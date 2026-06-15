import posixpath
import time
from typing import Optional
import ntpath

from Model.SwdlLogger import LoggerLoader
from Model.Jenkins import Jenkins
from Model.SWDL_Testing.Workspace_Manager import Workspace_Manager
from Model.EnumCollection import Topology
from Model.Masterdata import Testbench, Mainunit
from Model.Masterdata.OIA.MEB.MebTestbench import MebTestbench
from Model.Masterdata.OIA.MQB.MqbTestbench import MqbTestbench

from Model.Connections.ITG import ITG
from Model.Connections.ICC_Telnet import ICC_Telnet
from Model.Odis.Odis import Odis, OdisParser, OdisNode

from Model.File_Management.ResultLog import ResultLog
from Model.File_Management.FileReader import FileReader
from Model.File_Management.SyslogConverter import SyslogConverter

class DiagnoseLine:
    def __init__(self, odis_node):
        self.odis_node = odis_node
        self.coding_test = True
        self.sw_test = True
        self.coding_after_test = []

        self.sw_match = False
        self.fazit_match = False
        self.coding_passed = False
        self.test_passed = False

        #For import only
        self.software_version = ""
        self.fazit_sys = ""

        self.error_message = ''

class DiagnoseTest:
    def __init__(self, workspace: Workspace_Manager, odis: Odis, itg: ITG, icc_telnet: ICC_Telnet, testrun= "0"):
        self.logger = LoggerLoader().get_logger()
        self.odis = odis
        self.itg = itg
        self.icc_telnet = icc_telnet
        self.workspace = workspace
        self.testrun = testrun
        self.icc = Optional[Mainunit]
        self.testbench : Optional[MebTestbench] = None
        self.result_lines = []
        self.file = self.prepare_file()
        self.exit_message = ""

    def is_prod_test(self) -> bool:
        return "UOP" in self.icc.software_name

    def run(self):
        max_try = 3
        self.logger.info("Starting diagnose test")
        #pcap_filename = self.workspace.build + "_" + self.workspace.testrun + ".pcap"
        #self.logger.info(f"TCP-Dump stored at {pcap_filename}")
        #self.itg.tcpdump_start(pcap_filename)
        self.logger.info("Getting informations from mainunit")
        self.get_icc_information()
        self.get_fazit()
        for x in range(max_try):
            self.logger.info("Reading diagnose values from doip")
            nodes = self.odis.scan()
            self.logger.info("Parsing diagnose values")
            if self.icc.topology == Topology.MEB:
                self.testbench = OdisParser.create_testbench_oia_meb(nodes)
            elif self.icc.topology == Topology.MQBW:
                self.testbench = OdisParser.create_testbench_oia_mqb(nodes)
            if len(self.testbench.mainunit.odis_components) > 2:
                break
            else:
                self.logger.info(f"No icc components found. Wait 10 seconds and retry {str(x + 1)} of {max_try}.")
                time.sleep(10)
        self.logger.info("Searching icc nodes")
        self.transform_to_result()
        self.logger.info("Starting change coding test")
        self.changing_test()
        self.logger.info("validating results")
        self.validate_results()
        self.logger.info("Preparing result file")
        self.prepare_result()
        self.file.append_file()
        #self.itg.tcpdump_stop()
        self.logger.info("Finished diagnose test.")
        return self.exit_message

    def get_fazit(self):
        #No sys available in prod
        if self.is_prod_test():
            self.logger.info("Prod unit detected. Skipping fazit test.")
            self.icc.fazit = ""
            return

        max_tries = 3

        for i in range(max_tries):
            try:
                self.icc.fazit = self.icc_telnet.get_fazitid()
            except ValueError:
                continue
            except Exception as ex:
                self.logger.exception(ex)
                continue
            if len(self.icc.fazit) > 0:
                break

        if len(self.icc.fazit) == 0:
            ex = "Couldn't get fazit_sys from mainunit. Please check if the unit is available."
            raise Exception(ex)

        text = "fazit_sys: " + self.icc.fazit + "\n"
        self.logger.info(text)

    def get_icc_information(self):
        sys_path = self.itg.get_last_sys_log()
        filename = ntpath.basename(sys_path)
        directory = ntpath.dirname(sys_path)
        self.itg.copy_from_itg(itg_path=directory, itg_filename=filename, local_path=self.workspace.get_testrun_path())
        converter = SyslogConverter(full_path=str(posixpath.join(self.workspace.get_testrun_path(), filename)))
        self.icc = converter.get_oia_icc()

    def transform_to_result(self):
        for x in self.testbench.mainunit.odis_components:
            node = OdisParser.create_node_from_component(x)
            line = DiagnoseLine(odis_node=node)
            if x.odis_address == '0x1073':
                self.logger.info("Skipping 005F for coding because no test required.")
                line.coding_test = False
                self.logger.info("Skipping 005F for software-version match because no test required.")
                line.sw_test = False
            self.logger.info(F"Reached and added {node.get_node_from_address()}.")
            self.result_lines.append(line)

    def validate_results(self):
        for line in self.result_lines:
            self.validate_software(line)
            self.validate_fazit(line)
            self.validate_coding(line)
            if line.sw_match and line.fazit_match and line.coding_passed:
                line.test_passed = True
            else:
                self.exit_message = "One or more tests were not passed. Please check the result file for more information."

    def validate_software(self, line: DiagnoseLine):
        line.software_version = self.icc.software_name
        if not line.sw_test:
            line.sw_match = True
            return

        if "UOE" in line.software_version:
            if line.odis_node.software in line.software_version:
                line.sw_match = True
        elif "UOP" in line.software_version:
            if line.odis_node.software in line.software_version:
                line.sw_match = True
        else:
            if line.odis_node.software == "X001":
                line.sw_match = True

    def validate_fazit(self, line: DiagnoseLine):
        line.fazit_sys = self.icc.fazit
        if line.odis_node.fazit == line.fazit_sys or self.is_prod_test():
            line.fazit_match = True

    def validate_coding(self, line: DiagnoseLine):
        if not line.coding_test:
            line.coding_passed = True
            return  # <-- Explizites return hinzufügen!
        
        node = line.odis_node
        
        # Sicherheitsprüfung für leere Daten
        if not node.coding_hex or not line.coding_after_test:
            line.coding_passed = False
            line.error_message = "Missing coding data"
            return
        
        if len(node.coding_hex) == 0 or len(line.coding_after_test) == 0:
            line.coding_passed = False
            line.error_message = "Empty coding data"
            return
        
        # Jetzt ist der Zugriff auf [0] sicher
        if node.coding_hex[0] != line.coding_after_test[0]:
            line.coding_passed = True

    def changing_test(self):
        #self.deactivate_sfd()

        self.logger.info("Changing value")
        for line in self.result_lines:
            if not line.coding_test:
                continue
            try:
                line.coding_after_test = self.odis.test_coding(line.odis_node)
                self.logger.info(f"Coding finished for {line.odis_node.address}")
            except Exception as err:
                line.coding_after_test = line.odis_node.coding_hex
                line.error_message = err
                message = f"Failed writing coding to address {line.odis_node.address} with error {err}"
                self.logger.exception(message)

    def prepare_file(self) -> ResultLog:
        filename = "diagnose_result"
        file = ResultLog(self.workspace.get_testrun_path(), filename, testrun=self.testrun, ext=".csv")
        text = "Resultfile: " + Jenkins.jenkins_to_test_network(file.fullname)
        self.logger.info(text)
        return file

    def prepare_result(self):
        headers = ["Address", "ODX Name", "Part Nr.", "SW Version", "SW Odis", "HW", "FAZIT SYS", "FAZIT Odis"
            , "Coding", "Coding_After", "SW Match", "Fazit Match", "Coding passed", "Test passed", "Error"]

        # Header line
        header_line = ";".join(headers) + "\n"
        self.file.write_line(header_line)

        for node in self.result_lines:
            odis_node = node.odis_node

            row_line = (
                f"{odis_node.get_node_from_address()};"
                f"{odis_node.name};"
                f"{odis_node.part_number};"
                f"{node.software_version};"
                f"{odis_node.software};"
                f"{odis_node.hardware};"
                f"{node.fazit_sys};"
                f"{odis_node.fazit};"
                f"{odis_node.get_coding_formatted()};"
                f"{' '.join(node.coding_after_test)};"
                f"{node.sw_match};"
                f"{node.fazit_match};"
                f"{node.coding_passed};"
                f"{node.test_passed};"
                f"{node.error_message};"
                "\n"
            )
            self.file.write_line(row_line)

    @staticmethod
    def load_results_from_csv(path:str):
        logger = LoggerLoader().get_logger()
        diagnose_lines = []
        reader = FileReader()
        reader.load_from_path(path)

        for line in reader.content:
            try:
                line_array = line.split(';')
                if line_array[0] == "Address":
                    continue
                odis_node = OdisNode()
                diag_line = DiagnoseLine(odis_node)
                diagnose_lines.append(diag_line)
                odis_node.address = line_array[0]
                odis_node.name = line_array[1]
                odis_node.part_number = line_array[2]
                diag_line.software_version = line_array[3]
                odis_node.software = line_array[4]
                odis_node.hardware = line_array[5]
                diag_line.fazit_sys = line_array[6]
                odis_node.fazit = line_array[7]
                odis_node.coding_hex = line_array[8]
                diag_line.coding_after_test = line_array[9]
                diag_line.sw_match = line_array[10] == 'True'
                diag_line.fazit_match = line_array[11] == 'True'
                diag_line.coding_passed = line_array[12] == 'True'
                diag_line.test_passed = line_array[13] == 'True'
                diag_line.error_message = line_array[14]
            except Exception as err:
                logger.exception(err)
        return diagnose_lines
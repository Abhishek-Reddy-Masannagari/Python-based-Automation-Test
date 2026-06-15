import datetime
import time
from enum import Enum
import os
from typing import Optional
import ntpath
import posixpath

from Application import Application
from Model.Connections.ITG import ITG
from Model.Connections.ICC_Telnet import ICC_Telnet
from Model.Connections.ICC_ADB import ICC_ADB
from Model.Odis.Odis import Odis
from Model.File_Management.SyslogConverter import SyslogConverter
from Model.File_Management.FileManager import FileManager
from Model.File_Management.FileReader import FileReader
from Model.File_Management.ResultLog import ResultLog
from Model.File_Management.IVD_Analyser import IVD_Analyser, Main_mnf
from Model.SWDL_Testing.Workspace_Manager import Workspace_Manager
from Model.Project.OIA import OIA
from Model.Project.Backport import Backport
from Model.SwdlLogger import LoggerLoader
from Model.Jenkins import Jenkins
from Model.EnumCollection import Project, Topology, ExecutionType

def get_duration(total_seconds: float):
    hours = int(total_seconds // 3600)
    minutes = int((total_seconds % 3600) // 60)
    seconds = int(total_seconds % 60)

    return str(hours) + ":" + str(minutes) + ":" + str(seconds)

class CalculationResult(Enum):
    Successful = 0
    Failed = 1
    Running = 4

    @staticmethod
    def from_int(value:int) -> "CalculationResult":
        if value == 0:
            return CalculationResult.Successful
        elif value == 1:
            return CalculationResult.Failed
        elif value == 4:
            return CalculationResult.Running
        else:
            raise Exception("Not a valid status")

class IvdResult:
    def __init__(self, server_response: str = '', result_hash: [] = None):
        self.server_response = server_response
        if result_hash:
            self.result_hash = result_hash
        else:
            self.result_hash = []
        self.progress = 0
        self.status = CalculationResult.Running

    def convert_result(self):
        if len(self.result_hash) == 0:
            self.result_hash = self.get_hash_array()
        if len(self.result_hash) > 6:
            self.progress = self.get_progress()
            self.status = self.get_status()

    def get_hash_array(self):
        result = self.server_response.partition('response: [')[2]
        result = result.partition(']')[0]
        result_array = result.split(', ')
        return result_array

    def get_progress(self) -> int:
        progress_hash = self.result_hash[5]
        return int(progress_hash, 16)

    def get_status(self) -> CalculationResult:
        status_hash = self.result_hash[8]
        status = int(status_hash, 16)
        return CalculationResult.from_int(status)

    def get_ivd(self) -> str:
        result = ""
        for el in self.result_hash:
            result += el.replace(' ', '').replace('0x', '').zfill(2)
        return result[-64:]

class IvdComponent:
    def __init__(self, code: str, name: str, con):
        self.code = code
        self.name = name
        self.con = con
        self.calculated_value = ''
        self.errors = 0
        self.points = 1
        self.finished = False
        self.start = datetime.datetime.now()
        self.end = datetime.datetime.now()
        # There was a file-naming difference between clusters
        # In vr2 for example ICC-IVI_MQB_Rel_Manifest instead of LUM_V04007004BS_X001_ICCMRMVW8153V_V001_E.ecum
        # vr2 only exists for mqb. 0017 doesn't matter for this rule.
        if self.code == "813F":
            self.alternate_name = "SOUNDCUBE"
        elif self.code == "8125":
            self.alternate_name = "SYS"
        elif self.code == "8153":
            self.alternate_name = "IVI"
        else:
            self.alternate_name = ""

        #Import only
        self.medium_value = ''
        self.is_match = False

    def mark_start(self):
        self.start = datetime.datetime.now()

    def mark_stop(self):
        self.end = datetime.datetime.now()

    def get_total_seconds(self):
        return (self.end - self.start).total_seconds()

class IvdTest:
    max_errors = 10
    def __init__(self
                 , adb:ICC_ADB
                 , icc_telnet:ICC_Telnet
                 , itg:ITG
                 , workspace: Workspace_Manager
                 , expected_sw: str
                 , odis: Optional[Odis] = None
                 , testrun= "0"
                 , with_traces = False
                 , devices = "all"):
        self.adb = adb
        self.icc_telnet = icc_telnet
        self.odis = odis
        self.is_odis_con = False
        if self.odis:
            self.is_odis_con = True
        self.workspace = workspace
        self.testrun = testrun
        self.itg = itg
        self.expected_sw = expected_sw
        self.with_traces = with_traces
        self.project = OIA(self.workspace)
        self.logger = LoggerLoader().get_logger()

        self.file = self.prepare_file()
        self.global_result = self.prepare_global_file()
        self.create_header()
        self.ivd_analyser = IVD_Analyser(workspace_manager=self.workspace)

        self.exit_message = ""
        self.start = datetime.datetime.now()
        self.end = datetime.datetime.now()

        if self.is_odis_con:
            self.calculated_0017 = IvdComponent("0017", "cl", self.odis)
            self.calculated_813F = IvdComponent("813F", "snd", self.odis)
            self.calculated_8125 = IvdComponent("8125", "cn1", self.odis)
            self.calculated_8153 = IvdComponent("8153", "and", self.odis)
        else:
            self.calculated_0017 = IvdComponent("0017", "cl", self.icc_telnet)
            self.calculated_813F = IvdComponent("813F", "snd", self.icc_telnet)
            self.calculated_8125 = IvdComponent("8125", "cn1", self.icc_telnet)
            self.calculated_8153 = IvdComponent("8153", "and", self.adb)

        self.main_0017 = Main_mnf(code="0017", alternate_pattern="")
        self.main_813F = Main_mnf(code="813F", alternate_pattern=self.calculated_813F.alternate_name)
        self.main_8125 = Main_mnf(code="8125", alternate_pattern=self.calculated_8125.alternate_name)
        self.main_8153 = Main_mnf(code="8153", alternate_pattern=self.calculated_8153.alternate_name)

        self.components_download = [self.calculated_0017, self.calculated_813F,
                           self.calculated_8125, self.calculated_8153]

        if devices == "all":
            self.components = [self.calculated_0017, self.calculated_813F,
                          self.calculated_8125, self.calculated_8153]
        elif devices == "0017_cl":
            self.components = [self.calculated_0017]
        elif devices == "813f_snd":
            self.components = [self.calculated_813F]
        elif devices == "8125_cn1":
            self.components = [self.calculated_8125]
        elif devices == "8153_and":
            self.components = [self.calculated_8153]

    def validate(self):
        if self.project.is_prod() and not self.is_odis_con:
            # Adb diagtester doesn't work for prod
            raise Exception("Productive software detected. Serial/Adb calculation is not possible for productive. Please use Doip instead")

    def prepare_for_topology(self):
        if self.workspace.topology == Topology.MQBW:
            # 0017 Isn't required for MQB
            self.logger.info("MQB software detected. Removing 0017 because no delivery for MQB.")
            try:
                self.components_download.remove(self.calculated_0017)
                self.components.remove(self.calculated_0017)
            except:
                self.logger.debug("0017 not found.")

    # Logging
    def mark_start(self):
        self.start = datetime.datetime.now()

    def mark_stop(self):
        self.end = datetime.datetime.now()

    def get_total_seconds(self):
        return (self.end - self.start).total_seconds()

    def prepare_file(self) -> ResultLog:
        filename = "ivd_result"
        file = ResultLog(self.workspace.get_testrun_path(), filename, testrun=self.testrun)
        text = "Resultfile: " + Jenkins.jenkins_to_test_network(file.fullname)
        self.logger.info(text)
        return file

    def prepare_global_file(self) -> ResultLog:
        filename = "ivd_loop_result"
        file = ResultLog(self.workspace.path, filename, add_ts=False, ext=".csv")
        text = "Global_Resultfile: " + Jenkins.jenkins_to_test_network(file.fullname)
        self.logger.info(text)
        return file

    def create_header(self):
        if not self.global_result.file_exists():
            text = 'Testrun;Software;Topology;"0017";"813F";"8125";"8153";Total;All values matched; resultlog; Timestamp\n'
            self.global_result.write_and_flush(text)

    def add_global_result_line(self):
        text = self.testrun + ";"
        text += self.workspace.build + ";"
        text += self.workspace.topology.value + ";"
        text += get_duration(self.calculated_0017.get_total_seconds()) + ";"
        text += get_duration(self.calculated_813F.get_total_seconds()) + ";"
        text += get_duration(self.calculated_8125.get_total_seconds()) + ";"
        text += get_duration(self.calculated_8153.get_total_seconds()) + ";"
        text += get_duration(self.get_total_seconds()) + ";"

        if (self.calculated_0017.calculated_value == self.main_0017.value and self.calculated_813F.calculated_value == self.main_813F.value
            and self.calculated_8125.calculated_value == self.main_8125.value and self.calculated_8153.calculated_value == self.main_8153.value):
            text += "True;"
        else:
            text += "False;"

        text += self.file.fullname + ";"
        text += datetime.datetime.now().strftime("%d.%m.%Y, %H:%M:%S") + "\n"

        self.global_result.write_and_flush(text)

    def copy_logs(self):
        run_path = self.workspace.get_testrun_path()
        trace_path = self.workspace.get_testrun_trace_path()
        local_path = str(os.path.join(run_path, trace_path, ""))
        result = self.itg.copy_esotraces(local_path)
        self.logger.info(result)
        result = self.itg.copy_serial(local_path)
        self.logger.info(result)

    # Preparation
    def get_icc_information(self):
        sys_path = self.itg.get_last_sys_log()
        filename = ntpath.basename(sys_path)
        directory = ntpath.dirname(sys_path)
        self.itg.copy_from_itg(itg_path=directory, itg_filename=filename, local_path=self.workspace.get_testrun_path())
        converter = SyslogConverter(full_path=str(posixpath.join(self.workspace.get_testrun_path(), filename)))
        icc = converter.get_oia_icc()
        self.workspace.build = icc.software_name
        self.workspace.topology = icc.topology

    def download_files(self):
        text = "Starting download hashes from plugged in usb...\n"
        self.file.write_and_flush(text)
        self.logger.info(text)

        self.adb.connect()
        self.adb.download_main_zips(self.workspace.get_testrun_path())

        text = "Downloading finished\n"
        self.file.write_and_flush(text)
        self.logger.info(text)

    def download_files_from_network(self):
        medium_name = self.project.get_sw_name()
        sw_path = Jenkins(self.workspace.get_project()).get_jenkins_sw_path(medium_name)

        self.logger.debug(Application.ExecutionType.value)
        if Application.ExecutionType == ExecutionType.Exe:
            sw_path = Jenkins.jenkins_to_test_network(sw_path)
        self.logger.debug("SW-Path: " + sw_path)

        filemanager = FileManager(self.workspace)

        directory_exists = filemanager.directory_exists(sw_path)
        if not directory_exists:
            print_path = sw_path
            if Application.ExecutionType == ExecutionType.Jenkins:
                print_path = Jenkins.jenkins_to_test_network(print_path)
            self.logger.info(print_path + " not found.")
            self.logger.info("Trying to extract from J:.")
            self.prepare_files(filemanager, medium_name, sw_path)

        for component in self.components_download:
            try:
                filemanager.copy_files(sw_path, '*' + component.code + '*.zip', self.workspace.get_testrun_path())
            except FileNotFoundError as err:
                if component.alternate_name != "":
                    filemanager.copy_files(sw_path, '*' + component.alternate_name + '*.zip', self.workspace.get_testrun_path())
                else:
                    raise err

    def prepare_files(self, filemanager: FileManager, medium_name:str, target_path:str):
        files = []

        for component in self.components_download:
            files.append(component.code)
            if component.alternate_name != "":
                files.append(component.alternate_name)
        sw_base = self.project.get_sw_base()
        base_path = str(os.path.join(sw_base, self.workspace.build))
        if Application.ExecutionType == ExecutionType.Jenkins:
            base_path = Jenkins.build_network_to_jenkins(base_path)
        filemanager.extract_files(base_path, medium_name, files, target_path)

        print_path = os.path.join(base_path, medium_name)
        if Application.ExecutionType == ExecutionType.Jenkins:
            print_path = Jenkins.jenkins_to_build_network(print_path)
        self.logger.info("Files extracted from " + print_path + ".")

    def determine_project(self):
        if self.workspace.get_project() == Project.OIA:
            self.project = OIA(self.workspace)
        elif self.workspace.get_project() == Project.Backport:
            self.project = Backport(self.workspace)
        else:
            raise Exception(f"IVD hash not working for project {str(self.workspace.get_project())}")

    def read_main(self, main:Main_mnf):
        text = "Analysing " + main.code + "\n"
        self.file.write_and_flush(text)
        self.logger.info(text)

        self.ivd_analyser.read_main(main)
        text = main.code + " Build " + main.build + "\n"
        self.file.write_and_flush(text)
        self.logger.info(text)
        text = main.code + " Value " + main.value + "\n"
        self.file.write_and_flush(text)
        self.logger.info(text)

        if self.workspace.build != main.build:
            msg = "expected version: " + self.expected_sw + ". device version from usb: " + main.build
            raise VersionMismatch(msg=msg)

    def read_0017(self):
        if any(x.code == "0017" for x in self.components):
            self.read_main(self.main_0017)

    def read_813F(self):
        if any(x.code == "813F" for x in self.components):
            self.read_main(self.main_813F)

    def read_8125(self):
        if any(x.code == "8125" for x in self.components):
            self.read_main(self.main_8125)

    def read_8153(self):
        if any(x.code == "8153" for x in self.components):
            self.read_main(self.main_8153)

    # Calculation
    def start_calculation(self, component: IvdComponent):
        component.mark_start()
        component.con.stop_diagtest(component.name)
        time.sleep(1)
        component.con.start_diagtest(component.name)
        time.sleep(1)

    def stop_calculation(self, component: IvdComponent):
        component.finished = True
        component.mark_stop()
        text = component.name + " result: " + component.calculated_value + "\n"
        text += "Time spent: " + get_duration(component.get_total_seconds()) + "\n"
        self.logger.info(text)
        self.file.write_line(text)
        self.file.flush()

    def get_status(self, component: IvdComponent) -> IvdResult:
        if component.errors >= self.max_errors:
            text = "Maximal amount of errors (" + str(
                self.max_errors) + ") during calculation reached. Aborting calculation for device " + component.name + "!"
            component.finished = True
            raise Exception(text)

        response = component.con.result_diagtest(device=component.name)
        if self.is_odis_con:
            ivd_result = IvdResult(result_hash=response)
        else:
            ivd_result = IvdResult(server_response=response)

        if ivd_result.server_response == '' and len(ivd_result.result_hash) == 0:
            response = component.con.result_diagtest(device=component.name)
            if self.is_odis_con:
                ivd_result = IvdResult(result_hash=response)
                self.logger.debug("Odis_Result: " + str(response))
            else:
                ivd_result = IvdResult(server_response=response)
            if ivd_result.server_response == '' and len(ivd_result.result_hash) == 0:
                component.errors += 1
                return ivd_result
        ivd_result.convert_result()

        self.logger.debug("Resultarray: " + str(ivd_result.result_hash))

        # While calculating the answer should be 9 blocks
        # When answer is 3 blocks, the calculating has stopped for some reason and a restart is needed
        if len(ivd_result.result_hash) == 3:
            component.errors += 1
            self.start_calculation(component)

        self.logger.info("Diagtester calculating for device " + component.name + ". Status: " + str(ivd_result.status)
                         + ". Progress: " + str(ivd_result.progress) + ('.' * component.points))
        component.points += 1
        if component.points >= 4:
            component.points = 1
        if len(ivd_result.result_hash) == 0:
            component.errors += 1
            self.logger.info("No valid answer from mainunit found. Errorcount: " + str(component.errors))

        # Retry if calculation failed
        if ivd_result.status == CalculationResult.Failed:
            component.calculated_value = "Calculation returned status failed"
            component.finished = True

        return ivd_result

    def print_result(self, converted_result:str, main:Main_mnf):
        text = "\n------------------------" + main.code + "------------------------------\n"
        text += "Diag: " + converted_result + "\n"
        text += "Medium: " + main.value + "\n"
        if converted_result == main.value:
            text += "Match: True\n"
        else:
            text += "Match: False\n"
        self.file.write_and_flush(text)
        self.logger.info(text)

    def run(self):
        try:
            self.mark_start()
            #Preparing
            self.get_icc_information()
            self.determine_project()
            self.validate()
            self.prepare_for_topology()

            if len(self.components) == 0:
                self.logger.debug("Stopping ivd hash because no valid components found for given parameters")
                return

            if self.expected_sw == "":
                self.expected_sw = self.workspace.build
            elif self.expected_sw != self.workspace.build:
                msg = "expected version: " + self.expected_sw + ". Mainunit version: " + self.workspace.build
                raise VersionMismatch(msg=msg)

            self.download_files_from_network()

            #USB
            self.read_0017()
            self.read_813F()
            self.read_8125()
            self.read_8153()

            #pcap_filename = ""
            #if self.with_traces and self.is_odis_con:
            #    pcap_filename = self.workspace.build + "_" + self.workspace.testrun + ".pcap"
            #    self.itg.tcpdump_start(pcap_filename)

            #ICC
            # start for all devices
            for x in self.components:
                self.start_calculation(x)
                time.sleep(3)

            # check result for each component until all are finished
            result = False
            while not result:
                for x in self.components:
                    if x.finished:
                        continue
                    time.sleep(5)
                    try:
                        result = self.get_status(x)
                        if len(result.result_hash) >= 10:
                            x.calculated_value = result.get_ivd()
                            self.stop_calculation(x)
                    except Exception as err:
                        x.errors += 1
                        self.logger.exception(err)
                        self.file.write_line(str(err))
                        self.file.flush()

                result = all(value.finished for value in self.components)
            self.mark_stop()

            #Results
            self.print_result(self.calculated_0017.calculated_value, main=self.main_0017)
            self.print_result(self.calculated_813F.calculated_value, main=self.main_813F)
            self.print_result(self.calculated_8125.calculated_value, main=self.main_8125)
            self.print_result(self.calculated_8153.calculated_value, main=self.main_8153)

            self.add_global_result_line()

            if self.with_traces:
                #if self.is_odis_con:
                #    self.itg.tcpdump_stop()
                path = self.workspace.get_testrun_trace_path()
                if Application.ExecutionType == ExecutionType.Jenkins:
                    path = Jenkins.jenkins_to_test_network(path)
                self.logger.info("Copying traces to " + path)
                self.itg.copy_esotraces(self.workspace.get_testrun_trace_path())
                self.itg.copy_serial(self.workspace.get_testrun_trace_path())
                #if self.is_odis_con:
                #    try:
                #        self.itg.copy_tcpdump(self.workspace.get_testrun_trace_path(), filename=pcap_filename)
                #    except Exception as err:
                #        self.logger.exception(err)
                self.logger.info("Finished copying traces.")

            if (self.calculated_0017.calculated_value != self.main_0017.value
                or self.calculated_813F.calculated_value != self.main_813F.value
                or self.calculated_8125.calculated_value != self.main_8125.value
                or self.calculated_8153.calculated_value != self.main_8153.value):
                self.exit_message = "One or more tests were not passed. Please check the result file for more information."

        except Exception as err:
            self.logger.exception(err)
            self.file.write_line(str(err))
            self.file.flush()
            self.exit_message = err
            #if self.with_traces and self.is_odis_con:
            #    self.itg.tcpdump_stop()
        return self.exit_message

    @staticmethod
    def load_results_from_csv(path: str):
        logger = LoggerLoader().get_logger()
        reader = FileReader()
        reader.load_from_path(path)
        components = []
        comp_0017 = IvdComponent("0017", "cl", None)
        components.append(comp_0017)
        comp_813f = IvdComponent("813F", "snd", None)
        components.append(comp_813f)
        comp_8125 = IvdComponent("8125", "cn1", None)
        components.append(comp_8125)
        comp_8153 = IvdComponent("8153", "and", None)
        components.append(comp_8153)
        for comp in components:
            start_at = reader.find_index(f"------------------------{comp.code}------------------------------")
            if start_at:
                logger.info(f"Found: {comp.code}")
                comp.calculated_value = reader.content[start_at+1].replace("Diag: ", "")
                comp.medium_value = reader.content[start_at + 2].replace("Medium: ", "")
                comp.is_match = reader.content[start_at + 3].replace("Match: ", "") == "True\n"
            else:
                logger.info(f"Not found: {comp.code}")

        return components


class VersionMismatch(Exception):
    def __init__(self, msg):
        super().__init__(msg)
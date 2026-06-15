import os
import time
import subprocess
from time import perf_counter
from datetime import timedelta

from Application import Application
from Model.Odis.Odis import Odis
from Model.Odis.VAGDiagDefinitions import VAGNodeIdentifier
from Model.SWDL_Testing.FlashTest import FlashTest
from Model.Connections.Conmod_ADB import Conmod_ADB
from Model.SwdlLogger import LoggerLoader
from Model.File_Management.FileManager import FileManager
from Model.SWDL_Testing.Workspace_Manager import Workspace_Manager
from Model.Connections.ITG import ITG
from Model.Project.Conmod import ConmodVersion, Conmod
from Model.EnumCollection import ExecutionType
from Model.Jenkins import Jenkins


class ConmodPPEOdis(FlashTest):
    def __init__(self, itg: ITG, workspace: Workspace_Manager
                 , con_adb: Conmod_ADB, target_nad: str
                 , with_traces: bool = False
                 , is_downgrade = False, loop="0"):
        super().__init__(itg=itg, workspace=workspace, with_traces=with_traces
                         , is_downgrade=is_downgrade, loop=loop, with_summary=True)
        self.adb = con_adb
        self.logger = LoggerLoader().get_logger()
        self.version_before = ConmodVersion(partition="A")
        self.version_after = ConmodVersion(partition="A")
        self.con = Conmod(workspace=self.workspace)
        self.swdl_result.software_target = target_nad
        self.is_prod = False
        if self.con.is_prod_package():
            self.logger.info("Software package is productive software")
            self.is_prod = True
        else:
            self.logger.info("Software package is development software")


        self.sw_path = self.con.get_sw_path()
        if Application.ExecutionType == ExecutionType.Jenkins:
            self.sw_path = Jenkins.build_network_to_jenkins(self.sw_path)

    def flash_pdx(self, node: VAGNodeIdentifier):
        if self.with_traces:
            self.logger.info("Deleting traces...")
            self.itg.delete_serial()
            self.itg.delete_esotraces()
            self.itg.delete_conmod_lum()
            self.logger.info("Traces deleted. Rebooting...")

        self.logger.info("Getting installed versions...")
        self.get_version(self.version_before)
        self.logger.info("NAD: " + self.version_before.version)
        self.logger.info("IOC: " + self.version_before.ioc)
        self.logger.info("WUC: " + self.version_before.wuc)
        self.logger.info("HW: " + self.version_before.hw)
        self.swdl_result.software_base = self.version_before.version
        self.swdl_result.hardware = self.version_before.hw

        self.logger.info(f'Searching for pdx file...')
        filemanager = FileManager(workspace=self.workspace)
        files = filemanager.find_filenames_only(self.workspace.get_sw_path(), "*.pdx")
        if len(files) == 0:
            self.logger.info("No pdx files found. Exiting...")
            exit(0)
        filename = files.pop()
        self.logger.info(f'Found {filename}')

        self.logger.info(f'Start flashing software ' + filename)
        path_to_medium = self.workspace.get_sw_path() + '/' + filename
        self.logger.info("Starting update...")
        pcap_filename = self.workspace.build + "_" + self.workspace.testrun + ".pcap"
        start_time = perf_counter()
        try:
            if self.with_traces:
                self.itg.tcpdump_start(pcap_filename)
            odis = Odis(itg=self.itg)
            results = odis.scan()
            print(results)
            odis.flash(path=path_to_medium, node=node)
            self.swdl_result.error_code = 0
        except Exception as err:
            self.logger.exception(err)
        finally:
            if self.with_traces:
                self.itg.tcpdump_stop()

        elapsed_time = perf_counter() - start_time
        self.swdl_result.duration = str(timedelta(seconds=elapsed_time))
        self.logger.info("Time elapsed: " + self.swdl_result.duration)

        self.logger.info("Update finished.")

        if self.with_traces:
            path = self.workspace.get_testrun_trace_path()
            if Application.ExecutionType == ExecutionType.Jenkins:
                path = Jenkins.jenkins_to_test_network(path)
            self.swdl_result.trace_path = path
            self.logger.info("Copying traces to " + path)
            try:
                self.itg.copy_esotraces(self.workspace.get_testrun_trace_path(), pattern="conmod*")
            except Exception as err:
                self.logger.exception(err)
            try:
                self.itg.copy_serial(self.workspace.get_testrun_trace_path(), pattern="*CM*")
            except Exception as err:
                self.logger.exception(err)
            try:
                self.itg.copy_tcpdump(self.workspace.get_testrun_trace_path(), filename=pcap_filename)
            except Exception as err:
                self.logger.exception(err)
            self.logger.info("Finished copying traces.")

        self.logger.info("Waiting 30 seconds for adb...")
        time.sleep(30)

        self.adb.reset_serial()
        self.logger.info("Getting installed versions...")
        self.get_version(self.version_after)
        self.logger.info("NAD: " + self.version_after.version)
        self.logger.info("IOC: " + self.version_after.ioc)
        self.logger.info("WUC: " + self.version_after.wuc)
        self.logger.info("HW: " + self.version_after.hw)
        self.swdl_result.software_result = self.version_after.version

        if self.swdl_result.error_code == 0:
            if not self.version_after or self.version_after.version == "":
                self.swdl_result.error_code = -2
                self.swdl_result.error_message = "Couldn't get version. Please set confirm manually and change errorcode to 0 for success and -1 for failed."
            elif self.swdl_result.software_target != self.swdl_result.software_result:
                # If not the nad but the whole package was given then try to match at least ioc version
                # Mostly defined for downgrade
                if Conmod.is_full_package_name_by_param(self.swdl_result.software_target):
                    if not (self.version_after.ioc in self.swdl_result.software_target):
                        self.swdl_result.error_code = -1
                        self.swdl_result.error_message = "Unexpected Version after Update"
                else:
                    self.swdl_result.error_code = -1
                    self.swdl_result.error_message = "Unexpected Version after Update"

        self.logger.info("Updating global result file...")
        self.add_global_result_line()
        if self.with_traces:
            self.zip_traces()
        if self.swdl_result.error_code != 0:
            exit(42)

    def itg_delete_traces(self):
        self.itg.delete_serial()
        self.itg.delete_esotraces()

    def get_version(self, info: ConmodVersion):
        points = 1
        ret_val = False

        self.logger.info("Getting version info for " + info.partition + ".")
        if self.is_prod:
            result = self.adb.get_version_text_prod()
        else:
            result = self.adb.get_version_text()
        self.logger.debug(result)
        info.get_version(result)

        while not ret_val:
            self.logger.info("Getting version info for " + info.partition + ('.' * points))
            points += 1
            if points >= 4:
                points = 1
            if self.is_prod:
                result = self.adb.get_version_text_prod()
            else:
                result = self.adb.get_version_text()
            self.logger.debug(result)
            ret_val = info.get_version(result)
            time.sleep(5)

    def copy_files_to_itg(self, target_dir, source_dir):
        mkdir_result = self.itg.write_command(f"mkdir -p {target_dir}")
        self.logger.debug(mkdir_result)
        source_path = os.path.join(self.workspace.get_sw_path(), source_dir)
        result = self.itg.copy_to_itg(str(source_path), target_dir)
        self.logger.debug(result)
        self.logger.info(f"Copied software to {target_dir}")

    def prepare_pdx(self):
        self.download_sw()
        #Creating does only work on windows, not on linux (Jenkins)
        self.create_pdx()

    def download_sw(self):
        file_manager = FileManager(self.workspace)

        self.logger.info("Start downloading software from " + self.con.get_sw_path())

        self.logger.debug("Jenkins_path: " + self.con.get_sw_path())
        update_medium = self.con.get_ppe_swdl_blocks()
        medium_full = self.workspace.get_sw_path() + "/" + update_medium
        tests_file = self.con.get_ppe_tests()
        tests_full = self.workspace.get_sw_path() + "/" + tests_file

        file_manager.copy_sw(self.sw_path, update_medium, extension=".tgz")
        file_manager.copy_sw(self.sw_path, tests_file, extension=".zip")
        self.logger.info("Finished downloading software to " + self.workspace.get_sw_path())

        file_manager.extract_zip(tests_full + '.zip'
                                 , tests_full)
        self.logger.info("Finished extracting tools to " + tests_full)

        medium_target = tests_full + "/pdx_creator/scripts/"
        file_manager.copy_file(source_full=medium_full + ".tgz", target_full=medium_target)
        self.logger.info("Copied medium to " + medium_target)

    def create_pdx(self):
        cmd = f"python3 -u {self.con.get_ppe_tests_starter_script()} {self.con.get_ppe_swdl_blocks_script_target()}"
        proc = subprocess.Popen(cmd, shell=True, text=True)
        proc.communicate()
        self.logger.info(f"Pdx created")
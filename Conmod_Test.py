import time
import os
import datetime

from py7zr import SevenZipFile
import ntpath
import tarfile
from time import perf_counter
from datetime import timedelta

from Application import Application
from Model.Connections.Conmod_ADB import Conmod_ADB
from Model.Connections.Conmod_WUC import Conmod_WUC
from Model.Project.Conmod import Conmod, ConmodVersion
from Model.EnumCollection import ExecutionType
from Model.Jenkins import Jenkins
from Model.File_Management.FileManager import FileManager
from Model.File_Management.ResultLog import ResultLog
from Model.File_Management.IOCTraceConverter import IOCTraceConverter
from Model.SWDL_Testing.Workspace_Manager import Workspace_Manager
from Model.SwdlLogger import LoggerLoader
from Model.Connections.ITG import ITG
from Model.File_Management.ConmodAnalyser import ConmodAnalyser
from Model.Result import Result

class Conmod_Test:
    def __init__(self, itg: ITG, workspace: Workspace_Manager
                 , con_adb: Conmod_ADB, con_wuc:Conmod_WUC
                 , testrun: str, target_sw: str, with_traces: bool
                 , loop = "0"
                 , clean_up_after: bool = False):
        self.itg = itg
        self.workspace = workspace
        self.con = Conmod(self.workspace)
        self.adb = con_adb
        self.wuc = con_wuc
        self.logger = LoggerLoader().get_logger()
        self.itg_path = ''
        self.testrun = testrun
        self.with_traces = with_traces
        self.clean_up_after = clean_up_after
        self.flash_log = ''
        self.result = Result()
        self.duration = ''
        self.target_sw = target_sw
        self.loop = loop
        self.loop_file = None

        self.global_result = self.prepare_global_file()
        if self.loop != "0":
            self.loop_file = self.prepare_loop_file()
        self.create_header()

        self.sw_path = self.con.get_sw_path()
        if Application.ExecutionType == ExecutionType.Jenkins:
            self.sw_path = Jenkins.build_network_to_jenkins(self.sw_path)

        self.version_a = ConmodVersion(partition="A")
        self.version_b = ConmodVersion(partition="B")
        self.version_after = ConmodVersion(partition="A")

    def is_success(self):
        return self.result.error_code == 0

    def prepare_global_file(self) -> ResultLog:
        filename = "conmod_flash_result"
        file = ResultLog(self.workspace.get_build_path(), filename, add_ts=False, ext=".csv")
        text = "Global_Resultfile: " + Jenkins.jenkins_to_test_network(file.fullname)
        self.logger.info(text)
        return file

    def prepare_loop_file(self) -> ResultLog:
        folder_path = self.con.get_loop_path(self.loop)
        filename = f"conmod_flash_result"
        if not os.path.exists(folder_path):
            os.mkdir(folder_path)
        file = ResultLog(folder_path, filename, add_ts=False, ext=".csv")
        self.logger.info("Loop_Resultfile: " + Jenkins.jenkins_to_test_network(file.fullname))
        return file

    def create_header(self):
        text = 'Testrun;Hardware;Target Software;Base;Software;Installationtype;Result;Error Code;Message;Duration;Tracepath;Timestamp\n'
        if not self.global_result.file_exists():
            self.global_result.write_and_flush(text)
        if self.loop_file and not self.loop_file.file_exists() and self.loop != "0":
            self.loop_file.write_and_flush(text)

    def add_global_result_line(self, is_ifu = False):
        text = self.testrun + ";"
        text += self.version_a.hw + ";"
        text += self.workspace.build + ";"
        text += self.version_a.version + ";"
        text += self.version_after.version + ";"

        if self.version_a.version == self.workspace.build:
            text += "Equalgrade"
        else:
            text += "Upgrade"
        if is_ifu:
            text += "Downgrade"
        text += ";"

        if self.is_success():
            text += "True"
        else:
            text += "False"
        text += ";"
        text += str(self.result.error_code) + ";"
        text += self.result.error_message + ";"
        text += self.duration + ";"

        path = self.workspace.get_testrun_path()
        if Application.ExecutionType == ExecutionType.Jenkins:
            path = Jenkins.jenkins_to_test_network(path)
        text += path + ";"

        text += datetime.datetime.now().strftime("%d.%m.%Y, %H:%M:%S") + "\n"

        self.global_result.write_and_flush(text)
        if self.loop != "0":
            self.loop_file.write_and_flush(text)

    def get_version_short(self, info: ConmodVersion):
        points = 1
        result = ""
        ret_val = False

        self.logger.info("Getting version info for " + info.partition + ".")
        result = self.adb.get_version_text()
        self.logger.debug(result)
        info.get_version(result)

        while not ret_val:
            self.logger.info("Getting version info for " + info.partition + ('.' * points))
            points += 1
            if points >= 4:
                points = 1
            result = self.adb.get_version_text()
            self.logger.debug(result)
            ret_val = info.get_version(result)
            time.sleep(5)

    def get_version_long(self, info: ConmodVersion):
        points = 1
        result = ""
        ret_val = False

        self.wuc.reboot()
        time.sleep(1)
        self.wuc.login()
        self.wuc.switch_partition(info.partition)
        time.sleep(1)
        self.wuc.reboot()
        self.logger.info("WUC reboot has been sent. Waiting 10 seconds before continuing.")
        time.sleep(10)

        while not ret_val:
            self.logger.info("Getting version info for " + info.partition + ('.' * points))
            points += 1
            if points >= 4:
                points = 1
            result = self.adb.get_version_text()
            self.logger.debug(result)
            ret_val = info.get_version(result)
            time.sleep(5)

    def get_versions(self):
        self.get_version_long(self.version_a)
        self.logger.info("NAD: " + self.version_a.version)
        self.logger.info("IOC: " + self.version_a.ioc)
        self.logger.info("WUC: " + self.version_a.wuc)
        self.logger.info("HW: " + self.version_a.hw)
        time.sleep(5)
        self.adb.reset_serial()
        self.get_version_long(self.version_b)
        self.logger.info("NAD: " + self.version_b.version)
        self.logger.info("IOC: " + self.version_b.ioc)
        self.logger.info("WUC: " + self.version_b.wuc)
        self.logger.info("HW: " + self.version_a.hw)

    def download_sw(self):
        file_manager = FileManager(self.workspace)

        self.logger.info("Start downloading software to " + self.sw_path)

        self.logger.debug("Jenkins_path: " + self.sw_path)
        update_medium = self.con.get_update_medium_filename()
        tools_path = self.con.get_tools_filename()

        file_manager.copy_sw(self.sw_path, update_medium, extension=".tgz")
        file_manager.copy_sw(self.sw_path, tools_path, extension=".7z")
        self.logger.info("Finished downloading software to " + self.sw_path)

    def extract_tar(self, tar_url, extract_path): # Conmod_Test (maybe not needed at all)
        self.logger.info(f"Extracting to {extract_path}")
        tar = tarfile.open(tar_url, 'r')
        for item in tar:
            tar.extract(item, extract_path)

    def unpack_sw_archives(self):
        path = str(os.path.join(self.workspace.get_sw_path(), self.con.get_tools_filename()))
        self.logger.info("Start extracting software to " + path)
        cm_tools_full_path = path + ".7z"
        unpacked_tools_path = path
        self.logger.info(f"Extracting to {unpacked_tools_path}")
        with SevenZipFile(cm_tools_full_path, 'r') as zip_ref:
            zip_ref.extractall(unpacked_tools_path)
        self.logger.info("Finished extracting software to " + path)

    def copy_sw_to_itg(self, target_dir, source_dir):
        self.logger.info("Copying software to itg...")
        mkdir_result = self.itg.write_command(f"mkdir -p {target_dir}")
        self.logger.debug(mkdir_result)
        source_path = os.path.join(self.workspace.get_sw_path(), source_dir)
        result = self.itg.copy_to_itg(str(source_path), target_dir)
        self.logger.debug(result)
        self.logger.info(f"Copied software to {target_dir}")
        #self.itg_path = target_dir

    def ifu_prepare_sw(self):
        file_manager = FileManager(self.workspace)
        ifu_sw_zip = self.con.get_ifu_sw_folder() + ".zip"
        target_dir = self.workspace.get_sw_path()
        self.logger.debug(ifu_sw_zip)
        self.logger.debug(f"Target: {target_dir}")
        path_to_sw_zip = os.path.join(target_dir, ifu_sw_zip)
        self.logger.debug(f"Source {path_to_sw_zip}")
        file_manager.extract_zip(path_to_sw_zip, target_dir)

    def copy_medium_to_tools(self):
        file_manager = FileManager(self.workspace)
        tools_filename = self.con.get_tools_filename()
        medium_name = self.con.get_update_medium_filename()
        source = str(os.path.join(self.workspace.get_sw_path(), medium_name + ".tgz"))
        target = str(os.path.join(self.workspace.get_sw_path(), tools_filename, medium_name + ".tgz"))
        file_manager.copy_file(source, target)
        self.logger.info("Copied medium to tools folder.")

    def lum_prepare_sw(self):
        self.workspace.create_if_not_exists(self.workspace.get_sw_path())
        self.download_sw()
        self.unpack_sw_archives()
        self.copy_medium_to_tools()
        self.modify_adb_py()

    def modify_adb_py(self):
        file_manager = FileManager(self.workspace)
        tools_filename = self.con.get_tools_filename()
        file = str(os.path.join(self.workspace.get_sw_path(), tools_filename, "lum_utils", "adb.py"))
        self.logger.info("Start modifying file " + file)
        file_manager.modify_adb_to_unix(file)
        self.logger.info("Finished modifying file " + file)

    def copy_flash_log(self, file_pattern: str):
        self.logger.debug("Searching file...")
        result = self.itg.find_files(ITG.path_home, file_pattern).stdout
        self.logger.debug(result)
        files = result.split('\n')
        file = sorted(files)[-1]
        self.logger.debug("Found file " + file)
        filename = ntpath.basename(file)
        path = self.workspace.get_testrun_trace_path()
        target_file = os.path.join(path, filename)
        self.logger.debug("Copying to " + str(path))
        self.itg.copy_from_itg(ITG.path_home, filename, str(path))
        self.flash_log = target_file

    def get_harman_logs(self):
        path_to_sw = f"{ITG.path_swdl}/{self.workspace.build}/SWUP_{self.workspace.build}"
        harman_result = self.itg.find_files(path_to_sw, "Harman_flashing_*.log").stdout
        all_harman_files = harman_result.split('\n')
        harman_files = sorted(all_harman_files)[-2:]
        filename = ""
        for file in harman_files:
            if file == '':
                continue
            self.logger.debug("Found file " + file)
            filename = ntpath.basename(file)
        path = self.workspace.get_testrun_trace_path()
        self.logger.debug("Copying to " + str(path))
        if filename == "":
            self.logger.error("No harman log was found")
        else:
            self.itg.copy_from_itg(path_to_sw, filename, str(path))

    def create_outputs_and_reactions(self):
        outputs_reactions = dict()
        # add reactions to certain outputs
        # format:
        outputs_reactions["[update         ] Error: Failed to wait for an adb device: adb program timed out"] = {"count": 3, "reaction": self.wuc.reboot}
        return outputs_reactions

    def copy_coredumps(self, old_coredumps: bool):
        self.adb.reset_serial()
        new_coredumps = self.adb.pull_conmod_coredumps()
        self.logger.info("Copying Core dumps")
        path = self.workspace.get_testrun_trace_path()
        try:
            if old_coredumps:
                self.itg.copy_from_itg("/home/root/old_core", "*", f"{path}/old_core")
            if new_coredumps:
                self.itg.copy_from_itg("/home/root/core", "*", f"{path}/new_core")
        except Exception as err:
            self.logger.exception(err)

    def lum_start_update(self):
        tools_filename = self.con.get_tools_filename()
        medium_name = self.con.get_update_medium_filename()
        path_to_script = os.path.join(ITG.path_swdl, tools_filename, 'flash_conmod_lum.py')
        path_to_medium = os.path.join(ITG.path_swdl, tools_filename, medium_name + '.tgz')
        start_time = perf_counter()
        cmd = 'python3 -u ' + str(path_to_script) + " " + str(path_to_medium)
        # communicate_and_react is not needed currently
        # can be used instead of communicate if certain output needs a reaction
        self.itg.communicate_and_react(cmd, self.create_outputs_and_reactions())
        #self.itg.communicate(cmd)
        elapsed_time = perf_counter() - start_time
        self.duration = str(timedelta(seconds=elapsed_time))
        self.logger.info("Time elapsed: " + self.duration)

    def ifu_start_update(self, full, flag: str=""):
        path_to_sw = f"{ITG.path_swdl}/{self.workspace.build}/SWUP_{self.workspace.build}"
        self.logger.debug(path_to_sw)
        path_to_script = f"{path_to_sw}/flash_partitions.py {flag}"
        self.logger.debug(f"Script Path: {path_to_script}")
        start_time = perf_counter()
        cmd = f"python3 -u {path_to_script}"
        self.itg.communicate(cmd)
        if full:
            for i in range(2):
                path_to_harman = f"{path_to_sw}/flash_conmod_harman.py"
                cmd2 = f"cd {path_to_sw}; python3 -u {path_to_harman} -ha harman"
                self.itg.communicate(cmd2)
        elapsed_time = perf_counter() - start_time
        self.duration = str(timedelta(seconds=elapsed_time))
        self.logger.info("Time elapsed: " + self.duration)

    # Tracing
    def prepare_tracing(self, with_coredumps: bool, is_lum: bool):
        old_coredumps = None
        self.logger.info("Deleting traces...")
        self.itg.delete_serial()
        self.itg.delete_esotraces()
        if is_lum:
            self.itg.delete_conmod_lum()
        if with_coredumps:
            self.itg.delete_coredumps()
            self.check_adb_forwarding()
            old_coredumps = self.adb.pull_conmod_coredumps()
            if old_coredumps:
                self.itg.write_command("mv /home/root/core /home/root/old_core")
                self.adb.delete_conmod_core_dumps()
        self.logger.info("Traces deleted. Rebooting...")
        self.wuc.reboot()
        self.adb.reset_serial()
        return old_coredumps

    def collect_traces(self, old_coredumps: bool) -> None:
        eso_traces = True
        serial_traces = True
        if not old_coredumps is None:
            self.copy_coredumps(old_coredumps)
        path = self.workspace.get_testrun_path()
        if Application.ExecutionType == ExecutionType.Jenkins:
            path = Jenkins.jenkins_to_test_network(path)
        self.logger.info("Copying traces to " + path)
        try:
            self.itg.copy_esotraces(self.workspace.get_testrun_trace_path(), pattern="conmod*")
        except FileNotFoundError as err:
            self.logger.exception(err)
            eso_traces = False
            self.logger.debug(f"no esotraces were found: esotrace {eso_traces}")
        except Exception as err:
            self.logger.exception(err)
        try:
            self.itg.copy_serial(self.workspace.get_testrun_trace_path(), pattern="*CM*")
        except FileNotFoundError as err:
            self.logger.exception(err)
            serial_traces = False
            self.logger.debug(f"no serial traces were found: serial traces {serial_traces}")
        except Exception as err:
            self.logger.exception(err)
        self.logger.info("Finished copying traces.")
        if self.loop != "0":
            if not serial_traces or not eso_traces:
                try:
                    self.itg.copy_itk_log(self.workspace.get_testrun_path())
                    self.log_restart()
                except Exception as e:
                    self.logger.error(e)
                self.itg.restart_meb()
                self.adb.reset_serial()
        if serial_traces:
            self.convert_ioc_traces()

    def pull_v2x_core_if_needed(self):
        if "V2X" in self.result.error_message:
            coredump_available = self.adb.pull_v2x_core()
            if coredump_available:
                foldername = Conmod.v2x_tmp_coredump_folder
                self.itg.copy_from_itg(f"/home/root/{foldername}", "*", f"{self.workspace.get_testrun_trace_path()}/{foldername}")

    def convert_ioc_traces(self):
        file_manager = FileManager(self.workspace)
        try:
            tr_file = file_manager.find_files(path=self.workspace.get_sw_path(), pattern="*.tr")[0]
            ioc_files = sorted(file_manager.find_files(path=self.workspace.get_testrun_trace_path(), pattern="tty-CM-IOC-*"))
            i = 1
            for ioc_file in ioc_files:
                output_file = os.path.join(self.workspace.get_testrun_trace_path(), f"IOC{i}.txt")
                ioc = IOCTraceConverter(log_name=ioc_file, tr_name=tr_file, output_file=output_file)
                ioc.run()
                i += 1
        except Exception as e:
            self.logger.error(e)

    def log_restart(self):
        path = os.path.join(self.workspace.get_build_path(), "restart_log.txt")
        with open(path, "a+") as f:
            f.write(f"ITG was rebooted at {datetime.datetime.now()}\n")
            path = self.workspace.get_testrun_path()
            if Application.ExecutionType == ExecutionType.Jenkins:
                path = Jenkins.jenkins_to_test_network(path)
            f.write(f"ITK log was copied to {path}\n")

    def ifu_clean_up(self):
        file_manager = FileManager(self.workspace)
        file_manager.delete_sw(self.con.get_ifu_sw_folder(), ".zip")
        target_dir = f"{ITG.path_swdl}/{self.workspace.build}"
        self.itg.delete_from_itg(target_dir, "")

    def sw_on_itg(self, pattern = ""):
        if pattern != "":
            path = f"{ITG.path_swdl}/{self.workspace.build}"
        else:
            path = ITG.path_swdl
            pattern = f"{self.workspace.build}_conmodtools"
        result = self.itg.find_files(path, pattern)
        folder = f"{path}/{pattern}"
        if folder in result.stdout:
            self.logger.info("Software was found on the ITG")
            return True
        self.logger.info("Software was not found on the ITG")
        return False

    def lum_get_result(self):
        self.get_version_short(self.version_after)
        conmod_analyser = ConmodAnalyser(workspace=self.workspace)
        conmod_analyser.load_lum_traces_log(self.flash_log)
        self.result = conmod_analyser.get_result()
        if not self.is_success():
            try:
                esotrace_files = self.get_esotrace_files()
                self.result = conmod_analyser.get_error(esotrace_files)
                self.logger.info("Errorcode: " + str(self.result.error_code))
                self.logger.info("Errormessage: " + str(self.result.error_message))
                self.logger.debug(self.result)
            except Exception as err:
                self.logger.exception(err)

    def ifu_get_result(self):
        conmod_analyser = ConmodAnalyser(workspace=self.workspace)
        self.logger.debug(f"Flashlog: {self.flash_log}")
        conmod_analyser.load_ifu_traces_log(self.flash_log)
        self.result = conmod_analyser.get_result()

    def get_latest_esotrace_file(self):
        file_list = os.listdir(self.workspace.get_testrun_trace_path())
        for file in file_list:
            if "conmod" in file and "@" in file and ".esotrace" in file:
                return file
        self.logger.error("No esotrace file was detected")
        return None

    def get_esotrace_files(self):
        file_list = os.listdir(self.workspace.get_testrun_trace_path())
        list = []
        for file in file_list:
            if "conmod" in file and ".esotrace" in file and not "V2X" in file:
                list.append(file)
        file_list_sorted = sorted(list)
        return file_list_sorted

    def ifu_get_harman_results(self):
        file_manager = FileManager(workspace=self.workspace)
        path = self.workspace.get_testrun_trace_path()
        logs = file_manager.find_files(str(path), "Harman_flashing_*.log")
        failed = 0
        for log in logs:
            self.logger.info(f"Found log {log}")
            with open(log) as file:
                lines = file.readlines()
                for line in lines:
                    if "FlashingStatus" in line:
                        line_elements = line.split(" ")[-2:]
                        self.logger.info(f"{line_elements[0]} {line_elements[1]}")
                        if log == logs[1] and "FAILED" in line:
                            failed = 1
        return failed

    def get_topology(self):
        if "MEB" in self.workspace.build:
            self.logger.info("Topology MEB was detected")
            return "MEB"
        elif "MQB" in self.workspace.build:
            self.logger.info("Topology MQB was detected")
            return "MQB"
        else:
            self.logger.error("No Topology was found in the buildname")
            return ""

    def prep_lum_prepare_sw(self, topology):
        file_manager = FileManager(self.workspace)
        lum_sw_zip = self.con.get_prep_lum_sw_folder(topology) + ".zip"
        target_dir = f"{self.workspace.get_sw_path()}/{self.con.get_prep_lum_sw_folder(topology)}"
        self.logger.debug(lum_sw_zip)
        self.logger.debug(f"Target: {target_dir}")
        path_to_sw_zip = os.path.join(self.workspace.get_sw_path(), lum_sw_zip)
        self.logger.debug(f"Source {path_to_sw_zip}")
        file_manager.extract_zip(path_to_sw_zip, target_dir)
        self.prep_lum_modify_adb_py(topology)

    def prep_lum_modify_adb_py(self, topology):
        file_manager = FileManager(self.workspace)
        folder = self.con.get_prep_lum_sw_folder(topology)
        file = str(os.path.join(self.workspace.get_sw_path(), folder, "lum_utils", "adb.py"))
        self.logger.info("Start modifying file " + file)
        file_manager.modify_adb_to_unix(file)
        self.logger.info("Finished modifying file " + file)

    def prep_lum_start_update(self, topology):
        update_medium_folder = f"{ITG.path_swdl}/{self.workspace.build}/{self.con.get_prep_lum_sw_folder(topology)}"
        py_file = f"{update_medium_folder}/flash_conmod_lum.py"
        start_time = perf_counter()
        cmd = f"python3 -u {py_file} {update_medium_folder}"
        self.itg.communicate(cmd)
        elapsed_time = perf_counter() - start_time
        self.duration = str(timedelta(seconds=elapsed_time))
        self.logger.info("Time elapsed: " + self.duration)

    def check_adb_forwarding(self):
        if not self.adb.check_adb_workaround():
            self.adb.start_adb_workaround()
            time.sleep(13)

    def zip_traces(self):
        filemanager = FileManager(self.workspace)
        try:
            filemanager.create_7z_archive(self.workspace.get_testrun_trace_path(), f"{self.workspace.get_testrun_trace_path()}.7z")
            filemanager.delete_folder(self.workspace.get_testrun_trace_path())
        except Exception as err:
            self.logger.exception(err)

    def split_ifu_start(self, full):
        self.logger.info("Starting WNC Update")
        self.ifu_start_update(full=False, flag="--noESO")
        self.logger.info("Copying flash log...")
        self.copy_flash_log(file_pattern="flash_partitions*.log")
        self.ifu_get_result()
        if self.result.error_code != 0:
            exit(42)
        time.sleep(70)
        self.logger.info("Starting NAD Update")
        self.ifu_start_update(full=full, flag="--noWNC")

    def lum_run(self):
        if self.with_traces:
            old_coredumps = self.prepare_tracing(with_coredumps=True, is_lum=True)

        self.logger.info("Getting installed versions...")
        self.get_version_short(self.version_a)
        self.logger.info("NAD: " + self.version_a.version)
        self.logger.info("IOC: " + self.version_a.ioc)
        self.logger.info("WUC: " + self.version_a.wuc)
        self.logger.info("HW: " + self.version_a.hw)

        sw_already_prepared = self.workspace.exists_sw_path(self.con.get_tools_filename())
        if not self.sw_on_itg():
            if not sw_already_prepared:
                self.logger.info("Start preparing Software in " + self.workspace.get_sw_path())
                self.lum_prepare_sw()
            else:
                self.logger.info("Software found in " + self.workspace.get_sw_path())
            self.copy_sw_to_itg(target_dir=ITG.path_swdl, source_dir=self.con.get_tools_filename())

        self.logger.info("Starting update...")
        self.lum_start_update()
        self.logger.info("Update finished.")

        if self.with_traces:
            self.collect_traces(old_coredumps=old_coredumps)
        self.logger.info("Copying flash log...")
        self.copy_flash_log(file_pattern="flash_conmod_lum*.log")
        self.lum_get_result()
        self.logger.info("Updating global result file...")
        self.add_global_result_line()
        if self.with_traces:
            if self.result.error_code != 0:
                self.pull_v2x_core_if_needed()
            self.zip_traces()
        if self.result.error_code != 0:
            exit(42)

    def ifu_run(self, full, split):
        if self.with_traces:
            self.prepare_tracing(with_coredumps=False, is_lum=False)

        self.logger.info("Getting installed versions...")
        self.get_version_short(self.version_a)
        self.logger.info("NAD: " + self.version_a.version)
        self.logger.info("IOC: " + self.version_a.ioc)
        self.logger.info("WUC: " + self.version_a.wuc)
        self.logger.info("HW: " + self.version_a.hw)

        sw_already_prepared = self.workspace.exists_sw_path(self.con.get_ifu_sw_folder())
        if not self.sw_on_itg(f"SWUP_{self.workspace.build}"):
            if not sw_already_prepared:
                self.logger.info("Start preparing Software in " + self.workspace.get_sw_path())
                self.ifu_prepare_sw()
            else:
                self.logger.info("Software found in " + self.workspace.get_sw_path())
            self.copy_sw_to_itg(target_dir=f"{ITG.path_swdl}/{self.workspace.build}",
                                source_dir=self.con.get_ifu_sw_folder())
        self.logger.info("Starting update...")
        if split:
            self.split_ifu_start(full)
        else:
            self.ifu_start_update(full)
        self.logger.info("Update finished.")

        if self.with_traces:
            self.collect_traces(old_coredumps=None)
        self.logger.info("Copying flash log...")
        self.copy_flash_log(file_pattern="flash_partitions*.log")
        if full:
            self.get_harman_logs()
        self.ifu_get_result()
        self.get_version_short(self.version_after)
        self.logger.info("Updating global result file...")
        self.add_global_result_line()
        if self.clean_up_after:
            self.ifu_clean_up()
        if full:
            self.get_versions()
            version = self.workspace.build.split("_")[-1]
            self.logger.info("Checking if versions are correct...")
            if self.version_a.ioc != self.version_b.ioc:
                self.logger.error(f"IOC version is not the same on both partitions: {self.version_a.ioc} and {self.version_b.ioc}")
                self.result.set_error_code(-1)
            else:
                self.logger.info("IOC Versions on both partitions are the same")
            if self.version_a.wuc != self.version_b.wuc:
                self.logger.error(f"WUC version is not the same on both partitions: {self.version_a.wuc} and {self.version_b.wuc}")
                self.result.set_error_code(-1)
            else:
                self.logger.info("WUC Versions on both partitions are the same")
            if self.version_a.ioc != version:
                self.logger.error(f"IOC Version is incorrect! Version is {self.version_a.ioc}, but should be {version}")
                self.result.set_error_code(-1)
            else:
                self.logger.info("IOC is on the correct version")
            if self.version_a.wuc != version:
                self.logger.error(f"WUC Version is incorrect! Version is {self.version_b.wuc}, but should be {version}")
                self.result.set_error_code(-1)
            else:
                self.logger.info("WUC is on the correct version")
            status = self.ifu_get_harman_results()
            if status == 1:
                self.result.set_error_code(-1)
        if self.with_traces:
            self.zip_traces()
        if self.result.error_code != 0:
            exit(42)

    def prep_lum_run(self):
        topology = self.get_topology()
        if self.with_traces:
            old_coredumps = self.prepare_tracing(with_coredumps=True, is_lum=False)

        self.logger.info("Getting installed versions...")
        self.get_version_short(self.version_a)
        self.logger.info("NAD: " + self.version_a.version)
        self.logger.info("IOC: " + self.version_a.ioc)
        self.logger.info("WUC: " + self.version_a.wuc)
        self.logger.info("HW: " + self.version_a.hw)

        sw_already_prepared = self.workspace.exists_sw_path(self.con.get_prep_lum_sw_folder(topology))
        if not self.sw_on_itg(self.con.get_prep_lum_sw_folder(topology)):
            if not sw_already_prepared:
                self.logger.info("Start preparing Software in " + self.workspace.get_sw_path())
                self.prep_lum_prepare_sw(topology)
            else:
                self.logger.info("Software found in " + self.workspace.get_sw_path())
            self.copy_sw_to_itg(target_dir=f"{ITG.path_swdl}/{self.workspace.build}",
                                source_dir=self.con.get_prep_lum_sw_folder(topology))
        self.logger.info("Starting update...")
        self.prep_lum_start_update(topology)
        self.logger.info("Update finished.")

        if self.with_traces:
            self.collect_traces(old_coredumps=old_coredumps)
        self.logger.info("Copying flash log...")
        self.copy_flash_log(file_pattern="flash_conmod_lum*.log")
        self.lum_get_result()
        self.logger.info("Updating global result file...")
        self.add_global_result_line()
        if self.with_traces:
            if self.result.error_code != 0:
                self.pull_v2x_core_if_needed()
            self.zip_traces()
        if self.result.error_code != 0:
            exit(42)
import os
import posixpath
from Model.SwdlLogger import LoggerLoader
from Model.VersionInfo import VersionInfo
from Model.Result import Result
from Model.Jenkins import Jenkins

from Model.SWDL_Testing.SwdlResult import SwdlResult
from Model.File_Management.FileManager import FileManager
from Model.File_Management.ResultLog import ResultLog
from Model.SWDL_Testing.Workspace_Manager import Workspace_Manager
from Model.Connections.ITG import ITG

class FlashTest:
    def __init__(self, itg: ITG, workspace: Workspace_Manager
                 , with_traces = False, loop = "0", is_downgrade = False
                 , with_summary = False):
        self.itg = itg
        self.workspace = workspace
        self.with_traces = with_traces
        self.logger = LoggerLoader().get_logger()
        self.loop = loop
        self.loop_file = None
        self.with_summary = with_summary
        self.summary_file = None
        self.swdl_result = SwdlResult()
        self.swdl_result.is_downgrade = is_downgrade
        self.swdl_result.error_code = -1
        self.swdl_result.testrun = self.workspace.testrun

        self.global_result = self.prepare_global_file()
        if self.loop != "0":
            self.loop_file = self.prepare_loop_file()
        if self.with_summary:
            self.summary_file = self.prepare_summary_file()
        self.create_header()

# Results
    def prepare_global_file(self) -> ResultLog:
        filename = "flash_result"
        file = ResultLog(self.workspace.get_build_path(), filename, add_ts=False, ext=".csv")
        text = "Global_Resultfile: " + Jenkins.jenkins_to_test_network(file.fullname)
        self.logger.info(text)
        return file

    def prepare_loop_file(self) -> ResultLog:
        folder_path = posixpath.join(self.workspace.get_build_path(), f"{self.loop}")
        filename = f"flash_result"
        if not posixpath.exists(folder_path):
            os.mkdir(folder_path)
        file = ResultLog(folder_path, filename, add_ts=False, ext=".csv")
        self.logger.info("Loop_Resultfile: " + Jenkins.jenkins_to_test_network(file.fullname))
        return file

    def prepare_summary_file(self) -> ResultLog:
        folder_path = self.workspace.get_path()
        filename = f"flash_summary"
        if not posixpath.exists(folder_path):
            os.mkdir(folder_path)
        file = ResultLog(folder_path, filename, add_ts=False, ext=".csv")
        self.logger.info("Summary_Resultfile: " + Jenkins.jenkins_to_test_network(file.fullname))
        return file

    def create_header(self):
        text = 'Testrun;Hardware;Software_Target;Software_Base;Software_Result;Installationtype;Result;Error Code;Message;Duration;Tracepath;Timestamp\n'
        if not self.global_result.file_exists():
            self.global_result.write_and_flush(text)
        if self.loop_file and not self.loop_file.file_exists() and self.loop != "0":
            self.loop_file.write_and_flush(text)
        if not self.summary_file.file_exists():
            self.summary_file.write_and_flush(text)

    def add_global_result_line(self, write_summary= False):
        text = self.swdl_result.get_result_line()

        self.global_result.write_and_flush(text)
        if self.loop != "0":
            self.loop_file.write_and_flush(text)
        if self.with_summary:
            self.summary_file.write_and_flush(text)

# Software
    def sw_on_itg(self, pattern = ""):
        if pattern != "":
            path = f"{ITG.path_software}/{self.workspace.build}"
        else:
            path = ITG.path_software
            pattern = f"{self.workspace.build}_conmodtools"
        result = self.itg.find_files(path, pattern)
        folder = f"{path}/{pattern}"
        if folder in result.stdout:
            self.logger.info("Software was found on the ITG")
            return True
        self.logger.info("Software was not found on the ITG")
        return False

# Tracing
    def zip_traces(self):
        filemanager = FileManager(self.workspace)
        filemanager.create_7z_archive(self.workspace.get_testrun_trace_path(), f"{self.workspace.get_testrun_trace_path()}.7z")
        filemanager.delete_folder(self.workspace.get_testrun_trace_path())
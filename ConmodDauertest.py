import os
import datetime

from Model.Project.Conmod import Conmod
from Model.SWDL_Testing.Workspace_Manager import Workspace_Manager
from Model.SWDL_Testing.SwdlResult import SwdlResult
from Model.File_Management.FileManager import FileManager
from Model.File_Management.FileReader import FileReader
from Application import Application
from Model.EnumCollection import ExecutionType
from Model.SwdlLogger import LoggerLoader
from Model.Connections.ITG import ITG
from Model.Jenkins import Jenkins
from Model.File_Management.PolarionUpload import PolarionSettings, PolarionResults
from Model.Result import Result
from Model.Hardware import Hardware

class ConmodDauertest:

    def __init__(self, workspace: Workspace_Manager, itg: ITG, loop_id, project):
        self.workspace = workspace
        self.itg = itg
        self.loop_id = loop_id
        self.project = project
        self.loop_path = self.project.get_loop_path(self.loop_id)
        self.vbs_file = self.project.get_loop_vbs_file(self.loop_id)
        self.csv_path = self.project.get_loop_csv_path(self.loop_id)

        self.logger = LoggerLoader().get_logger()
        self.swdl_results = []

        self.sw_string = self.workspace.build
        self.hw_string = ""
        self.branch = self.workspace.build.split("_")[0]
        self.from_sw = ""
        self.number_tests = -1

        self.number_passed_up = 0
        self.number_failed_up = 0
        self.number_passed_eg = 0
        self.number_failed_eg = 0
        self.total_number = 0
        self.total_failed = 0

        self.percent_up = 0
        self.percent_eg = 0

        self.error_list_upgrade = []
        self.error_list_equalgrade = []
        self.error_list_overall = []

        if Application.ExecutionType == ExecutionType.Jenkins:
            self.run_path = Jenkins.jenkins_to_test_network(self.workspace.get_build_path())
            self.trace_path = Jenkins.jenkins_to_test_network(self.loop_path)
        else:
            self.run_path = self.workspace.get_build_path()
            self.trace_path = self.loop_path

    def copy_email_template(self):
        file_manager = FileManager(self.workspace)
        if Application.ExecutionType == ExecutionType.Jenkins:
            source_path = Jenkins.test_network_to_jenkins(Conmod.email_template_base)
            dest_path = Jenkins.test_network_to_jenkins(self.loop_path)
        else:
            source_path = Conmod.email_template_base
            dest_path = self.loop_path
        self.logger.info(f"Copying Template from {source_path} to {dest_path}")
        file_manager.copy_file(source_path, dest_path)

    def process_result_for_vbs(self):
        number_up = 0
        number_eg = 0

        for line in self.swdl_results:
            self.number_tests += 1

            if self.number_tests == 1:
                self.hw_string = line.hardware
            if not line.is_equalgrade():
                number_up += 1
                if line.error_code == "0":
                    self.from_sw = line.software_base
                    self.number_passed_up += 1
                else:
                    self.number_failed_up += 1
                    self.add_error_code(line)
            elif line.is_equalgrade():
                number_eg += 1
                if line.error_code == "0":
                    self.number_passed_eg += 1
                else:
                    self.number_failed_eg += 1
                    self.add_error_code(line)

        self.total_number = number_eg + number_up
        self.total_failed = self.number_failed_eg + self.number_failed_up
        up_quotient = 0
        eg_quotient = 0
        if number_up != 0:
            up_quotient = self.number_passed_up / number_up
        if number_eg != 0:
            eg_quotient = self.number_passed_eg / number_eg

        self.percent_up = int(up_quotient * 100)
        self.percent_eg = int(eg_quotient * 100)

    def update_error_list(self, error_list, error:Result):
        found_error = False
        for x in error_list:
            if x.get_error_key() == error.get_error_key():
                found_error = True
                x.increment_counter()
        if not found_error:
            error_list.append(error)
            self.logger.debug(
                f"added code {str(error.get_error_code())} with {error.get_error_message()} and count {str(error.get_counter())}")

    def add_error_code(self, line:SwdlResult):
        result = Result(error_code=line.error_code
                       , error_message=line.error_message)
        result_global = Result(error_code=line.error_code
                        , error_message=line.error_message)

        if not line.is_equalgrade():
            error_list = self.error_list_upgrade
        else:
            error_list = self.error_list_equalgrade

        self.update_error_list(error_list=error_list, error=result)
        self.update_error_list(error_list=self.error_list_overall, error=result_global)

    def get_error_lines(self, type):
        if type == "Upgrade":
            error_list = self.error_list_upgrade
            number_failed = self.number_failed_up
        else:
            error_list = self.error_list_equalgrade
            number_failed = self.number_failed_eg

        lines = ""
        lines += str(number_failed)
        for x in error_list:
            self.logger.info(f"found {x.get_error_code()} {x.get_counter()} times")
            lines += f"<br> {x.get_counter()} x {x.get_error_code()}"
        self.logger.info(lines)
        return lines

    def create_error_table_entry(self, error:Result):
        html_body = f""""ERRORDETAILS" & _
        "<tr>" & _
        "<td align='right'>" & _
        "<p>{error.get_error_code()}</span><o:p></o:p></b></p>" & _
        "</td>" & _
        "<td align='right'>" & _
        "<p><b>{error.get_counter()}<o:p></o:p></b></p>" & _
        "</td>" & _
        "<td>" & _
        "<p>{error.get_error_message()}<o:p></o:p></span></b></p>" & _
        "</td>" & _
        "<td>" & _
        "<p><b><span><o:p></o:p></span></b></p>" & _
        "</td>" & _
        "<td>" & _
        "<p><b><span><o:p></o:p></span></b></p>" & _
        "<p><b><span><a></a><o:p></o:p></span></b></p>" & _
        "</td>" & _
        "</tr>" & _"""
        return html_body

    def alter_vbs_file(self, polarion_link: str):
        error_lines_up = self.get_error_lines("Upgrade")
        error_lines_eg = self.get_error_lines("Equalgrade")
        with open(self.vbs_file) as vbs:
            try:
                data = vbs.read()
                data = data.replace("NUMBER_RUNS", str(self.total_number))
                data = data.replace("RUNS_FAILED", str(self.total_failed))
                data = data.replace("SW_STRING", self.sw_string)
                data = data.replace("HW_STRING", self.hw_string)
                data = data.replace("FROM_SW", self.from_sw)
                data = data.replace("NUMBER_PASSED_UP", str(self.number_passed_up))
                data = data.replace("NUMBER_FAILED_UP", error_lines_up)
                data = data.replace("NUMBER_PASSED_EG", str(self.number_passed_eg))
                data = data.replace("NUMBER_FAILED_EG", error_lines_eg)
                data = data.replace("PERCENT_UP", str(self.percent_up))
                data = data.replace("PERCENT_EG", str(self.percent_eg))
                data = data.replace("BRANCH", self.branch)
                data = data.replace("KWxx", f"KW{str(datetime.datetime.now().isocalendar()[1])}")
                for x in self.error_list_overall:
                    description = x.get_error_message()
                    amount = x.get_counter()
                    self.logger.info(f"adding error {x.get_error_code()} with description {description} and amount {amount}")
                    data = data.replace("\"ERRORDETAILS\" & _", self.create_error_table_entry(x))
                data = data.replace("\"ERRORDETAILS\" & _\n", "")
                data = data.replace("TRACEPATH", self.trace_path)
                data = data.replace("RUNFOLDER", self.run_path)
                data = data.replace("POLARION_LINK", polarion_link)
            except Exception as err:
                self.logger.error(err)
        with open(self.vbs_file, "w") as vbs:
            vbs.write(data)

    def create_polarion_files(self, component):
        csv_path = self.loop_path

        self.swdl_results = SwdlResult.load_result_csv(self.csv_path)

        settings = PolarionSettings(folder=self.loop_path, project=self.project, component=component, workspace=self.workspace)
        settings.load_from_results(self.swdl_results)
        settings.prepare_json()
        settings.save_to_file()

        results = PolarionResults(folder=csv_path, project=self.project)
        results.load_from_results(self.swdl_results)
        results.prepare_xml()
        results.save_to_file()

    def get_polarion_testrun(self):
        log_path = self.project.get_polarion_log_path(self.loop_id)
        reader = FileReader()
        reader.load_from_path(log_path)
        value = reader.find_last("TestRun ID=")
        testrun_id = value.split("TestRun ID=")[1]

        return self.project.get_testrun_url(testrun_id).strip()

    def run(self):
        self.copy_email_template()
        self.swdl_results = SwdlResult.load_result_csv(self.csv_path)
        self.process_result_for_vbs()
        try:
            link = self.get_polarion_testrun()
        except Exception as err:
            self.logger.error(err)
            self.logger.error("no Polarion link was found, it will have to be added manually")
            link = "No link available - please add the link manually"
        self.alter_vbs_file(link)
        self.itg.copy_itk_log(self.loop_path)

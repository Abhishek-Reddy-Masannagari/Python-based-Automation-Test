from Model.SWDL_Testing.OiaTest import OiaTest
from Model.SwdlLogger import LoggerLoader
from Model.Project.OIA import OIA
from Model.Masterdata.Device import Device

from eso_polarion_rest.client import Client
from eso_polarion_rest.project import Project
from eso_polarion_rest.test_run import TestRun
from eso_polarion_rest.test_step import TestStep
from eso_polarion_rest.workitem import Workitem

class PolarionTestrunCreator:
    def __init__(self, project: OIA, test: OiaTest, token: str):
        self.test = test
        self.token = token
        self.template = ""

        self.project = project
        self.logger = LoggerLoader().get_logger()
        self.work_item_lum = ""
        self.test_records_to_delete = []
        self.test_records_to_add = []
        self.devices = []

    def create_testrun(self, project: Project) -> str:
        body = [
            {"type": "testruns"
            , "attributes": {"title": self.test.target_build}
            , "relationships": {
                "template": {"data": {"id": f"OI_Global_CLU51/{self.template}", "type": "testruns"}}}
             }
        ]
        testrun = project.create_test_runs(body)
        return testrun.test_run_id

    def add_result(self, result):
        if result is not None:
            record = TestRecordForCreation(workitem_id=self.work_item_lum)
            record.add_param("From Release", result.software_base)
            record.add_param("Hardware Sample", result.hardware)

    def add_results(self):
        self.add_result(self.test.update_result)
        self.add_result(self.test.equalgrade_result)
        self.add_result(self.test.equalize_result)

    def prepare_software_specific(self):
        self.logger.info("Using super class")

    def delete_testrecords(self, test_run: TestRun):
        records = test_run.get_test_records()
        for record in records:
            if record.test_case_workitem_id in self.test_records_to_delete:
                self.logger.info(record.delete())

    def add_testrecords(self, test_run: TestRun):
        for records in self.test_records_to_add:
            test_run.create_test_records(records.get_record_string())

    def add_params(self, test_run: TestRun):
        records = test_run.get_test_records()
        for record_to_update in self.test_records_to_add:
            for record in records:
                if record_to_update.workitem_id == record.test_case_workitem_id:
                    record.create_test_parameters(record_to_update.params)

    def create_testrun_environment(self):
        environment_header = '''<div id="polarion-dle-clipboard-container" class="polarion-dle-clipboard-container" contenteditable="true">
<div id="polarion-dle-clipboard-container" class="polarion-dle-clipboard-container" contenteditable="true"><span id="polarion_source=OI_Global_CLU51/dlv_flash-20260128-1334" data-prototype="TestRun"></span>
<table id="polarion_wiki macro name=table;params=valign=middle|width=95%" class="polarion-Document-table" style="color: #000000; width: 789.562px; margin-left: auto; margin-right: auto; border: 1px solid #cccccc; empty-cells: show; border-collapse: collapse;">
<tbody>
<tr>
<th style="background-color: #f0f0f0; text-align: left; vertical-align: middle; width: 256px; height: 29px; border: 1px solid #cccccc; padding: 5px;">Component</th>
<th style="background-color: #f0f0f0; text-align: left; vertical-align: middle; width: 379px; height: 29px; border: 1px solid #cccccc; padding: 5px;">Software</th>
<th style="background-color: #f0f0f0; text-align: left; vertical-align: middle; width: 250px; height: 29px; border: 1px solid #cccccc; padding: 5px;">Hardware</th>
</tr>
<tr>
<td style="vertical-align: middle; width: 256px; height: 26px; border: 1px solid #cccccc; padding: 5px;">ICC MEBw</td>
<td style="vertical-align: middle; width: 379px; height: 26px; border: 1px solid #cccccc; padding: 5px;">@Target_SW</td>
<td style="vertical-align: middle; width: 250px; height: 26px; border: 1px solid #cccccc; padding: 5px;">@Hardware</td>
</tr>
<tr>
<td style="vertical-align: middle; width: 256px; height: 26px; border: 1px solid #cccccc; padding: 5px;">ICAS Gen2</td>
<td style="vertical-align: middle; width: 379px; height: 26px; border: 1px solid #cccccc; padding: 5px;">@ICAS_SW</td>
<td style="vertical-align: middle; width: 250px; height: 26px; border: 1px solid #cccccc; padding: 5px;">@ICAS_HW</td>
</tr>'''

        environment_footer = '''</tbody>
</table>
</div>
</div>'''

    def update_and_start_testrun(self, project: Project):
        self.logger.info("Using super class")

    def upload_to_polarion(self, token: str):
        #client = Client(server_url="https://polarion-tui.eso.local", token=token, verify_ssl=False)
        client = Client(server_url="https://polarion-hcp3.eso.local", token=self.token, verify_ssl=False)
        project = client.get_project("OI_Global_CLU51")
        testrun_id = "dlv_flash-20260128-1627"
        #testrun_id = self.create_testrun(project=project)
        test_run = project.get_test_run(test_run_id="dlv_flash-20260128-1627")

        self.prepare_software_specific()
        self.add_results()
        self.delete_testrecords(test_run)
        self.add_testrecords(test_run)
        self.add_params(test_run)

    def upload_to_polarion2(self, token: str):
        client = Client(server_url="https://polarion-hcp3.eso.local", token=token, verify_ssl=False)
        project = client.get_project("OI_Global_CLU51")
        test_run = project.get_test_run(test_run_id="dlv_flash-20260109-1048")
        records = test_run.get_test_records()
        for record in records:
            self.logger.info(record.raw)
            parameters = record.get_test_parameters()
            for parameter in parameters:
                self.logger.info(parameter)

    def get_testrun(self):
        client = Client(server_url="https://polarion-hcp3.eso.local", token=self.token, verify_ssl=False)
        project = client.get_project("OI_Global_CLU51")
        testrun_id = "dlv_flash-20260128-1627"
        test_run = project.get_test_run(test_run_id=testrun_id)
        #print(test_run.raw)
        records = test_run.get_test_records()
        for record in records:
            if record.test_case_workitem_id == "OIG-32593":
                try:
                    print(record.raw)
                    print(record.get_test_step_result(test_step_index=1))
                    print(record.get_test_step_result(test_step_index=2))
                    print(record.get_test_step_result(test_step_index=3))
                    steps = record.get_test_step_results()
                    print("Count: " + str(len(steps)))
                    for step in steps:
                        print(step.raw)
                except Exception as err:
                    self.logger.exception(err)
        # print(test_run.create_test_records([{"type": "testrecords"
        #     , "relationships":  {
        #         'testCase': {
        #             'data': {
        #                 'type': 'workitems', 'id': f'OI_Global_CLU51/OIG-53320'
        #             }
        #         }
        #     }
        # }]))

class TestRecordForCreation:
    def __init__(self, workitem_id:str):
        self.workitem_id = workitem_id
        self.params = dict()

    def add_param(self, name:str, value:str):
        self.params[name] = value

    def get_record_string(self):
        return [{"type": "testrecords"
            , "relationships":  {
                'testCase': {
                    'data': {
                        'type': 'workitems', 'id': f'OI_Global_CLU51/{self.workitem_id}'
                    }
                }
            }
        }]
from Model.SWDL_Testing.OiaTest import OiaTest
from Model.SWDL_Testing.PolarionTestrunCreator import PolarionTestrunCreator
from Model.Project.OIA import OIA
from Model.Masterdata.Device import Device

from eso_polarion_rest.project import Project

class PolarionTestrunCreatorMeb(PolarionTestrunCreator):
    def __init__(self, project: OIA, test: OiaTest, token: str):
        super().__init__(project=project, test=test, token=token)
        self.template = "1-flash-MAIN_OIA_MEB"

    def prepare_software_specific(self):
        self.logger.info("Using MEB class")
        if self.project.is_prod():
            self.work_item_lum = "OIG-80928"
        else:
            self.work_item_lum = "OIG-53320"

        device = Device()

    def update_and_start_testrun(self, project: Project):
        self.logger.info("Using MEB class")
        body = [
            {"type": "testruns"
                , "attributes": {"status": "In Progress"}
             }
        ]
        testrun = project.create_test_runs(body)
        return testrun.test_run_id
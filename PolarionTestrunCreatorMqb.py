from Model.SWDL_Testing.OiaTest import OiaTest
from Model.SWDL_Testing.PolarionTestrunCreator import PolarionTestrunCreator
from Model.Project.OIA import OIA

from eso_polarion_rest.project import Project

class PolarionTestrunCreatorMqb(PolarionTestrunCreator):
    def __init__(self, project: OIA, test: OiaTest, token: str):
        super().__init__(project=project, test=test, token=token)
        self.template = "1-flash-MAIN_OIA_MQB"

    def prepare_software_specific(self):
        self.logger.info("Using MQB class")
        if self.project.is_prod():
            self.work_item_lum = "OIG-80928"
        else:
            self.work_item_lum = "OIG-50773"
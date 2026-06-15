from typing import Optional
from Model.SWDL_Testing.Workspace_Manager import Workspace_Manager

from Model.File_Management.FileManager import FileManager
from Model.SwdlLogger import LoggerLoader

from Model.SWDL_Testing.DiagnoseTest import DiagnoseTest
from Model.SWDL_Testing.IvdTest import IvdTest
from Model.SWDL_Testing.SwdlResult import SwdlResult
from Model.Masterdata.Device import Device

class OiaTest:
    def __init__(self, target_build: str):
        self.target_build = target_build
        self.update_result : Optional[SwdlResult] = None
        self.equalgrade_result: Optional[SwdlResult] = None
        self.equalize_result: Optional[SwdlResult] = None
        self.diagnose_result = []
        self.ivd_result = []
        self.cluster = ""
        self.devices = []

        self.logger = LoggerLoader().get_logger()

    def get_target_build(self):
        return self.target_build

    def load_results_from_csv(self, path):
        swdl_results = SwdlResult.load_result_csv(path=path)

        swdl : SwdlResult
        for swdl in swdl_results:
            try:
                if swdl.is_equalize:
                    self.logger.info("Found equalize...")
                    self.equalize_result = swdl
                elif swdl.is_downgrade:
                    self.logger.info("Found downgrade but ignoring...")
                    continue
                elif swdl.is_equalgrade():
                    self.logger.info("Found equalgrade...")
                    self.equalgrade_result = swdl
                else:
                    self.logger.info("Found upgrade...")
                    self.update_result = swdl
            except Exception as err:
                self.logger.exception(err)


    @staticmethod
    def load_test_from_folder(workspace: Workspace_Manager,path: str):
        logger = LoggerLoader().get_logger()
        logger.info(f"Loading results from folder {path}")
        oia_test = OiaTest(workspace.build)
        manager = FileManager(workspace)

        logger.info(f"Searching swdl results...")
        swdl_path = manager.find_files(path, "swdl_result_*")
        if len(swdl_path) == 1:
            try:
                oia_test.load_results_from_csv(swdl_path.pop())
            except Exception as ex:
                logger.exception(ex)

        logger.info(f"Searching diagnose results...")
        diagnose_path = manager.find_files(path, "diagnose_result_*")
        if len(diagnose_path) == 1:
            try:
                oia_test.diagnose_result = DiagnoseTest.load_results_from_csv(diagnose_path.pop())
            except Exception as ex:
                logger.exception(ex)

        logger.info(f"Searching ivd results...")
        ivd_path = manager.find_files(path, "ivd_result_*")
        if len(ivd_path) == 1:
            try:
                oia_test.ivd_result = IvdTest.load_results_from_csv(ivd_path.pop())
            except Exception as ex:
                logger.exception(ex)

        return oia_test
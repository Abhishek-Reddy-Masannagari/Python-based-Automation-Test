import os

from Model.SwdlLogger import LoggerLoader
from Model.Connections.ITG import ITG

from Application import Application
from Model.SWDL_Testing.Workspace_Manager import Workspace_Manager
from Model.File_Management.FileManager import FileManager
from Model.EnumCollection import ExecutionType
from Model.Jenkins import Jenkins

class ITG_Cleanup:

    def __init__(self, itg: ITG):
        self.logger = LoggerLoader().get_logger()
        self.itg = itg

    def cleanup_itg(self, base_path, days):
        content = self.itg.list_content(base_path)
        current_date = self.itg.get_current_date()
        for name in content:
            full_name = f"{base_path}/{name}"
            file_date, directory = self.itg.get_creation_date(full_name)
            too_old = self.itg.compare_dates(current_date, file_date, days)
            if too_old:
                self.itg.remove_from_itg(full_name, directory)
        self.logger.info(f"Finished cleanup for {base_path}")

    def cleanup_itg_run(self, days):
        base_paths = [ITG.path_swdl, ITG.path_home]
        for b_path in base_paths:
            self.cleanup_itg(b_path, days)


class T_Cleanup:

    def __init__(self, workspace: Workspace_Manager):
        self.logger = LoggerLoader().get_logger()
        self.workspace = workspace
        self.filemanager = FileManager(self.workspace)

        if Application.ExecutionType == ExecutionType.Jenkins:
            self.base_path = Jenkins.Jenkins_T_Path
        else:
            self.base_path = Jenkins.Network_Test_Base

    def list_trace_dirs(self, trace_path, pattern):
        paths = self.filemanager.find_files(trace_path, pattern)
        #self.logger.debug(paths)
        return paths

    def check_path_and_delete(self, path, days):
        dt_file = self.filemanager.get_modification_date(path)
        too_old = self.filemanager.compare_date(dt_file, days)
        if too_old:
            # self.logger.info(f"{path} would be deleted")
            if os.path.isdir(path):
                self.filemanager.delete_folder(path)
            elif os.path.isfile(path):
                self.filemanager.delete_file(path)

    def t_cleanup_conmod_run(self, days):
        trace_path = os.path.join(self.base_path, "CONMOD_MTK", "Jenkins")
        pattern = os.path.join("*", "Result", "*", "*")
        exclude_list = [".csv", "Software", "loop_", "Conmod_LOOP_Mail", ".log"]
        paths = self.list_trace_dirs(trace_path, pattern)
        for path in paths:
            skip = False
            for element in exclude_list:
                if element in path:
                    skip = True
            if not skip:
                self.check_path_and_delete(path, days)



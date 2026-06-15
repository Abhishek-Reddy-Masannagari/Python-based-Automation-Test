import os
import posixpath
from Model.EnumCollection import Topology, Project

class Workspace_Manager:
    sw_sub = "Software"

    def __init__(self, path:str = "", build:str = "", testrun:str = ""
                 , topology = Topology.MEB):
        self.path = path
        self.build = build
        self.topology = topology
        self.testrun = testrun

    def set_workspace(self, path: str):
        self.path = path

    def set_build(self, build: str):
        self.build = build

    def set_topology(self, topology = Topology.MEB):
        self.topology = topology

    def get_path(self):
        return self.path

    def get_build_path(self):
        path = posixpath.join(self.path, self.build)
        Workspace_Manager.create_if_not_exists(path)
        return path

    def get_testrun_path(self):
        path = posixpath.join(self.path, self.build, self.testrun)
        Workspace_Manager.create_if_not_exists(path)
        return path

    def get_testrun_trace_path(self):
        path = posixpath.join(self.path, self.build, self.testrun, "traces")
        Workspace_Manager.create_if_not_exists(path)
        return path

    def get_project(self):
        if "HCP3" in self.build:
            return Project.Backport
        elif "OIA" in self.build:
            return Project.OIA
        else:
            raise Exception(f"Couldn't determine project from {self.build}")

    def exists_sw_path(self, sw_folder_name):
        path = posixpath.join(self.path, self.build, Workspace_Manager.sw_sub, sw_folder_name)
        return posixpath.exists(path) and os.path.isdir(path)

    def get_sw_path(self):
        path = posixpath.join(self.path, self.build, Workspace_Manager.sw_sub)
        return path

    @staticmethod
    def create_if_not_exists(path):
        if not posixpath.exists(path):
            os.makedirs(path, exist_ok=True)

    def createOiaWorkspaceStructure(self):
        target = posixpath.join(self.path, "target")
        if not posixpath.exists(target):
            os.makedirs(target, exist_ok=True)
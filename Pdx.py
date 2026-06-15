import zipfile
import sys

from Model.Odis.Odx import Odx

class Pdx:
    def __init__(self, pdx_path:str):
        self.pdx_path = pdx_path
        self.odx : Odx | None = None

    def prepare_odx(self):
        if self.pdx_path.endswith('.pdx'):
            pdx_file = zipfile.Path(self.pdx_path)
            odx_file_path = next(
                dirent for dirent in pdx_file.iterdir() if dirent.is_file() and dirent.name.endswith('.odx-f'))
            odx_file = odx_file_path.open()
            self.odx = Odx.load_odx(odx_file)
        else:
            raise ValueError("Extension must be .pdx")

        self.odx.parse()

        for data in self.odx.flash.ecu_mems[0].mem.flashdata:
            if data.datafile != "":
                filename = data.datafile
                zip_entry = next(
                    dirent for dirent in pdx_file.iterdir()
                    if dirent.is_file() and dirent.name == filename
                )
                data.data_to_transfer = zip_entry.read_bytes()
                #data.file = zip_entry.open('rb')

    def dispose(self):
        for data in self.odx.flash.ecu_mems[0].mem.flashdata:
            fobj = data.file
            try:
                if fobj:
                    fobj.close()
            except Exception:
                pass
from typing import Optional
import xml.etree.ElementTree as ET
from io import TextIOWrapper
from xml.etree.ElementTree import Element

class Odx:
    def __init__(self):
        self.xml_data: Element | None = None
        self.flash : Flash | None = None

    def parse(self):
        self.flash = Flash()
        self.flash.parse(self.xml_data.find("./FLASH"))

    @staticmethod
    def load_odx(file):
        odx = Odx()
        odx.xml_data = ET.parse(file).getroot()
        return odx

class Flash:
    def __init__(self):
        self.data : Element | None = None
        self.id = ''
        self.short_name = ''
        self.long_name = ''
        self.ecu_mems = []#list[Ecu_mem]()

    def parse(self, data : Element):
        self.data = data
        self.id = self.data.get('ID')
        self.short_name = get_str(self.data.find('SHORT-NAME'))
        self.long_name = get_str(self.data.find('LONG-NAME'))

        for x in self.data.findall('./ECU-MEMS/ECU-MEM'):
            ecu_mem = Ecu_mem()
            ecu_mem.parse(x)
            self.ecu_mems.append(ecu_mem)

class Ecu_mem:
    def __init__(self):
        self.data : Element | None = None
        self.id = ''
        self.short_name = ''
        self.long_name = ''
        self.mem : Mem | None = None

    def parse(self, data: Element):
        self.data = data
        self.id = self.data.get('ID')
        self.short_name = get_str(self.data.find('SHORT-NAME'))
        self.long_name = get_str(self.data.find('LONG-NAME'))
        self.mem = Mem()
        self.mem.parse(self.data.find('MEM'))

class Mem:
    def __init__(self):
        self.data: Element | None = None
        self.sessions = []#list[Session]()
        self.datablocks = []#list[Datablock]()
        self.flashdata = []#list[Flashdata]()

    def parse(self, data: Element):
        self.data = data

        for x in self.data.findall('./SESSIONS/SESSION'):
            session = Session()
            session.parse(x)
            self.sessions.append(session)

        for x in self.data.findall('./DATABLOCKS/DATABLOCK'):
            block = Datablock()
            block.parse(x)
            self.datablocks.append(block)

        for x in self.data.findall('./FLASHDATAS/FLASHDATA'):
            data = Flashdata()
            data.parse(x)
            self.flashdata.append(data)

class Session:
    def __init__(self):
        self.data: Element | None = None
        self.id = ''
        self.short_name = ''
        self.long_name = ''
        self.securities = []#list[Security]()
        self.datablock_refs = []#list[Datablock_Ref]()

    def parse(self, data: Element):
        self.data = data
        self.id = self.data.get('ID')
        self.short_name = get_str(self.data.find('SHORT-NAME'))
        self.long_name = get_str(self.data.find('LONG-NAME'))

        for x in self.data.findall('./SECURITYS/SECURITY'):
            data = Security()
            data.parse(x)
            self.securities.append(data)

        for x in self.data.findall('./DATABLOCK-REFS/DATABLOCK-REF'):
            data = Datablock_Ref()
            data.parse(x)
            self.datablock_refs.append(data)

class Security:
    def __init__(self):
        self.data: Element | None = None
        self.security_method = ''
        self.fw_signature = ''
        self.fw_checksum = ''

    def parse(self, data: Element):
        self.data = data
        self.security_method = get_str(self.data.find('./SECURITY-METHOD'))
        self.fw_signature = get_str(self.data.find('./FW-SIGNATURE'))
        self.fw_checksum = get_str(self.data.find('./FW-CHECKSUM'))

class Datablock_Ref:
    def __init__(self):
        self.data: Element | None = None
        self.id_ref = ''

    def parse(self, data: Element):
        self.data = data
        self.id_ref = self.data.get('ID-REF')

class Datablock:
    def __init__(self):
        self.data: Element | None = None
        self.id = ''
        self.type = ''
        self.short_name = ''
        self.long_name = ''
        self.id_ref = ''
        self.securities = []#list[Security]()
        self.segments = []#list[Segment]()

    def parse(self, data: Element):
        self.data = data
        self.id = self.data.get('ID')
        self.type = self.data.get('TYPE')
        self.short_name = get_str(self.data.find('SHORT-NAME'))
        self.long_name = get_str(self.data.find('LONG-NAME'))
        self.id_ref = self.data.find('FLASHDATA-REF').get('ID-REF')

        for x in self.data.findall('./SEGMENTS/SEGMENT'):
            segment = Segment()
            segment.parse(x)
            self.segments.append(segment)

        for x in self.data.findall('./SECURITYS/SECURITY'):
            security = Security()
            security.parse(x)
            self.securities.append(security)

class Segment:
    def __init__(self):
        self.data: Element | None = None
        self.id = ''
        self.short_name = ''
        self.long_name = ''
        self.short_start_address = ''
        self.compressed_size : int | None = None
        self.uncompressed_size : int | None = None

    def parse(self, data: Element):
        self.data = data
        self.id = self.data.get('ID')
        self.short_name = get_str(self.data.find('SHORT-NAME'))
        self.long_name = get_str(self.data.find('LONG-NAME'))
        self.short_start_address = get_int(self.data.find('SOURCE-START-ADDRESS'), 16) #if self.data.find('SOURCE-START-ADDRESS') else None
        self.compressed_size = get_int(self.data.find('COMPRESSED-SIZE')) #if self.data.find('COMPRESSED-SIZE') else None
        self.uncompressed_size = get_int(self.data.find('UNCOMPRESSED-SIZE')) #if self.data.find('UNCOMPRESSED-SIZE') else None

    def get_size(self):
        if self.compressed_size:
            return self.compressed_size
        else:
            return  self.uncompressed_size

class Flashdata:
    def __init__(self):
        self.data: Element | None = None
        self.id = ''
        self.type = ''
        self.short_name = ''
        self.long_name = ''
        self.encrypt_compress_method = ''
        self.dataformat = ''
        self.data_to_transfer = bytes
        self.datafile = ''
        #self.file = Optional[TextIOWrapper]

    def parse(self, data: Element):
        self.data = data
        self.id = self.data.get('ID')
        self.short_name = get_str(self.data.find('SHORT-NAME'))
        self.long_name = get_str(self.data.find('LONG-NAME'))
        self.dataformat = self.data.find('DATAFORMAT').get('SELECTION')
        self.encrypt_compress_method = get_int(self.data.find('ENCRYPT-COMPRESS-METHOD'), 16) #if self.data.find('ENCRYPT-COMPRESS-METHOD') else None
        self.datafile = get_str(self.data.find('DATAFILE'))

def get_str(data: Element) -> str:
    if data is not None:
        return data.text
    else:
        return ''

def get_int(data: Element, base = 10) -> Optional[int]:
    if data is not None:
        return int(data.text, base)
    else:
        return None
from enum import Enum

import udsoncan

class AsciiCodec(udsoncan.DidCodec):
   def encode(self, string_ascii):
      return string_ascii.encode('ascii')

   def decode(self, string_bin):
      string_ascii = string_bin.decode('ascii')
      return string_ascii

   def __len__(self):
      raise udsoncan.DidCodec.ReadAllRemainingData()

class ByteArrayCodec(udsoncan.DidCodec):
    def encode(self, values):
        return_value = b''
        for i in values:
            return_value += bytes.fromhex(i)
        return return_value

    def decode(self, string_bin):
        ret_val = []
        for i in string_bin:
            ret_val.append("{:02x}".format(i))
        return ret_val

    def __len__(self):
        raise udsoncan.DidCodec.ReadAllRemainingData()

class Busmaster_description_codec(udsoncan.DidCodec):

   def decode(self, payload):
      return {
         'ECU-ID' : int.from_bytes(payload[0:2], byteorder='big', signed=False),
         'NODE-ADDRESS': int.from_bytes(payload[2:4], byteorder='big', signed=False),
      }

   def __len__(self):
      return 5

class Programming_Pre_Conditions_codec(udsoncan.DidCodec):

   def decode(self, payload):
      return len(payload) == 0

   def __len__(self):
      raise udsoncan.DidCodec.ReadAllRemainingData()

class VAGRoutineIdentifier:
   Check_Memory = 0x0202
   Check_Programming_Preconditions = 0x0203
   Erase_Memory = 0xFF00
   Check_Programming_Dependencies = 0xFF01
   Start_LUM_Flash = 0x04C9
   ECU_Coding_Number = 0x0600

class VAGDataIdentifier:
    Fingerprint = 0xF15A
    ODXVersion = 0xF1A2
    ECU_Hardware_Version_Number = 0xF1A3
    ECU_Coding_Number = 0x0600
    Coding_Number = 0xF190
    ECU_FAZIT_Number = 0xF17C
    Workshop_System_Name = 0xF1AA
    Logical_Software_Block_Version = 0xF1AB
    Busmaster_description = 0xF1B5

class VAGNodeIdentifier(Enum):
    #Nodes = {
    #    "0075" : 0x1067
    #}
    #Node_0075 = 0x1067
    Node_0075 = 0x1067
    Node_0019 = 0x1010

    @staticmethod
    def from_hex(value: hex):
        if value == 0x1067:
            return VAGNodeIdentifier.Node_0075
        else:
            raise ValueError(f"Failed parsing to VAGNodeIdentifier. {str(value)} is an unknown address")

    @staticmethod
    def from_string(value: str):
        if value == "Node_0075":
            return VAGNodeIdentifier.Node_0075
        else:
            raise ValueError(f"Failed parsing to VAGNodeIdentifier. {value} is an unknown name")
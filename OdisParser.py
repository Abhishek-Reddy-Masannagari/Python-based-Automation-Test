from Model.Masterdata.Component import Component
from Model.Masterdata.OIA.MEB.MebTestbench import MebTestbench as MebTestbench
from Model.Masterdata.OIA.MQB.MqbTestbench import MqbTestbench


class OdisNode:
    ADDRESS_NODE_MAP = {
        '0x1073': '005f',
        '0x1014': '0017',
        '0x3108': '8125',
        '0x311e': '813f',
        '0x3130': '8153',
    }

    address: str
    name: str
    software: str
    hardware: str
    part_number: str
    coding_hex: []
    fazit: str

    def get_node_from_address(self):
        return OdisNode.ADDRESS_NODE_MAP.get(self.address, self.address)

    def get_coding_formatted(self) -> str:
        return ' '.join(self.coding_hex)

class OdisParser:
    @staticmethod
    def create_testbench_oia_meb(nodes: []) -> MebTestbench:
        testbench = MebTestbench()
        for node in nodes:
            comp = OdisParser.create_component(node)
            if comp.odis_address == '0x100e':
                testbench.sam.odis_components.append(comp)
            elif comp.odis_address in ('0x1010', '0x3828', '0x3829'):
                testbench.gateway.odis_components.append(comp)
            elif comp.odis_address in ('0x1014', '0x1073', '0x3108', '0x311e', '0x3130'):
                testbench.mainunit.odis_components.append(comp)
        return testbench

    @staticmethod
    def create_testbench_oia_mqb(nodes: []) -> MqbTestbench:
        testbench = MqbTestbench()
        for node in nodes:
            comp = OdisParser.create_component(node)
            if comp.odis_address in ('0x1010', '0x3828', '0x3829'):
                testbench.gateway.odis_components.append(comp)
            elif comp.odis_address in ('0x1073', '0x3108', '0x311e', '0x3130'):
                testbench.mainunit.odis_components.append(comp)
        return testbench

    @staticmethod
    def create_component(node: OdisNode):
        comp = Component()
        comp.odis_address = node.address
        comp.name = node.name
        comp.software = node.software
        comp.hardware = node.hardware
        comp.part_number = node.part_number
        comp.coding_hex = node.coding_hex
        comp.fazit = node.fazit

        return comp

    @staticmethod
    def create_node_from_component(comp: Component):
        node = OdisNode()
        node.address = comp.odis_address
        node.name = comp.name
        node.software = comp.software
        node.hardware = comp.hardware
        node.part_number = comp.part_number
        node.coding_hex = comp.coding_hex
        node.fazit = comp.fazit
        node.coding_success = False
        node.coding_test = True
        return node
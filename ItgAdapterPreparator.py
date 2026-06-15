import posixpath

import Application
from Model.SwdlLogger import LoggerLoader
from Model.Connections.ITG import ITG

class ItgAdapterPreparator:
    def __init__(self, itg: ITG):
        self.itg = itg
        loader = LoggerLoader()
        self.logger = loader.get_logger()
        self.resources_path = posixpath.join(Application.Application.get_path(),"Resources", "OdisAdapter")

    def copy_files_to_itg(self):
        self.itg.copy_to_itg(local_path=posixpath.join(self.resources_path, "etc"), itg_path="/")
        self.itg.copy_to_itg(local_path=posixpath.join(self.resources_path, "home"), itg_path="/")
        self.itg.copy_to_itg(local_path=posixpath.join(self.resources_path, "usr"), itg_path="/")

    def change_permissions(self):
        self.itg.modify_permission(full_path="/etc/init.d/doip_dhcp")
        self.itg.modify_permission(full_path="/home/root/doip_dhcp/doip_dhcp.py")
        self.itg.modify_permission(full_path="/usr/bin/doip_dhcp")
        self.itg.modify_permission(full_path="/etc/network/if-pre-up.d/eth-doip")
        self.itg.modify_permission(full_path="/etc/nftables/eth-doip.nft")

    def create_link_files(self):
        self.itg.create_link_file(link_path="/etc/rc0.d/K20doip_dhcp", target_path="/etc/init.d/doip_dhcp")
        self.itg.create_link_file(link_path="/etc/rc1.d/K20doip_dhcp", target_path="/etc/init.d/doip_dhcp")
        self.itg.create_link_file(link_path="/etc/rc2.d/S20doip_dhcp", target_path="/etc/init.d/doip_dhcp")
        self.itg.create_link_file(link_path="/etc/rc3.d/S20doip_dhcp", target_path="/etc/init.d/doip_dhcp")
        self.itg.create_link_file(link_path="/etc/rc4.d/S20doip_dhcp", target_path="/etc/init.d/doip_dhcp")
        self.itg.create_link_file(link_path="/etc/rc5.d/S20doip_dhcp", target_path="/etc/init.d/doip_dhcp")
        self.itg.create_link_file(link_path="/etc/rc6.d/K20doip_dhcp", target_path="/etc/init.d/doip_dhcp")

    def install_dhcppython(self):
        self.itg.install_python_module("dhcppython")

    def add_interface(self):
        self.itg.append_text_to_file_if_not_existing(full_path="/etc/network/interfaces", search_pattern="auto eth-doip"
                                                     , text='\n\nauto eth-doip\niface eth-doip inet static\naddress 192.168.42.1\nnetmask 255.255.255.0')

    def run(self):
        self.logger.info("Copying resource files to itg")
        self.copy_files_to_itg()
        self.logger.info("Changing permissions")
        self.change_permissions()
        self.logger.info("Creating link files")
        self.create_link_files()
        self.logger.info("Installing dhcppython")
        self.install_dhcppython()
        self.logger.info("Adding eth-doip to interfaces")
        self.add_interface()
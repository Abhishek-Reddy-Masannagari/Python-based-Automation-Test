import telnetlib
import time
import subprocess
from typing import List

from Model.Host import Host
from Model.SwdlLogger import LoggerLoader

class ICC_Telnet:
    stop_calculation = "diag-tester -n {device} uds -s ext raw 3102029A\n"
    start_calculation = "diag-tester -n {device} uds -s ext raw 3101029A0101\n"
    result_calculation = "diag-tester -n {device} uds -s ext raw 3103029A\n"

    def __init__(self, host:Host, workspace = ''):
        self.workspace = workspace
        self.host = host
        self.logger = LoggerLoader().get_logger()
        self.username = 'root'
        self.password = ''
        self.port = 51003
        self.session = telnetlib.Telnet()

    def connect(self):
        self.session.open(host=self.host.get_connection(), port=self.port, timeout=3)

    def get_ascii_line(self, cmd, match):
        self.connect()
        max_count = 20
        response = b''
        converted_match = str(match).encode('ascii')
        read_until = b'5 3 0:'
        self.session.write(str(cmd).encode('ascii'))

        for x in range(max_count):
            response += self.session.read_until(read_until, timeout=5)
            if not response:
                break
            if converted_match in response and response != '':
                break

        self.logger.debug(response)
        split_response = response.split(b'\r\n')
        return_line = b''
        for line in split_response:
            if str(match).encode('ascii') in line:
                return_line = line
                break
        return return_line.decode('ascii')

    def execCommand(self, cmd):
        self.connect()
        self.logger.debug(str(cmd).encode('ascii'))
        self.session.write(str(cmd).encode('ascii'))

    def send_char_loop_for(self, char, time_to_wait: int):
        self.session.open(host=self.host.get_connection(), port=51003, timeout=3)
        now = time.time()
        while int(time.time() - now) <= time_to_wait:
            self.session.write(char)
            time.sleep(0.1)

    # OIA commands
    def show_less_messages(self):
        self.execCommand("stfu\n")

    def get_version(self):
        cmd = "cat etc/version_info.txt\n"
        match = "Buildname"
        response = self.get_ascii_line(cmd, match)
        versioninfo = response.replace('Buildname = ', '')

        if "CLU" in versioninfo:
            return "CLU" + versioninfo.split("CLU")[1]
        elif "MAIN" in versioninfo:
            return "MAIN" + versioninfo.split("MAIN")[1]
        else:
            return versioninfo

    def get_fazitid(self):
        cmd = "ro_esosis -r FazitID\n"
        match = "JTH-"
        response = self.get_ascii_line(cmd, match)
        return response

    def get_devmode(self):
        cmd = "echo ooc_stats > /tmp/ooc-debug\n"
        match = "DevMode"
        response = self.get_ascii_line(cmd, match)
        devmode = response.replace('OOC: [OOC:OocStats:INF] DevMode: ', '')
        return devmode

    def set_devmode_on(self):
        self.execCommand("echo -n -e '\\x01\\x02\\x00\\x15\\x00\\x01' | rstpcat -w /tmp/rstp/engineeringmenu\n")

    def set_devmode_off(self):
        self.execCommand("echo -n -e '\\x01\\x02\\x00\\x15\\x00\\x00' | rstpcat -w /tmp/rstp/engineeringmenu\n")

    def switch_to_sys(self):
        self.execCommand("\x1BO6Q\n")

    def switch_to_ivi(self):
        self.execCommand("\x1BO6R\n")

    def switch_to_su(self):
        self.execCommand("su\n")

    def sync(self):
        self.execCommand("sync\n")
        time.sleep(1)

    def activate_write_permission(self):
        self.execCommand("rw\n")

    def get_typology(self):
        retVal = self.get_ascii_line("ro_esosis -r CarNwTopo\n", "M")
        self.logger.debug(retVal)
        if "MQB" in retVal:
            return "MQB"
        elif "MEB" in retVal:
            return "MEB"
        else:
            raise ValueError("Couldn't determine topology")

    def file_exists(self, file):
        cmd = f'[ -e "{file}" ] && echo "Filestatus found" || echo "Filestatus not found"\n'
        response = self.get_ascii_line(cmd=cmd, match="Filestatus")
        if "Filestatus not found" in response:
            return False
        else:
            return True

    def file_create(self, path, filename):
        cmd = f"touch {path}/{filename}\n"
        self.execCommand(cmd)
        time.sleep(0.1)
        cmd = f"chmod 664 {path}/{filename}\n"
        self.execCommand(cmd)
        time.sleep(0.1)

    def deactivate_sfd(self, nodes):
        node_8153 = None
        is_created = False

        self.activate_write_permission()
        time.sleep(0.1)

        for x in nodes:
            node = x.odis_node
            if not x.coding_test:
                continue
            if node.get_node_from_address() == "0017":
                path_template = f"/var/persist_cluster/diagnosis/{node.get_node_from_address()}"
            elif node.get_node_from_address() == "8153":
                node_8153 = node
                continue
            else:
                path_template = f"/var/persist/diagnosis/{node.get_node_from_address()}"

            self.logger.info(f"Deactivating sfd for {node.get_node_from_address()}.")
            if not self.file_exists(path_template + "/no_sfd"):
                time.sleep(0.5)
                self.file_create(path=path_template, filename="no_sfd")
                self.logger.info(f"File {path_template}/no_sfd created.")
                is_created = True
            else:
                self.logger.info(f"File {path_template}/no_sfd found.")

        if is_created:
            self.sync()

        # 8153 is on ivi, and we need to switch => last node we process
        if node_8153:
            path_template = f"/mnt/vendor/resources/diagnosis"
            self.switch_to_ivi()
            time.sleep(0.1)
            self.switch_to_su()
            time.sleep(0.1)

            self.logger.info(f"Deactivating sfd for {node_8153.get_node_from_address()}.")
            if not self.file_exists(path_template + "/no_sfd"):
                time.sleep(0.5)
                self.file_create(path=path_template, filename="no_sfd")
                self.logger.info(f"File {path_template}/no_sfd created.")
                is_created = True
                self.sync()
            else:
                self.logger.info(f"File {path_template}/no_sfd found.")

        if is_created:
            self.logger.info("No_sfd files created. Testbench needs a reboot.")

        return is_created

    # IVD
    def stop_diagtest(self, device: str):
        cmd = self.stop_calculation.format(device=device)
        self.logger.debug("Sending " + cmd)
        self.execCommand(cmd)
        time.sleep(1)

    def start_diagtest(self, device: str):
        cmd = self.start_calculation.format(device=device)
        self.logger.debug("Sending " + cmd)
        self.execCommand(cmd)
        time.sleep(1)

    def result_diagtest(self, device: str):
        cmd = self.result_calculation.format(device=device)
        self.logger.debug("Sending " + cmd)
        result = self.get_ascii_line(cmd, "response: ")
        self.logger.debug("Answer " + result)
        return result

    # HCP3 commands
    def hcp3_start_update(self):
        self.execCommand("/opt/lum/bin/local-diag-master-client")
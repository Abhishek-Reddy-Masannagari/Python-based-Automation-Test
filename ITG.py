import ntpath
import os
import shlex
import sys
import subprocess
import time
from subprocess import Popen, DEVNULL, CompletedProcess, PIPE, STDOUT
from pathlib import Path
from subprocess import CompletedProcess
from datetime import datetime, timedelta

import Application
from Model.EnumCollection import ExecutionType
from Model.Jenkins import Jenkins
from Model.Host import Host
from Model.SwdlLogger import LoggerLoader

class ITG:
    path_esotraces = "/media/card/esotrace"
    path_serial = "/media/card/itk-serial-log"
    path_home = "/home/root"
    path_swdl = "/media/card/SWDL_Testing"
    path_software = path_swdl + "/Software"
    path_tracing = path_swdl + "/Tracing"

    def __init__(self, host:Host):
        self.name = ''
        self.host = host
        self.username = 'root'
        self.password = ''
        self.port = 32
        self.logger = LoggerLoader().get_logger()
        self.tcpdump = None

    def set_name(self, name):
        self.name = name
        self.host.set_name(self.get_networkname())

    def set_ip(self, ip:str):
        self.host.set_ip(ip)

    def get_ip(self):
        if self.host.get_ip() == "":
            ip = self.request_ip()
            self.host.set_ip(ip)
        return self.host.get_ip()

    def request_ip(self):
        self.logger.info("Requesting ip from itg")
        cmd = "ip a"
        result = self.write_command(cmd=cmd).stdout
        ip = ""

        found_interface = False
        for x in result.splitlines():
            if found_interface and "inet" in x:
                ip = x.replace("inet ", "").split('/')[0]
                break
            if "eth0" in x:
                found_interface = True
        ip = ip.strip()
        self.logger.info(f"Found ip {ip}")
        return ip

    def get_networkname(self):
        return 'itg' + self.name + '.target.eso.local'

    def write_command(self, cmd):
        cmd = "ssh -o \"StrictHostKeyChecking no\" -p " + str(self.port) + " root@" + self.host.get_connection() + " \"" + cmd + "\""
        self.logger.debug("Sending: " + cmd)
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        self.logger.debug("Result: " + str(result))
        return result

    def change_directory(self, path):
        self.logger.info("Changing directory on itg")
        cmd = "cd " + path
        result = self.write_command(cmd)
        return result

    def use_background_command(self, cmd):
        cmd = "ssh -o \"StrictHostKeyChecking no\" -p " + str(self.port) + " root@" + self.host.get_connection() + " \"" + cmd + "\""
        self.logger.debug("Sending: " + cmd)
        with open(os.devnull, 'w') as fp:
            subprocess.Popen(cmd, shell=True, stdout=fp)

    def communicate(self, cmd):
        cmd = "ssh -o \"StrictHostKeyChecking no\" -p " + str(self.port) + " root@" + self.host.get_connection() + " \"" + cmd + "\""
        self.logger.debug("Sending: " + cmd)
        proc = subprocess.Popen(cmd, shell=True, text=True)
        proc.communicate()

    def communicate_and_react(self, cmd, outputs_and_reactions):
        cmd = "ssh -o \"StrictHostKeyChecking no\" -p " + str(self.port) + " root@" + self.host.get_connection() + " \"" + cmd + "\""
        cmd = shlex.split(cmd)
        self.logger.info(f"Sending: {cmd}")
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        buffer = ""
        for c in iter(lambda: process.stdout.read(1), b""):
            str_c = c.decode("utf-8")
            sys.stdout.write(str_c)
            buffer += str_c
            for expected_output, value in outputs_and_reactions.items():
                count = value["count"]
                reaction = value["reaction"]
                if expected_output in buffer and buffer.count(expected_output) >= count:
                    buffer = ""
                    reaction()
        process.wait()

    def turn_off(self):
        self.logger.info("Turn 30 off")
        cmd = "itg-clamp-30-off"
        result = self.write_command(cmd)
        return result

    def turn_on(self):
        self.logger.info("Turn 30 on")
        cmd = "itg-clamp-30-on"
        result = self.write_command(cmd)
        return result

    def turn_on_with_delay(self, delay:int):
        self.logger.info("Turn 30 on with delay " + str(delay))
        cmd = "sleep " + str(delay) + " && itg-clamp-30-on AND"
        result = self.write_command(cmd)
        return result

    def reboot(self):
        self.logger.info("Rebooting itg")
        cmd = "reboot"
        result = self.write_command(cmd)
        return result

    def tcpdump_start(self, filename: str):
        self.logger.info("Starting tcpdump")
        cmd = f"tcpdump -i eth-doip -A -w {self.path_tracing}/{filename}"
        cmd = "ssh -o \"StrictHostKeyChecking no\" -p " + str(
            self.port) + " root@" + self.host.get_connection() + " \"" + cmd + "\""
        #self.tcpdump = Popen(cmd, stdout=PIPE, stderr=STDOUT)
        self.tcpdump = Popen(cmd, stdout=DEVNULL)

    def tcpdump_stop(self):
        self.logger.info("Stopping tcpdump")
        self.tcpdump.terminate()

    def switch_cl_15(self):
        cmd = "itg-start-stop-button-press"
        self.logger.info(f"using {cmd}")
        result = self.write_command(cmd)
        return result

    def door_open(self):
        cmd = "itg-door-state-open"
        self.logger.info(f"using {cmd}")
        result = self.write_command(cmd)
        return result

    def door_closed(self):
        cmd = "itg-door-state-closed"
        self.logger.info(f"using {cmd}")
        result = self.write_command(cmd)
        return result

    def driver_present(self):
        cmd = "itg-driver-present"
        self.logger.info(f"using {cmd}")
        result = self.write_command(cmd)
        return result

    def driver_not_present(self):
        cmd = "itg-driver-not-present"
        self.logger.info(f"using {cmd}")
        result = self.write_command(cmd)
        return result

    # Filetransfer
    def copy_from_itg(self, itg_path: str, itg_filename: str, local_path: str) -> CompletedProcess:
        Path(local_path).mkdir(parents=True, exist_ok=True)
        cmd = f"scp -r -o \"StrictHostKeyChecking no\" -P {self.port} root@{self.host.get_connection()}:{itg_path}/{itg_filename} {local_path}"
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        if "Could not resolve Hostname" in result.stderr:
            raise ConnectionError(result.stderr.strip())
        elif "No such file or directory" in result.stderr:
            raise FileNotFoundError(result.stderr.strip())
        elif result.stderr:
            raise Exception(result.stderr)
        print_path = local_path
        if Application.ExecutionType == ExecutionType.Jenkins:
            print_path = Jenkins.jenkins_to_test_network(print_path)
        self.logger.info(f"Copied traces to {print_path}")
        self.logger.debug("Copying " + itg_path + "/" + itg_filename + " Answer:\n" + str(result))
        return result

    def copy_file_from_itg(self, itg_full: str, local_path: str):
        filename = ntpath.basename(itg_full)
        directory = ntpath.dirname(itg_full)
        self.copy_from_itg(itg_path=directory, itg_filename=filename, local_path=local_path)

    def copy_esotraces(self, local_path: str, pattern: str = "*"):
        result = self.copy_from_itg(self.path_esotraces, pattern, local_path)
        return result

    def copy_serial(self, local_path: str, pattern: str = "*"):
        result = self.copy_from_itg(self.path_serial, pattern, local_path)
        return result

    def copy_tcpdump(self, local_path: str, filename: str = ""):
        result = self.copy_from_itg(self.path_tracing, filename, local_path)
        return result

    def copy_to_itg(self, local_path: str, itg_path: str, filename: str = "") -> CompletedProcess:
        if filename == "":
            cmd = f"scp -r -o \"StrictHostKeyChecking no\" -P {self.port} {os.path.join(local_path, filename)} root@{self.host.get_connection()}:{itg_path}"
        else:
            cmd = f"scp -o \"StrictHostKeyChecking no\" -P {self.port} {os.path.join(local_path, filename)} root@{self.host.get_connection()}:{itg_path}"
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        self.logger.debug(result)
        if "Could not resolve Hostname" in result.stderr:
            raise ConnectionError(result.stderr.strip())
        elif "Connection timed out" in result.stderr:
            raise ConnectionError("Could not establish SSH Connection. Connection timed out")
        elif result.stderr:
            raise Exception("An error occurred while trying to copy to the itg")
        return result

    def modify_permission(self, full_path: str, chmod = '755'):
        cmd = f"chmod {chmod} {full_path}"
        self.logger.info(f"using {cmd}")
        result = self.write_command(cmd)
        self.logger.info(f"result {result}")
        return result

    def create_link_file(self, link_path:str, target_path:str):
        cmd = f"ln -sf {target_path} {link_path}"
        self.logger.info(f"using {cmd}")
        result = self.write_command(cmd)
        self.logger.info(f"result {result}")
        return result

    def install_python_module(self, module:str):
        cmd = f"pip3 install {module}"
        self.logger.info(f"using {cmd}")
        result = self.write_command(cmd)
        self.logger.info(f"result {result}")
        return result

    def create_file_with_content_if_not_existing(self, full_path:str, text:str):
        cmd = f'[ -f {full_path} ] || printf \\"{text}\\" >> {full_path}'
        self.logger.info(f"using {cmd}")
        result = self.write_command(cmd)
        self.logger.info(f"result {result}")
        return result

    def append_text_to_file_if_not_existing(self, full_path:str, search_pattern:str, text:str):
        cmd = f'grep \\"{search_pattern}\\" {full_path} || printf \\"{text}\\" >> {full_path}'
        self.logger.info(f"using {cmd}")
        result = self.write_command(cmd)
        self.logger.info(f"result {result}")
        return result

    def delete_from_itg(self, itg_path: str, itg_filename: str):
        cmd = f"rm -rf {itg_path}/{itg_filename}"
        result = self.write_command(cmd)
        if "Could not resolve Hostname" in result.stderr:
            raise ConnectionError(result.stderr.strip())
        elif "Connection timed out" in result.stderr:
            raise ConnectionError("Could not establish SSH Connection. Connection timed out")
        elif "No such file or directory" in result.stderr:
            raise FileNotFoundError(result.stderr.strip())
        elif result.stderr:
            raise Exception(result.stderr)
        self.logger.info(f"Deleting files from {itg_path}/{itg_filename}")
        return result

    def delete_conmod_lum(self, pattern: str = "*"):
        result = self.delete_from_itg(itg_path=self.path_home, itg_filename="flash_conmod_lum*.log")
        return result

    def delete_conmod_ifu(self, pattern: str = "*"):
        result = self.delete_from_itg(itg_path=self.path_home, itg_filename="flash_partitions*.log")
        return result

    def delete_esotraces(self, pattern: str = "*"):
        result = self.delete_from_itg(itg_path=self.path_esotraces, itg_filename=pattern)
        return result

    def delete_serial(self, pattern: str = "*"):
        result = self.delete_from_itg(itg_path=self.path_serial, itg_filename=pattern)
        return result

    def find_files(self, path: str, pattern: str = "*"):
        cmd = f"find {path} -name '{pattern}'"
        result = self.write_command(cmd)
        return result

    def get_last_sys_log(self):
        cmd = f"ls -d {self.path_serial}/tty-SOC-*.log --time=ctime | head -n 1"
        result = self.write_command(cmd)
        return result.stdout.replace("\n", "")

    def get_creation_date(self, path: str):
        cmd = f"stat {path}"
        output = self.write_command(cmd).stdout.split("\n")
        directory = False
        for line in output:
            if "Size:" in line:
                parts = line.split()
                self.logger.debug(parts)
                if parts[-1] == "directory":
                    directory = True
            if "Birth:" in line:
                date = line.split()[1]
                self.logger.info(date)
                date_parts = date.split("-")
                year = int(date_parts[0])
                month = int(date_parts[1])
                day = int(date_parts[2])
                date = datetime(year, month, day)
                return date, directory
        return None

    def get_current_date(self):
        cmd = "date '+%F'"
        output = self.write_command(cmd).stdout
        self.logger.info(f"Current date on the ITG is {output}")
        date_parts = output.split("-")
        year = int(date_parts[0])
        month = int(date_parts[1])
        day = int(date_parts[2])
        date = datetime(year, month, day)
        return date

    def list_content(self, path: str):
        cmd = f"ls {path}"
        output = self.write_command(cmd).stdout.split()
        self.logger.info(f"found these files/folders: {output}")
        return output

    def compare_dates(self, current_date: datetime, file_date: datetime, days):
        difference = current_date - file_date
        self.logger.debug(difference.days)
        if difference.days > days:
            return True
        return False

    def remove_from_itg(self, path: str, directory: bool):
        if directory:
            self.logger.info(f"removing folder {path}")
            cmd = f"rm -r {path}"
        else:
            self.logger.info(f"removing file {path}")
            cmd = f"rm {path}"
        self.write_command(cmd)

    def copy_itk_log(self, path):
        self.copy_from_itg("/var/volatile/log", "itk.log*", path)

    def restart_meb(self):
        self.reboot()
        time.sleep(60)
        self.turn_on()
        time.sleep(1)
        self.driver_present()
        time.sleep(1)
        self.door_closed()
        time.sleep(1)
        self.switch_cl_15()

    def restart_mainunit(self):
        self.turn_off()
        time.sleep(1)
        self.turn_on()
        time.sleep(1)
        self.switch_cl_15()

    def delete_coredumps(self):
        self.logger.info("Deleting core files on ITG")
        self.remove_from_itg("/home/root/core", True)
        self.remove_from_itg("/home/root/old_core", True)
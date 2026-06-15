import os
import subprocess
import time
from typing import List

from Model.Host import Host
from Model.SwdlLogger import LoggerLoader

class ICC_ADB:
    stop_calculation = "diag-tester -n {device} uds -s ext raw 3102029A"
    start_calculation = "diag-tester -n {device} uds -s ext raw 3101029A0101"
    result_calculation = "diag-tester -n {device} uds -s ext raw 3103029A"

    def __init__(self, host:Host):
        self.host = host
        self.logger = LoggerLoader().get_logger()

    def connect(self):
        self.write_command("adb connect " + self.host.get_connection())
        result = self.write_command("adb devices")
        self.logger.debug(result)

    def exec_command(self, cmd, max_tries = 3):
        for i in range(max_tries):
            try:
                result = self.write_command(cmd)
                return result
            except (AdbDeviceOfflineException, AdbDeviceNotFoundException, AdbNoDevicesFound, AdbDConnectionClosed) as err:
                self.logger.error(err)
                self.connect()
                time.sleep(1)
        return None

    def write_command(self, cmd):
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        if 'device offline' in result.stderr:
            raise AdbDeviceOfflineException(result.stderr)
        if 'not found' in result.stderr:
            raise AdbDeviceNotFoundException(result.stderr)
        if "error: closed" in result.stderr:
            raise AdbDConnectionClosed(result.stderr)

        return result

    def get_su_command(self, cmd):
        return "adb -s " + self.host.get_connection() + " shell su 0 \"" + cmd + "\""

    def get_mounted_usb(self):
        cmd = "find /mnt/media_rw/ -type d -maxdepth 1 -mindepth 1 -not -name sdcard -not -name usb1 -not -name usb2 -print"
        cmd = self.get_su_command(cmd)
        self.logger.debug(cmd)
        result = self.write_command(cmd)
        self.logger.debug(result)
        return result.stdout

    def stop_diagtest(self, device:str):
        cmd = self.stop_calculation.format(device=device)
        stop_cmd = self.get_su_command(cmd)
        self.logger.debug("Sending " + stop_cmd)
        result = self.exec_command(stop_cmd)
        self.logger.debug("Answer " + str(result))
        time.sleep(1)

    def start_diagtest(self, device:str):
        cmd = self.start_calculation.format(device=device)
        start_cmd = self.get_su_command(cmd)
        self.logger.debug("Sending " + start_cmd)
        result = self.exec_command(start_cmd)
        self.logger.debug("Answer " + str(result))
        time.sleep(1)

    def result_diagtest(self, device:str):
        cmd = self.result_calculation.format(device=device)
        result_cmd = self.get_su_command(cmd)
        self.logger.debug("result_diagtest Sending " + result_cmd)
        result = self.exec_command(result_cmd)
        self.logger.debug("result_diagtest Answer " + str(result))
        return result.stdout

    def download(self, source_full: str, target_path: str):
        filename = os.path.basename(source_full)
        if filename == "":
            return ""

        temporary_full = os.path.join("/sdcard/", filename)
        target_full = os.path.join(target_path, filename)
        self.logger.debug("download: " + filename + "\nfull: " + target_full)
        #copy file to sdcard of source cause of permission
        cmd = "cp " + source_full + " " + temporary_full
        cmd = self.get_su_command(cmd)
        result = self.write_command(cmd)
        #self.logger.debug("1-" + str(result))
        #copy file to local. adb pull has not to be triggered on target side!
        result = self.write_command("adb -s " + self.host.get_connection() + " pull " + temporary_full + " " + target_full)
        #self.logger.debug("2-" + str(result))
        #clean up on source side
        cmd = "rm " + temporary_full
        cmd = self.get_su_command(cmd)
        result = self.write_command(cmd)
        #self.logger.debug("3-" + str(result))
        return target_full

    def download_main_zips(self, target_path):
        usb_path = self.get_mounted_usb().replace('\n', '') + "/"
        cmd = "find " + usb_path + " -name *.zip"
        cmd = self.get_su_command(cmd)
        result = self.write_command(cmd)
        if result.stdout == "":
            raise Exception("No main zips found on path " + usb_path)
        files = result.stdout.split('\n')
        target_files = []
        for file in files:
            target_files.append(self.download(source_full=file, target_path=target_path))

        return target_files

class AdbNoDevicesFound(Exception):
    def __init__(self, msg):
        super().__init__(msg)

class AdbDeviceNotFoundException(Exception):
        def __init__(self, msg):
            super().__init__(msg)

class AdbDeviceOfflineException(Exception):
    def __init__(self, msg):
        super().__init__(msg)

class AdbDConnectionClosed(Exception):
    def __init__(self, msg):
        super().__init__(msg)
import time
import threading
import subprocess

from Model.Connections.ITG import ITG
from Model.SwdlLogger import LoggerLoader
from Model.Project.Conmod import Conmod

class Conmod_ADB:
    def __init__(self, itg:ITG) -> None:
        self.itg = itg
        self.logger = LoggerLoader().get_logger()
        self.serial = ""
        self.stop_loop_event = threading.Event()

    def get_serial(self, max_tries=20) -> None:
        points = 1
        cmd = "adb devices -l | grep 'usb' | awk '{print $1}'"
        result = self.itg.write_command(cmd).stdout
        tries = 0
        while tries <= max_tries and len(result) == 0:
            self.logger.info("Waiting for adb-device" + ('.' * points))
            points += 1
            if points >= 4:
                points = 1
            result = self.itg.write_command(cmd).stdout
            self.logger.debug(result)
            time.sleep(3)
            tries += 1

        #The return value can be something like 352425160031574        device usb:1-1.1.1.1
        self.serial = result.replace('\n', '').partition(' ')[0]
        self.logger.info("Found serial device: " + self.serial)

    def reset_serial(self) -> None:
        self.serial = ""

    def send_command(self, command) -> str:
        if len(self.serial) == 0:
            self.get_serial()
        cmd = "adb -s " + self.serial + " shell " + command
        return self.itg.write_command(cmd).stdout

    def adb_pull(self, command: str) -> str:
        if len(self.serial) == 0:
            self.get_serial()
        cmd = f"adb -s {self.serial} pull {command}"
        return self.itg.write_command(cmd).stdout

    def get_version_text(self) -> str:
        cmd = "chroot /opt/cust/init/secure/chroot eso/tools/getVersionInfo.sh"
        return self.send_command(cmd)

    def get_version_text_prod(self):
        cmd = "cat tmp/CMP_Software_Versions.txt system/version_info.txt"
        return self.send_command(cmd)

    def start_adb_loop(self) -> None:
        adb_loop_thread = threading.Thread(target=adb_loop, args=(self, self.itg, self.stop_loop_event))
        self.logger.info("Starting adb loop...")
        adb_loop_thread.start()

    def check_adb_workaround(self) -> bool:
        self.logger.info("Checking if adb workaround is active")
        cmd = 'ps | grep "adb"'
        result = self.itg.write_command(cmd)
        self.logger.debug(result)
        output = result.stdout
        if "/usr/bin/adb-workaround.sh" in output:
            self.logger.info("adb workaround is active")
            return True
        else:
            self.logger.info("adb workaround is not active")
            return False

    def check_adb_forward_list(self, meb) -> bool:
        self.logger.info('checking "adb forward --list"')
        cmd = "adb forward --list"
        result = self.itg.write_command(cmd)
        self.logger.debug(result)
        output = result.stdout
        if meb:
            self.logger.info("Checking for MEB")
            if "tcp:51007 tcp:21002" in output and "tcp:51005 tcp:21005" in output:
                self.logger.info("adb forwarding is active")
                return True
            else:
                self.logger.info("adb forwarding is not active")
                return False
        else:
            self.logger.info("Checking for MQB")
            if "tcp:51007 tcp:21002" in output:
                self.logger.info("adb forwarding is active")
                return True
            else:
                self.logger.info("adb forwarding is not active")
                return False

    def start_adb_workaround(self) -> None:
        cmd = "/etc/init.d/adb-workaround restart"
        self.logger.info(f"using {cmd}")
        self.itg.use_background_command(cmd)

    def stop_adb_loop(self) -> None:
        self.stop_loop_event.set()
        self.logger.info("adb loop was stopped")

    def pull_conmod_coredumps(self) -> bool:
        cmd = "/opt/cust/init/secure/chroot/eso-cache/core/"
        self.logger.info(f"pulling core dumps from {cmd}")
        result = self.adb_pull(cmd)
        if "0 files pulled" in result:
            self.logger.info("No core dumps available")
            return False
        return True

    def delete_conmod_core_dumps(self) -> None:
        cmd = "rm -rf /opt/cust/init/secure/chroot/eso-cache/core/*"
        self.logger.info("deleting core dumps")
        self.send_command(cmd)

    # V2X coredump

    def adjust_conmod_firewall(self) -> None:
        cmd = "ip6tables -I OUTPUT -j ACCEPT"
        self.send_command(cmd)

    def copy_v2x_coredump_to_nad(self) -> bool:
        success = False
        retries = 0
        user = Conmod.v2x_user
        ip = Conmod.v2X_ip
        coredump = Conmod.v2x_coredumps
        coredump_nad_path = f"{Conmod.nad_tmp}/{Conmod.v2x_tmp_coredump_folder}"
        port = Conmod.v2x_port
        while retries <= 2:
            self.logger.info("Trying to copy V2X core to NAD over scp...")
            cmd = f"scp -o StrictHostKeyChecking=no -6 -r -P {port} {user}@\[{ip}\]:{coredump} {coredump_nad_path}"
            output = self.send_command(cmd)
            if "Connection timed out" in output:
                retries += 1
            else:
                success = True
                break
        if not success:
            self.logger.info("copying from V2X was not possible")
        return success

    def pull_v2x_coredump_from_nad(self) -> bool:
        coredump_nad_path = f"{Conmod.nad_tmp}/{Conmod.v2x_tmp_coredump_folder}"
        result = self.adb_pull(f"{coredump_nad_path}")
        if "0 files pulled" in result:
            self.logger.info("No core dumps available")
            return False
        return True

    def pull_v2x_core(self) -> bool:
        self.adjust_conmod_firewall()
        success = self.copy_v2x_coredump_to_nad()
        if success:
            success = self.pull_v2x_coredump_from_nad()
        return success

def adb_loop(adb, itg, stop_event: threading.Event) -> None:
    stop_event.clear()
    while not stop_event.is_set():
        cmd = "adb wait-for-device"
        adb.logger.info(f"Loop-Thread: Executing {cmd}")
        proc = itg.write_command(cmd)
        cmd2 = "adb shell"
        adb.logger.info(f"Loop-Thread: Executing {cmd2}")
        proc = itg.write_command(cmd2)
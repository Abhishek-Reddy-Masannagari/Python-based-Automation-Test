import telnetlib

from Model.Host import Host
from Model.SwdlLogger import LoggerLoader

class Conmod_WUC:
    def __init__(self, host: Host):
        #self.workspace = workspace
        self.host = host
        self.logger = LoggerLoader().get_logger()
        self.username = 'root'
        self.password = ''
        self.port = 52001
        self.session = telnetlib.Telnet()

    def connect(self):
        self.session.open(host=self.host.get_connection(), port=self.port, timeout=3)

    def execCommand(self, cmd):
        self.connect()
        self.session.write(str(cmd).encode('ascii'))

    def reboot(self):
        self.execCommand("r")

    def login(self):
        self.execCommand("Xae%ph7T")

    def switch_partition(self, partition):
        self.execCommand(partition)
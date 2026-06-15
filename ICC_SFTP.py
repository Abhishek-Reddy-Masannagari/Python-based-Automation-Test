import paramiko
import os

from Model.Host import Host

class ICC_SFTP:
    def __init__(self, host:Host, workspace=''):
        self.host = host
        self.ssh = paramiko.SSHClient()
        self.workspace = workspace
        self.username = 'root'
        self.password = ''
        self.port = 2222

    def oia_lumcfg_download(self):
        remote = "/opt/lum/etc/lum/lum.cfg"
        local = os.path.join(self.workspace, "lum.cfg")
        with paramiko.SSHClient() as ssh:
            ssh.load_system_host_keys()
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            ssh.connect(self.host.get_connection(), username=self.username, port=self.port, password=self.password)
            with ssh.open_sftp() as sftp:
                sftp.get(remotepath=remote, localpath=local)

        return local

    def oia_lumcfg_upload(self):
        remote = "/opt/lum/etc/lum/lum.cfg"
        local = os.path.join(self.workspace, "lum.cfg")
        with paramiko.SSHClient() as ssh:
            ssh.load_system_host_keys()
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            ssh.connect(self.host.get_connection(), username=self.username, port=self.port, password=self.password)
            with ssh.open_sftp() as sftp:
                sftp.put(remotepath=remote, localpath=local)
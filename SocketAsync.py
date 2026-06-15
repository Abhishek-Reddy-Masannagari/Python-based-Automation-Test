import socket
from typing import Optional
from threading import Thread
from queue import Queue

from Model.SwdlLogger import LoggerLoader

# Not used. Can be deleted when if necessary
class SocketThread(Thread):
    def __init__(self, host:str, port:int):
        super().__init__()
        self._host = host
        self._port = port
        self._queue = Queue()
        self._messages = []
        self._sock : Optional[socket.socket] = None

    def run(self):
        self._sock = socket.create_connection((self._host, self._port))
        while True:
            if self._queue.qsize() > 0:
                self._sock.send(self._queue.get())
            self._messages.append(self._sock.recv(1024))

    def get_messages(self):
        return self._messages

    def add_cmd(self, cmd:str):
        self._queue.put(cmd)

    def close(self):
        print("Closing")
        self._sock.close()
        self._sock = None

class SocketAsync:
    def __init__(self, host:str, port:int):
        self._logger = LoggerLoader().get_logger()
        self._host = host
        self._port = port
        self._thread : Optional[SocketThread] = None

    def open(self):
        self._thread = SocketThread(host=self._host, port=self._port)
        self._thread.run()

    def close(self):
        self._thread.close()
        self._thread.join()
        self._thread = None

    def get_messages(self):
        return self._thread.get_messages()
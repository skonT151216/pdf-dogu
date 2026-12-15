"""SkonPDF가 한 번만 켜지게 한다.

PDF를 여러 개 열면 윈도는 파일마다 SkonPDF.exe를 따로 실행한다. 이미 켜진 SkonPDF가 있으면
새로 켜진 쪽은 파일 이름만 넘겨주고 바로 끝나고, 켜져 있던 SkonPDF가 파일마다 보기 창을 연다.
"""
import getpass
import json
import os
import re
import time
from pathlib import Path

from PySide6.QtCore import QDir, QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def _who() -> str:
    try:
        name = getpass.getuser()
    except Exception:
        name = "user"
    return re.sub(r"[^0-9A-Za-z_-]", "_", name)[:40] or "user"


SERVER = f"SkonPDF-{_who()}"


def _lock_path() -> str:
    return str(Path(QDir.tempPath()) / f"{SERVER}.lock")


def send(files: list[str], wait_s: float = 8.0) -> bool:
    """켜져 있는 SkonPDF에 파일을 넘긴다. 넘겼으면 True."""
    if os.name == "nt":  # 받는 쪽이 창을 맨 앞으로 올릴 수 있게 허락
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
        except Exception:
            pass
    data = (json.dumps({"files": files}, ensure_ascii=False) + "\n").encode("utf-8")
    end = time.monotonic() + wait_s
    while True:
        s = QLocalSocket()
        s.connectToServer(SERVER)
        if s.waitForConnected(500):
            s.write(data)
            s.flush()
            ok = s.waitForBytesWritten(3000) or s.bytesToWrite() == 0
            s.waitForReadyRead(3000)  # 받았다는 대답(없어도 이미 넘어감)
            s.disconnectFromServer()
            if ok:
                return True
        if time.monotonic() > end:
            return False
        time.sleep(0.2)


class Instance(QObject):
    """먼저 켜진 SkonPDF. 뒤에 켜진 SkonPDF가 넘긴 파일을 files_received로 알린다."""

    files_received = Signal(list)

    def __init__(self):
        super().__init__()
        self.lock = QLockFile(_lock_path())
        self.lock.setStaleLockTime(0)  # 꺼진 프로그램이 남긴 잠금은 알아서 정리
        self.first = self.lock.tryLock(0)
        self.server = None
        self._buf: dict[QLocalSocket, bytes] = {}
        if self.first:
            QLocalServer.removeServer(SERVER)
            self.server = QLocalServer(self)
            self.server.setSocketOptions(QLocalServer.UserAccessOption)
            if self.server.listen(SERVER):
                self.server.newConnection.connect(self._accept)
            else:
                self.server = None

    def _accept(self):
        while self.server and self.server.hasPendingConnections():
            s = self.server.nextPendingConnection()
            self._buf[s] = b""
            s.readyRead.connect(lambda s=s: self._read(s))
            s.disconnected.connect(lambda s=s: self._drop(s))
            if s.bytesAvailable():
                self._read(s)

    def _read(self, s: QLocalSocket):
        if s not in self._buf:
            return
        self._buf[s] += bytes(s.readAll())
        if b"\n" not in self._buf[s]:
            return
        line = self._buf[s].split(b"\n", 1)[0]
        self._buf[s] = b""
        try:
            files = [str(f) for f in json.loads(line.decode("utf-8")).get("files", [])]
        except Exception:
            files = []
        s.write(b"ok\n")
        s.flush()
        self.files_received.emit(files)

    def _drop(self, s: QLocalSocket):
        self._buf.pop(s, None)
        s.deleteLater()

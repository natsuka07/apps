"""ADB + scrcpy multi-touch controller supporting scrcpy v2/v3/v4/v5 and legacy v1.x."""

from pathlib import Path
import re
import socket
import struct
import subprocess
import threading
from typing import Optional

TYPE_INJECT_TOUCH_EVENT = 2


def list_adb_devices() -> list[str]:
    """Returns serial numbers of connected, authorized ADB devices."""
    try:
        out = subprocess.check_output(["adb", "devices"], text=True, stderr=subprocess.DEVNULL)
    except (FileNotFoundError, subprocess.CalledProcessError):
        return []
    devices: list[str] = []
    for line in out.splitlines()[1:]:
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
    return devices


def parse_server_version(server_file: Path) -> tuple[str, int]:
    """Extracts version string (e.g. '3.1' or '1.22') and major version integer."""
    match = re.search(r"scrcpy-server-v?(\d+(?:\.\d+)*)", server_file.name)
    if not match:
        raise RuntimeError(
            f"Cannot parse version from '{server_file.name}'. "
            "Name the file like 'scrcpy-server-v3.1' (matching its release version)."
        )
    ver_str = match.group(1)
    major = int(ver_str.split(".")[0])
    return ver_str, major


def pack_touch_event(
    x: int,
    y: int,
    width: int,
    height: int,
    action: int,
    pointer_id: int,
    pressure: int = 0xFFFF,
    protocol_major: int = 2,
    action_button: int = 0,
    buttons: int = 0,
) -> bytes:
    """Packs a scrcpy INJECT_TOUCH_EVENT packet.

    - scrcpy v2.0+ (v2, v3, v4, v5): 32 bytes (!BBqiiHHHII / unsigned pointerId via Q)
    - scrcpy v1.x (legacy):          28 bytes (!BBQiiHHHI)
    """
    if protocol_major >= 2:
        return struct.pack(
            "!BBQiiHHHII",
            TYPE_INJECT_TOUCH_EVENT,
            action,
            pointer_id & 0xFFFFFFFFFFFFFFFF,
            x,
            y,
            width,
            height,
            pressure,
            action_button,
            buttons,
        )
    return struct.pack(
        "!BBQiiHHHI",
        TYPE_INJECT_TOUCH_EVENT,
        action,
        pointer_id & 0xFFFFFFFFFFFFFFFF,
        x,
        y,
        width,
        height,
        pressure,
        1,
    )


class DeviceController:
    """Manages a scrcpy-server session over ADB for low-latency multi-touch injection."""

    def __init__(
        self,
        port: int = 27183,
        push_server: bool = True,
        server_dir: str | Path = ".",
        serial: Optional[str] = None,
        landscape: bool = True,
    ):
        self.serial = serial
        self.port = port
        self._stop_event = threading.Event()
        self.video_socket: Optional[socket.socket] = None
        self.control_socket: Optional[socket.socket] = None
        self.server_process: Optional[subprocess.Popen] = None
        self._threads: list[threading.Thread] = []

        server_file = self._find_server_file(Path(server_dir))
        self.server_version, self.protocol_major = parse_server_version(server_file)

        if push_server:
            self._adb("push", str(server_file), "/data/local/tmp/scrcpy-server.jar")

        try:
            self._adb("shell", "pkill", "-f", "com.genymobile.scrcpy.Server")
        except subprocess.CalledProcessError:
            pass

        self._adb("reverse", "localabstract:scrcpy", f"tcp:{port}")

        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.settimeout(15.0)
        listener.bind(("127.0.0.1", port))
        listener.listen(2)

        try:
            if self.protocol_major >= 2:
                self._start_v2_plus(listener, landscape=landscape)
            else:
                self._start_v1(listener)
        except Exception:
            self.close()
            raise
        finally:
            listener.close()
            try:
                self._adb("reverse", "--remove", "localabstract:scrcpy")
            except subprocess.CalledProcessError:
                pass

    def _adb_prefix(self) -> list[str]:
        return ["adb", "-s", self.serial] if self.serial else ["adb"]

    def _adb(self, *args: str) -> str:
        return subprocess.check_output(self._adb_prefix() + list(args), text=True)

    @staticmethod
    def _find_server_file(server_dir: Path) -> Path:
        candidates = sorted(
            p for p in server_dir.iterdir() if p.is_file() and p.name.startswith("scrcpy-server-v")
        )
        if not candidates:
            raise FileNotFoundError(
                f"No 'scrcpy-server-v*' file found in '{server_dir.resolve()}'. "
                "Download scrcpy-server from https://github.com/Genymobile/scrcpy/releases."
            )
        # Prefer the newest version if multiple server jars are present
        return candidates[-1]

    def _query_device_size(self, landscape: bool) -> tuple[int, int]:
        out = self._adb("shell", "wm", "size")
        matches = re.findall(r"(\d+)x(\d+)", out)
        if not matches:
            raise RuntimeError(f"Could not parse screen resolution from 'adb shell wm size': {out!r}")
        # Prefer Override size if present (last line)
        w, h = int(matches[-1][0]), int(matches[-1][1])
        if landscape and h > w:
            w, h = h, w
        return w, h

    def _start_v2_plus(self, listener: socket.socket, landscape: bool) -> None:
        self.device_size = self._query_device_size(landscape=landscape)
        cmd = self._adb_prefix() + [
            "shell",
            "CLASSPATH=/data/local/tmp/scrcpy-server.jar",
            "app_process",
            "/",
            "com.genymobile.scrcpy.Server",
            self.server_version,
            "log_level=warn",
            "video=false",
            "audio=false",
            "control=true",
            "send_device_meta=false",
            "clipboard_autosync=false",
            "cleanup=false",
        ]
        self.server_process = subprocess.Popen(cmd)
        self.control_socket, _ = listener.accept()
        self.control_socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.control_socket.settimeout(0.5)
        self._spawn_control_drain()

    def _start_v1(self, listener: socket.socket) -> None:
        cmd = self._adb_prefix() + [
            "shell",
            "CLASSPATH=/data/local/tmp/scrcpy-server.jar",
            "app_process",
            "/",
            "com.genymobile.scrcpy.Server",
            self.server_version,
            "log_level=warn",
            "bit_rate=8000000",
            "clipboard_autosync=false",
        ]
        self.server_process = subprocess.Popen(cmd)
        self.video_socket, _ = listener.accept()
        self.control_socket, _ = listener.accept()
        self.control_socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

        _ = self._recv_exact(self.video_socket, 64)
        w, h = struct.unpack("!HH", self._recv_exact(self.video_socket, 4))
        self.device_size = (w, h)
        self.video_socket.settimeout(0.5)
        self.control_socket.settimeout(0.5)

        t_vid = threading.Thread(target=self._drain_video_v1, daemon=True)
        t_vid.start()
        self._threads.append(t_vid)
        self._spawn_control_drain()

    @staticmethod
    def _recv_exact(sock: socket.socket, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("scrcpy socket closed unexpectedly")
            buf.extend(chunk)
        return bytes(buf)

    def _drain_video_v1(self) -> None:
        assert self.video_socket is not None
        while not self._stop_event.is_set():
            try:
                header = self._recv_exact(self.video_socket, 12)
                _pts, size = struct.unpack("!qI", header)
                self._recv_exact(self.video_socket, size)
            except socket.timeout:
                continue
            except OSError:
                break

    def _spawn_control_drain(self) -> None:
        def _drain() -> None:
            assert self.control_socket is not None
            while not self._stop_event.is_set():
                try:
                    data = self.control_socket.recv(4096)
                    if not data:
                        break
                except socket.timeout:
                    continue
                except OSError:
                    break

        t_ctrl = threading.Thread(target=_drain, daemon=True)
        t_ctrl.start()
        self._threads.append(t_ctrl)

    def touch(self, x: int, y: int, action: int, pressure: int = 0xFFFF, pointer_id: int = 0) -> None:
        if self.control_socket is None:
            raise RuntimeError("Controller is not connected.")
        packet = pack_touch_event(
            x=x,
            y=y,
            width=self.device_size[0],
            height=self.device_size[1],
            action=action,
            pointer_id=pointer_id,
            pressure=pressure,
            protocol_major=self.protocol_major,
        )
        self.control_socket.sendall(packet)

    def tap(self, x: int, y: int, pointer_id: int = 0, pressure: int = 0xFFFF) -> None:
        self.touch(x, y, 0, pressure=pressure, pointer_id=pointer_id)
        self.touch(x, y, 1, pressure=pressure, pointer_id=pointer_id)

    def close(self) -> None:
        self._stop_event.set()
        for sock in (self.control_socket, self.video_socket):
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    sock.close()
                except OSError:
                    pass
        self.control_socket = None
        self.video_socket = None
        if self.server_process is not None:
            try:
                self.server_process.terminate()
                self.server_process.wait(timeout=2.0)
            except Exception:
                try:
                    self.server_process.kill()
                except Exception:
                    pass
            self.server_process = None
        for t in self._threads:
            t.join(timeout=1.0)
        self._threads.clear()

    def __enter__(self) -> "DeviceController":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

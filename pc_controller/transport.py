"""
Cross-platform (macOS + Windows) transport layer:
  1. Esp32UdpTransport (Default): Sends 14-byte T98 packets over Wi-Fi UDP to ESP32-CAM
     (which forwards over UART0 to Arduino Nano) and receives 10-byte Nano telemetry back.
  2. SerialTxTransport (Optional NRF24L01 T98_TX compatibility): Sends 14-byte packets
     over USB Serial (/dev/cu.* on macOS or COM* on Windows) at 115200 baud.
"""

from __future__ import annotations

import socket
import threading
import time
import urllib.request
from typing import List, Optional

from protocol import (
    CTRL_PACKET_SIZE,
    TELEM_PACKET_SIZE,
    ControlPacket,
    NanoTelemetry,
)

try:
    import serial
    import serial.tools.list_ports
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False


class BaseTransport:
    def start(self) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

    def send(self, packet: ControlPacket) -> bool:
        raise NotImplementedError

    def get_telemetry(self) -> NanoTelemetry:
        return NanoTelemetry()

    @property
    def status_text(self) -> str:
        return "IDLE"


class Esp32UdpTransport(BaseTransport):
    """Wi-Fi UDP control & telemetry bridge to ESP32-CAM (192.168.4.1:4210)."""

    def __init__(self, ip: str = "192.168.4.1", port: int = 4210, control_base_url: str = "http://192.168.4.1"):
        self.ip = ip
        self.port = int(port)
        self.control_base_url = control_base_url.rstrip("/")
        self._sock: Optional[socket.socket] = None
        self._running = False
        self._rx_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._telemetry = NanoTelemetry()
        self.tx_count = 0
        self.rx_count = 0
        self.last_error = ""

    def start(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.settimeout(0.2)
        # Bind an ephemeral local port so ESP32 can reply with telemetry
        self._sock.bind(("0.0.0.0", 0))
        self._running = True
        self._rx_thread = threading.Thread(target=self._rx_loop, daemon=True)
        self._rx_thread.start()

    def stop(self) -> None:
        self._running = False
        if self._rx_thread and self._rx_thread.is_alive():
            self._rx_thread.join(timeout=0.5)
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def send(self, packet: ControlPacket) -> bool:
        if not self._sock:
            return False
        try:
            self._sock.sendto(packet.encode(), (self.ip, self.port))
            self.tx_count += 1
            self.last_error = ""
            return True
        except OSError as exc:
            self.last_error = str(exc)
            return False

    def _rx_loop(self) -> None:
        while self._running and self._sock:
            try:
                data, _ = self._sock.recvfrom(64)
            except socket.timeout:
                continue
            except OSError:
                break

            if len(data) == TELEM_PACKET_SIZE:
                telem = NanoTelemetry.decode(data, timestamp=time.time())
                if telem is not None:
                    with self._lock:
                        self._telemetry = telem
                        self.rx_count += 1

    def get_telemetry(self) -> NanoTelemetry:
        with self._lock:
            return self._telemetry

    def set_flash_led(self, on: bool) -> bool:
        url = f"{self.control_base_url}/config?led={1 if on else 0}"
        try:
            with urllib.request.urlopen(url, timeout=1.0):
                return True
        except Exception:
            return False

    def configure_camera(self, res: Optional[str] = None, quality: Optional[int] = None) -> bool:
        params = []
        if res:
            params.append(f"res={res}")
        if quality is not None:
            params.append(f"q={int(quality)}")
        if not params:
            return False
        url = f"{self.control_base_url}/config?" + "&".join(params)
        try:
            with urllib.request.urlopen(url, timeout=1.0):
                return True
        except Exception:
            return False

    @property
    def status_text(self) -> str:
        telem = self.get_telemetry()
        age = time.time() - telem.timestamp if telem.timestamp > 0 else 999.0
        link = "LINK OK" if age < 1.0 else "WAIT NANO"
        return f"UDP {self.ip}:{self.port} ({link}, TX:{self.tx_count} RX:{self.rx_count})"


class SerialTxTransport(BaseTransport):
    """
    Optional USB Serial transport compatible with WCL-INU T98_TX.ino (NRF24L01).
    Works on both macOS (/dev/cu.usb*) and Windows (COM*).
    """

    def __init__(self, port: str = "", baud: int = 115200):
        self.port = port
        self.baud = int(baud)
        self._ser = None
        self.tx_count = 0
        self.echo_count = 0
        self.last_error = ""

    @staticmethod
    def list_ports() -> List[str]:
        if not HAS_SERIAL:
            return []
        return [p.device for p in serial.tools.list_ports.comports()]

    @staticmethod
    def auto_detect_port() -> Optional[str]:
        if not HAS_SERIAL:
            return None
        ports = list(serial.tools.list_ports.comports())
        for p in ports:
            desc = (p.description or "").lower()
            dev = (p.device or "").lower()
            if any(k in desc or k in dev for k in ("arduino", "ch340", "usbmodem", "usbserial", "cp210", "ftdi")):
                return p.device
        return ports[0].device if ports else None

    def start(self) -> None:
        if not HAS_SERIAL:
            raise RuntimeError("pyserial is not installed. Run: pip install pyserial")
        target = self.port or self.auto_detect_port()
        if not target:
            raise RuntimeError("No serial port found for T98_TX Arduino.")
        self.port = target
        self._ser = serial.Serial(self.port, self.baud, timeout=0.02, write_timeout=0.05)
        # Arduino Uno resets on serial open; wait 2s as specified by WCL-INU README
        time.sleep(2.0)
        self._ser.reset_input_buffer()

    def stop(self) -> None:
        if self._ser:
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None

    def send(self, packet: ControlPacket) -> bool:
        if not self._ser or not self._ser.is_open:
            return False
        try:
            raw = packet.encode()
            self._ser.write(raw)
            self.tx_count += 1
            # Drain echo bytes non-blockingly
            waiting = self._ser.in_waiting
            if waiting >= CTRL_PACKET_SIZE:
                echoed = self._ser.read(waiting)
                self.echo_count += len(echoed) // CTRL_PACKET_SIZE
            self.last_error = ""
            return True
        except Exception as exc:
            self.last_error = str(exc)
            return False

    @property
    def status_text(self) -> str:
        return f"SERIAL {self.port} (TX:{self.tx_count} ECHO:{self.echo_count})"

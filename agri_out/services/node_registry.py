"""Sub-station telemetry registry, USB Serial CRC-16 parser, and command queue."""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from collections import deque
from typing import Any

import httpx

logger = logging.getLogger(__name__)


def crc16_ccitt(data: bytes) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) matching ESP32 firmware."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def parse_serial_frame(line: str) -> tuple[dict[str, Any] | None, str | None]:
    """Parse `$AGRI|<json>|<4-HEX-CRC>` frame and verify CRC-16 checksum."""
    raw = line.strip()
    if not raw.startswith("$AGRI|"):
        return None, "missing_prefix"
    parts = raw.split("|")
    if len(parts) != 3:
        return None, "invalid_frame_parts"

    _, payload_str, crc_hex = parts
    try:
        expected_crc = int(crc_hex, 16)
    except ValueError:
        return None, "invalid_crc_hex"

    actual_crc = crc16_ccitt(payload_str.encode("utf-8"))
    if actual_crc != expected_crc:
        return None, f"crc_mismatch:{actual_crc:04X}!={expected_crc:04X}"

    try:
        payload = json.loads(payload_str)
    except json.JSONDecodeError:
        return None, "invalid_json"

    if not isinstance(payload, dict) or "station_id" not in payload:
        return None, "missing_station_id"

    return payload, None


class NodeRegistry:
    """Tracks live state, freshness, and pending servo commands for Sub 1, 2, and 3."""

    def __init__(self, cfg: dict[str, Any], db: Any) -> None:
        self.cfg = cfg
        self.db = db
        self._lock = threading.Lock()
        self.stale_timeout_sec = float(cfg.get("mode", {}).get("node_stale_timeout_sec", 15.0))
        self.nodes: dict[str, dict[str, Any]] = {}
        self.pending_commands: dict[str, deque[dict[str, Any]]] = {}
        self.serial_stats = {
            "enabled": bool(cfg.get("main_station", {}).get("serial", {}).get("enabled", False)),
            "port": cfg.get("main_station", {}).get("serial", {}).get("port", "/dev/ttyUSB0"),
            "connected": False,
            "frames_ok": 0,
            "crc_errors": 0,
            "last_frame": "",
        }
        self._serial_stop = threading.Event()
        self._serial_thread: threading.Thread | None = None

        for sid, scfg in cfg.get("stations", {}).items():
            self.nodes[sid] = {
                "station_id": sid,
                "name": scfg.get("name", sid),
                "controller": scfg.get("controller", ""),
                "crop": scfg.get("crop", ""),
                "canal": scfg.get("canal"),
                "servo_id": scfg.get("servo_id"),
                "ip": scfg.get("ip", ""),
                "command_port": int(scfg.get("command_port", 80)),
                "last_seen": None,
                "seq": 0,
                "uptime_ms": 0,
                "camera_ready": False,
                "sensors": {},
                "actuators": {},
                "source": "none",
            }
            if scfg.get("servo_id"):
                self.nodes[sid]["actuators"][scfg["servo_id"]] = {"angle": 0, "state": "closed"}
            self.pending_commands[sid] = deque(maxlen=16)

    def start_serial_listener(self) -> None:
        """Optionally start background USB Serial reader for ESP32 framed packets."""
        serial_cfg = self.cfg.get("main_station", {}).get("serial", {})
        if not serial_cfg.get("enabled", False):
            return
        if self._serial_thread and self._serial_thread.is_alive():
            return
        self._serial_stop.clear()
        self._serial_thread = threading.Thread(target=self._serial_loop, daemon=True)
        self._serial_thread.start()

    def stop_serial_listener(self) -> None:
        self._serial_stop.set()
        if self._serial_thread and self._serial_thread.is_alive():
            self._serial_thread.join(timeout=1.5)

    def _serial_loop(self) -> None:
        import serial  # type: ignore

        port = str(self.serial_stats["port"])
        baud = int(self.cfg.get("main_station", {}).get("serial", {}).get("baud", 115200))
        while not self._serial_stop.is_set():
            try:
                with serial.Serial(port, baud, timeout=1.0) as ser:
                    self.serial_stats["connected"] = True
                    while not self._serial_stop.is_set():
                        raw_bytes = ser.readline()
                        if not raw_bytes:
                            continue
                        line = raw_bytes.decode("utf-8", errors="replace").strip()
                        if not line.startswith("$AGRI|"):
                            continue
                        self.serial_stats["last_frame"] = line
                        payload, err = parse_serial_frame(line)
                        if err or payload is None:
                            self.serial_stats["crc_errors"] += 1
                            continue
                        self.serial_stats["frames_ok"] += 1
                        self.ingest_telemetry(payload, source="usb_serial")
            except Exception as exc:
                self.serial_stats["connected"] = False
                logger.debug("Serial listener waiting on %s: %s", port, exc)
                self._serial_stop.wait(3.0)

    def ingest_telemetry(self, payload: dict[str, Any], source: str = "wifi_http") -> list[dict[str, Any]]:
        """Update station state from Wi-Fi HTTP or USB Serial and return queued commands."""
        sid = str(payload.get("station_id", "")).strip()
        if sid not in self.nodes:
            raise ValueError(f"Unknown station_id: {sid}")

        now = time.time()
        with self._lock:
            node = self.nodes[sid]
            node["last_seen"] = now
            node["seq"] = int(payload.get("seq", node["seq"] + 1))
            node["uptime_ms"] = int(payload.get("uptime_ms", node["uptime_ms"]))
            node["source"] = source
            if payload.get("ip"):
                node["ip"] = str(payload["ip"])
            if "camera_ready" in payload:
                node["camera_ready"] = bool(payload["camera_ready"])

            sensors = payload.get("sensors", {})
            if isinstance(sensors, dict):
                for key, sdata in sensors.items():
                    if isinstance(sdata, dict):
                        node["sensors"][key] = dict(sdata)

            actuators = payload.get("actuators", {})
            if isinstance(actuators, dict):
                for key, adata in actuators.items():
                    if isinstance(adata, dict):
                        node["actuators"][key] = dict(adata)

            cmds = list(self.pending_commands[sid])
            self.pending_commands[sid].clear()

        self.db.record_telemetry(sid, payload, ts=now)
        return cmds

    def update_node_config(self, station_id: str, ip: str | None = None) -> None:
        with self._lock:
            if station_id in self.nodes and ip:
                self.nodes[station_id]["ip"] = ip

    def queue_servo_command(
        self, station_id: str, servo_id: str, action: str, angle: int | None = None
    ) -> dict[str, Any]:
        """Queue servo command for piggyback delivery AND attempt direct HTTP push if IP known."""
        if station_id not in self.nodes:
            raise ValueError(f"Unknown station_id: {station_id}")

        resolved_angle = angle if angle is not None else (90 if action == "open" else 0)
        resolved_angle = max(0, min(180, int(resolved_angle)))
        resolved_state = "open" if resolved_angle > 15 else "closed"
        cmd = {"target": servo_id, "action": action, "angle": resolved_angle}

        node_ip = ""
        cmd_port = 80
        with self._lock:
            self.pending_commands[station_id].append(cmd)
            self.nodes[station_id]["actuators"][servo_id] = {
                "angle": resolved_angle,
                "state": resolved_state,
            }
            node_ip = self.nodes[station_id].get("ip", "")
            cmd_port = int(self.nodes[station_id].get("command_port", 80))

        # Best-effort non-blocking direct push so HTTP timeouts never hang automation
        pushed = False
        if node_ip and not node_ip.startswith("sim") and node_ip not in ("0.0.0.0", "127.0.0.1"):
            pushed = True

            def _async_push() -> None:
                try:
                    url = f"http://{node_ip}:{cmd_port}/cmd"
                    with httpx.Client(timeout=0.8) as client:
                        client.post(url, json={servo_id: action, "angle": resolved_angle})
                except Exception:
                    pass

            threading.Thread(target=_async_push, daemon=True).start()

        return {"queued": True, "direct_pushed": pushed, "command": cmd, "state": resolved_state}

    def get_snapshot(self, now: float | None = None) -> dict[str, dict[str, Any]]:
        """Return station snapshots with computed link freshness ('online' | 'stale' | 'offline')."""
        ts = now if now is not None else time.time()
        with self._lock:
            out: dict[str, dict[str, Any]] = {}
            for sid, node in self.nodes.items():
                copy_node = {
                    **node,
                    "sensors": {k: dict(v) for k, v in node["sensors"].items()},
                    "actuators": {k: dict(v) for k, v in node["actuators"].items()},
                }
                last_seen = copy_node["last_seen"]
                if last_seen is None:
                    copy_node["link_status"] = "offline"
                    copy_node["age_sec"] = None
                else:
                    age = max(0.0, ts - last_seen)
                    copy_node["age_sec"] = round(age, 1)
                    copy_node["link_status"] = "online" if age <= self.stale_timeout_sec else "stale"
                out[sid] = copy_node
            return out


def get_local_ip() -> str:
    """Resolve primary LAN IPv4 address without emitting network traffic."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    finally:
        sock.close()
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


class AgriBeacon:
    """Zero-config UDP LAN discovery broadcaster & responder for ESP32/ESP8266 field nodes."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        server_cfg = cfg.get("server", {})
        beacon_cfg = server_cfg.get("udp_beacon", {})
        self.enabled = bool(beacon_cfg.get("enabled", True))
        self.udp_port = int(beacon_cfg.get("port", 9999))
        self.http_port = int(server_cfg.get("port", 8000))
        self.interval_sec = max(0.5, float(beacon_cfg.get("interval_sec", 2.0)))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._stats: dict[str, Any] = {
            "enabled": self.enabled,
            "running": False,
            "udp_port": self.udp_port,
            "http_port": self.http_port,
            "lan_ip": get_local_ip(),
            "broadcasts_sent": 0,
            "discovery_requests": 0,
            "error": None,
        }

    def build_packet(self) -> bytes:
        return f"AGRI_MAIN|{self.http_port}".encode("utf-8")

    def start(self) -> None:
        if not self.enabled or (self._thread and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._stats["running"] = False

    def status(self) -> dict[str, Any]:
        lan_ip = get_local_ip()
        self._stats["lan_ip"] = lan_ip
        return {
            **self._stats,
            "dashboard_url": f"http://{lan_ip}:{self.http_port}",
        }

    def _run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind(("0.0.0.0", self.udp_port))
            sock.settimeout(0.5)
            self._stats["running"] = True
            self._stats["error"] = None
        except Exception as exc:
            self._stats["running"] = False
            self._stats["error"] = f"{type(exc).__name__}: {exc}"
            logger.warning("AgriBeacon UDP discovery unavailable on port %d: %s", self.udp_port, exc)
            sock.close()
            return

        last_bcast = 0.0
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                if now - last_bcast >= self.interval_sec:
                    last_bcast = now
                    packet = self.build_packet()
                    targets = {"255.255.255.255"}
                    lan_ip = get_local_ip()
                    self._stats["lan_ip"] = lan_ip
                    parts = lan_ip.split(".")
                    if len(parts) == 4 and parts[0] != "127":
                        targets.add(f"{parts[0]}.{parts[1]}.{parts[2]}.255")
                    for bcast_ip in targets:
                        try:
                            sock.sendto(packet, (bcast_ip, self.udp_port))
                            self._stats["broadcasts_sent"] += 1
                        except Exception:
                            pass

                try:
                    data, addr = sock.recvfrom(256)
                    msg = data.decode("utf-8", errors="ignore").strip()
                    if msg.startswith("AGRI_WHO_IS_MAIN"):
                        self._stats["discovery_requests"] += 1
                        sock.sendto(self.build_packet(), addr)
                except socket.timeout:
                    continue
                except Exception:
                    continue
        finally:
            self._stats["running"] = False
            sock.close()

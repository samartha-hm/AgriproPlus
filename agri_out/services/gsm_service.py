"""GSM / LTE SMS Alert Service (SIM800L / SIM7600 AT commands + Simulation fallback)."""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)


class GSMService:
    """Sends rate-limited SMS notifications via AT modem or logs simulated alerts."""

    def __init__(self, cfg: dict[str, Any], db: Any) -> None:
        self.cfg = cfg
        self.db = db
        self._lock = threading.Lock()
        self._serial_lock = threading.Lock()
        gsm_cfg = cfg.get("main_station", {}).get("gsm", {})
        self.enabled: bool = bool(gsm_cfg.get("enabled", False))
        self.port: str = str(gsm_cfg.get("port", "/dev/ttyS0"))
        self.baud: int = int(gsm_cfg.get("baud", 9600))
        self.recipient_number: str = str(gsm_cfg.get("recipient_number", "+919876543210"))
        self.cooldown_sec: float = float(gsm_cfg.get("cooldown_sec", 300))
        self._last_sent_by_code: dict[str, float] = {}
        self.modem_status: dict[str, Any] = {
            "enabled": self.enabled,
            "connected": False,
            "signal_csq": None,
            "registered": False,
            "last_error": None,
        }

    def configure(self, recipient_number: str | None = None, enabled: bool | None = None, port: str | None = None) -> dict[str, Any]:
        with self._lock:
            if recipient_number is not None:
                cleaned = recipient_number.strip()
                if not re.match(r"^\+?\d{7,15}$", cleaned):
                    raise ValueError("Invalid phone number format")
                self.recipient_number = cleaned
            if enabled is not None:
                self.enabled = bool(enabled)
                self.modem_status["enabled"] = self.enabled
            if port is not None:
                self.port = port.strip()
        return self.get_status()

    def _at_command(self, ser: Any, cmd: str, wait_sec: float = 0.5) -> str:
        ser.reset_input_buffer()
        ser.write((cmd + "\r\n").encode("ascii", errors="ignore"))
        time.sleep(wait_sec)
        return ser.read(ser.in_waiting or 256).decode("ascii", errors="ignore")

    def probe_modem(self) -> dict[str, Any]:
        """Query GSM modem responsiveness, signal strength (+CSQ), and network registration (+CREG?)."""
        if not self.enabled:
            with self._lock:
                self.modem_status.update({"enabled": False, "connected": False, "last_error": None})
            return self.get_status()

        try:
            import serial  # type: ignore

            with serial.Serial(self.port, self.baud, timeout=2.0) as ser:
                ok_resp = self._at_command(ser, "AT", 0.3)
                if "OK" not in ok_resp:
                    raise IOError(f"Unexpected AT response: {ok_resp!r}")

                csq_resp = self._at_command(ser, "AT+CSQ", 0.3)
                csq_match = re.search(r"\+CSQ:\s*(\d+),", csq_resp)
                csq_val = int(csq_match.group(1)) if csq_match else None

                creg_resp = self._at_command(ser, "AT+CREG?", 0.3)
                registered = bool(re.search(r"\+CREG:\s*\d+,[15]", creg_resp))

                with self._lock:
                    self.modem_status.update(
                        {
                            "enabled": True,
                            "connected": True,
                            "signal_csq": csq_val,
                            "registered": registered,
                            "last_error": None,
                        }
                    )
        except Exception as exc:
            with self._lock:
                self.modem_status.update({"enabled": True, "connected": False, "last_error": str(exc)})
        return self.get_status()

    def send_alert_sms(
        self, alert_code: str, message: str, force: bool = False, recipient: str | None = None, background: bool = False
    ) -> dict[str, Any]:
        """Send an alert SMS (respecting cooldown unless force=True)."""
        now = time.time()
        target_num = (recipient or self.recipient_number).strip()
        text = f"[AgriproPlus] {message}"[:160]

        with self._lock:
            last_ts = self._last_sent_by_code.get(alert_code, 0.0)
            if not force and (now - last_ts) < self.cooldown_sec:
                return {"sent": False, "reason": "cooldown_active", "alert_code": alert_code}
            self._last_sent_by_code[alert_code] = now
            hardware_enabled = self.enabled

        if not hardware_enabled:
            row_id = self.db.record_sms(target_num, alert_code, text, "simulated", "sim_gsm")
            return {"id": row_id, "sent": True, "status": "simulated", "recipient": target_num, "message": text}

        def _send_hw() -> dict[str, Any]:
            try:
                import serial  # type: ignore

                with self._serial_lock, serial.Serial(self.port, self.baud, timeout=3.0) as ser:
                    self._at_command(ser, "AT+CMGF=1", 0.3)
                    prompt = self._at_command(ser, f'AT+CMGS="{target_num}"', 0.4)
                    if ">" not in prompt and "ERROR" in prompt:
                        raise IOError(f"Modem rejected CMGS: {prompt}")
                    ser.write(text.encode("ascii", errors="replace") + b"\x1a")
                    time.sleep(2.5)
                    final = ser.read(ser.in_waiting or 256).decode("ascii", errors="ignore")
                    if "ERROR" in final:
                        raise IOError(f"SMS send failed: {final}")

                row_id = self.db.record_sms(target_num, alert_code, text, "sent", "at_gsm")
                return {"id": row_id, "sent": True, "status": "sent", "recipient": target_num, "message": text}
            except Exception as exc:
                logger.warning("GSM SMS hardware failed (%s); logging failure.", exc)
                with self._lock:
                    self.modem_status["last_error"] = str(exc)
                row_id = self.db.record_sms(target_num, alert_code, text, f"failed: {exc}", "at_gsm")
                return {"id": row_id, "sent": False, "status": "failed", "error": str(exc), "recipient": target_num}

        if background:
            threading.Thread(target=_send_hw, daemon=True).start()
            return {"sent": True, "status": "queued", "recipient": target_num, "message": text}
        return _send_hw()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                **self.modem_status,
                "port": self.port,
                "baud": self.baud,
                "recipient_number": self.recipient_number,
                "cooldown_sec": self.cooldown_sec,
                "history": self.db.get_sms_log(limit=20),
            }

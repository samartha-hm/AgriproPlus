"""Simulation HAL for bench development and missing hardware."""

from __future__ import annotations

import time
from typing import Any

from agri_out.hal.base import MainStationHAL
from agri_out.hal.flow_strip import FlowStripEngine


class SimMainStationHAL(MainStationHAL):
    """In-memory Hardware Abstraction Layer for Windows/simulation testing."""

    def __init__(self, init_error: str | None = None, flow_cfg: dict[str, Any] | None = None) -> None:
        self._pumps = {"irrigation_pump": False, "recycle_pump": False}
        self._buzzer = False
        self._isd1820_last_played: float | None = None
        self._isd1820_play_count = 0
        self._isd1820_recording = False
        self._init_error = init_error
        self._flow_step = 0
        self._flow_channels = {
            "canal_1": False,
            "canal_2": False,
            "common_canal": False,
            "irrigation": False,
        }
        self._strip_engine = FlowStripEngine(flow_cfg)

    def configure_flow_leds(self, flow_cfg: dict[str, Any]) -> None:
        self._strip_engine.configure(flow_cfg)

    @property
    def backend_name(self) -> str:
        return "simulation_hal"

    def set_pump(self, pump_id: str, on: bool) -> bool:
        if pump_id not in self._pumps:
            return False
        self._pumps[pump_id] = bool(on)
        return True

    def get_pumps(self) -> dict[str, bool]:
        return dict(self._pumps)

    def trigger_isd1820_play(self, mode: str = "edge") -> bool:
        self._isd1820_last_played = time.time()
        self._isd1820_play_count += 1
        return True

    def trigger_isd1820_record(self, duration_sec: float = 5.0) -> bool:
        self._isd1820_recording = True
        self._isd1820_recording = False
        return True

    def set_buzzer(self, on: bool) -> None:
        self._buzzer = bool(on)

    def update_flow_leds(
        self,
        canal_1: bool = False,
        canal_2: bool = False,
        common_canal: bool = False,
        irrigation: bool = False,
    ) -> None:
        self._flow_channels = {
            "canal_1": bool(canal_1),
            "canal_2": bool(canal_2),
            "common_canal": bool(common_canal),
            "irrigation": bool(irrigation),
        }
        if any(self._flow_channels.values()):
            self._flow_step = (self._flow_step + 1) % 10000
        else:
            self._flow_step = 0

    def emergency_cutoff(self) -> None:
        for k in self._pumps:
            self._pumps[k] = False
        self._buzzer = False
        self.update_flow_leds(False, False, False, False)

    def status(self) -> dict[str, Any]:
        pixels = self._strip_engine.render_ws2812_pixels(self._flow_channels, self._flow_step)
        return {
            "backend": self.backend_name,
            "init_error": self._init_error,
            "pumps": dict(self._pumps),
            "buzzer": self._buzzer,
            "flow_leds": {
                "channels": dict(self._flow_channels),
                "active_step": self._flow_step % 3,
                "tick": self._flow_step,
                "ws2812_enabled": self._strip_engine.ws_enabled,
                "shift_595_enabled": self._strip_engine.sr_enabled,
                "total_leds": self._strip_engine.ws_total_leds,
                "segments": {k: list(v) for k, v in self._strip_engine.ws_segments.items()},
                "pixels": self._strip_engine.pixels_to_hex(pixels),
            },
            "isd1820": {
                "play_count": self._isd1820_play_count,
                "last_played": self._isd1820_last_played,
                "recording": self._isd1820_recording,
            },
        }

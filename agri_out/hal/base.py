"""Hardware Abstraction Layer (HAL) for Main Station (Raspberry Pi 3B+ / Sim)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class MainStationHAL(ABC):
    """Abstract interface for Main Station GPIO hardware."""

    @property
    @abstractmethod
    def backend_name(self) -> str:
        """Name of the active HAL driver."""

    @abstractmethod
    def set_pump(self, pump_id: str, on: bool) -> bool:
        """Turn irrigation_pump or recycle_pump ON/OFF."""

    @abstractmethod
    def get_pumps(self) -> dict[str, bool]:
        """Return current pump states."""

    @abstractmethod
    def trigger_isd1820_play(self, mode: str = "edge") -> bool:
        """Trigger ISD1820 playback pin (PLAYE edge pulse or PLAYL)."""

    @abstractmethod
    def trigger_isd1820_record(self, duration_sec: float = 5.0) -> bool:
        """Trigger ISD1820 REC pin briefly to record a custom voice message."""

    @abstractmethod
    def set_buzzer(self, on: bool) -> None:
        """Control local alert buzzer."""

    @abstractmethod
    def update_flow_leds(
        self,
        canal_1: bool = False,
        canal_2: bool = False,
        common_canal: bool = False,
        irrigation: bool = False,
    ) -> None:
        """Update LED water-flow simulator channels (GPIO chasers, WS2812B strips, 74HC595)."""

    def configure_flow_leds(self, flow_cfg: dict[str, Any]) -> None:
        """Optional hook to apply flow LED scaling/strip geometry from config."""
        return None

    @abstractmethod
    def emergency_cutoff(self) -> None:
        """Immediately turn OFF all pumps and buzzer."""

    @abstractmethod
    def status(self) -> dict[str, Any]:
        """Return hardware state summary."""

    def close(self) -> None:
        """Release GPIO resources cleanly."""

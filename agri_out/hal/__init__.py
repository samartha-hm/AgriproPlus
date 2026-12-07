"""HAL factory selecting Raspberry Pi GPIO or simulation backend."""

from __future__ import annotations

import logging
from typing import Any

from agri_out.config import is_raspberry_pi
from agri_out.hal.base import MainStationHAL
from agri_out.hal.sim_hal import SimMainStationHAL

logger = logging.getLogger(__name__)


def create_hal(cfg: dict[str, Any]) -> MainStationHAL:
    """Create HAL according to hardware_mode ('auto', 'raspberry_pi', or 'simulation')."""
    mode = cfg.get("mode", {}).get("hardware_mode", "simulation").lower()
    main_cfg = cfg.get("main_station", {})
    flow_cfg = main_cfg.get("flow_leds", {})
    init_error: str | None = None
    if mode == "raspberry_pi" or (mode == "auto" and is_raspberry_pi()):
        try:
            from agri_out.hal.rpi_hal import RpiMainStationHAL

            hal = RpiMainStationHAL(main_cfg)
            logger.info("Initialized real Raspberry Pi GPIO HAL")
            return hal
        except Exception as exc:
            init_error = f"{type(exc).__name__}: {exc}"
            logger.warning("Falling back to SimMainStationHAL because RPi GPIO failed: %s", init_error)
    return SimMainStationHAL(init_error=init_error, flow_cfg=flow_cfg)

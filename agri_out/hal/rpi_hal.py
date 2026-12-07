"""Raspberry Pi 3B+ / Pi 5 GPIO HAL using gpiozero (pumps, ISD1820, buzzer, LED water-flow chasers)."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from agri_out.hal.base import MainStationHAL
from agri_out.hal.flow_strip import FlowStripEngine, SpidevWS2812Strip

logger = logging.getLogger(__name__)


def _resolve_pin_factory():
    """Select an available gpiozero pin factory cleanly across Pi OS Bullseye/Bookworm/Trixie."""
    try:
        from gpiozero import Device  # type: ignore

        if Device.pin_factory is not None:
            return Device.pin_factory
    except Exception:
        pass

    for mod_name, cls_name in (
        ("gpiozero.pins.lgpio", "LGPIOFactory"),
        ("gpiozero.pins.rpigpio", "RPiGPIOFactory"),
        ("gpiozero.pins.pigpio", "PiGPIOFactory"),
    ):
        try:
            mod = __import__(mod_name, fromlist=[cls_name])
            return getattr(mod, cls_name)()
        except Exception:
            continue
    return None


class RpiMainStationHAL(MainStationHAL):
    """Real GPIO HAL compatible with Raspberry Pi 3B+ and Pi 5."""

    def __init__(self, main_cfg: dict[str, Any]) -> None:
        from gpiozero import OutputDevice  # type: ignore

        factory = _resolve_pin_factory()
        dev_kwargs = {"pin_factory": factory} if factory is not None else {}

        pumps_cfg = main_cfg.get("pumps", {})
        active_low = bool(pumps_cfg.get("active_low_relay", True))
        self._irrigation_pin = OutputDevice(
            int(pumps_cfg.get("irrigation_pump_gpio", 23)),
            active_high=not active_low,
            initial_value=False,
            **dev_kwargs,
        )
        self._recycle_pin = OutputDevice(
            int(pumps_cfg.get("recycle_pump_gpio", 24)),
            active_high=not active_low,
            initial_value=False,
            **dev_kwargs,
        )
        self._buzzer_pin = OutputDevice(
            int(main_cfg.get("buzzer_gpio", 18)),
            active_high=True,
            initial_value=False,
            **dev_kwargs,
        )

        isd_cfg = main_cfg.get("isd1820", {})
        self._isd_pulse_sec = float(isd_cfg.get("pulse_ms", 150)) / 1000.0
        self._isd_playe = OutputDevice(int(isd_cfg.get("playe_gpio", 17)), active_high=True, initial_value=False, **dev_kwargs)
        self._isd_playl = OutputDevice(int(isd_cfg.get("playl_gpio", 27)), active_high=True, initial_value=False, **dev_kwargs)
        self._isd_rec = OutputDevice(int(isd_cfg.get("rec_gpio", 22)), active_high=True, initial_value=False, **dev_kwargs)

        # LED Water-Flow Simulator chaser strips + WS2812B SPI strip + optional 74HC595
        led_cfg = main_cfg.get("flow_leds", {})
        self._flow_enabled = bool(led_cfg.get("enabled", True))
        self._flow_step_sec = max(0.06, float(led_cfg.get("step_interval_ms", 180)) / 1000.0)
        self._strip_engine = FlowStripEngine(led_cfg)
        self._ws_strip: SpidevWS2812Strip | None = None
        self._ws_error: str | None = None
        self._sr_pins: tuple[Any, Any, Any] | None = None
        self._flow_pins: dict[str, list[Any]] = {
            "canal_1": [],
            "canal_2": [],
            "common_canal": [],
            "irrigation": [],
        }
        if self._flow_enabled:
            for ch, key in (
                ("canal_1", "canal_1_gpios"),
                ("canal_2", "canal_2_gpios"),
                ("common_canal", "common_canal_gpios"),
                ("irrigation", "irrigation_gpios"),
            ):
                for pin_num in led_cfg.get(key, []):
                    self._flow_pins[ch].append(
                        OutputDevice(int(pin_num), active_high=True, initial_value=False, **dev_kwargs)
                    )
            ws_cfg = led_cfg.get("ws2812", {})
            if self._strip_engine.ws_enabled:
                try:
                    self._ws_strip = SpidevWS2812Strip(
                        spi_bus=int(ws_cfg.get("spi_bus", 0)),
                        spi_device=int(ws_cfg.get("spi_device", 0)),
                        brightness=self._strip_engine.ws_brightness,
                    )
                except Exception as exc:
                    self._ws_error = f"{type(exc).__name__}: {exc}"
                    logger.warning("WS2812B SPI disabled (enable SPI via raspi-config if using strips): %s", self._ws_error)
            sr_cfg = led_cfg.get("shift_register_74hc595", {})
            if self._strip_engine.sr_enabled:
                self._sr_pins = (
                    OutputDevice(int(sr_cfg.get("data_gpio", 7)), active_high=True, initial_value=False, **dev_kwargs),
                    OutputDevice(int(sr_cfg.get("clock_gpio", 8)), active_high=True, initial_value=False, **dev_kwargs),
                    OutputDevice(int(sr_cfg.get("latch_gpio", 9)), active_high=True, initial_value=False, **dev_kwargs),
                )

        self._pumps = {"irrigation_pump": False, "recycle_pump": False}
        self._buzzer = False
        self._isd_play_count = 0
        self._isd_last_played: float | None = None
        self._isd_busy = False
        self._lock = threading.Lock()
        self._flow_channels = {
            "canal_1": False,
            "canal_2": False,
            "common_canal": False,
            "irrigation": False,
        }
        self._flow_step = 0
        self._stop_event = threading.Event()
        self._flow_thread = threading.Thread(target=self._flow_chase_loop, daemon=True)
        self._flow_thread.start()

    @property
    def backend_name(self) -> str:
        return "raspberry_pi_gpiozero"

    def configure_flow_leds(self, flow_cfg: dict[str, Any]) -> None:
        with self._lock:
            self._strip_engine.configure(flow_cfg)

    def _push_595(self, bits: list[int]) -> None:
        if not self._sr_pins:
            return
        data_pin, clock_pin, latch_pin = self._sr_pins
        latch_pin.off()
        for bit in reversed(bits):
            data_pin.on() if bit else data_pin.off()
            clock_pin.on()
            clock_pin.off()
        latch_pin.on()

    def _flow_chase_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                channels = dict(self._flow_channels)
                any_active = any(channels.values())
                if any_active:
                    self._flow_step = (self._flow_step + 1) % 10000
                else:
                    self._flow_step = 0
                step = self._flow_step

                for ch, pins in self._flow_pins.items():
                    if not pins:
                        continue
                    if not channels.get(ch, False):
                        for dev in pins:
                            dev.off()
                    elif len(pins) == 1:
                        pins[0].on()
                    else:
                        active_idx = step % len(pins)
                        for idx, dev in enumerate(pins):
                            dev.on() if idx == active_idx else dev.off()

                ws_pixels = self._strip_engine.render_ws2812_pixels(channels, step) if self._ws_strip else None
                sr_bits = self._strip_engine.render_595_bits(channels, step) if self._sr_pins else None

            if self._ws_strip and ws_pixels is not None:
                try:
                    self._ws_strip.show(ws_pixels)
                except Exception:
                    pass
            if self._sr_pins and sr_bits is not None:
                try:
                    self._push_595(sr_bits)
                except Exception:
                    pass

            self._stop_event.wait(self._flow_step_sec)

    def set_pump(self, pump_id: str, on: bool) -> bool:
        with self._lock:
            state = bool(on)
            if pump_id == "irrigation_pump":
                self._irrigation_pin.on() if state else self._irrigation_pin.off()
                self._pumps["irrigation_pump"] = state
                return True
            if pump_id == "recycle_pump":
                self._recycle_pin.on() if state else self._recycle_pin.off()
                self._pumps["recycle_pump"] = state
                return True
            return False

    def get_pumps(self) -> dict[str, bool]:
        with self._lock:
            return dict(self._pumps)

    def trigger_isd1820_play(self, mode: str = "edge") -> bool:
        with self._lock:
            if self._isd_busy:
                return False
            self._isd_busy = True

        def _pulse() -> None:
            pin = self._isd_playe if mode == "edge" else self._isd_playl
            try:
                pin.on()
                time.sleep(self._isd_pulse_sec if mode == "edge" else 2.5)
                pin.off()
            finally:
                with self._lock:
                    self._isd_busy = False

        threading.Thread(target=_pulse, daemon=True).start()
        self._isd_play_count += 1
        self._isd_last_played = time.time()
        return True

    def trigger_isd1820_record(self, duration_sec: float = 5.0) -> bool:
        with self._lock:
            if self._isd_busy:
                return False
            self._isd_busy = True
        clipped = max(1.0, min(10.0, float(duration_sec)))

        def _rec() -> None:
            try:
                self._isd_rec.on()
                time.sleep(clipped)
                self._isd_rec.off()
            finally:
                with self._lock:
                    self._isd_busy = False

        threading.Thread(target=_rec, daemon=True).start()
        return True

    def set_buzzer(self, on: bool) -> None:
        with self._lock:
            self._buzzer = bool(on)
            self._buzzer_pin.on() if self._buzzer else self._buzzer_pin.off()

    def update_flow_leds(
        self,
        canal_1: bool = False,
        canal_2: bool = False,
        common_canal: bool = False,
        irrigation: bool = False,
    ) -> None:
        with self._lock:
            self._flow_channels = {
                "canal_1": bool(canal_1),
                "canal_2": bool(canal_2),
                "common_canal": bool(common_canal),
                "irrigation": bool(irrigation),
            }

    def emergency_cutoff(self) -> None:
        with self._lock:
            self._irrigation_pin.off()
            self._recycle_pin.off()
            self._buzzer_pin.off()
            self._pumps["irrigation_pump"] = False
            self._pumps["recycle_pump"] = False
            self._buzzer = False
            self._flow_channels = {k: False for k in self._flow_channels}
            for pins in self._flow_pins.values():
                for dev in pins:
                    dev.off()

    def status(self) -> dict[str, Any]:
        with self._lock:
            channels = dict(self._flow_channels)
            step = self._flow_step
            pixels = self._strip_engine.render_ws2812_pixels(channels, step)
            return {
                "backend": self.backend_name,
                "pumps": dict(self._pumps),
                "buzzer": self._buzzer,
                "flow_leds": {
                    "channels": channels,
                    "active_step": step % 3,
                    "tick": step,
                    "ws2812_enabled": self._ws_strip is not None,
                    "ws2812_error": self._ws_error,
                    "shift_595_enabled": self._sr_pins is not None,
                    "total_leds": self._strip_engine.ws_total_leds,
                    "segments": {k: list(v) for k, v in self._strip_engine.ws_segments.items()},
                    "pixels": self._strip_engine.pixels_to_hex(pixels),
                },
                "isd1820": {
                    "play_count": self._isd_play_count,
                    "last_played": self._isd_last_played,
                },
            }

    def close(self) -> None:
        self._stop_event.set()
        if self._flow_thread.is_alive():
            self._flow_thread.join(timeout=1.0)
        self.emergency_cutoff()
        if self._ws_strip is not None:
            try:
                self._ws_strip.clear(self._strip_engine.ws_total_leds)
            except Exception:
                pass
            self._ws_strip.close()
        all_devs = [
            self._irrigation_pin,
            self._recycle_pin,
            self._buzzer_pin,
            self._isd_playe,
            self._isd_playl,
            self._isd_rec,
        ]
        if self._sr_pins is not None:
            all_devs.extend(self._sr_pins)
        for pins in self._flow_pins.values():
            all_devs.extend(pins)
        for dev in all_devs:
            try:
                dev.close()
            except Exception:
                pass

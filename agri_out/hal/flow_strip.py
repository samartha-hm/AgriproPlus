"""Shared water-flow LED pattern engine + pure-Python SPI WS2812B encoder.

Supports scaling water-flow simulation from 10 direct Raspberry Pi GPIOs up to
hundreds of LEDs via:
  1. Addressable WS2812B / NeoPixel strips over SPI (GPIO 10 MOSI, non-root)
  2. Daisy-chained 74HC595 shift registers (3 GPIOs -> 8/16/24/32+ LEDs)
  3. Phase-amplified GPIO chaser strips (3 GPIO phases via 2N2222/ULN2803 -> 30-100+ LEDs)
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# Precompute 16-entry nibble -> 2-byte SPI table for 3.2 MHz WS2812B encoding
# Each WS2812 bit maps to 4 SPI bits: 0 -> 0b1000 (0.31us H, 0.94us L), 1 -> 0b1110 (0.94us H, 0.31us L)
_WS2812_NIBBLE_LUT: list[tuple[int, int]] = []
for _nib in range(16):
    _b0 = (0xE0 if (_nib & 0x8) else 0x80) | (0x0E if (_nib & 0x4) else 0x08)
    _b1 = (0xE0 if (_nib & 0x2) else 0x80) | (0x0E if (_nib & 0x1) else 0x08)
    _WS2812_NIBBLE_LUT.append((_b0, _b1))

# Per-channel water palette: (head_rgb, trail_rgb, idle_rgb)
_CHANNEL_PALETTES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    "canal_1": ((170, 245, 255), (0, 155, 255), (0, 12, 32)),
    "canal_2": ((170, 245, 255), (0, 155, 255), (0, 12, 32)),
    "common_canal": ((195, 255, 250), (0, 200, 235), (0, 16, 28)),
    "irrigation": ((200, 255, 210), (16, 215, 130), (0, 18, 12)),
}

DEFAULT_WS2812_SEGMENTS: dict[str, list[int]] = {
    "canal_1": [0, 15],
    "canal_2": [15, 30],
    "common_canal": [30, 50],
    "irrigation": [50, 60],
}

DEFAULT_595_SEGMENTS: dict[str, list[int]] = {
    "canal_1": [0, 6],
    "canal_2": [6, 12],
    "common_canal": [12, 20],
    "irrigation": [20, 24],
}


def encode_ws2812_spi_bytes(pixels_rgb: list[tuple[int, int, int]], brightness: float = 0.45) -> bytes:
    """Encode RGB pixel tuples into WS2812B GRB SPI bytes at 3.2 MHz (+ reset latch)."""
    scale = max(0.05, min(1.0, float(brightness)))
    buf = bytearray()
    for r, g, b in pixels_rgb:
        grb = (
            max(0, min(255, int(g * scale))),
            max(0, min(255, int(r * scale))),
            max(0, min(255, int(b * scale))),
        )
        for ch_byte in grb:
            hi_b0, hi_b1 = _WS2812_NIBBLE_LUT[(ch_byte >> 4) & 0xF]
            lo_b0, lo_b1 = _WS2812_NIBBLE_LUT[ch_byte & 0xF]
            buf.extend((hi_b0, hi_b1, lo_b0, lo_b1))
    # Trailing zeros (> 280 us low at 3.2 MHz = 90+ zero bytes) latch WS2812B frame
    buf.extend(b"\x00" * 96)
    return bytes(buf)


class SpidevWS2812Strip:
    """Non-root Raspberry Pi WS2812B driver over /dev/spidev<bus>.<device> (GPIO 10 MOSI)."""

    def __init__(self, spi_bus: int = 0, spi_device: int = 0, brightness: float = 0.45) -> None:
        import spidev  # type: ignore

        self._spi = spidev.SpiDev()
        self._spi.open(int(spi_bus), int(spi_device))
        self._spi.max_speed_hz = 3_200_000
        self._spi.mode = 0
        self._brightness = max(0.05, min(1.0, float(brightness)))

    def show(self, pixels_rgb: list[tuple[int, int, int]]) -> None:
        payload = encode_ws2812_spi_bytes(pixels_rgb, brightness=self._brightness)
        # Send in <=4096-byte chunks so standard spidev buffer limit is never exceeded
        chunk = 4096
        for idx in range(0, len(payload), chunk):
            self._spi.writebytes2(payload[idx : idx + chunk])

    def clear(self, total_leds: int) -> None:
        self.show([(0, 0, 0)] * max(1, int(total_leds)))

    def close(self) -> None:
        try:
            self._spi.close()
        except Exception:
            pass


class FlowStripEngine:
    """Computes animated water-flow comet pixels & shift-register bits across all LED tiers."""

    def __init__(self, flow_cfg: dict[str, Any] | None = None) -> None:
        self.configure(flow_cfg or {})

    def configure(self, flow_cfg: dict[str, Any]) -> None:
        self.trail_length = max(1, min(8, int(flow_cfg.get("chase_trail_length", 3))))

        ws_cfg = flow_cfg.get("ws2812", {})
        self.ws_enabled = bool(ws_cfg.get("enabled", True))
        self.ws_total_leds = max(4, min(600, int(ws_cfg.get("total_leds", 60))))
        self.ws_brightness = max(0.05, min(1.0, float(ws_cfg.get("brightness", 0.45))))
        self.ws_segments = self._normalize_segments(
            ws_cfg.get("segments", DEFAULT_WS2812_SEGMENTS),
            self.ws_total_leds,
        )

        sr_cfg = flow_cfg.get("shift_register_74hc595", {})
        self.sr_enabled = bool(sr_cfg.get("enabled", False))
        self.sr_num_leds = max(8, min(128, int(sr_cfg.get("num_leds", 24))))
        self.sr_segments = self._normalize_segments(
            sr_cfg.get("segments", DEFAULT_595_SEGMENTS),
            self.sr_num_leds,
        )

    @staticmethod
    def _normalize_segments(raw_segments: dict[str, Any], total_leds: int) -> dict[str, tuple[int, int]]:
        normalized: dict[str, tuple[int, int]] = {}
        for ch in ("canal_1", "canal_2", "common_canal", "irrigation"):
            bounds = raw_segments.get(ch)
            if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
                start = max(0, min(total_leds, int(bounds[0])))
                end = max(start, min(total_leds, int(bounds[1])))
                normalized[ch] = (start, end)
            else:
                normalized[ch] = (0, 0)
        return normalized

    def render_ws2812_pixels(self, channels: dict[str, bool], step: int) -> list[tuple[int, int, int]]:
        """Render RGB water-comet animation frame across all configured WS2812B LEDs."""
        pixels: list[tuple[int, int, int]] = [(0, 0, 0)] * self.ws_total_leds
        any_active = any(channels.values())
        spacing = max(4, self.trail_length + 3)

        for ch, (start, end) in self.ws_segments.items():
            seg_len = end - start
            if seg_len <= 0:
                continue
            head_rgb, trail_rgb, idle_rgb = _CHANNEL_PALETTES[ch]
            if not channels.get(ch, False):
                if any_active:
                    for i in range(start, end):
                        pixels[i] = idle_rgb
                continue

            # Moving multiple droplets spaced along longer LED strips looks like continuous flow
            for offset in range(seg_len):
                phase = (offset - step) % spacing
                if phase == 0:
                    pixels[start + offset] = head_rgb
                elif phase < self.trail_length:
                    fade = 1.0 - (phase / float(self.trail_length + 0.5))
                    pixels[start + offset] = (
                        int(trail_rgb[0] * fade),
                        int(trail_rgb[1] * fade),
                        int(trail_rgb[2] * fade),
                    )
                else:
                    pixels[start + offset] = (idle_rgb[0] // 2, idle_rgb[1] // 2, idle_rgb[2] // 2)

        return pixels

    def render_595_bits(self, channels: dict[str, bool], step: int) -> list[int]:
        """Render binary 0/1 LED states for daisy-chained 74HC595 shift registers."""
        bits = [0] * self.sr_num_leds
        spacing = max(3, self.trail_length + 2)
        for ch, (start, end) in self.sr_segments.items():
            if not channels.get(ch, False):
                continue
            for offset in range(max(0, end - start)):
                if ((offset - step) % spacing) < 2:
                    bits[start + offset] = 1
        return bits

    @staticmethod
    def pixels_to_hex(pixels: list[tuple[int, int, int]]) -> list[str]:
        return [f"#{r:02x}{g:02x}{b:02x}" for r, g, b in pixels]

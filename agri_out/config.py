"""Configuration management for AgriproPlus Main Station."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DEFAULT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = DEFAULT_ROOT / "config" / "agri_config.json"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], val)
        else:
            merged[key] = val
    return merged


def is_raspberry_pi() -> bool:
    """Detect whether running on Raspberry Pi hardware."""
    model_path = Path("/proc/device-tree/model")
    if model_path.exists():
        try:
            text = model_path.read_text(encoding="utf-8", errors="ignore").lower()
            return "raspberry pi" in text
        except OSError:
            return False
    return False


def get_pi_model_name() -> str:
    """Return human-readable host board name."""
    model_path = Path("/proc/device-tree/model")
    if model_path.exists():
        try:
            return model_path.read_text(encoding="utf-8", errors="ignore").strip("\x00\r\n ")
        except OSError:
            pass
    return f"Host ({os.name})"


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load configuration from JSON with environment overrides."""
    path = Path(config_path) if config_path else Path(os.environ.get("AGRI_CONFIG", DEFAULT_CONFIG_PATH))
    with path.open("r", encoding="utf-8") as fh:
        cfg: dict[str, Any] = json.load(fh)

    env_mode = os.environ.get("AGRI_HARDWARE_MODE")
    if env_mode:
        cfg.setdefault("mode", {})["hardware_mode"] = env_mode

    env_db = os.environ.get("AGRI_DB_PATH")
    if env_db:
        cfg.setdefault("server", {})["db_path"] = env_db

    return cfg


def save_config(cfg: dict[str, Any], config_path: str | Path | None = None) -> None:
    """Persist runtime configuration updates back to disk."""
    path = Path(config_path) if config_path else Path(os.environ.get("AGRI_CONFIG", DEFAULT_CONFIG_PATH))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2)

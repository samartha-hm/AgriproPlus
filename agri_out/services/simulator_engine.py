"""Simulator engine for sensors not yet wired (Water Level, pH, NPK, 9 Tanks, Weather)."""

from __future__ import annotations

import math
import threading
import time
from typing import Any


class SimulatorEngine:
    """
    Provides realistic, controllable simulation for sensors noted as missing in the brief:
      - Water Level (Paddy field + 9-Tank array)
      - Soil pH (Sub 1 Paddy)
      - Soil NPK (Sub 1 Paddy, Sub 2 Maize, Sub 3 Tomato)
      - Common Canal flow, Rain, Light, Air Quality
      - Optional fallback Soil Moisture & DHT22 when hardware nodes are offline
    """

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self._lock = threading.Lock()
        self.auto_drift = bool(cfg.get("simulation", {}).get("auto_drift", True))
        self.active_preset = "normal"

        # Simulated missing sensors per station
        self.station_overrides: dict[str, dict[str, float]] = {
            "sub1": {
                "soil_moisture": 74.0,
                "water_level": 5.8,
                "ph": 6.4,
                "nitrogen": 54.0,
                "phosphorus": 32.0,
                "potassium": 46.0,
            },
            "sub2": {
                "soil_moisture": 59.0,
                "air_temp": 29.4,
                "humidity": 63.0,
                "nitrogen": 50.0,
                "phosphorus": 30.0,
                "potassium": 44.0,
            },
            "sub3": {
                "soil_moisture": 61.0,
                "nitrogen": 48.0,
                "phosphorus": 36.0,
                "potassium": 52.0,
            },
        }

        # 9 Tanks matching AgriproPlus Report Section 7
        self.tank_levels_pct: dict[int, float] = {
            1: 82.0,  # Main Water Tank
            2: 45.0,  # Recycle Water Tank
            3: 76.0,  # Nitrogen Tank
            4: 70.0,  # Phosphorus Tank
            5: 74.0,  # Potassium Tank
            6: 85.0,  # Herbicide Tank (LED/colour sim)
            7: 88.0,  # Insecticide Tank (LED/colour sim)
            8: 90.0,  # Fungicide Tank (LED/colour sim)
            9: 79.0,  # pH-Treatment Tank (LED/colour sim)
        }
        self.tank_faults: dict[int, bool] = {i: False for i in range(1, 10)}

        self.environment = {
            "rain_detected": False,
            "rain_intensity": 0.0,
            "light_lux": 18500.0,
            "air_quality_ppm": 135.0,
            "common_canal_flow_lpm": 0.0,
            "total_recycled_liters": 12.4,
            "solar_voltage": 13.4,
            "battery_pct": 86.0,
            "solar_tracker_deg": 90,
        }

    def apply_preset(self, preset: str) -> str:
        """Apply quick demonstration scenarios for testing & exhibition."""
        name = preset.strip().lower()
        with self._lock:
            self.active_preset = name
            if name == "normal":
                self.station_overrides["sub1"].update(
                    {"soil_moisture": 74.0, "water_level": 5.8, "ph": 6.4, "nitrogen": 54.0, "phosphorus": 32.0, "potassium": 46.0}
                )
                self.station_overrides["sub2"].update(
                    {"soil_moisture": 59.0, "air_temp": 29.4, "humidity": 63.0, "nitrogen": 50.0, "phosphorus": 30.0, "potassium": 44.0}
                )
                self.station_overrides["sub3"].update(
                    {"soil_moisture": 61.0, "nitrogen": 48.0, "phosphorus": 36.0, "potassium": 52.0}
                )
                self.tank_levels_pct[1] = 82.0
                self.tank_levels_pct[2] = 45.0
                self.environment["rain_detected"] = False
                self.environment["rain_intensity"] = 0.0
            elif name == "paddy_flood":
                self.station_overrides["sub1"].update({"soil_moisture": 95.0, "water_level": 13.5})
                self.station_overrides["sub3"].update({"soil_moisture": 84.0})
                self.environment["rain_detected"] = True
                self.environment["rain_intensity"] = 78.0
            elif name == "drought":
                self.station_overrides["sub1"].update({"soil_moisture": 42.0, "water_level": 1.2})
                self.station_overrides["sub2"].update({"soil_moisture": 28.0, "air_temp": 39.5, "humidity": 31.0})
                self.station_overrides["sub3"].update({"soil_moisture": 31.0})
                self.environment["rain_detected"] = False
                self.environment["rain_intensity"] = 0.0
            elif name == "soil_imbalance":
                self.station_overrides["sub1"].update({"ph": 4.7, "nitrogen": 22.0, "phosphorus": 14.0, "potassium": 24.0})
                self.station_overrides["sub2"].update({"nitrogen": 25.0, "phosphorus": 18.0, "potassium": 28.0})
                self.station_overrides["sub3"].update({"nitrogen": 24.0, "phosphorus": 19.0, "potassium": 27.0})
            elif name == "tank1_empty":
                self.tank_levels_pct[1] = 4.0
                self.station_overrides["sub2"]["soil_moisture"] = 30.0
            else:
                raise ValueError(f"Unknown preset: {preset}")
        return name

    def update_override(
        self,
        station_id: str | None = None,
        sensor: str | None = None,
        value: float | None = None,
        tank_id: int | None = None,
        tank_level_pct: float | None = None,
        tank_fault: bool | None = None,
        rain_detected: bool | None = None,
        auto_drift: bool | None = None,
    ) -> None:
        with self._lock:
            if auto_drift is not None:
                self.auto_drift = bool(auto_drift)
            if station_id and sensor and value is not None:
                if station_id not in self.station_overrides:
                    raise ValueError(f"Unknown station_id: {station_id}")
                self.station_overrides[station_id][sensor] = float(value)
            if tank_id is not None:
                if tank_id not in self.tank_levels_pct:
                    raise ValueError(f"Invalid tank_id: {tank_id}")
                if tank_level_pct is not None:
                    self.tank_levels_pct[tank_id] = max(0.0, min(100.0, float(tank_level_pct)))
                if tank_fault is not None:
                    self.tank_faults[tank_id] = bool(tank_fault)
            if rain_detected is not None:
                self.environment["rain_detected"] = bool(rain_detected)
                self.environment["rain_intensity"] = 65.0 if rain_detected else 0.0

    def step_physics(self, pumps: dict[str, bool], servos: dict[str, str], dt_sec: float) -> None:
        """Advance realistic water/canal physics based on active pumps and servo gates."""
        with self._lock:
            dt = max(0.1, min(10.0, dt_sec))
            s1_open = servos.get("servo_1") == "open"
            s2_open = servos.get("servo_2") == "open"

            # Drainage through Canal 1 (Paddy) & Canal 2 (Tomato) into Common Canal
            flow_lpm = 0.0
            if s1_open:
                flow_lpm += 2.6
                if self.station_overrides["sub1"]["water_level"] > 0.5:
                    self.station_overrides["sub1"]["water_level"] = max(
                        0.5, self.station_overrides["sub1"]["water_level"] - 0.12 * dt
                    )
                self.station_overrides["sub1"]["soil_moisture"] = max(
                    55.0, self.station_overrides["sub1"]["soil_moisture"] - 0.15 * dt
                )
            if s2_open:
                flow_lpm += 1.8
                self.station_overrides["sub3"]["soil_moisture"] = max(
                    45.0, self.station_overrides["sub3"]["soil_moisture"] - 0.25 * dt
                )

            if self.environment["rain_detected"]:
                flow_lpm += 1.2
                self.station_overrides["sub1"]["water_level"] = min(
                    16.0, self.station_overrides["sub1"]["water_level"] + 0.08 * dt
                )
                for sid in ("sub1", "sub2", "sub3"):
                    self.station_overrides[sid]["soil_moisture"] = min(
                        98.0, self.station_overrides[sid]["soil_moisture"] + 0.2 * dt
                    )

            # Irrigation pump consumes Tank 1 and increases moisture in dry plots
            if pumps.get("irrigation_pump"):
                self.tank_levels_pct[1] = max(0.0, self.tank_levels_pct[1] - 0.4 * dt)
                for sid in ("sub1", "sub2", "sub3"):
                    self.station_overrides[sid]["soil_moisture"] = min(
                        92.0, self.station_overrides[sid]["soil_moisture"] + 0.35 * dt
                    )

            # Recycle pump moves water from Common Canal into Tank 2 (Recycle Water Tank)
            if pumps.get("recycle_pump") and (flow_lpm > 0.1 or self.environment["rain_detected"]):
                recovered = (flow_lpm / 60.0) * dt
                self.environment["total_recycled_liters"] = round(
                    self.environment["total_recycled_liters"] + recovered, 2
                )
                self.tank_levels_pct[2] = min(100.0, self.tank_levels_pct[2] + 0.45 * dt)

            self.environment["common_canal_flow_lpm"] = round(flow_lpm, 2)

            # Solar panel, single-axis sun tracker servo angle, and LiFePO4/SLA battery simulation
            tracker_deg = int(round(90 + 55 * math.sin(time.time() / 45.0))) if self.auto_drift else int(self.environment["solar_tracker_deg"])
            lux = 4200.0 if self.environment["rain_detected"] else max(8000.0, float(self.environment["light_lux"]))
            solar_v = 11.9 + (lux / 20000.0) * 2.1
            batt = float(self.environment["battery_pct"])
            pump_load = (0.14 if pumps.get("irrigation_pump") else 0.0) + (0.10 if pumps.get("recycle_pump") else 0.0)
            net_charge = (0.08 if solar_v >= 12.8 else -0.04) - pump_load
            batt = max(12.0, min(100.0, batt + net_charge * dt))
            self.environment["light_lux"] = round(lux, 0)
            self.environment["solar_tracker_deg"] = tracker_deg
            self.environment["solar_voltage"] = round(solar_v, 2)
            self.environment["battery_pct"] = round(batt, 1)

    def get_station_simulated_sensors(self, station_id: str, real_sensors: dict[str, Any], link_status: str) -> dict[str, Any]:
        """
        Merge real hardware sensors from a node with simulated missing sensors
        (Water Level, pH, NPK), clearly flagging `simulated: true|false`.
        """
        with self._lock:
            base = dict(self.station_overrides.get(station_id, {}))
            t = time.time()
            drift = math.sin(t / 15.0) * 0.4 if self.auto_drift else 0.0

            merged: dict[str, Any] = {}
            units = {
                "soil_moisture": "%",
                "water_level": "cm",
                "ph": "pH",
                "nitrogen": "mg/kg",
                "phosphorus": "mg/kg",
                "potassium": "mg/kg",
                "air_temp": "C",
                "humidity": "%",
            }
            always_simulated = set(self.cfg.get("stations", {}).get(station_id, {}).get("simulated_sensors", []))

            for key, default_val in base.items():
                real_entry = real_sensors.get(key)
                use_real = (
                    real_entry is not None
                    and link_status == "online"
                    and key not in always_simulated
                    and not real_entry.get("simulated", False)
                    and real_entry.get("status") == "ok"
                )
                if use_real:
                    merged[key] = dict(real_entry)
                else:
                    val = default_val + (drift if key != "ph" else drift * 0.05)
                    merged[key] = {
                        "value": round(val, 2 if key == "ph" else 1),
                        "unit": units.get(key, ""),
                        "status": "ok",
                        "simulated": True,
                    }

            # Include any extra real sensors sent by hardware not in base map
            for key, sdata in real_sensors.items():
                if key not in merged:
                    merged[key] = dict(sdata)
            return merged

    def get_tanks_snapshot(self) -> list[dict[str, Any]]:
        """Return all 9 tanks with status classification matching Report Section 7."""
        with self._lock:
            tanks_cfg = self.cfg.get("tanks", [])
            result = []
            for tcfg in tanks_cfg:
                tid = int(tcfg["id"])
                lvl = round(self.tank_levels_pct.get(tid, 0.0), 1)
                fault = self.tank_faults.get(tid, False)
                if fault:
                    state = "fault"
                elif lvl <= 10.0:
                    state = "empty"
                elif lvl <= 25.0:
                    state = "low"
                else:
                    state = "normal"

                result.append(
                    {
                        "id": tid,
                        "name": tcfg["name"],
                        "category": tcfg["category"],
                        "color": tcfg.get("color", "#38bdf8"),
                        "safety_sim": bool(tcfg.get("safety_sim", False)),
                        "level_pct": lvl,
                        "state": state,
                        "simulated": True,
                    }
                )
            return result

    def get_environment_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self.environment)

"""Automation, canal/gate control, and safety interlock engine for AgriproPlus."""

from __future__ import annotations

import threading
import time
from typing import Any

from agri_out.hal.base import MainStationHAL
from agri_out.services.node_registry import NodeRegistry
from agri_out.services.simulator_engine import SimulatorEngine


def classify_ph(ph_value: float) -> str:
    """Classify soil pH per Report Section 13.2."""
    if ph_value < 5.8:
        return "acidic"
    if ph_value > 7.5:
        return "alkaline"
    return "neutral"


class AutomationEngine:
    """
    Coordinates irrigation, 2-canal servo gates (Servo 1 & Servo 2 -> Common Canal),
    water recycling into Tank 2, soil nutrient/pH advisories, E-STOP, and stale safe-state.
    """

    def __init__(
        self,
        cfg: dict[str, Any],
        db: Any,
        hal: MainStationHAL,
        registry: NodeRegistry,
        simulator: SimulatorEngine,
        gsm_service: Any = None,
        voice_service: Any = None,
    ) -> None:
        self.cfg = cfg
        self.db = db
        self.hal = hal
        self.registry = registry
        self.simulator = simulator
        self.gsm_service = gsm_service
        self.voice_service = voice_service

        self._lock = threading.Lock()
        self.operating_mode: str = cfg.get("mode", {}).get("operating_mode", "manual")
        self.emergency_stop: bool = False
        self.flow_demo_active: bool = False
        self.safe_state_active: bool = False
        self.safe_state_reason: str = ""
        self.servos: dict[str, dict[str, Any]] = {
            "servo_1": {"station_id": "sub1", "canal": "canal_1", "state": "closed", "angle": 0},
            "servo_2": {"station_id": "sub3", "canal": "canal_2", "state": "closed", "angle": 0},
        }
        self._last_alert_ts: dict[str, float] = {}
        self._last_tick = time.time()

    def set_operating_mode(self, mode: str) -> str:
        mode_norm = mode.strip().lower()
        if mode_norm not in ("manual", "auto"):
            raise ValueError("operating_mode must be 'manual' or 'auto'")
        with self._lock:
            self.operating_mode = mode_norm
        self.db.log_actuator("user", "system", "set_mode", mode_norm)
        return mode_norm

    def trigger_emergency_stop(self, active: bool) -> bool:
        with self._lock:
            self.emergency_stop = bool(active)
            if self.emergency_stop:
                self.flow_demo_active = False
                self.hal.emergency_cutoff()
                self.operating_mode = "manual"
                self.db.add_alert(
                    "critical",
                    "main",
                    "EMERGENCY_STOP",
                    "Emergency Stop engaged: all pumps shut off and auto mode disabled.",
                )
                self.db.log_actuator("user", "system", "emergency_stop", "engaged")
                if self.voice_service:
                    self.voice_service.trigger_hardware_alert("Emergency stop engaged")
            else:
                self.db.log_actuator("user", "system", "emergency_stop", "cleared")
        return self.emergency_stop

    def control_pump(self, pump_id: str, on: bool, actor: str = "user") -> dict[str, Any]:
        with self._lock:
            if self.emergency_stop and on:
                raise PermissionError("Cannot start pump while Emergency Stop is active.")

            tanks = {t["id"]: t for t in self.simulator.get_tanks_snapshot()}
            if pump_id == "irrigation_pump" and on:
                t1 = tanks.get(1, {})
                if t1.get("state") in ("empty", "fault"):
                    self._raise_alert(
                        "critical",
                        "tank_1",
                        "DRY_RUN_PROTECTION",
                        "Dry-run protection blocked Irrigation Pump: Tank 1 is empty or faulty.",
                        sms_notify=True,
                    )
                    raise PermissionError("Dry-run protection: Main Water Tank (Tank 1) is empty or faulted.")

            if pump_id == "recycle_pump" and on:
                t2 = tanks.get(2, {})
                if t2.get("state") == "fault" or t2.get("level_pct", 0.0) >= 98.0:
                    raise PermissionError("Recycle Pump blocked: Tank 2 is full or faulted.")

            ok = self.hal.set_pump(pump_id, on)
            if not ok:
                raise ValueError(f"Unknown pump_id: {pump_id}")
            self._sync_flow_leds(self.hal.get_pumps(), self.simulator.get_environment_snapshot())
            self.db.log_actuator(actor, pump_id, "on" if on else "off")
            return {"pump_id": pump_id, "on": bool(on)}

    def control_servo(self, servo_id: str, action: str, angle: int | None = None, actor: str = "user") -> dict[str, Any]:
        if servo_id not in self.servos:
            raise ValueError(f"Unknown servo_id: {servo_id}")
        if self.emergency_stop and action == "open":
            raise PermissionError("Cannot open drainage gate while Emergency Stop is active.")

        target_angle = angle if angle is not None else (90 if action == "open" else 0)
        target_angle = max(0, min(180, int(target_angle)))
        state_str = "open" if target_angle > 15 else "closed"
        station_id = self.servos[servo_id]["station_id"]

        res = self.registry.queue_servo_command(station_id, servo_id, action, target_angle)
        with self._lock:
            self.servos[servo_id]["angle"] = target_angle
            self.servos[servo_id]["state"] = state_str
            self._sync_flow_leds(self.hal.get_pumps(), self.simulator.get_environment_snapshot())
        self.db.log_actuator(actor, servo_id, state_str, f"angle={target_angle}")
        return {"servo_id": servo_id, **self.servos[servo_id], **res}

    def set_flow_demo(self, active: bool) -> bool:
        """Toggle Dry-Mode LED Water-Flow simulation across Canal 1, Canal 2, Common Canal & Irrigation."""
        with self._lock:
            if self.emergency_stop and active:
                raise PermissionError("Cannot start LED Flow Demo while Emergency Stop is active.")
            self.flow_demo_active = bool(active)
            pumps = self.hal.get_pumps()
            env = self.simulator.get_environment_snapshot()
            self._sync_flow_leds(pumps, env)
        self.db.log_actuator("user", "flow_leds", "demo_on" if self.flow_demo_active else "demo_off")
        return self.flow_demo_active

    def _sync_flow_leds(self, pumps: dict[str, bool], env: dict[str, Any]) -> dict[str, bool]:
        if self.emergency_stop:
            channels = {"canal_1": False, "canal_2": False, "common_canal": False, "irrigation": False}
        elif self.flow_demo_active:
            channels = {"canal_1": True, "canal_2": True, "common_canal": True, "irrigation": True}
        else:
            c1 = self.servos["servo_1"]["state"] == "open"
            c2 = self.servos["servo_2"]["state"] == "open"
            common = c1 or c2 or (float(env.get("common_canal_flow_lpm", 0.0)) > 0.05) or bool(pumps.get("recycle_pump"))
            irrig = bool(pumps.get("irrigation_pump"))
            channels = {"canal_1": c1, "canal_2": c2, "common_canal": common, "irrigation": irrig}
        self.hal.update_flow_leds(**channels)
        return channels

    def _raise_alert(
        self,
        severity: str,
        source: str,
        code: str,
        message: str,
        sms_notify: bool = False,
        play_isd: bool = False,
        cooldown_sec: float = 45.0,
    ) -> None:
        now = time.time()
        dedupe_key = f"{source}:{code}"
        if now - self._last_alert_ts.get(dedupe_key, 0.0) < cooldown_sec:
            return
        self._last_alert_ts[dedupe_key] = now
        self.db.add_alert(severity, source, code, message, ts=now)
        if play_isd and self.voice_service:
            self.voice_service.trigger_hardware_alert(message)
        if sms_notify and self.gsm_service:
            try:
                self.gsm_service.send_alert_sms(code, message, background=True)
            except TypeError:
                self.gsm_service.send_alert_sms(code, message)

    def evaluate_step(self) -> dict[str, Any]:
        """Run one monitoring, physics, safety, and automation cycle."""
        now = time.time()
        dt = now - self._last_tick
        self._last_tick = now

        pumps = self.hal.get_pumps()
        servo_states = {sid: s["state"] for sid, s in self.servos.items()}
        self.simulator.step_physics(pumps, servo_states, dt)

        nodes = self.registry.get_snapshot(now)
        tanks = {t["id"]: t for t in self.simulator.get_tanks_snapshot()}
        env = self.simulator.get_environment_snapshot()

        # Check node communication freshness (Section 5.3 / 22.2 safe-state rule)
        stale_nodes = [sid for sid, n in nodes.items() if n["link_status"] == "stale"]
        if stale_nodes:
            self.safe_state_active = True
            self.safe_state_reason = f"Stale telemetry from {', '.join(stale_nodes)}"
            self._raise_alert(
                "warning",
                ",".join(stale_nodes),
                "COMM_STALE",
                f"Communication timeout on {', '.join(stale_nodes)}; auto irrigation locked.",
                sms_notify=True,
                cooldown_sec=90.0,
            )
            if self.operating_mode == "auto" and pumps.get("irrigation_pump"):
                self.hal.set_pump("irrigation_pump", False)
        else:
            self.safe_state_active = False
            self.safe_state_reason = ""

        # Evaluate merged sensors per station + crop thresholds
        merged_stations: dict[str, dict[str, Any]] = {}
        dry_plot_needed = False
        paddy_drain_needed = False
        tomato_drain_needed = False

        for sid, node in nodes.items():
            sensors = self.simulator.get_station_simulated_sensors(sid, node["sensors"], node["link_status"])
            merged_node = {**node, "sensors": sensors}
            merged_stations[sid] = merged_node

            th = self.cfg.get("stations", {}).get(sid, {}).get("thresholds", {})
            crop = merged_node.get("crop", sid)

            # Soil moisture check
            sm = sensors.get("soil_moisture", {}).get("value")
            if sm is not None:
                if sm < float(th.get("soil_moisture_min", 40.0)):
                    dry_plot_needed = True
                    self._raise_alert(
                        "warning",
                        sid,
                        "LOW_MOISTURE",
                        f"{crop} ({sid}) soil moisture low ({sm:.1f}% < {th.get('soil_moisture_min')}%).",
                        sms_notify=True,
                        play_isd=True,
                    )
                elif sm > float(th.get("soil_moisture_max", 90.0)):
                    if sid == "sub1":
                        paddy_drain_needed = True
                    elif sid == "sub3":
                        tomato_drain_needed = True
                    self._raise_alert(
                        "warning",
                        sid,
                        "HIGH_MOISTURE",
                        f"{crop} ({sid}) excess moisture ({sm:.1f}% > {th.get('soil_moisture_max')}%). Drainage advised.",
                    )

            # Paddy Water Level check (Sub 1)
            wl = sensors.get("water_level", {}).get("value")
            if sid == "sub1" and wl is not None:
                if wl > float(th.get("water_level_max_cm", 10.0)):
                    paddy_drain_needed = True
                    self._raise_alert(
                        "warning",
                        "sub1",
                        "PADDY_HIGH_WATER",
                        f"Paddy water level high ({wl:.1f} cm); Canal 1 drainage gate (Servo 1) recommended.",
                    )
                elif wl < float(th.get("water_level_min_cm", 3.0)):
                    dry_plot_needed = True

            # Soil pH check (Sub 1)
            ph_val = sensors.get("ph", {}).get("value")
            if ph_val is not None:
                ph_class = classify_ph(float(ph_val))
                merged_node["ph_classification"] = ph_class
                if ph_val < float(th.get("ph_min", 5.5)) or ph_val > float(th.get("ph_max", 7.5)):
                    self._raise_alert(
                        "info",
                        sid,
                        "PH_OUT_OF_RANGE",
                        f"{crop} soil pH is {ph_val:.2f} ({ph_class}). Check Tank 9 advisory (no auto dosing).",
                        sms_notify=True,
                        cooldown_sec=120.0,
                    )

            # Air temperature heat-stress check (Sub 2 Maize DHT22)
            air_temp = sensors.get("air_temp", {}).get("value")
            air_temp_max = th.get("air_temp_max")
            if air_temp is not None and air_temp_max is not None and float(air_temp) > float(air_temp_max):
                dry_plot_needed = True
                self._raise_alert(
                    "warning",
                    sid,
                    "HIGH_AIR_TEMP",
                    f"{crop} ({sid}) heat stress detected ({float(air_temp):.1f}C > {float(air_temp_max):.1f}C). Cooling irrigation advised.",
                    sms_notify=True,
                    play_isd=True,
                    cooldown_sec=90.0,
                )

            # NPK checks
            for nutrient, min_key, tank_num in (
                ("nitrogen", "n_min", 3),
                ("phosphorus", "p_min", 4),
                ("potassium", "k_min", 5),
            ):
                n_val = sensors.get(nutrient, {}).get("value")
                if n_val is not None and n_val < float(th.get(min_key, 25.0)):
                    self._raise_alert(
                        "info",
                        sid,
                        f"LOW_{nutrient.upper()}",
                        f"{crop} ({sid}) {nutrient} low ({n_val:.1f} mg/kg). Verify Tank {tank_num} & soil test.",
                        cooldown_sec=120.0,
                    )

        # Evaluate 9 Tanks alerts
        for tid, tank in tanks.items():
            if tank["state"] == "fault":
                self._raise_alert("critical", f"tank_{tid}", "TANK_SENSOR_FAULT", f"{tank['name']} sensor fault.")
            elif tank["state"] == "empty":
                self._raise_alert(
                    "critical" if tid in (1, 2) else "warning",
                    f"tank_{tid}",
                    "TANK_EMPTY",
                    f"{tank['name']} is EMPTY ({tank['level_pct']}%).",
                    sms_notify=tid in (1, 2, 3, 4, 5),
                )
            elif tank["state"] == "low":
                self._raise_alert(
                    "warning",
                    f"tank_{tid}",
                    "TANK_LOW",
                    f"{tank['name']} is LOW ({tank['level_pct']}%).",
                    sms_notify=tid in (1, 2),
                    cooldown_sec=120.0,
                )

        # Automated control loop (ONLY runs when mode == 'auto', E-STOP off, and link healthy)
        if self.operating_mode == "auto" and not self.emergency_stop:
            # 1. Servo 1 (Canal 1 / Paddy)
            desired_s1 = "open" if paddy_drain_needed else "closed"
            if self.servos["servo_1"]["state"] != desired_s1:
                self.control_servo("servo_1", desired_s1, actor="auto")

            # 2. Servo 2 (Canal 2 / Tomato)
            desired_s2 = "open" if tomato_drain_needed else "closed"
            if self.servos["servo_2"]["state"] != desired_s2:
                self.control_servo("servo_2", desired_s2, actor="auto")

            # 3. Irrigation pump (with rain & dry-run & stale interlocks)
            t1_ok = tanks[1]["state"] not in ("empty", "fault")
            want_irrigate = dry_plot_needed and not env["rain_detected"] and not self.safe_state_active and t1_ok
            if pumps.get("irrigation_pump") != want_irrigate:
                if want_irrigate:
                    try:
                        self.control_pump("irrigation_pump", True, actor="auto")
                    except PermissionError:
                        pass
                else:
                    self.hal.set_pump("irrigation_pump", False)
                    self.db.log_actuator("auto", "irrigation_pump", "off", "target_satisfied_or_interlock")

            # 4. Recycle pump (recover Common Canal water into Tank 2)
            t2_has_space = tanks[2]["state"] != "fault" and tanks[2]["level_pct"] < 96.0
            want_recycle = env["common_canal_flow_lpm"] > 0.2 and t2_has_space
            if pumps.get("recycle_pump") != want_recycle:
                if want_recycle:
                    try:
                        self.control_pump("recycle_pump", True, actor="auto")
                        self._raise_alert(
                            "info",
                            "common_canal",
                            "DRAINAGE_FLOW_DETECTED",
                            f"Common canal flow {env['common_canal_flow_lpm']} L/min; Recycle Pump active to Tank 2.",
                            sms_notify=True,
                            cooldown_sec=120.0,
                        )
                    except PermissionError:
                        pass
                else:
                    self.hal.set_pump("recycle_pump", False)

        pumps_after = self.hal.get_pumps()
        flow_channels = self._sync_flow_leds(pumps_after, env)

        return {
            "ts": now,
            "operating_mode": self.operating_mode,
            "emergency_stop": self.emergency_stop,
            "flow_demo_active": self.flow_demo_active,
            "flow_leds": flow_channels,
            "safe_state": {"active": self.safe_state_active, "reason": self.safe_state_reason},
            "stations": merged_stations,
            "servos": {k: dict(v) for k, v in self.servos.items()},
            "pumps": pumps_after,
            "tanks": list(tanks.values()),
            "environment": env,
            "hal": self.hal.status(),
            "alerts": self.db.get_alerts(limit=15, unacknowledged_only=False),
        }

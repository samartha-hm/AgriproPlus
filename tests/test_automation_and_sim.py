"""Tests for missing-sensor simulation, automation gates/pumps, dry-run interlock, and E-STOP."""

import time
import pytest

from agri_out.config import load_config
from agri_out.db import AgriDatabase
from agri_out.hal.sim_hal import SimMainStationHAL
from agri_out.services.automation_engine import AutomationEngine, classify_ph
from agri_out.services.node_registry import NodeRegistry
from agri_out.services.simulator_engine import SimulatorEngine


def _build_engine(tmp_path):
    cfg = load_config()
    db = AgriDatabase(tmp_path / "auto.db")
    hal = SimMainStationHAL()
    reg = NodeRegistry(cfg, db)
    sim = SimulatorEngine(cfg)
    engine = AutomationEngine(cfg, db, hal, reg, sim)
    return engine, sim, hal, reg


def test_ph_classification():
    assert classify_ph(4.9) == "acidic"
    assert classify_ph(6.5) == "neutral"
    assert classify_ph(8.1) == "alkaline"


def test_paddy_flood_opens_servo1_and_runs_recycle_pump_in_auto(tmp_path):
    engine, sim, hal, _ = _build_engine(tmp_path)
    engine.set_operating_mode("auto")
    sim.apply_preset("paddy_flood")

    # First step opens Servo 1 due to high Paddy water level / moisture
    state1 = engine.evaluate_step()
    assert state1["servos"]["servo_1"]["state"] == "open"

    # Next step simulates canal flow > 0 and activates Recycle Pump into Tank 2
    state2 = engine.evaluate_step()
    assert state2["environment"]["common_canal_flow_lpm"] > 0.0
    assert state2["pumps"]["recycle_pump"] is True


def test_dry_run_protection_blocks_irrigation_when_tank1_empty(tmp_path):
    engine, sim, _, _ = _build_engine(tmp_path)
    sim.apply_preset("tank1_empty")

    with pytest.raises(PermissionError, match="Dry-run"):
        engine.control_pump("irrigation_pump", True)


def test_estop_cuts_pumps_and_blocks_restart(tmp_path):
    engine, _, hal, _ = _build_engine(tmp_path)
    engine.control_pump("irrigation_pump", True)
    assert hal.get_pumps()["irrigation_pump"] is True

    engine.trigger_emergency_stop(True)
    assert hal.get_pumps()["irrigation_pump"] is False
    assert engine.operating_mode == "manual"

    with pytest.raises(PermissionError, match="Emergency Stop"):
        engine.control_pump("irrigation_pump", True)


def test_stale_node_triggers_safe_state(tmp_path):
    engine, _, _, reg = _build_engine(tmp_path)
    reg.stale_timeout_sec = 0.05
    reg.ingest_telemetry({"station_id": "sub1", "seq": 1, "sensors": {}})
    time.sleep(0.08)

    state = engine.evaluate_step()
    assert state["safe_state"]["active"] is True
    assert "sub1" in state["safe_state"]["reason"]


def test_led_water_flow_sync_and_dry_demo(tmp_path):
    engine, _, hal, _ = _build_engine(tmp_path)

    # Opening Servo 1 triggers Canal 1 and Common Canal LED flow chasers
    engine.control_servo("servo_1", "open", 90)
    flow = hal.status()["flow_leds"]
    assert flow["channels"]["canal_1"] is True
    assert flow["channels"]["common_canal"] is True
    assert flow["channels"]["canal_2"] is False

    # Dry Demo mode activates all 4 LED water-flow channels
    engine.set_flow_demo(True)
    flow_demo = hal.status()["flow_leds"]
    assert all(flow_demo["channels"].values())

    # E-STOP immediately halts Dry Demo and turns off all LED flow channels
    engine.trigger_emergency_stop(True)
    assert engine.flow_demo_active is False
    assert not any(hal.status()["flow_leds"]["channels"].values())

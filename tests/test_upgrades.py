"""Tests for multi-LED flow scaling, WS2812B SPI encoding, Lab mildew vision, heat-stress, solar sim, CSV export, and UDP beacon."""

import socket
from fastapi.testclient import TestClient

from agri_out.config import load_config
from agri_out.db import AgriDatabase
from agri_out.hal.flow_strip import FlowStripEngine, encode_ws2812_spi_bytes
from agri_out.hal.sim_hal import SimMainStationHAL
from agri_out.main import create_app
from agri_out.services.ai_vision import AIVisionService
from agri_out.services.automation_engine import AutomationEngine
from agri_out.services.gsm_service import GSMService
from agri_out.services.node_registry import AgriBeacon, NodeRegistry
from agri_out.services.simulator_engine import SimulatorEngine
from agri_out.services.voice_service import VoiceService


def _isolated_cfg(tmp_path):
    cfg = load_config()
    cfg["mode"]["hardware_mode"] = "simulation"
    cfg["server"]["db_path"] = str(tmp_path / "test.db")
    cfg["server"]["captures_dir"] = str(tmp_path / "captures")
    cfg["server"]["udp_beacon"] = {"enabled": False, "port": 19998, "interval_sec": 2.0}
    return cfg


def test_flow_strip_ws2812_and_74hc595_scaling():
    engine = FlowStripEngine(
        {
            "chase_trail_length": 3,
            "ws2812": {
                "enabled": True,
                "total_leds": 150,
                "segments": {
                    "canal_1": [0, 40],
                    "canal_2": [40, 80],
                    "common_canal": [80, 125],
                    "irrigation": [125, 150],
                },
            },
            "shift_register_74hc595": {"enabled": True, "num_leds": 24},
        }
    )

    pixels_idle = engine.render_ws2812_pixels({"canal_1": False, "canal_2": False, "common_canal": False, "irrigation": False}, 0)
    assert len(pixels_idle) == 150
    assert all(px == (0, 0, 0) for px in pixels_idle)

    pixels_c1 = engine.render_ws2812_pixels({"canal_1": True, "canal_2": False, "common_canal": False, "irrigation": False}, 2)
    assert len(pixels_c1) == 150
    assert any(px[2] > 100 for px in pixels_c1[:40])

    spi_bytes = encode_ws2812_spi_bytes(pixels_c1, brightness=0.5)
    assert len(spi_bytes) == 150 * 12 + 96

    bits_c1 = engine.render_595_bits({"canal_1": True, "canal_2": False, "common_canal": False, "irrigation": False}, 1)
    assert len(bits_c1) == 24
    assert sum(bits_c1[:6]) >= 1
    assert sum(bits_c1[6:]) == 0


def test_api_flow_leds_dynamic_resize(tmp_path):
    cfg = _isolated_cfg(tmp_path)
    app = create_app(cfg)
    with TestClient(app) as client:
        res = client.post("/api/control/flow_leds/config", json={"total_leds": 120, "brightness": 0.6})
        assert res.status_code == 200
        body = res.json()
        assert body["flow_leds"]["total_leds"] == 120
        assert len(body["flow_leds"]["pixels"]) == 120

        demo = client.post("/api/control/flow_demo", json={"active": True})
        assert demo.status_code == 200 and demo.json()["flow_demo_active"] is True

        state = client.get("/api/state").json()
        assert state["hal"]["flow_leds"]["total_leds"] == 120
        assert any(c != "#000000" for c in state["hal"]["flow_leds"]["pixels"])


def test_ai_vision_lab_mildew_and_health_score(tmp_path):
    cfg = _isolated_cfg(tmp_path)
    db = AgriDatabase(cfg["server"]["db_path"])
    vision = AIVisionService(cfg, db)

    mildew_bytes = vision.generate_demo_leaf_image("mildew")
    res = vision.analyze_image(mildew_bytes, station_id="sub3", crop="Tomato")
    assert res["category"] == "mildew_symptom"
    assert res["severity"] == "warning"
    assert res["details"]["engine"] == "opencv_botanical_v2"
    assert res["health_score"] < 95.0
    assert "Tank 8" in res["advisory"]


def test_heat_stress_solar_and_csv_export(tmp_path):
    cfg = _isolated_cfg(tmp_path)
    app = create_app(cfg)
    with TestClient(app) as client:
        # Ingest sample hardware telemetry first
        r_tel = client.post(
            "/api/nodes/telemetry",
            json={
                "station_id": "sub2",
                "sensors": {"air_temp": {"value": 39.8, "unit": "C", "status": "ok", "simulated": False}},
            },
        )
        assert r_tel.status_code == 200

        state = client.get("/api/state").json()
        env = state["environment"]
        assert "solar_voltage" in env and env["solar_voltage"] > 10.0
        assert "battery_pct" in env and 0 <= env["battery_pct"] <= 100
        assert "solar_tracker_deg" in env
        alert_codes = {a["code"] for a in state["alerts"]}
        assert "HIGH_AIR_TEMP" in alert_codes

        csv_res = client.get("/api/export/csv")
        assert csv_res.status_code == 200
        assert "text/csv" in csv_res.headers["content-type"]
        text = csv_res.text
        assert "record_type,timestamp_iso" in text
        assert "HIGH_AIR_TEMP" in text
        assert "air_temp" in text


def test_udp_beacon_packet_and_responder(tmp_path):
    cfg = _isolated_cfg(tmp_path)
    cfg["server"]["udp_beacon"] = {"enabled": True, "port": 19997, "interval_sec": 1.0}
    beacon = AgriBeacon(cfg)
    beacon.start()
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(3.0)
        sock.sendto(b"AGRI_WHO_IS_MAIN", ("127.0.0.1", 19997))
        data, _ = sock.recvfrom(128)
        sock.close()
        assert data == b"AGRI_MAIN|8000"
    finally:
        beacon.stop()


def test_captures_auto_prune_keeps_latest_snapshot(tmp_path):
    cfg = _isolated_cfg(tmp_path)
    db = AgriDatabase(cfg["server"]["db_path"])
    vision = AIVisionService(cfg, db)
    img_bytes = vision.generate_demo_leaf_image("healthy")
    vision.save_latest_frame("sub3", img_bytes)
    cap_dir = vision.captures_dir
    for idx in range(70):
        (cap_dir / f"sub3_{1000 + idx}_orig.jpg").write_bytes(b"jpg")
    vision._prune_old_captures(max_files=60)
    remaining = list(cap_dir.glob("sub3_*_orig.jpg"))
    assert len(remaining) == 60
    assert (cap_dir / "latest_sub3.jpg").exists()

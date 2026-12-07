"""Tests for AI Crop Vision, GSM SMS rate-limiting, Voice/ISD1820, and Market Comparator."""

from agri_out.config import load_config
from agri_out.db import AgriDatabase
from agri_out.hal.sim_hal import SimMainStationHAL
from agri_out.services.ai_vision import AIVisionService
from agri_out.services.gsm_service import GSMService
from agri_out.services.market_service import MarketService
from agri_out.services.voice_service import VoiceService


def test_ai_vision_analyzes_synthetic_scenarios(tmp_path):
    cfg = load_config()
    cfg["server"]["captures_dir"] = str(tmp_path / "captures")
    db = AgriDatabase(tmp_path / "vision.db")
    vision = AIVisionService(cfg, db)

    healthy_bytes = vision.generate_demo_leaf_image("healthy")
    res_healthy = vision.analyze_image(healthy_bytes, station_id="sub3", crop="Tomato")
    assert res_healthy["category"] == "healthy"
    assert res_healthy["confidence"] > 0.5
    assert "not a confirmed agricultural diagnosis" in res_healthy["details"]["disclaimer"]

    disease_bytes = vision.generate_demo_leaf_image("disease")
    res_disease = vision.analyze_image(disease_bytes, station_id="sub3", crop="Tomato")
    assert res_disease["category"] == "disease_symptom"
    assert res_disease["severity"] == "warning"

    pest_bytes = vision.generate_demo_leaf_image("pest")
    res_pest = vision.analyze_image(pest_bytes, station_id="sub3", crop="Tomato")
    assert res_pest["category"] == "pest_damage"
    assert res_pest["severity"] == "warning"

    weed_bytes = vision.generate_demo_leaf_image("weed")
    res_weed = vision.analyze_image(weed_bytes, station_id="sub3", crop="Tomato")
    assert res_weed["category"] == "weed_competition"


def test_gsm_cooldown_and_simulated_logging(tmp_path):
    cfg = load_config()
    db = AgriDatabase(tmp_path / "gsm.db")
    gsm = GSMService(cfg, db)

    r1 = gsm.send_alert_sms("TANK_LOW", "Main Water Tank is low.")
    assert r1["sent"] is True
    assert r1["status"] == "simulated"

    # Repeat same code within cooldown is suppressed
    r2 = gsm.send_alert_sms("TANK_LOW", "Main Water Tank is still low.")
    assert r2["sent"] is False
    assert r2["reason"] == "cooldown_active"

    # Forced test SMS bypasses cooldown
    r3 = gsm.send_alert_sms("TANK_LOW", "Forced test.", force=True)
    assert r3["sent"] is True


def test_voice_queries_and_isd1820(tmp_path):
    db = AgriDatabase(tmp_path / "voice.db")
    hal = SimMainStationHAL()
    voice = VoiceService(hal, db)

    fake_state = {
        "stations": {
            "sub1": {"sensors": {"soil_moisture": {"value": 74.0}, "water_level": {"value": 5.5}, "ph": {"value": 6.4}}, "ph_classification": "neutral"},
            "sub2": {"sensors": {"soil_moisture": {"value": 58.0}, "air_temp": {"value": 29.0}, "humidity": {"value": 62.0}}},
            "sub3": {"sensors": {"soil_moisture": {"value": 61.0}}},
        },
        "tanks": [{"id": 1, "level_pct": 80.0, "state": "normal"}, {"id": 2, "level_pct": 45.0, "state": "normal"}],
        "pumps": {"irrigation_pump": False, "recycle_pump": True},
        "servos": {"servo_1": {"state": "closed"}, "servo_2": {"state": "open"}},
        "alerts": [],
    }

    res_en = voice.answer_query("What is the current soil moisture?", fake_state, lang="en")
    assert res_en["intent"] == "soil_moisture"
    assert "74.0%" in res_en["reply"]

    res_hi = voice.answer_query("What is the water tank level?", fake_state, lang="hi")
    assert res_hi["intent"] == "tank_level"
    assert "80.0%" in res_hi["reply"]

    isd = voice.trigger_hardware_alert("test")
    assert isd["ok"] is True
    assert hal.status()["isd1820"]["play_count"] == 1


def test_market_comparator_net_sorting():
    market = MarketService()
    res = market.compare_markets("Paddy", quantity_quintals=10)
    assert res["crop"] == "Paddy"
    assert len(res["markets"]) == 3
    nets = [m["net_price_per_q"] for m in res["markets"]]
    assert nets == sorted(nets, reverse=True)

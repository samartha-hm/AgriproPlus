"""FastAPI end-to-end REST & WebSocket integration tests."""

from fastapi.testclient import TestClient

from agri_out.config import load_config
from agri_out.main import create_app


def _make_client(tmp_path):
    cfg = load_config()
    cfg["server"]["db_path"] = str(tmp_path / "api.db")
    cfg["server"]["captures_dir"] = str(tmp_path / "captures")
    app = create_app(cfg)
    return TestClient(app)


def test_full_api_flow(tmp_path):
    with _make_client(tmp_path) as client:
        # 1. Dashboard HTML served
        home = client.get("/")
        assert home.status_code == 200
        assert "AgriproPlus" in home.text

        # 2. Sub-station telemetry ingestion & piggybacked servo command
        servo_resp = client.post("/api/control/servo", json={"servo_id": "servo_1", "action": "open"})
        assert servo_resp.status_code == 200
        assert servo_resp.json()["state"] == "open"

        t_resp = client.post(
            "/api/nodes/telemetry",
            json={
                "station_id": "sub1",
                "controller": "ESP32",
                "crop": "Paddy",
                "seq": 10,
                "sensors": {"soil_moisture": {"value": 76.5, "unit": "%", "status": "ok", "simulated": False}},
            },
        )
        assert t_resp.status_code == 200
        cmds = t_resp.json()["commands"]
        assert len(cmds) == 1
        assert cmds[0]["target"] == "servo_1"

        # 3. Simulated override & preset
        assert client.post("/api/sim/preset", json={"preset": "paddy_flood"}).status_code == 200
        state = client.get("/api/state").json()
        assert state["stations"]["sub1"]["sensors"]["water_level"]["simulated"] is True
        assert state["stations"]["sub1"]["sensors"]["soil_moisture"]["value"] == 76.5

        # 4. Vision demo analysis
        v_resp = client.post("/api/vision/analyze", data={"station_id": "sub3", "crop": "Tomato", "demo_scenario": "pest"})
        assert v_resp.status_code == 200
        assert v_resp.json()["category"] in ("pest_damage", "disease_symptom")

        # 5. Voice & GSM & Market endpoints
        vq = client.post("/api/voice/query", json={"query": "Is the recycle pump operating?", "lang": "en"})
        assert vq.status_code == 200
        assert "recycle pump" in vq.json()["reply"].lower()

        gsm_test = client.post("/api/gsm/test", json={"message": "Hello farmer"})
        assert gsm_test.status_code == 200
        assert gsm_test.json()["sent"] is True

        mkt = client.get("/api/market/compare?crop=Tomato&quantity=5")
        assert mkt.status_code == 200
        assert mkt.json()["crop"] == "Tomato"

        # 6. LED Water-Flow Dry Demo endpoint
        fd_on = client.post("/api/control/flow_demo", json={"active": True})
        assert fd_on.status_code == 200
        assert fd_on.json()["flow_demo_active"] is True

        # 7. WebSocket pushes initial live snapshot
        with client.websocket_connect("/ws/telemetry") as ws:
            snap = ws.receive_json()
            assert "stations" in snap
            assert len(snap["tanks"]) == 9
            assert snap["flow_demo_active"] is True

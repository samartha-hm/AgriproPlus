"""AgriproPlus (AgriAI) Main Station FastAPI Server (Raspberry Pi 3B+ / Windows Dev)."""

from __future__ import annotations

import asyncio
import csv
import io
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agri_out.config import get_pi_model_name, load_config
from agri_out.db import AgriDatabase
from agri_out.hal import create_hal
from agri_out.services.ai_vision import AIVisionService
from agri_out.services.automation_engine import AutomationEngine
from agri_out.services.gsm_service import GSMService
from agri_out.services.market_service import MarketService
from agri_out.services.node_registry import AgriBeacon, NodeRegistry
from agri_out.services.simulator_engine import SimulatorEngine
from agri_out.services.voice_service import VoiceService

STATIC_DIR = Path(__file__).resolve().parent / "static"


class ModeRequest(BaseModel):
    mode: str


class EStopRequest(BaseModel):
    active: bool


class FlowLedsConfigRequest(BaseModel):
    total_leds: int = 60
    brightness: float = 0.45
    trail_length: int = 3


class PumpRequest(BaseModel):
    pump_id: str
    on: bool


class ServoRequest(BaseModel):
    servo_id: str
    action: str
    angle: int | None = None


class SimPresetRequest(BaseModel):
    preset: str


class SimOverrideRequest(BaseModel):
    station_id: str | None = None
    sensor: str | None = None
    value: float | None = None
    tank_id: int | None = None
    tank_level_pct: float | None = None
    tank_fault: bool | None = None
    rain_detected: bool | None = None
    auto_drift: bool | None = None


class VoiceQueryRequest(BaseModel):
    query: str
    lang: str = "en"
    speak: bool = False


class ISDRecordRequest(BaseModel):
    duration_sec: float = 5.0


class GSMConfigRequest(BaseModel):
    recipient_number: str | None = None
    enabled: bool | None = None
    port: str | None = None


class GSMTestRequest(BaseModel):
    message: str = "AgriproPlus test alert from Main Station (Raspberry Pi)."
    recipient: str | None = None


class AckAlertRequest(BaseModel):
    alert_id: int | None = None


def _get_system_health() -> dict[str, Any]:
    """Read lightweight host metrics (including RPi CPU temp & RAM if on Linux)."""
    mem_used_pct = None
    cpu_temp_c = None
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        try:
            lines = meminfo.read_text(encoding="utf-8").splitlines()
            kv = {}
            for line in lines:
                parts = line.split(":")
                if len(parts) == 2:
                    kv[parts[0].strip()] = int(parts[1].strip().split()[0])
            total = kv.get("MemTotal", 0)
            avail = kv.get("MemAvailable", 0)
            if total > 0:
                mem_used_pct = round(100.0 * (total - avail) / total, 1)
        except Exception:
            pass
    temp_path = Path("/sys/class/thermal/thermal_zone0/temp")
    if temp_path.exists():
        try:
            cpu_temp_c = round(int(temp_path.read_text(encoding="utf-8").strip()) / 1000.0, 1)
        except Exception:
            pass
    return {
        "host_board": get_pi_model_name(),
        "pid": os.getpid(),
        "mem_used_pct": mem_used_pct,
        "cpu_temp_c": cpu_temp_c,
    }


def create_app(cfg: dict[str, Any] | None = None) -> FastAPI:
    """Application factory enabling clean testing and production startup."""
    config = cfg if cfg is not None else load_config()
    db = AgriDatabase(config.get("server", {}).get("db_path", "data/agriproplus.db"))
    hal = create_hal(config)
    registry = NodeRegistry(config, db)
    beacon = AgriBeacon(config)
    simulator = SimulatorEngine(config)
    gsm = GSMService(config, db)
    voice = VoiceService(hal, db)
    ai_vision = AIVisionService(config, db)
    market = MarketService()
    automation = AutomationEngine(
        cfg=config,
        db=db,
        hal=hal,
        registry=registry,
        simulator=simulator,
        gsm_service=gsm,
        voice_service=voice,
    )

    def _enrich_snapshot(snap: dict[str, Any]) -> dict[str, Any]:
        snap["system"] = _get_system_health()
        snap["serial"] = dict(registry.serial_stats)
        snap["network"] = beacon.status()
        return snap

    def _evaluate_enriched() -> dict[str, Any]:
        return _enrich_snapshot(automation.evaluate_step())

    state_cache: dict[str, Any] = {"latest": _evaluate_enriched()}
    ws_clients: set[WebSocket] = set()

    async def _automation_loop() -> None:
        interval = float(config.get("mode", {}).get("auto_loop_interval_sec", 2.0))
        while True:
            try:
                snapshot = await asyncio.to_thread(_evaluate_enriched)
                state_cache["latest"] = snapshot
                dead = []
                for ws in list(ws_clients):
                    try:
                        await asyncio.wait_for(ws.send_json(snapshot), timeout=1.5)
                    except Exception:
                        dead.append(ws)
                for ws in dead:
                    ws_clients.discard(ws)
            except Exception:
                pass
            await asyncio.sleep(interval)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        registry.start_serial_listener()
        beacon.start()
        task = asyncio.create_task(_automation_loop())
        try:
            yield
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            beacon.stop()
            registry.stop_serial_listener()
            hal.close()

    app = FastAPI(title="AgriproPlus AgriAI Main Station", version="1.0.0", lifespan=lifespan)
    app.state.agri = {
        "config": config,
        "db": db,
        "hal": hal,
        "registry": registry,
        "beacon": beacon,
        "simulator": simulator,
        "gsm": gsm,
        "voice": voice,
        "ai_vision": ai_vision,
        "market": market,
        "automation": automation,
    }

    captures_dir = Path(config.get("server", {}).get("captures_dir", "data/captures"))
    captures_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/captures", StaticFiles(directory=str(captures_dir)), name="captures")
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(str(STATIC_DIR / "index.html"))

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "system": _get_system_health(),
            "hal": hal.backend_name,
            "hal_detail": hal.status(),
            "network": beacon.status(),
        }

    @app.get("/api/state")
    def get_state() -> dict[str, Any]:
        snap = _enrich_snapshot(automation.evaluate_step())
        state_cache["latest"] = snap
        return snap

    @app.get("/api/history/{station_id}")
    def get_history(station_id: str, limit: int = 40) -> dict[str, Any]:
        return {"station_id": station_id, "records": db.get_telemetry_history(station_id, limit=limit)}

    @app.post("/api/nodes/telemetry")
    async def ingest_node_telemetry(request: Request) -> dict[str, Any]:
        payload = await request.json()
        try:
            cmds = registry.ingest_telemetry(payload, source="wifi_http")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "server_ts": asyncio.get_event_loop().time(), "commands": cmds}

    @app.post("/api/control/mode")
    def set_mode(req: ModeRequest) -> dict[str, Any]:
        try:
            mode = automation.set_operating_mode(req.mode)
            return {"ok": True, "operating_mode": mode}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/control/estop")
    def set_estop(req: EStopRequest) -> dict[str, Any]:
        active = automation.trigger_emergency_stop(req.active)
        return {"ok": True, "emergency_stop": active}

    @app.post("/api/control/flow_demo")
    def set_flow_demo(req: EStopRequest) -> dict[str, Any]:
        try:
            active = automation.set_flow_demo(req.active)
            return {"ok": True, "flow_demo_active": active}
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/control/flow_leds/config")
    def configure_flow_leds(req: FlowLedsConfigRequest) -> dict[str, Any]:
        total = max(12, min(300, int(req.total_leds)))
        c1 = max(2, round(total * 0.25))
        c2 = max(2, round(total * 0.25))
        common = max(3, round(total * 0.34))
        flow_cfg = config.setdefault("main_station", {}).setdefault("flow_leds", {})
        flow_cfg["chase_trail_length"] = max(1, min(8, int(req.trail_length)))
        ws_cfg = flow_cfg.setdefault("ws2812", {})
        ws_cfg["total_leds"] = total
        ws_cfg["brightness"] = max(0.05, min(1.0, float(req.brightness)))
        ws_cfg["segments"] = {
            "canal_1": [0, c1],
            "canal_2": [c1, c1 + c2],
            "common_canal": [c1 + c2, c1 + c2 + common],
            "irrigation": [c1 + c2 + common, total],
        }
        hal.configure_flow_leds(flow_cfg)
        return {"ok": True, "flow_leds": hal.status().get("flow_leds", {})}

    @app.post("/api/control/pump")
    def control_pump(req: PumpRequest) -> dict[str, Any]:
        try:
            res = automation.control_pump(req.pump_id, req.on, actor="touchscreen")
            return {"ok": True, **res}
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/control/servo")
    def control_servo(req: ServoRequest) -> dict[str, Any]:
        try:
            res = automation.control_servo(req.servo_id, req.action, req.angle, actor="touchscreen")
            return {"ok": True, **res}
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/alerts/ack")
    def ack_alerts(req: AckAlertRequest) -> dict[str, Any]:
        db.acknowledge_alert(req.alert_id)
        return {"ok": True}

    @app.get("/api/actuators/log")
    def actuator_log(limit: int = 30) -> dict[str, Any]:
        return {"records": db.get_actuator_log(limit=limit)}

    @app.post("/api/sim/preset")
    def apply_sim_preset(req: SimPresetRequest) -> dict[str, Any]:
        try:
            name = simulator.apply_preset(req.preset)
            return {"ok": True, "preset": name}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sim/override")
    def sim_override(req: SimOverrideRequest) -> dict[str, Any]:
        try:
            simulator.update_override(
                station_id=req.station_id,
                sensor=req.sensor,
                value=req.value,
                tank_id=req.tank_id,
                tank_level_pct=req.tank_level_pct,
                tank_fault=req.tank_fault,
                rain_detected=req.rain_detected,
                auto_drift=req.auto_drift,
            )
            return {"ok": True}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/vision/upload/{station_id}")
    async def upload_camera_frame(station_id: str, request: Request) -> dict[str, Any]:
        raw = await request.body()
        if not raw:
            raise HTTPException(status_code=400, detail="Empty image body")
        try:
            saved = ai_vision.save_latest_frame(station_id, raw)
            return {"ok": True, "path": f"/captures/{saved.name}"}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/vision/analyze")
    async def analyze_crop_image(
        station_id: str = Form("sub3"),
        crop: str = Form("Tomato"),
        demo_scenario: str | None = Form(None),
        file: UploadFile | None = File(None),
    ) -> dict[str, Any]:
        if file is not None:
            img_bytes = await file.read()
        elif demo_scenario:
            img_bytes = ai_vision.generate_demo_leaf_image(demo_scenario)
        else:
            # Prefer fresh ESP32-CAM push frame (<20s old), otherwise pull /capture off the event loop
            latest_file = captures_dir / f"latest_{station_id}.jpg"
            fresh_push = latest_file.exists() and (time.time() - latest_file.stat().st_mtime) < 20.0
            node_ip = registry.get_snapshot().get(station_id, {}).get("ip", "")
            if fresh_push:
                img_bytes = latest_file.read_bytes()
            elif node_ip and node_ip not in ("0.0.0.0", "127.0.0.1", "sim") and not node_ip.startswith("sim-"):
                try:
                    img_bytes = await asyncio.to_thread(ai_vision.fetch_from_esp32cam, node_ip)
                except Exception:
                    img_bytes = latest_file.read_bytes() if latest_file.exists() else ai_vision.generate_demo_leaf_image("healthy")
            elif latest_file.exists():
                img_bytes = latest_file.read_bytes()
            else:
                img_bytes = ai_vision.generate_demo_leaf_image("healthy")

        try:
            result = ai_vision.analyze_image(img_bytes, station_id=station_id, crop=crop)
            return {"ok": True, **result}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/vision/observations")
    def list_observations(limit: int = 12) -> dict[str, Any]:
        return {"observations": db.get_ai_observations(limit=limit)}

    @app.post("/api/voice/query")
    def voice_query(req: VoiceQueryRequest) -> dict[str, Any]:
        snap = state_cache.get("latest") or automation.evaluate_step()
        return voice.answer_query(req.query, snap, lang=req.lang, speak=req.speak)

    @app.post("/api/voice/isd1820/play")
    def isd_play() -> dict[str, Any]:
        return voice.trigger_hardware_alert("manual_touchscreen_test")

    @app.post("/api/voice/isd1820/record")
    def isd_record(req: ISDRecordRequest) -> dict[str, Any]:
        return voice.record_isd1820_clip(req.duration_sec)

    @app.get("/api/gsm/status")
    def gsm_status() -> dict[str, Any]:
        return gsm.get_status()

    @app.post("/api/gsm/probe")
    def gsm_probe() -> dict[str, Any]:
        return gsm.probe_modem()

    @app.post("/api/gsm/config")
    def gsm_config(req: GSMConfigRequest) -> dict[str, Any]:
        try:
            return gsm.configure(req.recipient_number, req.enabled, req.port)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/gsm/test")
    def gsm_test(req: GSMTestRequest) -> dict[str, Any]:
        return gsm.send_alert_sms("MANUAL_TEST", req.message, force=True, recipient=req.recipient)

    @app.get("/api/market/compare")
    def market_compare(crop: str = "Paddy", quantity: float = 10.0) -> dict[str, Any]:
        return market.compare_markets(crop=crop, quantity_quintals=quantity)

    @app.get("/api/export/csv")
    def export_csv(limit: int = 120) -> Response:
        """Export field telemetry history and recent alerts as CSV for student lab reports."""
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["record_type", "timestamp_iso", "station_or_source", "metric_or_code", "value_or_message", "unit_or_severity"])

        for sid in ("sub1", "sub2", "sub3"):
            for rec in db.get_telemetry_history(sid, limit=limit):
                ts_val = rec.get("_recorded_ts", "")
                ts_iso = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(ts_val))) if ts_val else ""
                for sname, sdata in (rec.get("sensors") or {}).items():
                    if isinstance(sdata, dict):
                        writer.writerow(["telemetry", ts_iso, sid, sname, sdata.get("value", ""), sdata.get("unit", "")])

        for alert in db.get_alerts(limit=limit):
            ts_val = alert.get("ts", "")
            ts_iso = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(ts_val))) if ts_val else ""
            writer.writerow(["alert", ts_iso, alert.get("source", ""), alert.get("code", ""), alert.get("message", ""), alert.get("severity", "")])

        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="agriproplus_field_report.csv"'},
        )

    @app.websocket("/ws/telemetry")
    async def telemetry_ws(websocket: WebSocket) -> None:
        await websocket.accept()
        ws_clients.add(websocket)
        try:
            snap = _enrich_snapshot(automation.evaluate_step())
            state_cache["latest"] = snap
            await websocket.send_json(snap)
            while True:
                # Keep socket open; listen for optional ping
                await websocket.receive_text()
        except WebSocketDisconnect:
            ws_clients.discard(websocket)
        except Exception:
            ws_clients.discard(websocket)

    return app


app = create_app()


def main() -> None:
    cfg = load_config()
    srv = cfg.get("server", {})
    uvicorn.run(
        "agri_out.main:app",
        host=str(srv.get("host", "0.0.0.0")),
        port=int(srv.get("port", 8000)),
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()

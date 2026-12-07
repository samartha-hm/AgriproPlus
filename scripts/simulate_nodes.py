"""Standalone Node Simulator: emulates Sub1 (ESP32), Sub2 (ESP8266), Sub3 (ESP32-CAM)."""

from __future__ import annotations

import argparse
import math
import time

import httpx

from agri_out.services.ai_vision import AIVisionService
from agri_out.config import load_config
from agri_out.db import AgriDatabase


def main(base_url: str = "http://127.0.0.1:8000", skip_stations: set[str] | None = None) -> None:
    skip = {s.strip().lower() for s in (skip_stations or set()) if s.strip()}
    cfg = load_config()
    vision = AIVisionService(cfg, AgriDatabase("data/sim_temp.db"))
    seq = 0
    active = [s for s in ("sub1", "sub2", "sub3") if s not in skip]
    print(f"Streaming simulated nodes {active} -> {base_url} (skipping: {sorted(skip)})")
    print("Press Ctrl+C to stop.")

    with httpx.Client(timeout=3.0) as client:
        while True:
            seq += 1
            t = time.time()
            # Sub 1: ESP32 Paddy
            p1 = {
                "station_id": "sub1",
                "controller": "ESP32",
                "crop": "Paddy",
                "seq": seq,
                "uptime_ms": int((t % 10000) * 1000),
                "ip": "sim-192.168.4.11",
                "sensors": {
                    "soil_moisture": {"value": round(74.0 + math.sin(t / 14) * 4.0, 1), "unit": "%", "status": "ok", "simulated": False},
                },
            }
            # Sub 2: ESP8266-12E Maize
            p2 = {
                "station_id": "sub2",
                "controller": "ESP8266-12E",
                "crop": "Maize",
                "seq": seq,
                "uptime_ms": int((t % 10000) * 1000),
                "ip": "sim-192.168.4.12",
                "sensors": {
                    "soil_moisture": {"value": round(58.0 + math.cos(t / 16) * 3.5, 1), "unit": "%", "status": "ok", "simulated": False},
                    "air_temp": {"value": round(29.2 + math.sin(t / 25) * 1.1, 1), "unit": "C", "status": "ok", "simulated": False},
                    "humidity": {"value": round(64.0 + math.cos(t / 20) * 3.0, 1), "unit": "%", "status": "ok", "simulated": False},
                },
            }
            # Sub 3: ESP32-CAM Tomato
            p3 = {
                "station_id": "sub3",
                "controller": "ESP32-CAM",
                "crop": "Tomato",
                "seq": seq,
                "uptime_ms": int((t % 10000) * 1000),
                "ip": "sim-192.168.4.13",
                "camera_ready": True,
                "sensors": {
                    "soil_moisture": {"value": round(61.5 + math.sin(t / 12) * 3.0, 1), "unit": "%", "status": "ok", "simulated": False},
                },
            }

            for payload in (p1, p2, p3):
                if payload["station_id"] in skip:
                    continue
                try:
                    resp = client.post(f"{base_url}/api/nodes/telemetry", json=payload)
                    if resp.status_code == 200:
                        cmds = resp.json().get("commands", [])
                        if cmds:
                            print(f"[{payload['station_id']}] Executed piggybacked commands: {cmds}")
                except Exception as exc:
                    print(f"Post failed: {exc}")

            if "sub3" not in skip and seq % 5 == 1:
                try:
                    jpg = vision.generate_demo_leaf_image("healthy")
                    client.post(f"{base_url}/api/vision/upload/sub3", content=jpg, headers={"Content-Type": "image/jpeg"})
                except Exception:
                    pass

            time.sleep(2.5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AgriproPlus simulated field sub-stations")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--skip", default="", help="Comma-separated station IDs to skip (e.g. sub3)")
    args = parser.parse_args()
    main(base_url=args.url, skip_stations=set(args.skip.split(",")))

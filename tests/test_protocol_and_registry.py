"""Tests for serial CRC-16 protocol framing, Wi-Fi ingestion, command piggybacking, and stale safe state."""

import json
import time

from agri_out.config import load_config
from agri_out.db import AgriDatabase
from agri_out.services.node_registry import NodeRegistry, crc16_ccitt, parse_serial_frame


def test_serial_crc16_valid_and_corrupted(tmp_path):
    payload = {
        "station_id": "sub1",
        "seq": 7,
        "uptime_ms": 15400,
        "sensors": {"soil_moisture": {"value": 72.5, "unit": "%", "status": "ok", "simulated": False}},
    }
    raw_json = json.dumps(payload, separators=(",", ":"))
    crc = crc16_ccitt(raw_json.encode("utf-8"))
    frame = f"$AGRI|{raw_json}|{crc:04X}\n"

    parsed, err = parse_serial_frame(frame)
    assert err is None
    assert parsed is not None
    assert parsed["station_id"] == "sub1"
    assert parsed["sensors"]["soil_moisture"]["value"] == 72.5

    # Flip one character inside payload and confirm CRC rejects it
    bad_frame = frame.replace("72.5", "73.5")
    parsed_bad, err_bad = parse_serial_frame(bad_frame)
    assert parsed_bad is None
    assert err_bad is not None and err_bad.startswith("crc_mismatch")


def test_registry_piggybacks_servo_commands_and_detects_stale(tmp_path):
    cfg = load_config()
    cfg["mode"]["node_stale_timeout_sec"] = 5.0
    db = AgriDatabase(tmp_path / "test.db")
    reg = NodeRegistry(cfg, db)

    reg.queue_servo_command("sub1", "servo_1", "open", 90)
    cmds = reg.ingest_telemetry(
        {
            "station_id": "sub1",
            "seq": 1,
            "sensors": {"soil_moisture": {"value": 68.0, "unit": "%", "status": "ok", "simulated": False}},
        }
    )
    assert len(cmds) == 1
    assert cmds[0]["target"] == "servo_1"
    assert cmds[0]["angle"] == 90

    # Queue should be drained after delivery
    cmds_next = reg.ingest_telemetry({"station_id": "sub1", "seq": 2, "sensors": {}})
    assert cmds_next == []

    # Fresh check vs stale check
    now = time.time()
    snap_fresh = reg.get_snapshot(now=now + 1.0)
    assert snap_fresh["sub1"]["link_status"] == "online"
    assert snap_fresh["sub2"]["link_status"] == "offline"

    snap_stale = reg.get_snapshot(now=now + 10.0)
    assert snap_stale["sub1"]["link_status"] == "stale"

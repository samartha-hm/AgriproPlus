"""Lightweight AI Crop, Pest, Disease & Weed Vision Service (Pi 3B+ 1GB RAM safe)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import cv2
import httpx
import numpy as np


class AIVisionService:
    """
    Performs crop, pest-damage, disease-symptom, and weed-competition observation.
    Uses optional ONNX model if provided; otherwise uses a real zero-dependency
    OpenCV botanical HSV/LAB feature & contour analyzer suitable for RPi 3B+.
    """

    DISCLAIMER = (
        "AI observation is decision support only and not a confirmed agricultural diagnosis. "
        "Please verify symptoms in the field or consult an agricultural expert."
    )

    def __init__(self, cfg: dict[str, Any], db: Any) -> None:
        self.cfg = cfg
        self.db = db
        self.captures_dir = Path(cfg.get("server", {}).get("captures_dir", "data/captures"))
        self.captures_dir.mkdir(parents=True, exist_ok=True)
        ai_cfg = cfg.get("main_station", {}).get("ai", {})
        self.model_path = Path(ai_cfg.get("model_path", "models/agri_classifier.onnx"))
        self._onnx_session = None
        self._onnx_labels: list[str] = []
        self._latest_images: dict[str, str] = {}
        self._try_load_onnx()

    def _try_load_onnx(self) -> None:
        if not self.model_path.exists():
            return
        try:
            import onnxruntime as ort  # type: ignore

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2  # Keep RAM & CPU balanced on RPi 3B+
            self._onnx_session = ort.InferenceSession(str(self.model_path), sess_options=opts)
            labels_path = self.model_path.with_suffix(".labels.json")
            if labels_path.exists():
                self._onnx_labels = json.loads(labels_path.read_text(encoding="utf-8"))
        except Exception:
            self._onnx_session = None

    def save_latest_frame(self, station_id: str, image_bytes: bytes) -> Path:
        """Save latest incoming camera JPEG (e.g. from ESP32-CAM Sub Station 3)."""
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Invalid image bytes")

        latest_path = self.captures_dir / f"latest_{station_id}.jpg"
        cv2.imwrite(str(latest_path), img, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        self._latest_images[station_id] = str(latest_path)
        return latest_path

    def fetch_from_esp32cam(self, station_ip: str) -> bytes:
        """Pull on-demand JPEG snapshot from ESP32-CAM /capture endpoint."""
        url = f"http://{station_ip}/capture"
        with httpx.Client(timeout=4.0) as client:
            resp = client.get(url)
            resp.raise_for_status()
            return resp.content

    def generate_demo_leaf_image(self, scenario: str = "healthy") -> bytes:
        """Generate a clean synthetic leaf/crop test image for bench & exhibition demos."""
        # Realistic dark neutral/earthy soil background (not green!)
        img = np.full((360, 480, 3), (42, 46, 52), dtype=np.uint8)
        rng = np.random.default_rng(42)
        noise = rng.integers(-8, 8, size=img.shape, dtype=np.int16)
        img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)

        # Draw tomato/crop leaf silhouette
        cv2.ellipse(img, (240, 185), (125, 80), -12, 0, 360, (42, 148, 48), -1)
        cv2.line(img, (125, 205), (355, 165), (65, 178, 65), 3)

        mode = scenario.lower().strip()
        if mode == "pest":
            for cx, cy, r in ((195, 165, 14), (245, 205, 18), (285, 175, 12), (215, 210, 10)):
                cv2.circle(img, (cx, cy), r, (28, 42, 95), -1)
                cv2.circle(img, (cx, cy), r + 3, (35, 95, 130), 2)
        elif mode == "disease":
            cv2.ellipse(img, (215, 175), (42, 24), 10, 0, 360, (35, 165, 195), -1)
            cv2.ellipse(img, (275, 195), (30, 18), -15, 0, 360, (40, 140, 175), -1)
            cv2.circle(img, (220, 178), 11, (25, 35, 78), -1)
        elif mode == "weed":
            # Scattered invasive weed tufts around field corners outside central crop leaf
            for cx, cy in ((55, 55), (420, 50), (60, 305), (415, 310), (110, 315), (370, 55)):
                cv2.line(img, (cx, cy + 25), (cx - 12, cy - 22), (52, 175, 78), 4)
                cv2.line(img, (cx, cy + 25), (cx + 14, cy - 18), (58, 182, 82), 4)
                cv2.line(img, (cx, cy + 25), (cx + 2, cy - 28), (48, 165, 72), 3)
        elif mode == "mildew":
            # Powdery white/ashy mildew colonies on the upper leaf surface
            for cx, cy, rx, ry in ((200, 172, 26, 15), (265, 195, 22, 14), (242, 160, 18, 11)):
                cv2.ellipse(img, (cx, cy), (rx + 3, ry + 3), 8, 0, 360, (165, 178, 172), -1)
                cv2.ellipse(img, (cx, cy), (rx, ry), 8, 0, 360, (208, 214, 218), -1)

        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        if not ok:
            raise RuntimeError("Failed to encode demo image")
        return bytes(buf)

    def analyze_image(
        self,
        image_bytes: bytes,
        station_id: str = "sub3",
        crop: str = "Tomato",
    ) -> dict[str, Any]:
        """Analyze crop image for possible pest damage, disease spots, chlorosis, or weeds."""
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Unable to decode image")

        # Resize to max width 640 for predictable low RAM on RPi 3B+
        h, w = img.shape[:2]
        if w > 640:
            scale = 640.0 / w
            img = cv2.resize(img, (640, int(h * scale)), interpolation=cv2.INTER_AREA)

        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        total_px = float(img.shape[0] * img.shape[1])

        # Masks: Healthy green foliage, Yellowing/chlorosis, Brown/necrotic lesions, Powdery mildew
        green_mask = cv2.inRange(hsv, np.array([35, 45, 40]), np.array([88, 255, 255]))
        yellow_raw = cv2.inRange(hsv, np.array([18, 65, 65]), np.array([34, 255, 255]))
        brown_low = cv2.inRange(hsv, np.array([0, 75, 30]), np.array([17, 255, 165]))
        brown_high = cv2.inRange(hsv, np.array([168, 75, 30]), np.array([180, 255, 165]))
        brown_raw = cv2.bitwise_or(brown_low, brown_high)

        # Powdery mildew / fungal white ash: high L* lightness, low saturation inside canopy
        lab_l = lab[:, :, 0]
        hsv_s = hsv[:, :, 1]
        mildew_raw = (((lab_l >= 165) & (hsv_s <= 68)).astype(np.uint8)) * 255

        # Fill exterior contours of green foliage so interior lesions/mildew are covered
        # without expanding outward into background soil.
        canopy_region = np.zeros_like(green_mask)
        leaf_cnts, _ = cv2.findContours(green_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(canopy_region, leaf_cnts, -1, 255, thickness=cv2.FILLED)
        yellow_mask = cv2.bitwise_and(yellow_raw, canopy_region)
        brown_mask = cv2.bitwise_and(brown_raw, canopy_region)
        mildew_mask = cv2.bitwise_and(mildew_raw, canopy_region)

        # Excess green vegetation segmentation for weed-patch cluster analysis
        b, g, r = cv2.split(img.astype(np.float32))
        exg = 2.0 * g - r - b
        veg_mask = cv2.bitwise_and((exg > 25.0).astype(np.uint8) * 255, green_mask)

        # Leaf texture crispness metric via Laplacian variance inside canopy
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        lap = cv2.Laplacian(gray, cv2.CV_64F)
        canopy_px_mask = canopy_region > 0
        texture_sharpness = float(np.var(lap[canopy_px_mask])) if np.any(canopy_px_mask) else float(np.var(lap))

        # Count distinct vegetation clusters (multiple dispersed patches suggest weeds)
        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(veg_mask)
        significant_patches = sum(
            1 for idx in range(1, num_labels) if stats[idx, cv2.CC_STAT_AREA] > 120
        )

        # Find lesion/mildew contours for visual annotation
        symptom_mask = cv2.bitwise_or(cv2.bitwise_or(yellow_mask, brown_mask), mildew_mask)
        kernel = np.ones((3, 3), np.uint8)
        symptom_mask = cv2.morphologyEx(symptom_mask, cv2.MORPH_OPEN, kernel)
        contours, _ = cv2.findContours(symptom_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        lesion_boxes = []
        annotated = img.copy()
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < 65:
                continue
            x, y, bw, bh = cv2.boundingRect(cnt)
            lesion_boxes.append({"x": int(x), "y": int(y), "w": int(bw), "h": int(bh), "area": int(area)})
            cv2.rectangle(annotated, (x, y), (x + bw, y + bh), (0, 165, 255), 2)

        green_px = float(np.count_nonzero(green_mask))
        yellow_px = float(np.count_nonzero(yellow_mask))
        brown_px = float(np.count_nonzero(brown_mask))
        mildew_px = float(np.count_nonzero(mildew_mask))
        foliage_px = max(1.0, green_px + yellow_px + brown_px + mildew_px)

        green_pct = (green_px / total_px) * 100.0
        yellow_pct = (yellow_px / total_px) * 100.0
        brown_pct = (brown_px / total_px) * 100.0
        mildew_pct = (mildew_px / total_px) * 100.0
        yellow_foliage_pct = (yellow_px / foliage_px) * 100.0
        brown_foliage_pct = (brown_px / foliage_px) * 100.0
        mildew_foliage_pct = (mildew_px / foliage_px) * 100.0
        affected_area_pct = min(100.0, yellow_foliage_pct + brown_foliage_pct + mildew_foliage_pct)
        veg_pct = (np.count_nonzero(veg_mask) / total_px) * 100.0

        health_score = round(
            max(
                5.0,
                min(
                    100.0,
                    100.0
                    - brown_foliage_pct * 2.8
                    - yellow_foliage_pct * 1.9
                    - mildew_foliage_pct * 2.2
                    - max(0, significant_patches - 4) * 3.5,
                ),
            ),
            1,
        )

        # Optional ONNX inference fusion if user deploys a trained model
        onnx_pred = self._run_onnx_if_available(img)

        # Observation decision logic (ratios measured relative to foliage area for camera distance invariance)
        advisory = "Continue routine irrigation and monitoring."
        if onnx_pred:
            category = onnx_pred["category"]
            observation = onnx_pred["observation"]
            confidence = onnx_pred["confidence"]
            severity = onnx_pred["severity"]
            advisory = f"Verify ONNX prediction ({onnx_pred['observation']}) visually and consult agronomy advisor."
        elif mildew_foliage_pct >= 4.0 and len(lesion_boxes) >= 2:
            category = "mildew_symptom"
            observation = f"Possible powdery mildew / white fungal patches on {crop} ({mildew_foliage_pct:.1f}% canopy area)."
            confidence = min(0.91, 0.57 + mildew_foliage_pct * 0.014)
            severity = "warning"
            advisory = "Check Tank 8 (Fungicide advisory), reduce excess overhead humidity, and inspect leaf undersides."
        elif brown_foliage_pct >= 3.5 and len(lesion_boxes) >= 2 and yellow_foliage_pct < 8.0:
            category = "pest_damage"
            observation = f"Possible pest-bite or necrotic spotting detected on {crop} foliage ({len(lesion_boxes)} regions)."
            confidence = min(0.92, 0.58 + brown_foliage_pct * 0.015)
            severity = "warning"
            advisory = "Check Tank 7 (Insecticide advisory) and inspect stem/undersides before manual treatment."
        elif yellow_foliage_pct >= 6.0 or (yellow_foliage_pct >= 3.5 and brown_foliage_pct >= 2.5):
            category = "disease_symptom"
            observation = f"Possible chlorosis / early leaf blight symptom on {crop} ({yellow_foliage_pct:.1f}% leaf yellowing)."
            confidence = min(0.90, 0.56 + (yellow_foliage_pct + brown_foliage_pct) * 0.012)
            severity = "warning"
            advisory = "Check soil Nitrogen (Tank 3) and Tank 8 (Fungicide advisory); avoid over-watering."
        elif significant_patches >= 5 and veg_pct > 12.0:
            category = "weed_competition"
            observation = f"Possible weed competition detected ({significant_patches} scattered vegetation clusters)."
            confidence = min(0.86, 0.55 + significant_patches * 0.035)
            severity = "info"
            advisory = "Inspect inter-row weeds and check Tank 6 (Herbicide advisory)."
        elif green_pct >= 10.0 or veg_pct >= 10.0:
            category = "healthy"
            observation = f"{crop} canopy appears predominantly healthy (Health Score {health_score:.0f}/100, {green_pct:.1f}% green coverage)."
            confidence = min(0.94, 0.68 + green_pct * 0.005)
            severity = "normal"
            advisory = "No pest, chlorosis, or mildew stress detected; keep scheduled irrigation active."
        else:
            category = "low_vegetation"
            observation = "Low foliage coverage in frame — adjust camera framing or lighting and re-capture."
            confidence = 0.52
            severity = "info"
            health_score = 50.0
            advisory = "Center the crop leaf 20-35 cm under diffuse light and re-scan."

        # Draw footer banner on annotated image
        cv2.rectangle(annotated, (0, annotated.shape[0] - 32), (annotated.shape[1], annotated.shape[0]), (12, 18, 24), -1)
        cv2.putText(
            annotated,
            f"{category.upper()} ({confidence*100:.0f}%) - {crop}",
            (10, annotated.shape[0] - 10),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

        stamp = int(time.time() * 1000)
        orig_name = f"{station_id}_{stamp}_orig.jpg"
        anno_name = f"{station_id}_{stamp}_anno.jpg"
        orig_path = self.captures_dir / orig_name
        anno_path = self.captures_dir / anno_name
        cv2.imwrite(str(orig_path), img, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        cv2.imwrite(str(anno_path), annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        self._prune_old_captures(max_files=60)

        details = {
            "green_pct": round(green_pct, 2),
            "yellow_pct": round(yellow_pct, 2),
            "brown_pct": round(brown_pct, 2),
            "mildew_pct": round(mildew_pct, 2),
            "affected_area_pct": round(affected_area_pct, 2),
            "health_score": health_score,
            "texture_sharpness": round(texture_sharpness, 1),
            "advisory": advisory,
            "vegetation_clusters": significant_patches,
            "lesion_regions": lesion_boxes[:12],
            "engine": "onnx+opencv_v2" if onnx_pred else "opencv_botanical_v2",
            "disclaimer": self.DISCLAIMER,
        }

        obs_id = self.db.record_ai_observation(
            station_id=station_id,
            crop=crop,
            observation=observation,
            category=category,
            confidence=round(float(confidence), 3),
            severity=severity,
            image_path=f"/captures/{orig_name}",
            annotated_path=f"/captures/{anno_name}",
            details=details,
        )

        if severity in ("warning", "critical"):
            self.db.add_alert(severity, station_id, f"AI_{category.upper()}", observation)

        return {
            "id": obs_id,
            "ts": time.time(),
            "station_id": station_id,
            "crop": crop,
            "category": category,
            "observation": observation,
            "confidence": round(float(confidence), 3),
            "severity": severity,
            "health_score": health_score,
            "advisory": advisory,
            "image_url": f"/captures/{orig_name}",
            "annotated_url": f"/captures/{anno_name}",
            "details": details,
        }

    def _prune_old_captures(self, max_files: int = 60) -> None:
        """Bound capture cache size on Raspberry Pi SD card without deleting latest_* snapshots."""
        try:
            dated = sorted(
                (p for p in self.captures_dir.glob("*_*.jpg") if not p.name.startswith("latest_")),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old in dated[max_files:]:
                old.unlink(missing_ok=True)
        except Exception:
            pass

    def _run_onnx_if_available(self, img_bgr: np.ndarray) -> dict[str, Any] | None:
        if self._onnx_session is None:
            return None
        try:
            inp = self._onnx_session.get_inputs()[0]
            shape = inp.shape
            target_h = int(shape[2]) if len(shape) == 4 and isinstance(shape[2], int) else 224
            target_w = int(shape[3]) if len(shape) == 4 and isinstance(shape[3], int) else 224
            rgb = cv2.cvtColor(cv2.resize(img_bgr, (target_w, target_h)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
            tensor = np.transpose(rgb, (2, 0, 1))[None, ...]
            outputs = self._onnx_session.run(None, {inp.name: tensor})[0][0]
            probs = np.exp(outputs - np.max(outputs))
            probs = probs / np.sum(probs)
            best_idx = int(np.argmax(probs))
            conf = float(probs[best_idx])
            label = self._onnx_labels[best_idx] if best_idx < len(self._onnx_labels) else f"class_{best_idx}"
            is_healthy = "healthy" in label.lower()
            return {
                "category": "healthy" if is_healthy else "disease_symptom",
                "observation": f"ONNX observation: {label}",
                "confidence": conf,
                "severity": "normal" if is_healthy else "warning",
            }
        except Exception:
            return None

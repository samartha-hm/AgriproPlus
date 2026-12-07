"""Voice Assistant (ISD1820 GPIO playback + Multi-language offline query engine)."""

from __future__ import annotations

import shutil
import subprocess
import threading
from typing import Any

from agri_out.hal.base import MainStationHAL


class VoiceService:
    """
    Combines physical ISD1820 Voice Record/Playback module on Raspberry Pi 3B+
    with an interactive multi-language query engine (English, Hindi, Kannada)
    covering all AgriproPlus voice commands from Report Section 15.
    """

    SUPPORTED_LANGUAGES = ("en", "hi", "kn")

    def __init__(self, hal: MainStationHAL, db: Any) -> None:
        self.hal = hal
        self.db = db
        self._tts_lock = threading.Lock()
        self._tts_cmd = self._detect_tts()

    @staticmethod
    def _detect_tts() -> str | None:
        for exe in ("espeak-ng", "espeak", "piper"):
            if shutil.which(exe):
                return exe
        try:
            import importlib.util

            if importlib.util.find_spec("pyttsx3") is not None:
                return "pyttsx3"
        except Exception:
            pass
        return None

    def trigger_hardware_alert(self, reason: str = "") -> dict[str, Any]:
        """Trigger ISD1820 PLAYE GPIO pin on Main Station."""
        ok = self.hal.trigger_isd1820_play("edge")
        self.db.log_actuator("system", "isd1820", "play", reason or "alert_clip")
        return {"ok": ok, "module": "isd1820", "reason": reason}

    def record_isd1820_clip(self, duration_sec: float = 5.0) -> dict[str, Any]:
        """Pulse ISD1820 REC pin to store a custom farmer alert message."""
        ok = self.hal.trigger_isd1820_record(duration_sec)
        self.db.log_actuator("user", "isd1820", "record", f"{duration_sec}s")
        return {"ok": ok, "module": "isd1820", "duration_sec": duration_sec}

    def speak_local(self, text: str, lang: str = "en") -> bool:
        """Speak response asynchronously via local Pi audio (espeak-ng / pyttsx3) if available."""
        if not self._tts_cmd:
            return False

        def _run() -> None:
            with self._tts_lock:
                try:
                    if self._tts_cmd in ("espeak-ng", "espeak"):
                        voice_flag = {"en": "en", "hi": "hi", "kn": "kn"}.get(lang, "en")
                        subprocess.run([self._tts_cmd, "-v", voice_flag, text], check=False, timeout=15)
                    elif self._tts_cmd == "pyttsx3":
                        import pyttsx3  # type: ignore

                        engine = pyttsx3.init()
                        engine.say(text)
                        engine.runAndWait()
                except Exception:
                    pass

        threading.Thread(target=_run, daemon=True).start()
        return True

    def answer_query(self, query: str, state: dict[str, Any], lang: str = "en", speak: bool = False) -> dict[str, Any]:
        """Resolve natural-language farmer query against live state."""
        q = query.strip().lower()
        lang = lang if lang in self.SUPPORTED_LANGUAGES else "en"
        stations = state.get("stations", {})
        tanks = state.get("tanks", [])
        pumps = state.get("pumps", {})
        alerts = state.get("alerts", [])
        servos = state.get("servos", {})

        s1 = stations.get("sub1", {}).get("sensors", {})
        s2 = stations.get("sub2", {}).get("sensors", {})
        s3 = stations.get("sub3", {}).get("sensors", {})

        intent = "summary"
        reply = ""

        if any(k in q for k in ("moisture", "soil", "wet", "dry", "नमी", "ತೇವಾಂಶ")):
            intent = "soil_moisture"
            m1 = s1.get("soil_moisture", {}).get("value", 0)
            m2 = s2.get("soil_moisture", {}).get("value", 0)
            m3 = s3.get("soil_moisture", {}).get("value", 0)
            if lang == "hi":
                reply = f"धान में मिट्टी की नमी {m1}%, मक्का में {m2}%, और टमाटर में {m3}% है।"
            elif lang == "kn":
                reply = f"ಭತ್ತದಲ್ಲಿ ಮಣ್ಣಿನ ತೇವಾಂಶ {m1}%, ಮೆಕ್ಕೆಜೋಳದಲ್ಲಿ {m2}%, ಮತ್ತು ಟೊಮೆಟೊದಲ್ಲಿ {m3}% ಇದೆ."
            else:
                reply = f"Current soil moisture is Paddy {m1}%, Maize {m2}%, and Tomato {m3}%."

        elif any(k in q for k in ("tank", "water level", "टैंक", "पानी", "ಟ್ಯಾಂಕ್", "ನೀರು")):
            intent = "tank_level"
            t1 = next((t for t in tanks if t["id"] == 1), {"level_pct": 0, "state": "unknown"})
            t2 = next((t for t in tanks if t["id"] == 2), {"level_pct": 0, "state": "unknown"})
            wl = s1.get("water_level", {}).get("value", 0)
            if lang == "hi":
                reply = f"मुख्य पानी टैंक {t1['level_pct']}% ({t1['state']}), रीसायकल टैंक {t2['level_pct']}%, और धान का जल स्तर {wl} सेंटीमीटर है।"
            elif lang == "kn":
                reply = f"ಮುಖ್ಯ ನೀರಿನ ಟ್ಯಾಂಕ್ {t1['level_pct']}% ({t1['state']}), ಮರುಬಳಕೆ ಟ್ಯಾಂಕ್ {t2['level_pct']}%, ಮತ್ತು ಭತ್ತದ ನೀರಿನ ಮಟ್ಟ {wl} ಸೆಂ.ಮೀ ಇದೆ."
            else:
                reply = (
                    f"Main Water Tank is at {t1['level_pct']}% ({t1['state']}), "
                    f"Recycle Tank is at {t2['level_pct']}%, and Paddy field water level is {wl} cm."
                )

        elif any(k in q for k in ("recycle", "pump", "पंप", "ಪಂಪ್")):
            intent = "pump_status"
            irr = "operating" if pumps.get("irrigation_pump") else "stopped"
            rec = "operating" if pumps.get("recycle_pump") else "stopped"
            if lang == "hi":
                reply = f"सिंचाई पंप { 'चालू' if irr=='operating' else 'बंद' } है और रीसायकल पंप { 'चालू' if rec=='operating' else 'बंद' } है।"
            elif lang == "kn":
                reply = f"ನೀರಾವರಿ ಪಂಪ್ {'ಚಾಲನೆಯಲ್ಲಿದೆ' if irr=='operating' else 'ನಿಲ್ಲಿಸಲಾಗಿದೆ'} ಮತ್ತು ಮರುಬಳಕೆ ಪಂಪ್ {'ಚಾಲನೆಯಲ್ಲಿದೆ' if rec=='operating' else 'ನಿಲ್ಲಿಸಲಾಗಿದೆ'}."
            else:
                reply = f"The irrigation pump is currently {irr}, and the recycle pump is {rec}."

        elif any(k in q for k in ("temp", "humidity", "weather", "तापमान", "उष्णांश", "ತಾಪಮಾನ")):
            intent = "temperature"
            temp = s2.get("air_temp", {}).get("value", 0)
            hum = s2.get("humidity", {}).get("value", 0)
            if lang == "hi":
                reply = f"वर्तमान तापमान {temp} डिग्री सेल्सियस और हवा में नमी {hum}% है।"
            elif lang == "kn":
                reply = f"ಪ್ರಸ್ತುತ ತಾಪಮಾನ {temp} ಡಿಗ್ರಿ ಸೆಲ್ಸಿಯಸ್ ಮತ್ತು ತೇವಾಂಶ {hum}% ಇದೆ."
            else:
                reply = f"Current air temperature at Sub Station 2 is {temp} degrees Celsius with {hum}% humidity."

        elif any(k in q for k in ("ph", "acid", "alkaline", "पीएच")):
            intent = "soil_ph"
            ph = s1.get("ph", {}).get("value", 6.5)
            ph_cls = stations.get("sub1", {}).get("ph_classification", "neutral")
            if lang == "hi":
                reply = f"धान के खेत की मिट्टी का पीएच {ph} ({ph_cls}) है।"
            elif lang == "kn":
                reply = f"ಭತ್ತದ ಗದ್ದೆಯ ಮಣ್ಣಿನ ಪಿಎಚ್ {ph} ({ph_cls}) ಆಗಿದೆ."
            else:
                reply = f"Current Paddy plot soil pH is {ph}, classified as {ph_cls}."

        elif any(k in q for k in ("npk", "nutrient", "nitrogen", "phosphorus", "potassium", "खाद", "ಪೋಷಕಾಂಶ")):
            intent = "npk"
            n = s1.get("nitrogen", {}).get("value", 0)
            p = s1.get("phosphorus", {}).get("value", 0)
            k = s1.get("potassium", {}).get("value", 0)
            reply = f"Paddy plot NPK readings (simulated) are Nitrogen {n}, Phosphorus {p}, and Potassium {k} mg/kg."

        elif any(k in q for k in ("alert", "warning", "fault", "अलर्ट", "ಎಚ್ಚರಿಕೆ")):
            intent = "alerts"
            active = [a for a in alerts if not a.get("acknowledged")]
            if not active:
                reply = (
                    "कोई सक्रिय अलर्ट नहीं है।" if lang == "hi"
                    else "ಯಾವುದೇ ಸಕ್ರಿಯ ಎಚ್ಚರಿಕೆಗಳಿಲ್ಲ." if lang == "kn"
                    else "There are no active unacknowledged alerts."
                )
            else:
                top = active[0]["message"]
                reply = f"There are {len(active)} active alerts. Latest: {top}"

        elif any(k in q for k in ("gate", "canal", "servo", "drain", "नहर", "ಕಾಲುವೆ")):
            intent = "gates"
            g1 = servos.get("servo_1", {}).get("state", "closed")
            g2 = servos.get("servo_2", {}).get("state", "closed")
            reply = f"Canal 1 Gate (Servo 1) is {g1}, and Canal 2 Gate (Servo 2) is {g2}."

        else:
            m1 = s1.get("soil_moisture", {}).get("value", 0)
            temp = s2.get("air_temp", {}).get("value", 0)
            active_cnt = sum(1 for a in alerts if not a.get("acknowledged"))
            reply = (
                f"Farm summary: Paddy moisture {m1}%, air temperature {temp} C, "
                f"and {active_cnt} active alert(s). Ask about soil moisture, tank levels, pH, recycle pump, or alerts."
            )

        spoken_locally = self.speak_local(reply, lang=lang) if speak else False
        return {
            "query": query,
            "intent": intent,
            "language": lang,
            "reply": reply,
            "spoken_locally": spoken_locally,
            "tts_backend": self._tts_cmd or "browser_speech_synthesis",
        }

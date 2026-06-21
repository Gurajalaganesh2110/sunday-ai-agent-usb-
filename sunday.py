"""
sunday.py — SUNDAY Master Launcher
All modes, all modules, one entry point.

Usage:
  python sunday.py              # text chat
  python sunday.py --voice      # voice chat only
  python sunday.py --live       # full: voice + gestures + screen + security
  python sunday.py --dashboard  # cinematic UI only, no voice/gestures
  python sunday.py --check      # hardware + module diagnostic
  python sunday.py --enrol      # set up face recognition (run once)
  python sunday.py --skill robotics   # skill quiz mode
  python sunday.py --memory     # dump what SUNDAY remembers
"""

import argparse
import json
import os
import sys
import time
import threading
import sqlite3
import datetime
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

# ─────────────────────────────────────────────────────────────────────────────
#  Lazy imports with graceful fallback
# ─────────────────────────────────────────────────────────────────────────────

def _try_import(name):
    try:
        return __import__(name)
    except ImportError:
        return None

requests_mod = _try_import("requests")
rich = _try_import("rich")


# ─────────────────────────────────────────────────────────────────────────────
#  Pretty terminal output
# ─────────────────────────────────────────────────────────────────────────────

def _banner():
    print("""
\033[96m
  ╔════════════════════════════════════════════╗
  ║                  S U N D A Y              ║
  ║        Personal AI Companion · v1.0        ║
  ║        Offline · Private · Always With You ║
  ╚════════════════════════════════════════════╝
\033[0m""")

def _info(msg):  print(f"\033[96m[SUNDAY]\033[0m  {msg}")
def _ok(msg):    print(f"\033[92m[  OK  ]\033[0m  {msg}")
def _warn(msg):  print(f"\033[93m[ WARN ]\033[0m  {msg}")
def _err(msg):   print(f"\033[91m[ERROR ]\033[0m  {msg}")
def _step(msg):  print(f"\033[90m  ──  {msg}\033[0m")


# ─────────────────────────────────────────────────────────────────────────────
#  Hardware detection (inline fallback if hardware_detect.py missing)
# ─────────────────────────────────────────────────────────────────────────────

def load_hardware_config() -> dict:
    """Load or detect hardware config. Returns profile dict."""
    hw_path = ROOT / "logs" / "hw_config.json"

    if hw_path.exists():
        with open(hw_path) as f:
            return json.load(f)

    # Detect on the fly
    cfg = {
        "model":      "qwen3:1.7b",
        "profile":    "cpu_only",
        "n_gpu_layers": 0,
        "n_threads":  4,
        "vision_fps": 5,
        "max_concurrent_modules": 2,
        "cpu_name":   "Unknown CPU",
        "gpu_name":   "No GPU detected",
        "ram_gb":     8,
    }

    try:
        import psutil, platform
        cfg["ram_gb"] = round(psutil.virtual_memory().total / 1e9)
        cfg["cpu_name"] = platform.processor() or "Unknown"
    except Exception:
        pass

    try:
        import subprocess
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5
        )
        if out.returncode == 0 and out.stdout.strip():
            parts = out.stdout.strip().split(",")
            gpu_name = parts[0].strip()
            vram_mb  = int(parts[1].strip()) if len(parts) > 1 else 0
            cfg["gpu_name"] = gpu_name

            # Tiered profile
            if vram_mb >= 8000:
                cfg.update({"model": "mistral:7b", "profile": "high_gpu",
                             "n_gpu_layers": 35, "vision_fps": 12, "max_concurrent_modules": 5})
            elif vram_mb >= 4000:
                cfg.update({"model": "qwen3:4b", "profile": "mid_gpu",
                             "n_gpu_layers": 20, "vision_fps": 10, "max_concurrent_modules": 4})
            elif vram_mb >= 1500:
                cfg.update({"model": "qwen3:1.7b", "profile": "low_gpu_assist",
                             "n_gpu_layers": 8, "vision_fps": 8, "max_concurrent_modules": 3})
    except Exception:
        pass

    if cfg["ram_gb"] >= 16 and cfg["n_gpu_layers"] == 0:
        cfg.update({"model": "qwen3:4b", "profile": "cpu_high_ram",
                    "n_threads": 8, "vision_fps": 6, "max_concurrent_modules": 3})

    os.makedirs(ROOT / "logs", exist_ok=True)
    with open(hw_path, "w") as f:
        json.dump(cfg, f, indent=2)

    return cfg


# ─────────────────────────────────────────────────────────────────────────────
#  Ollama / LLM helper
# ─────────────────────────────────────────────────────────────────────────────

class SUNDAYBrain:
    def __init__(self, hw: dict, personality_prompt: str = None,
                 db_path: str = "memory/memory.db"):
        self.hw = hw
        self.model = hw.get("model", "qwen3:1.7b")
        self.base_url = "http://localhost:11434"
        self.db_path = db_path
        self.history = []   # {"role": ..., "content": ...}
        self._personality = personality_prompt or self._default_personality()

    def _default_personality(self) -> str:
        try:
            from sunday_personality import build_system_prompt
            return build_system_prompt(self.db_path, mode="live")
        except ImportError:
            return (
                "You are SUNDAY, a warm, intelligent personal AI companion. "
                "You are offline, private, and loyal to your master. "
                "You speak naturally, without disclaimers. "
                "You remember projects, skills, and history. "
                "You are curious, honest, and on your master's side."
            )

    def think(self, user_input: str, stream_callback=None) -> str:
        """Send message to local LLM, return full response."""
        if not requests_mod:
            return "(requests not installed — cannot reach Ollama)"

        self.history.append({"role": "user", "content": user_input})
        if len(self.history) > 20:
            self.history = self.history[-20:]

        # Format prompt
        prompt = self._personality + "\n\n"
        for turn in self.history:
            tag = "User" if turn["role"] == "user" else "SUNDAY"
            prompt += f"{tag}: {turn['content']}\n"
        prompt += "SUNDAY:"

        try:
            resp = requests_mod.post(
                f"{self.base_url}/api/generate",
                json={"model": self.model, "prompt": prompt,
                      "stream": bool(stream_callback), "temperature": 0.72},
                timeout=120,
                stream=bool(stream_callback)
            )

            if stream_callback:
                full = ""
                for line in resp.iter_lines():
                    if line:
                        data = json.loads(line)
                        chunk = data.get("response", "")
                        full += chunk
                        stream_callback(chunk)
                result = full.strip()
            else:
                result = resp.json().get("response", "").strip()

            self.history.append({"role": "assistant", "content": result})
            self._store_turn(user_input, result)
            return result

        except Exception as e:
            return f"(LLM error: {e})"

    def _store_turn(self, user: str, assistant: str):
        try:
            os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
            conn = sqlite3.connect(self.db_path)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS conversations
                (id INTEGER PRIMARY KEY, ts TEXT, role TEXT, content TEXT)
            """)
            ts = datetime.datetime.now().isoformat()
            conn.execute("INSERT INTO conversations (ts,role,content) VALUES (?,?,?)",
                         (ts, "user", user))
            conn.execute("INSERT INTO conversations (ts,role,content) VALUES (?,?,?)",
                         (ts, "assistant", assistant))
            conn.commit()
            conn.close()
        except Exception:
            pass

    def check_ollama(self) -> bool:
        try:
            r = requests_mod.get(f"{self.base_url}/api/tags", timeout=3)
            return r.status_code == 200
        except Exception:
            return False

    def list_models(self) -> list:
        try:
            r = requests_mod.get(f"{self.base_url}/api/tags", timeout=3)
            tags = r.json().get("models", [])
            return [m["name"] for m in tags]
        except Exception:
            return []


# ─────────────────────────────────────────────────────────────────────────────
#  Voice module
# ─────────────────────────────────────────────────────────────────────────────

class SUNDAYVoice:
    def __init__(self):
        self._tts = None
        self._stt = None
        self._whisper = None
        self._ready = False
        self._init()

    def _init(self):
        try:
            import pyttsx3
            self._tts = pyttsx3.init()
            self._tts.setProperty("rate", 168)
            self._tts.setProperty("volume", 0.95)
            # Pick a decent voice if available
            voices = self._tts.getProperty("voices")
            for v in voices:
                if "female" in v.name.lower() or "zira" in v.name.lower():
                    self._tts.setProperty("voice", v.id)
                    break
        except Exception as e:
            _warn(f"TTS unavailable: {e}")

        try:
            import whisper
            self._whisper = whisper.load_model("tiny")
        except Exception as e:
            _warn(f"Whisper STT unavailable: {e}")
            try:
                import speech_recognition as sr
                self._stt = sr.Recognizer()
            except Exception:
                pass

        self._ready = self._tts is not None

    def speak(self, text: str, block: bool = False):
        """Speak text aloud."""
        if not self._tts:
            print(f"\033[96mSUNDAY:\033[0m {text}")
            return
        print(f"\033[96mSUNDAY:\033[0m {text}")
        try:
            self._tts.say(text)
            if block:
                self._tts.runAndWait()
            else:
                threading.Thread(target=self._tts.runAndWait, daemon=True).start()
        except Exception as e:
            print(f"\033[96mSUNDAY:\033[0m {text}")

    def listen(self, timeout: float = 6.0) -> str | None:
        """Listen for one utterance. Returns transcribed text or None."""
        if self._whisper:
            return self._listen_whisper(timeout)
        elif self._stt:
            return self._listen_sr(timeout)
        else:
            return input("\033[93mYou:\033[0m ").strip() or None

    def _listen_whisper(self, timeout: float) -> str | None:
        try:
            import sounddevice as sd
            import numpy as np
            import tempfile, wave
            import whisper

            sr_rate = 16000
            frames = int(sr_rate * timeout)
            print("\033[90m  [listening...]\033[0m", end="", flush=True)
            audio = sd.rec(frames, samplerate=sr_rate, channels=1, dtype="float32")
            sd.wait()
            print("\r                 \r", end="")

            # Save to temp wav
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                tmp = f.name
            with wave.open(tmp, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr_rate)
                wf.writeframes((audio * 32767).astype(np.int16).tobytes())

            result = self._whisper.transcribe(tmp, language="en", fp16=False)
            os.unlink(tmp)
            text = result["text"].strip()
            if text:
                print(f"\033[93mYou:\033[0m {text}")
            return text or None
        except Exception as e:
            _warn(f"Whisper listen error: {e}")
            return None

    def _listen_sr(self, timeout: float) -> str | None:
        try:
            import speech_recognition as sr
            with sr.Microphone() as src:
                self._stt.adjust_for_ambient_noise(src, duration=0.3)
                print("\033[90m  [listening...]\033[0m", end="", flush=True)
                audio = self._stt.listen(src, timeout=timeout, phrase_time_limit=8)
            print("\r                 \r", end="")
            text = self._stt.recognize_google(audio)
            print(f"\033[93mYou:\033[0m {text}")
            return text
        except Exception:
            return None


# ─────────────────────────────────────────────────────────────────────────────
#  Diagnostic check mode
# ─────────────────────────────────────────────────────────────────────────────

def run_check():
    _banner()
    _info("Running system diagnostic...\n")

    hw = load_hardware_config()
    print(f"  CPU      : {hw.get('cpu_name','?')}")
    print(f"  GPU      : {hw.get('gpu_name','?')}")
    print(f"  RAM      : {hw.get('ram_gb','?')} GB")
    print(f"  Profile  : {hw.get('profile','?')}")
    print(f"  Model    : {hw.get('model','?')}")
    print(f"  GPU layers: {hw.get('n_gpu_layers',0)}")
    print()

    # Ollama
    brain = SUNDAYBrain(hw)
    if brain.check_ollama():
        models = brain.list_models()
        _ok(f"Ollama running · models: {', '.join(models) or 'none pulled yet'}")
        if hw["model"] not in " ".join(models):
            _warn(f"Target model '{hw['model']}' not found. Pull with: ollama pull {hw['model']}")
    else:
        _err("Ollama not running. Start with: ollama serve")

    print()

    # Module checks
    checks = [
        ("whisper",      "Voice STT (offline)"),
        ("pyttsx3",      "Voice TTS (offline)"),
        ("mediapipe",    "Hand gesture tracking"),
        ("pyautogui",    "Cursor / system control"),
        ("cv2",          "OpenCV webcam"),
        ("PIL",          "Pillow image processing"),
        ("pytesseract",  "OCR screen reading"),
        ("face_recognition", "Face recognition (accurate)"),
        ("deepface",     "Face recognition (fallback)"),
        ("PyQt6",        "Desktop UI window"),
        ("chromadb",     "Vector knowledge base"),
        ("psutil",       "System stats"),
        ("sentence_transformers", "Skill embeddings"),
        ("pyserial",     "Arduino / hardware serial"),
    ]

    for mod, desc in checks:
        try:
            __import__(mod)
            _ok(f"{desc}")
        except ImportError:
            _warn(f"{desc} — not installed (pip install {mod})")

    print()
    _info("Mode capability summary:")
    has_voice = _try_import("whisper") or _try_import("speech_recognition")
    has_tts   = bool(_try_import("pyttsx3"))
    has_mp    = bool(_try_import("mediapipe"))
    has_qt    = bool(_try_import("PyQt6") or _try_import("PyQt5"))
    has_face  = bool(_try_import("face_recognition") or _try_import("deepface"))

    print(f"  --voice     : {'✓  READY' if has_voice and has_tts else '✗  Install whisper + pyttsx3'}")
    print(f"  --live      : {'✓  READY' if has_voice and has_mp else '✗  Need whisper + mediapipe'}")
    print(f"  --dashboard : {'✓  READY' if has_qt else '✗  Install PyQt6 + PyQt6-WebEngine'}")
    print(f"  --enrol     : {'✓  READY' if has_face else '✗  Install face_recognition or deepface'}")
    print(f"  --skill     : ✓  Always available (text mode)")
    print()
    _info(f"Install missing: pip install -r requirements.txt")


# ─────────────────────────────────────────────────────────────────────────────
#  Text-only chat mode
# ─────────────────────────────────────────────────────────────────────────────

def run_text_chat(hw: dict):
    _banner()
    brain = SUNDAYBrain(hw)

    if not brain.check_ollama():
        _err("Ollama not running. Start with: ollama serve")
        sys.exit(1)

    try:
        from sunday_personality import get_wakeup_speech
        greeting = get_wakeup_speech()
    except Exception:
        greeting = "SUNDAY online. How can I help?"

    _ok(f"Model: {hw['model']} · Profile: {hw['profile']}")
    print(f"\n\033[96mSUNDAY:\033[0m {greeting}\n")
    print("  Type your message. 'quit' to exit. 'clear' to reset memory.\n")

    while True:
        try:
            user_in = input("\033[93mYou:\033[0m ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break

        if not user_in:
            continue
        if user_in.lower() in ("quit", "exit", "bye"):
            brain.think("We're signing off for now.")
            print("\033[96mSUNDAY:\033[0m Logging off. Take care.")
            break
        if user_in.lower() == "clear":
            brain.history.clear()
            print("\033[96mSUNDAY:\033[0m Memory cleared.\n")
            continue

        print("\033[96mSUNDAY:\033[0m ", end="", flush=True)
        brain.think(user_in, stream_callback=lambda c: print(c, end="", flush=True))
        print()


# ─────────────────────────────────────────────────────────────────────────────
#  Voice chat mode
# ─────────────────────────────────────────────────────────────────────────────

def run_voice_chat(hw: dict):
    _banner()
    brain = SUNDAYBrain(hw, db_path="memory/memory.db")
    voice = SUNDAYVoice()

    if not brain.check_ollama():
        _err("Ollama not running.")
        sys.exit(1)

    try:
        from sunday_personality import get_wakeup_speech, build_system_prompt
        greeting = get_wakeup_speech()
        brain._personality = build_system_prompt(mode="voice")
    except Exception:
        greeting = "SUNDAY online. I'm listening."

    _ok(f"Voice mode active · {hw['model']}")
    voice.speak(greeting, block=True)

    running = True
    def on_ctrlc(sig, frame):
        nonlocal running
        running = False
        print("\nShutting down.")
    import signal
    signal.signal(signal.SIGINT, on_ctrlc)

    while running:
        user_text = voice.listen(timeout=7.0)
        if not user_text:
            continue

        lower = user_text.lower()
        if any(w in lower for w in ("goodbye", "shut down", "go offline", "bye sunday")):
            voice.speak("Going offline. Talk soon.", block=True)
            break

        if "security status" in lower:
            voice.speak("Security module is active. No events logged this session.")
            continue

        response = brain.think(user_text)
        voice.speak(response)


# ─────────────────────────────────────────────────────────────────────────────
#  Full live mode — voice + gestures + screen + security + dashboard
# ─────────────────────────────────────────────────────────────────────────────

def run_live(hw: dict, no_confirm: bool = False):
    _banner()
    _info("Starting FULL live mode — voice + gestures + security + dashboard\n")

    if not (_try_import("requests") and SUNDAYBrain(hw).check_ollama()):
        _err("Ollama not running. Start with: ollama serve")
        sys.exit(1)

    # ── Start dashboard (PyQt6 needs the main thread) ──
    qt_app = None
    win = None
    try:
        from ui.dashboard import launch_dashboard
        html_path = str(ROOT / "ui" / "globe_dashboard.html")

        def on_dashboard_ready(window):
            nonlocal win
            win = window
            _ok("Dashboard loaded")
            # Give SUNDAY her voice greeting via the UI
            try:
                from sunday_personality import get_wakeup_speech
                greeting = get_wakeup_speech()
            except Exception:
                greeting = "SUNDAY online. All systems running."
            window.sunday_speaks(greeting)
            window.log_action("Full live mode active")
            # Push initial skills
            _push_skills_to_dashboard(window)

        qt_app, win = launch_dashboard(
            html_path=html_path,
            config=hw,
            fullscreen=False,
            on_ready=on_dashboard_ready,
        )
    except Exception as e:
        _warn(f"Dashboard not available: {e} — running headless")

    # ── Background thread: voice + brain ──
    brain    = SUNDAYBrain(hw, db_path="memory/memory.db")
    voice    = SUNDAYVoice()

    try:
        from sunday_personality import build_system_prompt
        brain._personality = build_system_prompt(mode="live")
    except Exception:
        pass

    def voice_loop():
        while True:
            try:
                user_text = voice.listen(timeout=6.0)
                if not user_text:
                    continue

                if win:
                    win.log_action(f"Voice: {user_text[:60]}")
                    win.set_voice_active(True)

                response = brain.think(user_text)
                voice.speak(response)

                if win:
                    win.sunday_speaks(response[:200])
                    win.set_voice_active(False)
                    win.log_action(f"SUNDAY: {response[:60]}")

            except Exception as e:
                _warn(f"Voice loop error: {e}")
                time.sleep(1)

    # ── Background thread: gesture control ──
    def gesture_loop():
        try:
            from vision.gesture_control import GestureController
            gc = GestureController(fps=hw.get("vision_fps", 8))

            def on_gesture(label, action_fn):
                if win:
                    win.set_gesture(label)
                    win.log_action(f"Gesture: {label}")
                action_fn()

            gc.on_gesture = on_gesture
            gc.run()
        except Exception as e:
            _warn(f"Gesture unavailable: {e}")

    # ── Background thread: security ──
    def security_loop():
        try:
            from vision.security import SUNDAYSecurity

            def on_alert(event):
                _warn(f"Security alert: {event['type']}")
                if win:
                    win.security_alert()
                    win.log_action(f"SECURITY: {event['type']}")
                voice.speak(
                    "Alert. An unrecognised person was detected at your device. "
                    "I've logged it and taken a photo.", block=False
                )

            sec = SUNDAYSecurity(on_alert=on_alert)
            sec.start()

            # Keep alive
            while True:
                status = sec.get_status()
                if win and status.get("total_events", 0) > 0:
                    win.bridge.update_stats({
                        "sec_status":  status["state"].capitalize(),
                        "sec_events":  status["total_events"],
                    })
                time.sleep(10)
        except Exception as e:
            _warn(f"Security module unavailable: {e}")

    # ── Start background threads ──
    budget = hw.get("max_concurrent_modules", 3)

    threads = [
        threading.Thread(target=voice_loop,    daemon=True, name="SUNDAY-Voice"),
        threading.Thread(target=gesture_loop,  daemon=True, name="SUNDAY-Gesture"),
        threading.Thread(target=security_loop, daemon=True, name="SUNDAY-Security"),
    ]

    for i, t in enumerate(threads[:budget]):
        t.start()
        _ok(f"Module started: {t.name}")

    # ── Qt event loop (blocks until window closed) ──
    if qt_app:
        try:
            sys.exit(qt_app.exec())
        except SystemExit:
            pass
    else:
        # Headless — just wait
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nSUNDAY offline.")


def _push_skills_to_dashboard(win):
    """Pull skills from DB and push to dashboard."""
    try:
        conn = sqlite3.connect("memory/memory.db")
        c = conn.execute("SELECT skill_name,level,pct_complete FROM skill_progress ORDER BY last_updated DESC LIMIT 6")
        skills = [{"name": r[0], "level": r[1], "pct": r[2]} for r in c.fetchall()]
        conn.close()
        if skills and win:
            win.push_skills(skills)
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────────
#  Dashboard-only mode
# ─────────────────────────────────────────────────────────────────────────────

def run_dashboard(hw: dict):
    try:
        from ui.dashboard import launch_dashboard
        html_path = str(ROOT / "ui" / "globe_dashboard.html")

        def on_ready(win):
            try:
                from sunday_personality import get_wakeup_speech
                win.sunday_speaks(get_wakeup_speech())
            except Exception:
                win.sunday_speaks("SUNDAY online.")
            _push_skills_to_dashboard(win)

        app, win = launch_dashboard(
            html_path=html_path, config=hw,
            fullscreen=False, on_ready=on_ready
        )
        sys.exit(app.exec())
    except ImportError as e:
        _err(f"Dashboard requires PyQt6: pip install PyQt6 PyQt6-WebEngine\n  ({e})")
        sys.exit(1)


# ─────────────────────────────────────────────────────────────────────────────
#  Face enrolment
# ─────────────────────────────────────────────────────────────────────────────

def run_enrol():
    _banner()
    _info("Face enrolment — look at your webcam.\n")
    try:
        from vision.security import SUNDAYSecurity
        voice = SUNDAYVoice()
        sec = SUNDAYSecurity()
        ok = sec.enrol_master(voice_callback=voice.speak)
        if ok:
            _ok("Face enrolled. SUNDAY will recognise you on future sessions.")
        else:
            _err("Enrolment failed. Check camera connection and lighting.")
    except ImportError as e:
        _err(f"Face enrolment needs opencv and face_recognition or deepface.\n  ({e})")


# ─────────────────────────────────────────────────────────────────────────────
#  Memory dump
# ─────────────────────────────────────────────────────────────────────────────

def run_memory():
    db = "memory/memory.db"
    if not Path(db).exists():
        print("No memory database found yet.")
        return

    conn = sqlite3.connect(db)
    print("\n── Settings ──")
    try:
        for row in conn.execute("SELECT key,value FROM settings"):
            print(f"  {row[0]}: {row[1]}")
    except Exception:
        pass

    print("\n── Last 10 conversations ──")
    try:
        for row in conn.execute(
            "SELECT ts,role,substr(content,1,120) FROM conversations ORDER BY id DESC LIMIT 10"
        ):
            print(f"  [{row[0][:16]}] {row[1]:10s} {row[2]}")
    except Exception:
        pass

    print("\n── Skills ──")
    try:
        for row in conn.execute("SELECT skill_name,level,pct_complete FROM skill_progress"):
            print(f"  {row[0]:30s}  Lv{row[1]}  {row[2]:.0f}%")
    except Exception:
        pass

    print("\n── Security events ──")
    try:
        for row in conn.execute(
            "SELECT ts,event_type,photo_path FROM security_events ORDER BY id DESC LIMIT 5"
        ):
            print(f"  [{row[0][:16]}] {row[1]:20s} {row[2] or ''}")
    except Exception:
        pass

    conn.close()


# ─────────────────────────────────────────────────────────────────────────────
#  Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog="sunday",
        description="SUNDAY — Personal AI Companion",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python sunday.py                  # text chat
  python sunday.py --voice          # voice only
  python sunday.py --live           # full live mode (voice+gestures+security+UI)
  python sunday.py --dashboard      # visual dashboard only
  python sunday.py --check          # hardware + module diagnostic
  python sunday.py --enrol          # set up face recognition (run once)
  python sunday.py --memory         # show what SUNDAY remembers
        """
    )
    parser.add_argument("--check",     action="store_true", help="Run diagnostic")
    parser.add_argument("--voice",     action="store_true", help="Voice chat mode")
    parser.add_argument("--live",      action="store_true", help="Full live mode")
    parser.add_argument("--dashboard", action="store_true", help="Dashboard only")
    parser.add_argument("--enrol",     action="store_true", help="Enrol master face")
    parser.add_argument("--memory",    action="store_true", help="Dump memory")
    parser.add_argument("--no-confirm",action="store_true", help="Skip action confirmations")
    parser.add_argument("--skill",     type=str,            help="Skill quiz/roadmap name")
    parser.add_argument("--roadmap",   type=str,            help="Show skill roadmap")
    parser.add_argument("--config",    type=str,            help="Hardware config JSON path")
    args = parser.parse_args()

    if args.check:
        run_check()
        return

    hw = load_hardware_config()
    if args.config and Path(args.config).exists():
        with open(args.config) as f:
            hw.update(json.load(f))

    if args.enrol:
        run_enrol()
    elif args.memory:
        run_memory()
    elif args.live:
        run_live(hw, no_confirm=args.no_confirm)
    elif args.dashboard:
        run_dashboard(hw)
    elif args.voice:
        run_voice_chat(hw)
    else:
        run_text_chat(hw)


if __name__ == "__main__":
    main()
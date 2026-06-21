"""
vision/security.py — SUNDAY Security Layer

Runs on YOUR OWN laptops. Watches the webcam continuously.
Recognises your face. If someone else sits down, it logs them,
takes a photo, alerts you, and locks SUNDAY.

This never runs silently without your knowledge —
it announces itself when it starts and shows the camera feed status
in the dashboard. You can always disable it with 'sunday security off'.
"""

import cv2
import sqlite3
import time
import os
import threading
import json
import datetime
import hashlib
from pathlib import Path

# Optional: face_recognition (deepface as fallback)
try:
    import face_recognition
    import numpy as np
    FACE_ENGINE = "face_recognition"
except ImportError:
    try:
        from deepface import DeepFace
        FACE_ENGINE = "deepface"
    except ImportError:
        FACE_ENGINE = "opencv_fallback"


class SUNDAYSecurity:
    """
    Security sentinel for your own machine.
    Enrols your face once, then watches continuously.
    If an unknown face appears: log + photo + alert + soft lock.
    """

    STATES = {"active", "paused", "locked", "enrolling", "disabled"}

    def __init__(
        self,
        db_path: str = "memory/memory.db",
        photos_dir: str = "logs/security_photos",
        master_face_path: str = "logs/master_face.json",
        cam_index: int = 0,
        check_interval: float = 5.0,       # seconds between full checks
        unknown_threshold: int = 3,         # unknown-face frames before alert
        on_alert=None,                       # callback(event_dict)
        on_unlock=None,                      # callback()
    ):
        self.db_path = db_path
        self.photos_dir = Path(photos_dir)
        self.master_face_path = Path(master_face_path)
        self.cam_index = cam_index
        self.check_interval = check_interval
        self.unknown_threshold = unknown_threshold
        self.on_alert = on_alert
        self.on_unlock = on_unlock

        self.photos_dir.mkdir(parents=True, exist_ok=True)

        self._state = "active"
        self._master_encoding = None
        self._consecutive_unknown = 0
        self._cap = None
        self._thread = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

        # Stats
        self.total_events = 0
        self.last_check_time = None
        self.last_face_seen = None   # "master" | "unknown" | "no_face"

        self._init_db()
        self._load_master_face()

    # ─── DB setup ────────────────────────────────────────────────────────────

    def _init_db(self):
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS security_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                event_type TEXT NOT NULL,
                photo_path TEXT,
                face_hash TEXT,
                notes TEXT
            )
        """)
        conn.commit()
        conn.close()

    def _log_event(self, event_type: str, photo_path: str = None,
                   face_hash: str = None, notes: str = None):
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT INTO security_events (ts,event_type,photo_path,face_hash,notes) VALUES (?,?,?,?,?)",
            (datetime.datetime.now().isoformat(), event_type, photo_path, face_hash, notes)
        )
        conn.commit()
        conn.close()
        self.total_events += 1

    # ─── Face enrolment ──────────────────────────────────────────────────────

    def enrol_master(self, samples: int = 5, voice_callback=None) -> bool:
        """
        Capture your face from webcam. Stores encoding locally.
        Call once during first-time setup.
        """
        if voice_callback:
            voice_callback("Starting face enrolment. Look at the camera.")

        cap = cv2.VideoCapture(self.cam_index)
        if not cap.isOpened():
            if voice_callback:
                voice_callback("Cannot open camera for face enrolment.")
            return False

        encodings = []
        attempts = 0
        max_attempts = 60

        print("[SUNDAY Security] Enrolling master face... Look at the camera.")

        while len(encodings) < samples and attempts < max_attempts:
            ret, frame = cap.read()
            if not ret:
                attempts += 1
                continue

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            if FACE_ENGINE == "face_recognition":
                locs = face_recognition.face_locations(rgb, model="hog")
                if locs:
                    enc = face_recognition.face_encodings(rgb, locs)
                    if enc:
                        encodings.append(enc[0].tolist())
                        print(f"[SUNDAY Security] Sample {len(encodings)}/{samples} captured.")
                        time.sleep(0.4)
            elif FACE_ENGINE == "opencv_fallback":
                # OpenCV Haar fallback (no encoding, just detection)
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                fc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
                faces = fc.detectMultiScale(gray, 1.1, 5)
                if len(faces) > 0:
                    encodings.append([int(x) for x in faces[0]])
                    print(f"[SUNDAY Security] Sample {len(encodings)}/{samples} captured (Haar).")
                    time.sleep(0.4)

            attempts += 1
            time.sleep(0.1)

        cap.release()

        if len(encodings) < samples:
            if voice_callback:
                voice_callback("Could not capture enough face samples. Try again in better lighting.")
            return False

        # Save
        face_data = {
            "engine": FACE_ENGINE,
            "enrolled_at": datetime.datetime.now().isoformat(),
            "encodings": encodings,
        }
        self.master_face_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.master_face_path, "w") as f:
            json.dump(face_data, f)

        self._master_encoding = encodings
        self._log_event("master_enrolled")

        if voice_callback:
            voice_callback("Face enrolment complete. I'll recognise you from now on.")

        print("[SUNDAY Security] Enrolment complete.")
        return True

    def _load_master_face(self):
        if self.master_face_path.exists():
            with open(self.master_face_path) as f:
                data = json.load(f)
            self._master_encoding = data.get("encodings")
            print(f"[SUNDAY Security] Master face loaded ({FACE_ENGINE}).")
        else:
            print("[SUNDAY Security] No master face enrolled yet. Run enrol_master() first.")

    # ─── Recognition ─────────────────────────────────────────────────────────

    def _is_master(self, frame) -> str:
        """Returns 'master', 'unknown', or 'no_face'."""
        if self._master_encoding is None:
            return "no_enrolment"

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        if FACE_ENGINE == "face_recognition":
            locs = face_recognition.face_locations(rgb, model="hog")
            if not locs:
                return "no_face"
            encs = face_recognition.face_encodings(rgb, locs)
            if not encs:
                return "no_face"

            master_encs = [np.array(e) for e in self._master_encoding]
            for enc in encs:
                results = face_recognition.compare_faces(master_encs, enc, tolerance=0.52)
                if any(results):
                    return "master"
            return "unknown"

        elif FACE_ENGINE == "deepface":
            try:
                # Save frame temporarily
                tmp = "/tmp/sunday_check.jpg"
                cv2.imwrite(tmp, frame)
                ref = "/tmp/sunday_master_ref.jpg"
                # Use first enrolment as reference
                # (deepface verify compares two image files)
                result = DeepFace.verify(tmp, ref, enforce_detection=False)
                return "master" if result.get("verified") else "unknown"
            except Exception:
                return "no_face"

        else:
            # Haar fallback: just detect presence, can't distinguish who
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            fc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
            faces = fc.detectMultiScale(gray, 1.1, 5)
            if len(faces) == 0:
                return "no_face"
            # No identity check possible — treat as unknown (conservative)
            return "unknown"

    def _save_intruder_photo(self, frame) -> str:
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = str(self.photos_dir / f"intruder_{ts}.jpg")
        cv2.imwrite(path, frame)
        return path

    def _face_hash(self, frame) -> str:
        """A rough hash of the face region for dedup."""
        small = cv2.resize(frame, (32, 32))
        return hashlib.md5(small.tobytes()).hexdigest()[:12]

    # ─── Main loop ───────────────────────────────────────────────────────────

    def start(self):
        """Start security monitoring in a background thread."""
        if self._thread and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="SUNDAY-Security")
        self._thread.start()
        print("[SUNDAY Security] Monitoring started.")

    def stop(self):
        self._stop_event.set()
        if self._cap:
            self._cap.release()
        print("[SUNDAY Security] Monitoring stopped.")

    def pause(self):
        with self._lock:
            self._state = "paused"
        print("[SUNDAY Security] Paused.")

    def resume(self):
        with self._lock:
            self._state = "active"
        self._consecutive_unknown = 0
        print("[SUNDAY Security] Resumed.")

    def _run_loop(self):
        self._cap = cv2.VideoCapture(self.cam_index)
        if not self._cap.isOpened():
            print("[SUNDAY Security] ERROR: Cannot open camera.")
            return

        last_check = 0

        while not self._stop_event.is_set():
            with self._lock:
                state = self._state

            if state == "disabled":
                time.sleep(1)
                continue

            if state == "paused":
                time.sleep(0.5)
                continue

            ret, frame = self._cap.read()
            if not ret:
                time.sleep(0.2)
                continue

            now = time.time()
            if now - last_check < self.check_interval:
                time.sleep(0.1)
                continue

            last_check = now
            self.last_check_time = datetime.datetime.now().isoformat()

            # ── Classify who's there ──
            result = self._is_master(frame)
            self.last_face_seen = result

            if result == "master":
                # All good — reset unknown counter
                self._consecutive_unknown = 0
                if state == "locked":
                    with self._lock:
                        self._state = "active"
                    self._log_event("master_returned")
                    if self.on_unlock:
                        self.on_unlock()

            elif result == "unknown":
                self._consecutive_unknown += 1
                print(f"[SUNDAY Security] Unknown face ({self._consecutive_unknown}/{self.unknown_threshold})")

                if self._consecutive_unknown >= self.unknown_threshold:
                    # Fire alert
                    photo_path = self._save_intruder_photo(frame)
                    fhash = self._face_hash(frame)
                    self._log_event("intruder_detected", photo_path=photo_path, face_hash=fhash)

                    with self._lock:
                        self._state = "locked"
                    self._consecutive_unknown = 0

                    event = {
                        "type": "intruder",
                        "ts": self.last_check_time,
                        "photo": photo_path,
                        "face_hash": fhash,
                    }
                    if self.on_alert:
                        self.on_alert(event)

                    print(f"[SUNDAY Security] INTRUDER DETECTED — photo saved: {photo_path}")

            elif result == "no_face":
                # Nothing to report
                self._consecutive_unknown = max(0, self._consecutive_unknown - 1)

        if self._cap:
            self._cap.release()

    # ─── Status / summary ────────────────────────────────────────────────────

    def get_status(self) -> dict:
        return {
            "state": self._state,
            "engine": FACE_ENGINE,
            "enrolled": self._master_encoding is not None,
            "last_check": self.last_check_time,
            "last_face": self.last_face_seen,
            "total_events": self.total_events,
        }

    def get_event_log(self, limit: int = 20) -> list:
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.execute(
                "SELECT ts, event_type, photo_path, notes FROM security_events ORDER BY id DESC LIMIT ?",
                (limit,)
            )
            rows = [{"ts": r[0], "type": r[1], "photo": r[2], "notes": r[3]} for r in c.fetchall()]
            conn.close()
            return rows
        except Exception:
            return []

    def describe_for_voice(self) -> str:
        """Human-readable status for TTS."""
        status = self.get_status()
        if not status["enrolled"]:
            return "Security is not set up yet. I haven't enrolled your face."
        if status["state"] == "active":
            events = status["total_events"]
            return f"Security active. {events} event{'s' if events != 1 else ''} logged this session."
        if status["state"] == "locked":
            return "SUNDAY is locked — an unrecognised face triggered the alert. Show me your face to unlock."
        if status["state"] == "paused":
            return "Security is paused."
        return f"Security is {status['state']}."


# ─────────────────────────────────────────────────────────────────────────────
#  Quick test / setup helper
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    def alert_handler(event):
        print(f"\n⚠ ALERT: {event['type']} at {event['ts']}")
        print(f"  Photo: {event['photo']}\n")

    sec = SUNDAYSecurity(on_alert=alert_handler)

    if "--enrol" in sys.argv:
        sec.enrol_master(voice_callback=print)
    elif "--status" in sys.argv:
        s = sec.get_status()
        print(json.dumps(s, indent=2))
        events = sec.get_event_log(5)
        print(f"\nLast {len(events)} events:")
        for e in events:
            print(f"  {e['ts']}  {e['type']}  {e.get('photo','')}")
    else:
        print("Starting security monitor. Press Ctrl+C to stop.")
        sec.start()
        try:
            while True:
                time.sleep(2)
                print(f"  Status: {sec.last_face_seen} | Events: {sec.total_events}")
        except KeyboardInterrupt:
            sec.stop()
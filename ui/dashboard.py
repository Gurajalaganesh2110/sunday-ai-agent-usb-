"""
ui/dashboard.py — SUNDAY's cinematic desktop window.

PyQt6 WebEngineView loads globe_dashboard.html.
Python pushes live data in via evaluateJavaScript calls.
This IS the face of SUNDAY — not a browser tab, not a terminal. A real window.
"""

import json
import os
import sys
import threading
import time
import psutil
from pathlib import Path

try:
    from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWebEngineCore import QWebEngineSettings
    from PyQt6.QtCore import QUrl, QTimer, Qt, pyqtSignal, QObject
    from PyQt6.QtGui import QIcon, QColor
    QT_VERSION = 6
except ImportError:
    try:
        from PyQt5.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout
        from PyQt5.QtWebEngineWidgets import QWebEngineView, QWebEngineSettings
        from PyQt5.QtCore import QUrl, QTimer, Qt, pyqtSignal, QObject
        from PyQt5.QtGui import QIcon, QColor
        QT_VERSION = 5
    except ImportError:
        print("[SUNDAY UI] PyQt6/PyQt5 not found. Install with: pip install PyQt6 PyQt6-WebEngine")
        sys.exit(1)


class DashboardBridge(QObject):
    """Thread-safe bridge — queues JS calls to run on the Qt main thread."""
    _js_signal = pyqtSignal(str)

    def __init__(self, webview):
        super().__init__()
        self._view = webview
        self._js_signal.connect(self._run_js)

    def call(self, js: str):
        """Call from any thread safely."""
        self._js_signal.emit(js)

    def _run_js(self, js: str):
        self._view.page().runJavaScript(js)

    # Convenience helpers
    def speak(self, text: str):
        safe = text.replace("'", "\\'").replace("\n", " ")
        self.call(f"SUNDAY.speak('{safe}')")

    def notify(self, text: str):
        safe = text.replace("'", "\\'")
        self.call(f"SUNDAY.notify('{safe}')")

    def gesture(self, label: str):
        safe = label.replace("'", "\\'")
        self.call(f"SUNDAY.gesture('{safe}')")

    def action(self, text: str):
        safe = text.replace("'", "\\'")
        self.call(f"SUNDAY.action('{safe}')")

    def set_skills(self, skills: list):
        js_data = json.dumps(skills)
        self.call(f"SUNDAY.setSkills({js_data})")

    def set_feed(self, items: list):
        js_data = json.dumps(items)
        self.call(f"SUNDAY.setFeed({js_data})")

    def update_stats(self, stats: dict):
        js_data = json.dumps(stats)
        self.call(f"SUNDAY.updateStats({js_data})")

    def sec_alert(self):
        self.call("SUNDAY.secAlert()")

    def set_voice(self, on: bool):
        self.call(f"SUNDAY.setVoice({'true' if on else 'false'})")

    def set_start_time(self, ms: int):
        self.call(f"SUNDAY.setStartTime({ms})")


class SUNDAYWindow(QMainWindow):
    """Main SUNDAY desktop window — cinematic, dark, fullscreen by default."""

    def __init__(self, html_path: str = None, config: dict = None):
        super().__init__()
        self.config = config or {}
        self._start_ms = int(time.time() * 1000)

        # ── Window setup ──
        self.setWindowTitle("SUNDAY")
        self.setMinimumSize(1200, 700)

        # Dark title bar (Windows 11 / macOS)
        self.setStyleSheet("QMainWindow { background: #04080F; }")

        # ── WebEngine view ──
        self._view = QWebEngineView()

        # Allow local file access (needed for HTML loading local assets)
        settings = self._view.settings()
        if QT_VERSION == 6:
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        else:
            settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
            settings.setAttribute(QWebEngineSettings.JavascriptEnabled, True)

        # Load HTML
        if html_path and Path(html_path).exists():
            self._view.setUrl(QUrl.fromLocalFile(str(Path(html_path).resolve())))
        else:
            # Fallback: embedded minimal page
            self._view.setHtml(self._fallback_html())

        # Bridge (after view is created)
        self.bridge = DashboardBridge(self._view)

        # Layout
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)
        self.setCentralWidget(container)

        # ── Page-ready callback: push initial data ──
        self._view.loadFinished.connect(self._on_load_finished)

        # ── Live stats timer (every 5s) ──
        self._stats_timer = QTimer(self)
        self._stats_timer.timeout.connect(self._push_live_stats)
        self._stats_timer.start(5000)

    def _on_load_finished(self, ok: bool):
        if ok:
            # Set session start time
            self.bridge.set_start_time(self._start_ms)
            # Push initial config stats
            self._push_initial_stats()
            self.bridge.action("Dashboard loaded · SUNDAY online")
        else:
            print("[SUNDAY UI] Page load failed")

    def _push_initial_stats(self):
        cfg = self.config
        self.bridge.update_stats({
            "model":    cfg.get("model", "qwen3:1.7b"),
            "profile":  cfg.get("profile", "low_gpu_assist"),
            "hw_name":  cfg.get("cpu_name", "i5-10210U"),
            "hw_sub":   f"{cfg.get('ram_gb', 8)} GB RAM · {cfg.get('gpu_name', 'MX130')}",
        })

    def _push_live_stats(self):
        try:
            ram = psutil.virtual_memory()
            stats = {
                "ram_pct": int(ram.percent),
            }
            self.bridge.update_stats(stats)
        except Exception:
            pass

    def push_skills(self, skills: list):
        """
        skills: [{"name": str, "level": int, "pct": float}, ...]
        """
        self.bridge.set_skills(skills)

    def push_feed(self, items: list):
        """
        items: [{"tag": str, "text": str, "type": str}, ...]
        """
        self.bridge.set_feed(items)

    def sunday_speaks(self, text: str):
        """Show chat bubble + trigger voice wave."""
        self.bridge.speak(text)

    def sunday_notifies(self, text: str):
        self.bridge.notify(text)

    def security_alert(self):
        self.bridge.sec_alert()

    def set_gesture(self, label: str):
        self.bridge.gesture(label)

    def log_action(self, text: str):
        self.bridge.action(text)

    def set_voice_active(self, on: bool):
        self.bridge.set_voice(on)

    def keyPressEvent(self, event):
        # F11 = toggle fullscreen
        if event.key() == Qt.Key.F11:
            if self.isFullScreen():
                self.showNormal()
            else:
                self.showFullScreen()
        # Esc = exit fullscreen
        elif event.key() == Qt.Key.Escape and self.isFullScreen():
            self.showNormal()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        self._stats_timer.stop()
        event.accept()

    def _fallback_html(self) -> str:
        return """<!DOCTYPE html><html><head>
<style>body{background:#04080F;color:#00C8FF;font-family:monospace;
display:flex;align-items:center;justify-content:center;height:100vh;margin:0}
h1{letter-spacing:8px;font-size:32px;opacity:.8}p{color:#3A6080;font-size:12px;text-align:center}
</style></head><body>
<div style='text-align:center'>
<h1>SUNDAY</h1>
<p>Dashboard HTML not found.<br>Place globe_dashboard.html in ui/</p>
</div></body></html>"""


# ─────────────────────────────────────────────────────────────────────────────
#  Standalone launcher
# ─────────────────────────────────────────────────────────────────────────────

def launch_dashboard(
    html_path: str = "ui/globe_dashboard.html",
    config: dict = None,
    fullscreen: bool = False,
    on_ready=None,
) -> tuple:
    """
    Launch the dashboard. Returns (app, window).
    Caller can push data to window via window.push_skills(), etc.

    Usage:
        app, win = launch_dashboard(config=hw_config)
        win.sunday_speaks("Online and ready.")
        app.exec()
    """
    app = QApplication.instance() or QApplication(sys.argv)

    # Dark palette
    palette = app.palette()
    palette.setColor(palette.ColorRole.Window, QColor("#04080F"))
    palette.setColor(palette.ColorRole.WindowText, QColor("#A0D8EF"))
    app.setPalette(palette)

    win = SUNDAYWindow(html_path=html_path, config=config or {})

    if fullscreen:
        win.showFullScreen()
    else:
        win.resize(1440, 900)
        win.show()

    if on_ready:
        # Fire on_ready after the page loads
        QTimer.singleShot(1800, lambda: on_ready(win))

    return app, win


# ─────────────────────────────────────────────────────────────────────────────
#  Dev preview (run directly)
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    SCRIPT_DIR = Path(__file__).parent

    sample_config = {
        "model":    "qwen3:1.7b",
        "profile":  "low_gpu_assist · 8 GPU layers",
        "cpu_name": "i5-10210U",
        "gpu_name": "MX130 2GB",
        "ram_gb":   8,
    }

    sample_skills = [
        {"name": "Robotics & ROS2",    "level": 2, "pct": 34},
        {"name": "Python",             "level": 3, "pct": 61},
        {"name": "AI / Deep Learning", "level": 1, "pct": 22},
        {"name": "Embedded Systems",   "level": 3, "pct": 47},
        {"name": "Mathematics",        "level": 2, "pct": 29},
    ]

    sample_feed = [
        {"tag": "SKILL",  "text": "Completed ROS2 publisher node exercise",    "type": "LEARNING"},
        {"tag": "VOICE",  "text": "Asked about inverse kinematics",             "type": "QUERY"},
        {"tag": "ACTION", "text": "Opened VS Code · robotics_ws/src/talker.py", "type": "SYSTEM"},
        {"tag": "SKILL",  "text": "Python level-up: Intermediate achieved",     "type": "MILESTONE"},
    ]

    html_file = str(SCRIPT_DIR / "globe_dashboard.html")

    def on_ready(win):
        win.push_skills(sample_skills)
        win.push_feed(sample_feed)
        win.sunday_speaks("SUNDAY online. All systems running. Good to see you.")
        win.log_action("Dev mode · sample data loaded")

    app, win = launch_dashboard(
        html_path=html_file,
        config=sample_config,
        fullscreen=False,
        on_ready=on_ready,
    )

    sys.exit(app.exec())

"""
NOVA Master Desktop Orchestrator & Process Lifecycle Manager
============================================================
Discovers, health-checks, initializes, and manages all NOVA ecosystem services:
1. Ollama Inference Service (port 11434)
2. NOVA Backend API Server (port 8000)
3. NOVA Web Workspace / Vite Server (port 5173)
4. NOVA Desktop Companion (transparent floating widget & Alt+Space hotkey)
5. NOVA Native Desktop Application Window (exact website interface reproduction)

Features:
- Dynamic discovery: Checks what is running before launching anything.
- Zero duplicate processes: Reuses already-running services.
- Process tracking: Only terminates processes started by this session upon shutdown.
- Startup splash screen with live diagnostic progress.
- Windows Desktop shortcut creation with official NOVA icon.
- Thread-safe, cross-platform and graceful shutdown handlers.
"""

from __future__ import annotations

import atexit
import ctypes
import json
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

# =====================================================================
# PATHS & CONSTANTS
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
RUNTIME_DIR = PROJECT_ROOT / "runtime"
LOGS_DIR = RUNTIME_DIR / "logs"
DESKTOP_PROFILE_DIR = RUNTIME_DIR / "desktop_profile"
SESSION_PID_FILE = RUNTIME_DIR / "session_pids.json"
ICON_FILE = PROJECT_ROOT / "nova_app.ico"
LOGO_FILE = FRONTEND_DIR / "src" / "assets" / "nova-logo.png"

OLLAMA_URL = os.environ.get("NOVA_OLLAMA_URL", "http://127.0.0.1:11434/api/tags")
BACKEND_URL = os.environ.get("NOVA_BACKEND_URL", "http://127.0.0.1:8000/api/health")
HAS_PRODUCTION_DIST = (FRONTEND_DIR / "dist" / "index.html").is_file()
USE_VITE_DEV = os.environ.get("NOVA_USE_VITE_DEV") == "1"
FRONTEND_URL = os.environ.get(
    "NOVA_FRONTEND_URL",
    "http://127.0.0.1:8000" if (HAS_PRODUCTION_DIST and not USE_VITE_DEV) else "http://127.0.0.1:5173",
)

# Ensure runtime directories exist
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)
DESKTOP_PROFILE_DIR.mkdir(parents=True, exist_ok=True)

# Configure logging
LOG_FILE = LOGS_DIR / "nova_desktop.log"
_log_handlers: list[logging.Handler] = [logging.FileHandler(LOG_FILE, encoding="utf-8")]
if sys.stdout is not None:
    _log_handlers.append(logging.StreamHandler(sys.stdout))
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=_log_handlers,
)
logger = logging.getLogger("NOVA-Orchestrator")


# =====================================================================
# SERVICE STATUS & HEALTH CHECK HELPERS
# =====================================================================

@dataclass
class ServiceItem:
    name: str
    port: int
    health_url: str
    is_running: bool = False
    process: Optional[subprocess.Popen] = None
    started_by_us: bool = False


def check_port_open(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (OSError, socket.timeout):
        return False


def check_http_ok(url: str, timeout: float = 1.5) -> bool:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "NOVA-Orchestrator"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status in (200, 304)
    except Exception:
        return False


def get_python_executable(windowless: bool = False) -> str:
    # Prefer virtual environment python if available
    exe_name = "pythonw.exe" if (windowless and os.name == "nt") else "python.exe"
    venv_py = PROJECT_ROOT / ".venv" / "Scripts" / exe_name
    if venv_py.is_file():
        return str(venv_py)
    return sys.executable


def get_npm_executable() -> str:
    return "npm.cmd" if os.name == "nt" else "npm"


# =====================================================================
# BROWSER / NATIVE DESKTOP WINDOW DETECTOR
# =====================================================================

def find_browser_engine() -> tuple[str, Path] | None:
    """Finds installed modern Chromium engines for dedicated application window mode."""
    candidates = [
        ("Edge", Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft/Edge/Application/msedge.exe"),
        ("Edge", Path(os.environ.get("PROGRAMFILES", "")) / "Microsoft/Edge/Application/msedge.exe"),
        ("Edge", Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Edge/Application/msedge.exe"),
        ("Brave", Path(os.environ.get("LOCALAPPDATA", "")) / "BraveSoftware/Brave-Browser/Application/brave.exe"),
        ("Brave", Path(os.environ.get("PROGRAMFILES", "")) / "BraveSoftware/Brave-Browser/Application/brave.exe"),
        ("Chrome", Path(os.environ.get("PROGRAMFILES", "")) / "Google/Chrome/Application/chrome.exe"),
        ("Chrome", Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Google/Chrome/Application/chrome.exe"),
        ("Chrome", Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe"),
    ]
    for name, path in candidates:
        if path.is_file():
            return name, path
    return None


# =====================================================================
# ORCHESTRATOR ENGINE
# =====================================================================

class NovaOrchestrator:
    def __init__(self):
        self.services: dict[str, ServiceItem] = {
            "ollama": ServiceItem(name="Ollama Inference", port=11434, health_url=OLLAMA_URL),
            "backend": ServiceItem(name="NOVA Backend API", port=8000, health_url=BACKEND_URL),
            "frontend": ServiceItem(name="NOVA Web Workspace", port=5173, health_url=FRONTEND_URL),
        }
        self.companion_process: Optional[subprocess.Popen] = None
        self.desktop_window_process: Optional[subprocess.Popen] = None
        self.on_progress: Optional[Callable[[str, float], None]] = None
        self._shutdown_registered = False
        self._shutdown_done = False

    def notify_progress(self, message: str, percent: float):
        logger.info(f"[{int(percent * 100)}%] {message}")
        if self.on_progress:
            try:
                self.on_progress(message, percent)
            except Exception:
                pass

    # -----------------------------------------------------------------
    # SERVICE INITIALIZATION
    # -----------------------------------------------------------------
    def start_all_services(self) -> bool:
        """Starts all missing required services in strict dependency order."""
        self._register_shutdown()
        py_exe = get_python_executable()
        npm_cmd = get_npm_executable()

        # Step 1: Check / Start Ollama
        self.notify_progress("Checking Ollama local inference service...", 0.15)
        win_flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == "nt" else 0
        utf8_env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}

        if check_http_ok(OLLAMA_URL):
            logger.info("Ollama is already running. Reusing existing instance.")
            self.services["ollama"].is_running = True
        else:
            logger.info("Starting Ollama service...")
            try:
                p = subprocess.Popen(
                    ["ollama", "serve"],
                    creationflags=win_flags,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
                self.services["ollama"].process = p
                self.services["ollama"].started_by_us = True
                self._wait_for_health("ollama", timeout=6.0)
            except Exception as e:
                logger.warning(f"Could not start Ollama automatically ({e}). If using cloud Gemini, NOVA will continue.")

        # Step 2: Check / Start NOVA Backend (api.py on port 8000)
        self.notify_progress("Checking NOVA Backend API...", 0.35)
        if check_http_ok(BACKEND_URL):
            logger.info("NOVA Backend API is already running. Reusing existing instance.")
            self.services["backend"].is_running = True
        else:
            logger.info("Starting NOVA Backend API (api.py)...")
            backend_log = open(LOGS_DIR / "backend.log", "a", encoding="utf-8")
            p = subprocess.Popen(
                [py_exe, "-u", "api.py"],
                cwd=str(PROJECT_ROOT),
                env=utf8_env,
                stdout=backend_log,
                stderr=subprocess.STDOUT,
                creationflags=win_flags,
            )
            self.services["backend"].process = p
            self.services["backend"].started_by_us = True
            if not self._wait_for_health("backend", timeout=15.0):
                logger.error("NOVA Backend API failed to initialize.")
                return False

        # Step 3: Check / Select Production Dist vs Vite Dev Server
        self.notify_progress("Preparing NOVA Web Workspace...", 0.60)
        global FRONTEND_URL
        if check_http_ok("http://127.0.0.1:5173"):
            FRONTEND_URL = os.environ.get("NOVA_FRONTEND_URL", "http://127.0.0.1:5173")
            logger.info("NOVA Vite dev server detected on 5173. Reusing existing instance.")
            self.services["frontend"].port = 5173
            self.services["frontend"].health_url = FRONTEND_URL
            self.services["frontend"].is_running = True
        elif HAS_PRODUCTION_DIST and not USE_VITE_DEV:
            FRONTEND_URL = os.environ.get("NOVA_FRONTEND_URL", "http://127.0.0.1:8000")
            self.services["frontend"].port = 8000
            self.services["frontend"].health_url = BACKEND_URL
            self.services["frontend"].is_running = True
            logger.info("Serving compiled frontend/dist directly from NOVA Backend (Vite-free desktop mode).")
        else:
            logger.info("Starting NOVA Frontend (npm run dev)...")
            frontend_log = open(LOGS_DIR / "frontend.log", "a", encoding="utf-8")
            p = subprocess.Popen(
                [npm_cmd, "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173"],
                cwd=str(FRONTEND_DIR),
                env=utf8_env,
                stdout=frontend_log,
                stderr=subprocess.STDOUT,
                creationflags=win_flags,
            )
            self.services["frontend"].process = p
            self.services["frontend"].started_by_us = True
            if not self._wait_for_health("frontend", timeout=15.0):
                logger.error("NOVA Frontend server failed to initialize.")
                return False
        os.environ["NOVA_FRONTEND_URL"] = FRONTEND_URL

        # Step 4: Start Floating Desktop Companion
        self.notify_progress("Summoning NOVA Desktop Companion...", 0.80)
        self.start_desktop_companion()

        # Step 5: Ready
        self.notify_progress("NOVA Ecosystem Ready! Launching Desktop Application...", 1.0)
        self._record_session_pids()
        return True

    def _wait_for_health(self, service_key: str, timeout: float = 10.0) -> bool:
        srv = self.services[service_key]
        start_time = time.time()
        while time.time() - start_time < timeout:
            if check_http_ok(srv.health_url, timeout=0.5):
                srv.is_running = True
                logger.info(f"Service {srv.name} is verified HEALTHY on port {srv.port}.")
                return True
            time.sleep(0.15)
        return False

    # -----------------------------------------------------------------
    # COMPANION LAUNCHER
    # -----------------------------------------------------------------
    def start_desktop_companion(self):
        """Launches the floating desktop companion if not already running."""
        companion_script = PROJECT_ROOT / "nova_desktop_companion.py"
        if not companion_script.is_file():
            logger.warning("nova_desktop_companion.py not found.")
            return

        # Launch companion using windowless pythonw.exe on Windows
        py_exe = get_python_executable(windowless=True)
        try:
            self.companion_process = subprocess.Popen(
                [py_exe, str(companion_script)],
                cwd=str(PROJECT_ROOT),
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
            )
            logger.info("NOVA Desktop Companion launched.")
        except Exception as e:
            logger.error(f"Failed to launch desktop companion: {e}")

    # -----------------------------------------------------------------
    # DESKTOP APPLICATION WINDOW (EXACT WEBSITE INTERFACE)
    # -----------------------------------------------------------------
    def launch_desktop_application_window(self) -> bool:
        """Opens the full NOVA website interface in a frameless native WebView2 desktop window."""
        window_script = PROJECT_ROOT / "nova_desktop_window.py"
        if window_script.is_file():
            py_exe = get_python_executable(windowless=True)
            win_flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == "nt" else 0
            try:
                logger.info("Launching frameless native WebView2 Desktop App window...")
                self.desktop_window_process = subprocess.Popen(
                    [py_exe, str(window_script), "--mode", "full"],
                    cwd=str(PROJECT_ROOT),
                    creationflags=win_flags,
                )
                self._record_session_pids()
                logger.info("NOVA Desktop Application Window active.")
                return True
            except Exception as e:
                logger.warning(f"WebView2 window launch failed ({e}); falling back to Chromium app mode...")

        browser_info = find_browser_engine()
        app_url = f"{FRONTEND_URL}/?desktop=1"  # EXACT same website interface

        if browser_info:
            engine_name, engine_path = browser_info
            logger.info(f"Launching standalone Desktop App window via {engine_name}...")
            cmd = [
                str(engine_path),
                f"--app={app_url}",
                f"--user-data-dir={DESKTOP_PROFILE_DIR}",
                "--window-size=1440,900",
                "--class=NOVA",
                "--name=NOVA",
                "--disable-extensions",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=Translate",
                "--disable-pinch",
            ]
            try:
                self.desktop_window_process = subprocess.Popen(
                    cmd,
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
                )
                logger.info("NOVA Desktop Application Window active.")
                return True
            except Exception as e:
                logger.error(f"Failed to launch native app window: {e}")

        # Fallback to default system browser
        logger.info("Fallback: Opening NOVA interface in default browser...")
        webbrowser.open(app_url)
        return True

    # -----------------------------------------------------------------
    # WINDOWS DESKTOP SHORTCUT CREATOR
    # -----------------------------------------------------------------
    def create_desktop_shortcut(self) -> bool:
        """Creates a high-quality Windows desktop shortcut with the official NOVA logo icon."""
        if os.name != "nt":
            return False

        try:
            # Locate Desktop folder (prefer OneDrive Desktop if present)
            desktop_candidates = [
                Path(os.environ.get("USERPROFILE", "")) / "OneDrive" / "Desktop",
                Path(os.environ.get("USERPROFILE", "")) / "Desktop",
            ]
            desktop_dir = next((p for p in desktop_candidates if p.is_dir()), None)
            if not desktop_dir:
                return False

            shortcut_path = desktop_dir / "NOVA.lnk"
            installed_exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "NOVA" / "NOVA.exe"
            target_path = installed_exe if installed_exe.is_file() else (PROJECT_ROOT / "Launch-NOVA-Desktop.bat")
            work_dir = installed_exe.parent if installed_exe.is_file() else PROJECT_ROOT
            icon_location = str(ICON_FILE.resolve()) if ICON_FILE.is_file() else ""

            # PowerShell command to create WScript.Shell shortcut
            ps_script = f"""
            $WshShell = New-Object -ComObject WScript.Shell
            $Shortcut = $WshShell.CreateShortcut('{shortcut_path}')
            $Shortcut.TargetPath = '{target_path}'
            $Shortcut.WorkingDirectory = '{work_dir}'
            $Shortcut.Description = 'NOVA — Desktop AI Companion & Assistant'
            if ('{icon_location}') {{
                $Shortcut.IconLocation = '{icon_location}'
            }}
            $Shortcut.Save()
            """
            subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], check=True, capture_output=True)
            logger.info(f"Created Windows Desktop Shortcut at: {shortcut_path}")
            return True
        except Exception as e:
            logger.warning(f"Could not create desktop shortcut: {e}")
            return False

    # -----------------------------------------------------------------
    # LIFECYCLE & PROCESS TRACKING
    # -----------------------------------------------------------------
    def _record_session_pids(self):
        pids = {}
        for k, srv in self.services.items():
            if srv.started_by_us and srv.process:
                pids[k] = srv.process.pid
        if self.companion_process:
            pids["companion"] = self.companion_process.pid
        if self.desktop_window_process:
            pids["desktop_window"] = self.desktop_window_process.pid

        try:
            with open(SESSION_PID_FILE, "w", encoding="utf-8") as f:
                json.dump(pids, f, indent=2)
        except Exception:
            pass

    def _register_shutdown(self):
        if self._shutdown_registered:
            return
        self._shutdown_registered = True
        atexit.register(self.shutdown)

        def signal_handler(signum, frame):
            logger.info(f"Received signal {signum}. Initiating graceful shutdown...")
            self.shutdown()
            sys.exit(0)

        try:
            signal.signal(signal.SIGINT, signal_handler)
            signal.signal(signal.SIGTERM, signal_handler)
        except Exception:
            pass

    def _restart_service_if_dead(self, key: str) -> None:
        srv = self.services.get(key)
        if not srv or check_http_ok(srv.health_url, timeout=0.8):
            return
        logger.warning(f"Watchdog detected {srv.name} unresponsive on port {srv.port}. Restarting...")
        win_flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == "nt" else 0
        utf8_env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
        if key == "backend":
            backend_log = open(LOGS_DIR / "backend.log", "a", encoding="utf-8")
            p = subprocess.Popen(
                [get_python_executable(), "-u", "api.py"],
                cwd=str(PROJECT_ROOT),
                env=utf8_env,
                stdout=backend_log,
                stderr=subprocess.STDOUT,
                creationflags=win_flags,
            )
            srv.process = p
            srv.started_by_us = True
            self._wait_for_health("backend", timeout=12.0)
        elif key == "frontend":
            frontend_log = open(LOGS_DIR / "frontend.log", "a", encoding="utf-8")
            p = subprocess.Popen(
                [get_npm_executable(), "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173"],
                cwd=str(FRONTEND_DIR),
                env=utf8_env,
                stdout=frontend_log,
                stderr=subprocess.STDOUT,
                creationflags=win_flags,
            )
            srv.process = p
            srv.started_by_us = True
            self._wait_for_health("frontend", timeout=15.0)

    def wait_for_session(self):
        """Keeps the orchestrator alive supervising spawned services with a health watchdog."""
        last_check = time.time()
        if self.companion_process is not None:
            logger.info("NOVA session active. Supervising background services with watchdog...")
            try:
                while self.companion_process.poll() is None:
                    if time.time() - last_check >= 12.0:
                        last_check = time.time()
                        self._restart_service_if_dead("backend")
                        self._restart_service_if_dead("frontend")
                    time.sleep(0.5)
            except KeyboardInterrupt:
                logger.info("KeyboardInterrupt received during session supervision.")
            return

        if self.desktop_window_process is not None:
            logger.info("NOVA desktop window active. Supervising background services until window exits...")
            try:
                while self.desktop_window_process.poll() is None:
                    if time.time() - last_check >= 12.0:
                        last_check = time.time()
                        self._restart_service_if_dead("backend")
                        self._restart_service_if_dead("frontend")
                    time.sleep(0.5)
            except KeyboardInterrupt:
                logger.info("KeyboardInterrupt received during session supervision.")

    def shutdown(self):
        """Gracefully terminates only services started by this specific session."""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        logger.info("NOVA Orchestrator shutting down spawned services...")
        # Clean up companion, backend & frontend started by us
        if self.companion_process and self.companion_process.poll() is None:
            try:
                logger.info(f"Stopping NOVA Desktop Companion (PID {self.companion_process.pid})...")
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.companion_process.pid)], capture_output=True)
                else:
                    self.companion_process.terminate()
            except Exception:
                pass

        if self.desktop_window_process and self.desktop_window_process.poll() is None:
            try:
                logger.info(f"Stopping NOVA Desktop Window (PID {self.desktop_window_process.pid})...")
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.desktop_window_process.pid)], capture_output=True)
                else:
                    self.desktop_window_process.terminate()
            except Exception:
                pass

        for k in ("frontend", "backend"):
            srv = self.services.get(k)
            if srv and srv.started_by_us and srv.process:
                try:
                    logger.info(f"Stopping {srv.name} (PID {srv.process.pid})...")
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/F", "/T", "/PID", str(srv.process.pid)], capture_output=True)
                    else:
                        srv.process.terminate()
                except Exception:
                    pass

        # Clean up session PID file
        try:
            if SESSION_PID_FILE.is_file():
                SESSION_PID_FILE.unlink()
        except Exception:
            pass
        logger.info("NOVA Shutdown complete.")


# =====================================================================
# NATIVE SPLASH SCREEN (TKINTER)
# =====================================================================

def show_startup_splash_and_launch():
    """Displays a native, modern, dark-themed splash screen while services initialize."""
    import tkinter as tk
    from PIL import Image, ImageTk

    root = tk.Tk()
    root.title("NOVA")
    root.overrideredirect(True)
    root.attributes("-topmost", True)

    width = 460
    height = 280
    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    x = (screen_w - width) // 2
    y = (screen_h - height) // 2
    root.geometry(f"{width}x{height}+{x}+{y}")
    root.configure(bg="#0c0d0e")

    # Outer border frame
    border_frame = tk.Frame(root, bg="#272a2e", padx=1, pady=1)
    border_frame.pack(fill="both", expand=True)

    inner_frame = tk.Frame(border_frame, bg="#0c0d0e", padx=24, pady=24)
    inner_frame.pack(fill="both", expand=True)

    # Logo
    tk_logo = None
    if LOGO_FILE.is_file():
        try:
            img = Image.open(LOGO_FILE).convert("RGBA").resize((60, 60), Image.Resampling.LANCZOS)
            tk_logo = ImageTk.PhotoImage(img)
            logo_label = tk.Label(inner_frame, image=tk_logo, bg="#0c0d0e")
            logo_label.pack(pady=(8, 12))
        except Exception:
            pass

    title_label = tk.Label(
        inner_frame,
        text="N O V A",
        font=("Segoe UI", 18, "bold"),
        fg="#fafafa",
        bg="#0c0d0e",
        letter_spacing=4 if hasattr(tk.Label, "letter_spacing") else None
    )
    title_label.pack()

    subtitle_label = tk.Label(
        inner_frame,
        text="Natural-language Operating & Virtual Assistant",
        font=("Segoe UI", 9),
        fg="#a1a1aa",
        bg="#0c0d0e"
    )
    subtitle_label.pack(pady=(2, 20))

    # Progress text
    status_label = tk.Label(
        inner_frame,
        text="Initializing NOVA ecosystem…",
        font=("Segoe UI", 9, "bold"),
        fg="#e4e4e7",
        bg="#0c0d0e"
    )
    status_label.pack()

    # Minimalist Progress Bar
    bar_canvas = tk.Canvas(inner_frame, width=380, height=4, bg="#1c1e21", highlightthickness=0)
    bar_canvas.pack(pady=(10, 8))
    progress_rect = bar_canvas.create_rectangle(0, 0, 0, 4, fill="#a68b64", width=0)

    orchestrator = NovaOrchestrator()
    startup_succeeded = False

    def update_ui(msg: str, pct: float):
        def _update():
            status_label.config(text=msg)
            bar_canvas.coords(progress_rect, 0, 0, int(380 * pct), 4)
        root.after(0, _update)

    orchestrator.on_progress = update_ui

    def startup_worker():
        nonlocal startup_succeeded
        success = orchestrator.start_all_services()
        if success:
            startup_succeeded = True
            orchestrator.create_desktop_shortcut()
            time.sleep(0.5)
            # Launch the application window
            orchestrator.launch_desktop_application_window()
            # Close splash
            root.after(800, root.destroy)
        else:
            def show_err():
                status_label.config(text="Startup check failed. Check logs in runtime/logs.", fg="#ef4444")
            root.after(0, show_err)
            time.sleep(4)
            root.after(0, root.destroy)

    threading.Thread(target=startup_worker, daemon=True).start()
    root.mainloop()

    if startup_succeeded:
        orchestrator.wait_for_session()


# =====================================================================
# MAIN ENTRY POINT
# =====================================================================

def main():
    if "--no-splash" in sys.argv:
        orch = NovaOrchestrator()
        if orch.start_all_services():
            orch.create_desktop_shortcut()
            orch.launch_desktop_application_window()
            orch.wait_for_session()
    else:
        show_startup_splash_and_launch()


if __name__ == "__main__":
    main()

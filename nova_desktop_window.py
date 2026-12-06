"""
NOVA Frameless Native Desktop Window (WebView2 via pywebview)
=============================================================
Hosts either:
- Full NOVA Desktop Application (?desktop=1)
- Floating Mini Access Panel (?view=compact&desktop=1)

Provides a JS bridge (window.pywebview.api) for custom theme-reactive
window controls (minimize, maximize/restore, close, resize) and live
synchronization with nova_desktop_config.json.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
import subprocess
import sys
from pathlib import Path

import webview

PROJECT_ROOT = Path(__file__).resolve().parent
CONFIG_FILE = PROJECT_ROOT / "nova_desktop_config.json"
ICON_FILE = PROJECT_ROOT / "nova_app.ico"


def resolve_frontend_url() -> str:
    explicit = os.environ.get("NOVA_FRONTEND_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    import socket
    try:
        with socket.create_connection(("127.0.0.1", 5173), timeout=0.25):
            return "http://127.0.0.1:5173"
    except OSError:
        pass
    if (PROJECT_ROOT / "frontend" / "dist" / "index.html").is_file():
        return "http://127.0.0.1:8000"
    return "http://127.0.0.1:5173"


FRONTEND_URL = resolve_frontend_url()


def get_work_area() -> tuple[int, int, int, int]:
    """Returns (left, top, width, height) of the primary display excluding the Windows taskbar."""
    rect = wintypes.RECT()
    if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
        return rect.left, rect.top, max(640, rect.right - rect.left), max(480, rect.bottom - rect.top)
    sw = ctypes.windll.user32.GetSystemMetrics(0)
    sh = ctypes.windll.user32.GetSystemMetrics(1)
    return 0, 0, sw, max(480, sh - 48)


def load_config() -> dict:
    defaults = {
        "x": None,
        "y": None,
        "always_on_top": True,
        "hotkey": "Alt+Space",
        "size_preset": "small",
        "avatar": "logo",
        "theme": "dark",
        "accent": "bronze",
        "mini_width": 440,
        "mini_height": 640,
    }
    if CONFIG_FILE.is_file():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update(data)
        except Exception:
            pass
    return defaults


def save_config(cfg: dict) -> None:
    try:
        CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except Exception:
        pass


class DesktopBridgeApi:
    def __init__(self, mode: str, initial_bounds: tuple[int, int, int, int]):
        self._mode = mode
        self._window: webview.Window | None = None
        self._maximized = False
        self._normal_bounds = initial_bounds

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def minimize(self) -> bool:
        if self._window is not None:
            self._window.minimize()
            return True
        return False

    def toggle_maximize(self) -> bool:
        if self._window is None:
            return False
        if self._maximized:
            x, y, w, h = self._normal_bounds
            self._window.move(x, y)
            self._window.resize(w, h)
            self._maximized = False
        else:
            self._normal_bounds = (
                int(self._window.x),
                int(self._window.y),
                int(self._window.width),
                int(self._window.height),
            )
            wx, wy, ww, wh = get_work_area()
            self._window.move(wx, wy)
            self._window.resize(ww, wh)
            self._maximized = True
        return self._maximized

    def close(self) -> bool:
        if self._window is not None:
            self._window.destroy()
            return True
        return False

    def resize_window(self, width: int, height: int) -> bool:
        if self._window is None:
            return False
        w = max(340, min(1200, int(width)))
        h = max(420, min(1100, int(height)))
        self._window.resize(w, h)
        if self._mode == "mini":
            cfg = load_config()
            cfg["mini_width"] = w
            cfg["mini_height"] = h
            save_config(cfg)
        return True

    def get_desktop_config(self) -> dict:
        return load_config()

    def update_desktop_config(self, patch: dict) -> dict:
        cfg = load_config()
        if isinstance(patch, dict):
            cfg.update(patch)
            save_config(cfg)
        return cfg

    def open_full_app(self) -> bool:
        pyw = PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe"
        py = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
        exe = str(pyw if pyw.is_file() else (py if py.is_file() else sys.executable))
        subprocess.Popen(
            [exe, str(Path(__file__).resolve()), "--mode", "full"],
            cwd=str(PROJECT_ROOT),
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
        )
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description="NOVA Desktop Window")
    parser.add_argument("--mode", choices=["full", "mini"], default="full")
    args = parser.parse_args()

    cfg = load_config()
    wx, wy, ww, wh = get_work_area()

    if args.mode == "mini":
        w = max(340, min(ww - 32, int(cfg.get("mini_width", 440))))
        h = max(420, min(wh - 32, int(cfg.get("mini_height", 640))))
        x = wx + max(16, ww - w - 24)
        y = wy + max(16, wh - h - 24)
        api = DesktopBridgeApi(args.mode, (x, y, w, h))
        url = f"{FRONTEND_URL}/?view=compact&desktop=1"
        window = webview.create_window(
            title="NOVA Mini Access",
            url=url,
            js_api=api,
            width=w,
            height=h,
            x=x,
            y=y,
            min_size=(340, 420),
            resizable=True,
            frameless=True,
            easy_drag=False,
            on_top=True,
        )
    else:
        w = min(1560, max(960, int(ww * 0.96)))
        h = min(960, max(640, int(wh * 0.94)))
        w = min(w, ww)
        h = min(h, wh)
        x = wx + max(0, (ww - w) // 2)
        y = wy + max(0, (wh - h) // 2)
        api = DesktopBridgeApi(args.mode, (x, y, w, h))
        url = f"{FRONTEND_URL}/?desktop=1"
        window = webview.create_window(
            title="NOVA",
            url=url,
            js_api=api,
            width=w,
            height=h,
            x=x,
            y=y,
            min_size=(min(780, ww), min(520, wh)),
            resizable=True,
            frameless=True,
            easy_drag=False,
            on_top=False,
        )

    api.attach_window(window)
    storage_dir = PROJECT_ROOT / "runtime" / "desktop_webview_storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    webview.settings["ALLOW_DOWNLOADS"] = True
    icon_arg = str(ICON_FILE) if ICON_FILE.is_file() else None
    webview.start(icon=icon_arg, private_mode=False, storage_path=str(storage_dir))


if __name__ == "__main__":
    main()

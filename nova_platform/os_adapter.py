"""Cross-platform OS, browser, and desktop application adapter for NOVA.

Supports Windows, macOS (Darwin), and Linux (X11/Wayland) without external
dependencies, providing a single source of truth for:
- OS & display-server detection
- Installed & default web browser discovery
- Installed desktop application discovery & launching
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

_SYSTEM = platform.system().lower()  # "windows", "darwin", "linux"


def get_os_name() -> str:
    if _SYSTEM.startswith("win"):
        return "windows"
    if _SYSTEM == "darwin":
        return "darwin"
    return "linux"


def get_display_server() -> str:
    if get_os_name() != "linux":
        return get_os_name()
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "headless"


def _which_any(candidates: list[str]) -> str | None:
    for cmd in candidates:
        found = shutil.which(cmd)
        if found:
            return found
    return None


def discover_installed_browsers() -> list[dict[str, str]]:
    """Return a list of installed browsers on Windows, macOS, or Linux."""
    os_name = get_os_name()
    found: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(bid: str, name: str, path: str | None) -> None:
        if path and bid not in seen and os.path.exists(path):
            seen.add(bid)
            found.append({"id": bid, "name": name, "path": path})

    if os_name == "windows":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            ("brave", "Brave", [
                os.path.join(pf, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
                os.path.join(pf86, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
                os.path.join(local, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            ]),
            ("chrome", "Google Chrome", [
                os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
                os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"),
                os.path.join(local, r"Google\Chrome\Application\chrome.exe"),
            ]),
            ("edge", "Microsoft Edge", [
                os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"),
                os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
            ]),
            ("firefox", "Mozilla Firefox", [
                os.path.join(pf, r"Mozilla Firefox\firefox.exe"),
                os.path.join(pf86, r"Mozilla Firefox\firefox.exe"),
            ]),
        ]
        for bid, name, paths in candidates:
            for p in paths:
                if p and os.path.isfile(p):
                    _add(bid, name, p)
                    break
    elif os_name == "darwin":
        candidates = [
            ("brave", "Brave", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
            ("chrome", "Google Chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            ("edge", "Microsoft Edge", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            ("firefox", "Mozilla Firefox", "/Applications/Firefox.app/Contents/MacOS/firefox"),
            ("safari", "Safari", "/Applications/Safari.app/Contents/MacOS/Safari"),
        ]
        for bid, name, p in candidates:
            _add(bid, name, p)
    else:
        linux_map = [
            ("brave", "Brave", ["brave-browser", "brave", "brave-browser-stable"]),
            ("chrome", "Google Chrome", ["google-chrome", "google-chrome-stable"]),
            ("chromium", "Chromium", ["chromium", "chromium-browser"]),
            ("edge", "Microsoft Edge", ["microsoft-edge", "microsoft-edge-stable"]),
            ("firefox", "Mozilla Firefox", ["firefox"]),
        ]
        for bid, name, cmds in linux_map:
            _add(bid, name, _which_any(cmds))

    return found


def get_default_browser_id() -> str | None:
    """Best-effort detection of the user's default OS browser."""
    os_name = get_os_name()
    if os_name == "linux":
        try:
            out = subprocess.check_output(
                ["xdg-settings", "get", "default-web-browser"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=1.5,
            ).strip().lower()
            for key in ("brave", "chrome", "chromium", "edge", "firefox"):
                if key in out:
                    return key
        except Exception:
            pass
    installed = discover_installed_browsers()
    return installed[0]["id"] if installed else None


_APP_INDEX_CACHE: set[str] | None = None


def discover_installed_apps() -> set[str]:
    """Return a cached set of normalized installed desktop app names for the current OS."""
    global _APP_INDEX_CACHE
    if _APP_INDEX_CACHE is not None:
        return _APP_INDEX_CACHE

    apps: set[str] = set()
    os_name = get_os_name()

    if os_name == "windows":
        dirs = [
            os.path.expandvars(r"%PROGRAMDATA%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
        ]
        for base in dirs:
            if base and os.path.isdir(base):
                for root, _, files in os.walk(base):
                    for fname in files:
                        if fname.lower().endswith(".lnk"):
                            stem = os.path.splitext(fname)[0].strip().lower()
                            if stem:
                                apps.add(stem)
                                apps.add(re.sub(r"[^a-z0-9]+", "", stem))
    elif os_name == "darwin":
        for app_dir in ("/Applications", os.path.expanduser("~/Applications")):
            if os.path.isdir(app_dir):
                try:
                    for entry in os.listdir(app_dir):
                        if entry.lower().endswith(".app"):
                            stem = entry[:-4].strip().lower()
                            apps.add(stem)
                            apps.add(re.sub(r"[^a-z0-9]+", "", stem))
                except Exception:
                    pass
    else:
        desktop_dirs = [
            "/usr/share/applications",
            "/usr/local/share/applications",
            os.path.expanduser("~/.local/share/applications"),
            "/var/lib/flatpak/exports/share/applications",
        ]
        for d in desktop_dirs:
            if os.path.isdir(d):
                try:
                    for fname in os.listdir(d):
                        if fname.lower().endswith(".desktop"):
                            stem = fname[:-8].strip().lower()
                            # Handle reverse-DNS names like com.discordapp.Discord
                            short = stem.split(".")[-1]
                            for val in (stem, short):
                                if val:
                                    apps.add(val)
                                    apps.add(re.sub(r"[^a-z0-9]+", "", val))
                except Exception:
                    pass

    _APP_INDEX_CACHE = apps
    return apps


def is_app_installed(target_name: str) -> bool:
    clean = re.sub(r"\s+", " ", str(target_name or "").strip().lower())
    if not clean:
        return False
    compact = re.sub(r"[^a-z0-9]+", "", clean)
    apps = discover_installed_apps()
    if clean in apps or (compact and compact in apps):
        return True
    if shutil.which(clean):
        return True
    if get_os_name() == "windows" and shutil.which(f"{clean}.exe"):
        return True
    return False


def launch_desktop_app(app_name: str) -> dict[str, Any]:
    """Launch a desktop application on Windows, macOS, or Linux."""
    os_name = get_os_name()
    clean = str(app_name or "").strip()
    if not clean:
        return {"success": False, "error": "Empty application name."}

    try:
        if os_name == "darwin":
            subprocess.Popen(["open", "-a", clean])
            return {"success": True, "os": "darwin", "app": clean}
        if os_name == "linux":
            exe = shutil.which(clean.lower()) or shutil.which(clean)
            if exe:
                subprocess.Popen([exe], start_new_session=True)
                return {"success": True, "os": "linux", "app": clean, "exe": exe}
            if shutil.which("gtk-launch"):
                subprocess.Popen(["gtk-launch", clean.lower()], start_new_session=True)
                return {"success": True, "os": "linux", "app": clean, "method": "gtk-launch"}
            return {"success": False, "os": "linux", "error": f"Could not find executable for {clean}"}
        # Windows fallback
        subprocess.Popen(["cmd", "/c", "start", "", clean], shell=False)
        return {"success": True, "os": "windows", "app": clean}
    except Exception as exc:
        return {"success": False, "os": os_name, "error": str(exc)}


def get_platform_info() -> dict[str, Any]:
    """Return full OS, shortcut, and browser profile for backend & frontend sync."""
    os_name = get_os_name()
    return {
        "os": os_name,
        "display_server": get_display_server(),
        "is_windows": os_name == "windows",
        "is_macos": os_name == "darwin",
        "is_linux": os_name == "linux",
        "primary_modifier": "Cmd" if os_name == "darwin" else "Ctrl",
        "palette_shortcut": "Cmd+K" if os_name == "darwin" else "Ctrl+K",
        "default_browser": get_default_browser_id(),
        "installed_browsers": discover_installed_browsers(),
    }

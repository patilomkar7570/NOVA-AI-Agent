"""
NOVA Deep Windows OS Automation, File Utilities, Undo Log & Spotlight (#38-#50)
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import uuid
import zipfile
from collections import defaultdict
from pathlib import Path

from .db import DB_LOCK, PROJECT_ROOT, get_conn, init_platform_db
from .security_ops import log_audit


def get_active_window_context() -> dict:
    """Returns foreground window title and process name (#39)."""
    if os.name != "nt":
        return {"ok": False, "title": "", "process": ""}
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return {"ok": True, "title": "", "process": ""}
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc_name = ""
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid.value} -ErrorAction SilentlyContinue).ProcessName"],
            capture_output=True, text=True, timeout=2, creationflags=subprocess.CREATE_NO_WINDOW
        )
        proc_name = res.stdout.strip()
    except Exception:
        pass
    return {"ok": True, "hwnd": int(hwnd), "pid": int(pid.value), "title": buf.value, "process": proc_name}


def list_open_windows() -> list[dict]:
    """Enumerates visible top-level windows (#40/#41)."""
    if os.name != "nt":
        return []
    user32 = ctypes.windll.user32
    items = []

    def _cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            ln = user32.GetWindowTextLengthW(hwnd)
            if ln > 0:
                buf = ctypes.create_unicode_buffer(ln + 1)
                user32.GetWindowTextW(hwnd, buf, ln + 1)
                if buf.value.strip():
                    items.append({"hwnd": int(hwnd), "title": buf.value})
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return items[:40]


def _record_file_undo(action: str, src_path: str, dst_path: str) -> None:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute(
                "INSERT INTO file_undo_log (id, action, src_path, dst_path, created_ts, reverted) VALUES (?, ?, ?, ?, ?, 0)",
                (f"undo-{uuid.uuid4().hex[:10]}", action, src_path, dst_path, time.time()),
            )
            conn.commit()
        finally:
            conn.close()


def list_undo_log() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM file_undo_log ORDER BY created_ts DESC LIMIT 40").fetchall()]
        finally:
            conn.close()


def undo_file_action(undo_id: str) -> dict:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM file_undo_log WHERE id = ? AND reverted = 0", (undo_id,)).fetchone()
            if not row:
                return {"ok": False, "error": "Undo entry not found or already reverted."}
            src, dst = Path(row["src_path"]), Path(row["dst_path"])
            if dst.exists() and not src.exists():
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(src))
                conn.execute("UPDATE file_undo_log SET reverted = 1 WHERE id = ?", (undo_id,))
                conn.commit()
                log_audit("files", "undo_action", f"Restored {dst.name} -> {src}")
                return {"ok": True, "restored": str(src)}
            return {"ok": False, "error": "Target file cannot be safely restored."}
        finally:
            conn.close()


def organize_downloads(dry_run: bool = True) -> dict:
    """Categorizes files in Downloads into PDFs, Images, Documents, Archives, Installers, Code (#42)."""
    dl = Path(os.environ.get("USERPROFILE", "")) / "Downloads"
    if not dl.is_dir():
        return {"ok": False, "error": "Downloads folder not found."}
    cats = {
        "PDFs": {".pdf"},
        "Images": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".ico"},
        "Documents": {".docx", ".doc", ".xlsx", ".csv", ".txt", ".md", ".pptx"},
        "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
        "Installers": {".exe", ".msi"},
        "Code": {".py", ".js", ".ts", ".json", ".html", ".css"},
    }
    moves = []
    for f in dl.iterdir():
        if not f.is_file():
            continue
        ext = f.suffix.lower()
        target_cat = next((c for c, exts in cats.items() if ext in exts), None)
        if not target_cat:
            continue
        dest = dl / target_cat / f.name
        if dest.exists():
            continue
        moves.append({"file": f.name, "from": str(f), "to": str(dest), "category": target_cat})
        if not dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(dest))
            _record_file_undo("move", str(f), str(dest))
    if not dry_run and moves:
        log_audit("files", "organize_downloads", f"Moved {len(moves)} files")
    return {"ok": True, "dry_run": dry_run, "count": len(moves), "moves": moves[:50]}


def find_duplicate_files(folder_path: str) -> dict:
    """Finds duplicate files by size + SHA256 hash (#43)."""
    root = Path(folder_path.strip().strip('"'))
    if not root.is_dir():
        return {"ok": False, "error": f"Folder not found: {root}"}
    by_size: dict[int, list[Path]] = defaultdict(list)
    for p in root.rglob("*"):
        if p.is_file() and p.stat().st_size > 0:
            by_size[p.stat().st_size].append(p)
            if len(by_size) > 2000:
                break
    dupes = []
    for sz, paths in by_size.items():
        if len(paths) < 2:
            continue
        hashes: dict[str, list[str]] = defaultdict(list)
        for p in paths:
            try:
                h = hashlib.sha256(p.read_bytes()[:262144]).hexdigest()
                hashes[h].append(str(p))
            except Exception:
                pass
        for h, group in hashes.items():
            if len(group) > 1:
                dupes.append({"size_kb": round(sz / 1024, 1), "files": group})
    return {"ok": True, "duplicate_groups": dupes[:30]}


def spotlight_search(query: str) -> dict:
    """Fast local search across Desktop, Documents, Downloads, and Project (#49)."""
    q = query.strip().lower()
    if not q:
        return {"ok": True, "results": []}
    up = Path(os.environ.get("USERPROFILE", ""))
    roots = [up / "OneDrive" / "Desktop", up / "Desktop", up / "Documents", up / "Downloads", PROJECT_ROOT]
    results = []
    seen = set()
    for r in roots:
        if not r.is_dir():
            continue
        for p in r.glob("*"):
            if q in p.name.lower() and str(p) not in seen:
                seen.add(str(p))
                results.append({"name": p.name, "path": str(p), "is_dir": p.is_dir()})
            if len(results) >= 25:
                break
    return {"ok": True, "results": results}


def get_battery_and_startup_diagnostics() -> dict:
    """Returns battery, CPU, RAM, and top startup items (#46)."""
    if os.name != "nt":
        return {"ok": False, "error": "Windows only"}
    ps = (
        "$bat = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1 EstimatedChargeRemaining, BatteryStatus;"
        "$os = Get-CimInstance Win32_OperatingSystem;"
        "$cpu = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average;"
        "$startup = Get-CimInstance Win32_StartupCommand | Select-Object -First 8 Name, Location;"
        "@{battery=$bat; freeRAM_GB=[math]::Round($os.FreePhysicalMemory/1MB,1); totalRAM_GB=[math]::Round($os.TotalVisibleMemorySize/1MB,1); cpuPct=$cpu; startup=$startup} | ConvertTo-Json -Compress"
    )
    try:
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=6, creationflags=subprocess.CREATE_NO_WINDOW)
        data = json.loads(res.stdout.strip()) if res.stdout.strip() else {}
        return {"ok": True, "diagnostics": data}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def toggle_windows_setting(setting: str) -> dict:
    """Opens or toggles Windows quick settings like dark_mode, wifi, bluetooth, night_light (#44)."""
    s = setting.strip().lower()
    uri_map = {
        "wifi": "ms-settings:network-wifi",
        "bluetooth": "ms-settings:bluetooth",
        "night_light": "ms-settings:nightlight",
        "display": "ms-settings:display",
        "sound": "ms-settings:sound",
        "battery": "ms-settings:batterysaver",
    }
    if s in uri_map:
        os.startfile(uri_map[s])  # type: ignore[attr-defined]
        return {"ok": True, "message": f"Opened Windows {s.replace('_', ' ')} settings."}
    if s == "dark_mode_toggle":
        ps = (
            "$p='HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize';"
            "$v=(Get-ItemProperty -Path $p -Name AppsUseLightTheme).AppsUseLightTheme;"
            "$nv=if($v -eq 1){0}else{1};"
            "Set-ItemProperty -Path $p -Name AppsUseLightTheme -Value $nv;"
            "Set-ItemProperty -Path $p -Name SystemUsesLightTheme -Value $nv;"
            "$nv"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
        return {"ok": True, "light_mode": res.stdout.strip() == "1"}
    return {"ok": False, "error": f"Unknown setting: {setting}"}


def launch_windows_snip() -> dict:
    """Launches native Windows region snip overlay (#38)."""
    if os.name == "nt":
        os.startfile("ms-screenclip:")  # type: ignore[attr-defined]
        return {"ok": True, "message": "Launched Windows Region Snip overlay."}
    return {"ok": False, "error": "Windows only"}


def ocr_image_windows(image_path: str) -> dict:
    """Extracts text from an image/screenshot using native Windows.Media.Ocr WinRT API (zero external installs)."""
    p = Path(image_path.strip().strip('"'))
    if not p.is_file():
        return {"ok": False, "error": f"Image not found: {p}"}
    if os.name != "nt":
        return {"ok": False, "error": "Windows only"}
    safe_path = str(p.resolve()).replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
        "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0];"
        "Function Await($WinRtTask, $ResultType) { $asTask = $asTaskGeneric.MakeGenericMethod($ResultType); $netTask = $asTask.Invoke($null, @($WinRtTask)); $netTask.Wait(-1) | Out-Null; $netTask.Result };"
        "[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] > $null;"
        "[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime] > $null;"
        "[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime] > $null;"
        f"$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{safe_path}')) ([Windows.Storage.StorageFile]);"
        "$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream]);"
        "$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder]);"
        "$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]);"
        "$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages();"
        "$res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult]);"
        "$res.Text"
    )
    try:
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
        txt = res.stdout.strip()
        return {"ok": res.returncode == 0, "text": txt, "chars": len(txt)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

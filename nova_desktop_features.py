"""
NOVA Desktop Assistant Features Engine
======================================
Additive, self-contained module providing:
1. Reminders, Timers & Scheduled Routines (SQLite-backed + background thread)
2. Clipboard Intelligence & History (last 20 items, auto-classified)
3. Screen-Context & Region Capture (PIL ImageGrab)
4. Local File & Document Text Extraction (PDF, DOCX, CSV, TXT, MD, JSON)
5. Quick Notes & Local Calendar / Agenda
6. Saved Multi-Step Workflows (Routines)
7. Fast OS, Window & Media Controls (Win32 media keys & system stats)
8. Structured Personal Preferences & Habit Memory
9. Proactive Notification Queue for Floating Companion Bubbles
"""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import io
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
import uuid
import webbrowser
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent
from nova_agents.security_helpers import resolve_runtime_db
DB_PATH = resolve_runtime_db("nova_assistant_features.sqlite3", PROJECT_ROOT)
_DB_LOCK = threading.Lock()
_MONITOR_STARTED = False
_LAST_CLIPBOARD_TEXT = ""


# =====================================================================
# DATABASE INITIALIZATION
# =====================================================================

def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_features_db() -> None:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    due_ts REAL NOT NULL,
                    recurrence TEXT DEFAULT '',
                    status TEXT DEFAULT 'pending',
                    created_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS clipboard_history (
                    id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    preview TEXT NOT NULL,
                    created_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notes (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    pinned INTEGER DEFAULT 0,
                    updated_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS calendar_events (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    event_date TEXT NOT NULL,
                    event_time TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    created_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS routines (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    steps_json TEXT NOT NULL,
                    created_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notifications (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    kind TEXT DEFAULT 'info',
                    delivered INTEGER DEFAULT 0,
                    created_ts REAL NOT NULL
                );
                """
            )
            # Seed starter routines if empty
            count = conn.execute("SELECT COUNT(*) FROM routines").fetchone()[0]
            if count == 0:
                now = time.time()
                starter_routines = [
                    (
                        "routine-focus",
                        "Focus Mode",
                        "Mute distraction audio, set a 25-minute focus timer, and open workspace.",
                        json.dumps([
                            {"type": "timer", "minutes": 25, "label": "Focus Session Complete"},
                            {"type": "notify", "message": "Focus Mode active for 25 minutes."},
                        ]),
                        now,
                    ),
                    (
                        "routine-morning",
                        "Morning Briefing",
                        "Check today's agenda and pending reminders.",
                        json.dumps([
                            {"type": "agenda"},
                            {"type": "notify", "message": "Morning briefing ready."},
                        ]),
                        now,
                    ),
                ]
                conn.executemany(
                    "INSERT INTO routines (id, name, description, steps_json, created_ts) VALUES (?, ?, ?, ?, ?)",
                    starter_routines,
                )
            conn.commit()
        finally:
            conn.close()


# =====================================================================
# 1. PROACTIVE NOTIFICATIONS & WINDOWS TOASTS
# =====================================================================

def push_notification(title: str, body: str, kind: str = "info", show_toast: bool = True) -> dict:
    nid = f"notif-{uuid.uuid4().hex[:10]}"
    now = time.time()
    with _DB_LOCK:
        conn = _get_conn()
        try:
            conn.execute(
                "INSERT INTO notifications (id, title, body, kind, delivered, created_ts) VALUES (?, ?, ?, ?, 0, ?)",
                (nid, title, body, kind, now),
            )
            conn.commit()
        finally:
            conn.close()
    if show_toast and os.name == "nt":
        threading.Thread(target=_show_windows_toast, args=(title, body), daemon=True).start()
    return {"id": nid, "title": title, "body": body, "kind": kind, "created_ts": now}


def pop_pending_notifications() -> list[dict]:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            rows = conn.execute(
                "SELECT id, title, body, kind, created_ts FROM notifications WHERE delivered = 0 ORDER BY created_ts ASC LIMIT 5"
            ).fetchall()
            if rows:
                ids = [(r["id"],) for r in rows]
                conn.executemany("UPDATE notifications SET delivered = 1 WHERE id = ?", ids)
                conn.commit()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def _show_windows_toast(title: str, body: str) -> None:
    try:
        safe_t = title.replace("'", "''")[:80]
        safe_b = body.replace("'", "''")[:200]
        ps = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
            "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
            "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
            "$nodes = $t.GetElementsByTagName('text');"
            f"$nodes.Item(0).AppendChild($t.CreateTextNode('{safe_t}')) > $null;"
            f"$nodes.Item(1).AppendChild($t.CreateTextNode('{safe_b}')) > $null;"
            "$toast = [Windows.UI.Notifications.ToastNotification]::new($t);"
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('NOVA').Show($toast);"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except Exception:
        pass


# =====================================================================
# 2. REMINDERS & TIMERS
# =====================================================================

def parse_reminder_time(text: str) -> tuple[float, str] | None:
    """Parses 'in 10 minutes', 'in 2 hours', 'at 6:30 pm', etc. Returns (due_ts, clean_title)."""
    now = datetime.now()
    lower = text.lower().strip()

    # "in X seconds/minutes/hours"
    rel = re.search(r"\bin\s+(\d+)\s*(sec(?:ond)?s?|min(?:ute)?s?|h(?:ou)?rs?)\b", lower)
    if rel:
        amt = int(rel.group(1))
        unit = rel.group(2)
        if unit.startswith("sec"):
            due = now + timedelta(seconds=amt)
        elif unit.startswith("min"):
            due = now + timedelta(minutes=amt)
        else:
            due = now + timedelta(hours=amt)
        title = re.sub(r"\bin\s+\d+\s*(?:sec(?:ond)?s?|min(?:ute)?s?|h(?:ou)?rs?)\b", "", text, flags=re.I)
        title = re.sub(r"^(?:remind\s+me\s+(?:to\s+)?|set\s+(?:a\s+)?timer\s+(?:for\s+)?)", "", title, flags=re.I).strip(" .,")
        return due.timestamp(), (title or f"Timer ({amt} {unit})")

    # "at HH[:MM] [am/pm]"
    at_m = re.search(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", lower)
    if at_m:
        hr = int(at_m.group(1))
        mn = int(at_m.group(2) or 0)
        ampm = (at_m.group(3) or "").lower()
        if ampm == "pm" and hr < 12:
            hr += 12
        elif ampm == "am" and hr == 12:
            hr = 0
        target = now.replace(hour=hr % 24, minute=mn % 60, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        title = re.sub(r"\bat\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?\b", "", text, flags=re.I)
        title = re.sub(r"^(?:remind\s+me\s+(?:to\s+)?)", "", title, flags=re.I).strip(" .,")
        return target.timestamp(), (title or "Scheduled Reminder")

    return None



def add_reminder(title: str, due_ts: float, recurrence: str = "") -> dict:
    rid = f"rem-{uuid.uuid4().hex[:10]}"
    now = time.time()
    with _DB_LOCK:
        conn = _get_conn()
        try:
            conn.execute(
                "INSERT INTO reminders (id, title, due_ts, recurrence, status, created_ts) VALUES (?, ?, ?, ?, 'pending', ?)",
                (rid, title.strip(), float(due_ts), recurrence, now),
            )
            conn.commit()
        finally:
            conn.close()
    return {"id": rid, "title": title.strip(), "due_ts": float(due_ts), "recurrence": recurrence, "status": "pending", "created_ts": now}


def list_reminders() -> list[dict]:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            rows = conn.execute(
                "SELECT id, title, due_ts, recurrence, status, created_ts FROM reminders ORDER BY due_ts ASC LIMIT 50"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def delete_reminder(rid: str) -> bool:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            cur = conn.execute("DELETE FROM reminders WHERE id = ?", (rid,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


# =====================================================================
# 3. CLIPBOARD INTELLIGENCE & HISTORY (LAST 20 ITEMS)
# =====================================================================

def classify_clipboard_text(text: str) -> str:
    s = text.strip()
    if re.match(r"^https?://", s, re.I):
        return "url"
    if re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", s):
        return "email"
    if any(k in s for k in ("Traceback", "Error:", "Exception", "SyntaxError", "def ", "function ", "const ", "import ", "{", "};")):
        return "code"
    return "text"


def _read_windows_clipboard() -> str:
    if os.name != "nt":
        return ""
    CF_UNICODETEXT = 13
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    if not user32.OpenClipboard(0):
        return ""
    try:
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return ""
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr) or ""
        finally:
            kernel32.GlobalUnlock(handle)
    except Exception:
        return ""
    finally:
        user32.CloseClipboard()


def write_windows_clipboard(text: str) -> bool:
    if os.name != "nt":
        return False
    try:
        subprocess.run(["clip"], input=text.encode("utf-16-le"), check=True)
        return True
    except Exception:
        return False


def record_clipboard_item(text: str) -> dict | None:
    cleaned = text.strip()
    if not cleaned:
        return None

    kind = classify_clipboard_text(cleaned)
    preview = cleaned[:140].replace("\n", " ")
    cid = f"clip-{uuid.uuid4().hex[:10]}"
    now = time.time()
    with _DB_LOCK:
        conn = _get_conn()
        try:
            last = conn.execute(
                "SELECT content FROM clipboard_history ORDER BY created_ts DESC LIMIT 1"
            ).fetchone()
            if last and last["content"] == cleaned:
                return None

            conn.execute(
                "INSERT INTO clipboard_history (id, content, kind, preview, created_ts) VALUES (?, ?, ?, ?, ?)",
                (cid, cleaned[:20000], kind, preview, now),
            )
            # Keep strictly last 20 items
            conn.execute(
                """
                DELETE FROM clipboard_history WHERE id NOT IN (
                    SELECT id FROM clipboard_history ORDER BY created_ts DESC LIMIT 20
                )
                """
            )
            conn.commit()
        finally:
            conn.close()
    return {"id": cid, "content": cleaned, "kind": kind, "preview": preview, "created_ts": now}


def list_clipboard_history() -> list[dict]:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            rows = conn.execute(
                "SELECT id, content, kind, preview, created_ts FROM clipboard_history ORDER BY created_ts DESC LIMIT 20"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def clear_clipboard_history() -> None:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            conn.execute("DELETE FROM clipboard_history")
            conn.commit()
        finally:
            conn.close()


# =====================================================================
# 4. SCREEN CAPTURE & LOCAL DOCUMENT Q&A
# =====================================================================

def _win32_gdi_grab():
    """Win32 GDI BitBlt fallback when PIL.ImageGrab raises OSError on headless/multi-DPI setups."""
    if os.name != "nt":
        return None
    from PIL import Image
    user32_l = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    w = int(user32_l.GetSystemMetrics(0))
    h = int(user32_l.GetSystemMetrics(1))
    if w <= 0 or h <= 0:
        return None
    hdc_screen = user32_l.GetDC(0)
    if not hdc_screen:
        return None
    hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
    old_obj = gdi32.SelectObject(hdc_mem, hbmp)
    try:
        if not gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, 0, 0, 0x00CC0020):
            return None
        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
            ]
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0
        buf = ctypes.create_string_buffer(w * h * 4)
        if not gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0):
            return None
        return Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1)
    finally:
        gdi32.SelectObject(hdc_mem, old_obj)
        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(hdc_mem)
        user32_l.ReleaseDC(0, hdc_screen)


def capture_screen_base64() -> dict:
    try:
        from PIL import ImageGrab
        img = None
        last_exc = None
        for grab_fn in (
            lambda: ImageGrab.grab(),
            lambda: ImageGrab.grab(all_screens=True),
            _win32_gdi_grab,
        ):
            try:
                candidate = grab_fn()
                if candidate is not None and candidate.size[0] > 0 and candidate.size[1] > 0:
                    img = candidate
                    break
            except Exception as exc:
                last_exc = exc
        if img is None:
            raise RuntimeError(str(last_exc or "screen grab failed"))
        w, h = img.size
        thumb = img.copy()
        thumb.thumbnail((1280, 720))
        buf = io.BytesIO()
        thumb.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return {"ok": True, "width": w, "height": h, "image_data_url": f"data:image/png;base64,{b64}"}
    except Exception as exc:
        return {"ok": False, "error": f"Screen capture unavailable in this session: {exc}"}


def extract_document_text(file_path: str = "", raw_text: str = "") -> dict:
    if raw_text.strip():
        return {"ok": True, "source": "pasted", "text": raw_text[:40000], "chars": len(raw_text)}

    p = Path(file_path.strip().strip('"'))
    if not p.is_file():
        return {"ok": False, "error": f"File not found: {p}"}

    ext = p.suffix.lower()
    extracted = ""
    if ext in (".txt", ".md", ".csv", ".json", ".py", ".js", ".jsx", ".ts", ".log", ".html", ".css"):
        extracted = p.read_text(encoding="utf-8", errors="ignore")
    elif ext == ".docx":
        with zipfile.ZipFile(p) as zf:
            xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            extracted = "\n".join("".join(el.itertext()) for el in root.iter() if el.tag.endswith("}p"))
    elif ext == ".pdf":
        try:
            import pypdf  # type: ignore
            reader = pypdf.PdfReader(str(p))
            extracted = "\n\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception:
            try:
                import fitz  # type: ignore
                doc = fitz.open(str(p))
                extracted = "\n\n".join(page.get_text() for page in doc)
            except Exception as e:
                return {"ok": False, "error": f"PDF reader unavailable ({e}). Install pypdf to parse PDFs."}
    else:
        return {"ok": False, "error": f"Unsupported document type: {ext}"}

    return {"ok": True, "source": p.name, "text": extracted[:40000], "chars": len(extracted)}


# =====================================================================
# 5. NOTES, CALENDAR, ROUTINES & PREFERENCES
# =====================================================================

def list_notes() -> list[dict]:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM notes ORDER BY pinned DESC, updated_ts DESC LIMIT 50").fetchall()]
        finally:
            conn.close()


def save_note(title: str, content: str, note_id: str = "", pinned: bool = False) -> dict:
    nid = note_id or f"note-{uuid.uuid4().hex[:10]}"
    now = time.time()
    with _DB_LOCK:
        conn = _get_conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO notes (id, title, content, pinned, updated_ts) VALUES (?, ?, ?, ?, ?)",
                (nid, title.strip() or "Untitled Note", content, 1 if pinned else 0, now),
            )
            conn.commit()
        finally:
            conn.close()
    return {"id": nid, "title": title.strip() or "Untitled Note", "content": content, "pinned": pinned, "updated_ts": now}


def delete_note(nid: str) -> bool:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            cur = conn.execute("DELETE FROM notes WHERE id = ?", (nid,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def list_calendar_events() -> list[dict]:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM calendar_events ORDER BY event_date ASC, event_time ASC LIMIT 50").fetchall()]
        finally:
            conn.close()


def add_calendar_event(title: str, event_date: str, event_time: str = "", notes: str = "") -> dict:
    eid = f"evt-{uuid.uuid4().hex[:10]}"
    now = time.time()
    with _DB_LOCK:
        conn = _get_conn()
        try:
            conn.execute(
                "INSERT INTO calendar_events (id, title, event_date, event_time, notes, created_ts) VALUES (?, ?, ?, ?, ?, ?)",
                (eid, title.strip(), event_date.strip(), event_time.strip(), notes.strip(), now),
            )
            conn.commit()
        finally:
            conn.close()
    return {"id": eid, "title": title.strip(), "event_date": event_date.strip(), "event_time": event_time.strip(), "notes": notes.strip()}


def delete_calendar_event(eid: str) -> bool:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            cur = conn.execute("DELETE FROM calendar_events WHERE id = ?", (eid,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def list_routines() -> list[dict]:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            rows = conn.execute("SELECT * FROM routines ORDER BY created_ts ASC").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["steps"] = json.loads(d.pop("steps_json", "[]"))
                except Exception:
                    d["steps"] = []
                out.append(d)
            return out
        finally:
            conn.close()


def save_routine(name: str, description: str, steps: list[dict]) -> dict:
    rid = f"routine-{uuid.uuid4().hex[:8]}"
    now = time.time()
    with _DB_LOCK:
        conn = _get_conn()
        try:
            conn.execute(
                "INSERT INTO routines (id, name, description, steps_json, created_ts) VALUES (?, ?, ?, ?, ?)",
                (rid, name.strip(), description.strip(), json.dumps(steps), now),
            )
            conn.commit()
        finally:
            conn.close()
    return {"id": rid, "name": name.strip(), "description": description.strip(), "steps": steps}


def delete_routine(rid: str) -> bool:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            cur = conn.execute("DELETE FROM routines WHERE id = ?", (rid,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def run_routine(rid: str) -> dict:
    routines = list_routines()
    target = next((r for r in routines if r["id"] == rid or r["name"].lower() == rid.lower()), None)
    if not target:
        return {"ok": False, "error": "Routine not found."}
    results = []
    for step in target.get("steps", []):
        stype = step.get("type")
        if stype == "timer":
            mins = float(step.get("minutes", 25))
            rem = add_reminder(step.get("label", target["name"]), time.time() + mins * 60)
            results.append(f"Timer set for {int(mins)} min")
        elif stype == "url" and step.get("url"):
            webbrowser.open(str(step["url"]))
            results.append(f"Opened {step['url']}")
        elif stype == "notify":
            push_notification("NOVA Routine", str(step.get("message", f"Running {target['name']}")), "info")
            results.append("Notification sent")
        elif stype == "agenda":
            events = list_calendar_events()
            rems = [r for r in list_reminders() if r["status"] == "pending"]
            results.append(f"{len(events)} event(s), {len(rems)} pending reminder(s)")
    return {"ok": True, "routine": target["name"], "results": results}


def list_preferences() -> list[dict]:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT key, value, updated_ts FROM preferences ORDER BY key ASC").fetchall()]
        finally:
            conn.close()


def set_preference(key: str, value: str) -> dict:
    now = time.time()
    k = key.strip()
    v = value.strip()
    with _DB_LOCK:
        conn = _get_conn()
        try:
            conn.execute("INSERT OR REPLACE INTO preferences (key, value, updated_ts) VALUES (?, ?, ?)", (k, v, now))
            conn.commit()
        finally:
            conn.close()
    return {"key": k, "value": v, "updated_ts": now}


def delete_preference(key: str) -> bool:
    with _DB_LOCK:
        conn = _get_conn()
        try:
            cur = conn.execute("DELETE FROM preferences WHERE key = ?", (key,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


# =====================================================================
# 6. FAST MEDIA & SYSTEM CONTROLS
# =====================================================================

_VK_MEDIA = {
    "play_pause": 0xB3,
    "next_track": 0xB0,
    "prev_track": 0xB1,
    "stop_media": 0xB2,
    "volume_mute": 0xAD,
    "volume_down": 0xAE,
    "volume_up": 0xAF,
}


def execute_system_action(action: str) -> dict:
    if os.name != "nt":
        return {"ok": False, "error": "Windows system controls only."}

    user32 = ctypes.windll.user32
    act = action.strip().lower()
    if act in _VK_MEDIA:
        vk = _VK_MEDIA[act]
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)
        return {"ok": True, "action": act, "message": f"Executed {act.replace('_', ' ')}."}

    if act == "snap_left":
        # Win + Left
        user32.keybd_event(0x5B, 0, 0, 0)
        user32.keybd_event(0x25, 0, 0, 0)
        user32.keybd_event(0x25, 0, 2, 0)
        user32.keybd_event(0x5B, 0, 2, 0)
        return {"ok": True, "action": act, "message": "Snapped active window left."}

    if act == "snap_right":
        user32.keybd_event(0x5B, 0, 0, 0)
        user32.keybd_event(0x27, 0, 0, 0)
        user32.keybd_event(0x27, 0, 2, 0)
        user32.keybd_event(0x5B, 0, 2, 0)
        return {"ok": True, "action": act, "message": "Snapped active window right."}

    if act == "minimize_all":
        user32.keybd_event(0x5B, 0, 0, 0)
        user32.keybd_event(0x4D, 0, 0, 0)  # Win + M
        user32.keybd_event(0x4D, 0, 2, 0)
        user32.keybd_event(0x5B, 0, 2, 0)
        return {"ok": True, "action": act, "message": "Minimized open windows."}

    if act == "dnd_toggle":
        # Open Focus Assist / Notification Center shortcut (Win + N) or toggle Windows Quiet Hours registry
        try:
            subprocess.run(
                [
                    "powershell", "-NoProfile", "-Command",
                    "$p='HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Notifications\\Settings';"
                    "if(Test-Path $p){$cur=(Get-ItemProperty -Path $p -Name NOC_GLOBAL_SETTING_TOASTS_ENABLED -ErrorAction SilentlyContinue).NOC_GLOBAL_SETTING_TOASTS_ENABLED;"
                    "$next=if($cur -eq 0){1}else{0};Set-ItemProperty -Path $p -Name NOC_GLOBAL_SETTING_TOASTS_ENABLED -Value $next -Type DWord;$next}"
                ],
                capture_output=True, text=True, timeout=4, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return {"ok": True, "action": act, "message": "Toggled Windows Do Not Disturb / toast notifications."}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    if act == "system_health":
        try:
            ps = (
                "$os = Get-CimInstance Win32_OperatingSystem;"
                "$freeGB = [math]::Round($os.FreePhysicalMemory / 1MB, 1);"
                "$totGB = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1);"
                "$top = Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 5 ProcessName, @{N='MB';E={[math]::Round($_.WorkingSet64/1MB,0)}};"
                "@{freeGB=$freeGB; totalGB=$totGB; top=$top} | ConvertTo-Json -Compress"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True, text=True, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            data = json.loads(res.stdout.strip()) if res.stdout.strip() else {}
            return {"ok": True, "action": act, "data": data}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    return {"ok": False, "error": f"Unknown system action: {action}"}


# =====================================================================
# 7. BACKGROUND DAEMON (REMINDER SCHEDULER + CLIPBOARD WATCHER)
# =====================================================================

def start_background_monitors() -> None:
    global _MONITOR_STARTED
    if _MONITOR_STARTED:
        return
    init_features_db()
    _MONITOR_STARTED = True

    def _scheduler_loop():
        last_watcher_check = 0.0
        while True:
            try:
                now = time.time()
                due_items = []
                with _DB_LOCK:
                    conn = _get_conn()
                    try:
                        rows = conn.execute(
                            "SELECT id, title, due_ts FROM reminders WHERE status = 'pending' AND due_ts <= ?",
                            (now,),
                        ).fetchall()
                        for r in rows:
                            due_items.append(dict(r))
                            conn.execute("UPDATE reminders SET status = 'fired' WHERE id = ?", (r["id"],))
                        if rows:
                            conn.commit()
                    finally:
                        conn.close()
                for item in due_items:
                    push_notification("NOVA Reminder", item["title"], kind="reminder", show_toast=True)

                # Poll registered web watchers gently every 5 minutes
                if now - last_watcher_check >= 300.0:
                    last_watcher_check = now
                    try:
                        from nova_agents.power_tools import check_watchers_once
                        for ch in check_watchers_once():
                            push_notification(
                                f"Watcher Alert: {ch['label']}",
                                f"Detected an update on {ch['url']}",
                                kind="watcher",
                                show_toast=True,
                            )
                    except Exception:
                        pass
            except Exception:
                pass
            time.sleep(1.5)

    def _clipboard_loop():
        global _LAST_CLIPBOARD_TEXT
        while True:
            try:
                txt = _read_windows_clipboard()
                if txt and txt.strip() != _LAST_CLIPBOARD_TEXT:
                    _LAST_CLIPBOARD_TEXT = txt.strip()
                    record_clipboard_item(_LAST_CLIPBOARD_TEXT)
            except Exception:
                pass
            time.sleep(1.2)

    threading.Thread(target=_scheduler_loop, daemon=True, name="NOVA-ReminderScheduler").start()
    threading.Thread(target=_clipboard_loop, daemon=True, name="NOVA-ClipboardWatcher").start()


# =====================================================================
# 8. FAST-PATH NATURAL LANGUAGE HANDLER
# =====================================================================

def try_fast_assistant_command(command: str) -> str | None:
    """Handles instant local assistant commands (reminders, media, clipboard, preferences, routines) without slow LLM roundtrips."""
    cmd = (command or "").strip()
    if not cmd:
        return None

    lower = cmd.lower()

    # Fast Media Controls
    if re.fullmatch(r"(?:pause|play|resume|toggle)(?:\s+(?:music|media|song|audio|playback))?", lower):
        execute_system_action("play_pause")
        return "Toggled media playback."
    if re.fullmatch(r"(?:next|skip)(?:\s+(?:song|track|music))?", lower):
        execute_system_action("next_track")
        return "Skipped to the next track."
    if re.fullmatch(r"(?:previous|prev|back)(?:\s+(?:song|track|music))?", lower):
        execute_system_action("prev_track")
        return "Went back to the previous track."
    if re.fullmatch(r"(?:mute|unmute)(?:\s+(?:volume|audio|sound))?", lower):
        execute_system_action("volume_mute")
        return "Toggled system mute."

    # Reminders / Timers
    if re.match(r"^(?:remind\s+me|set\s+(?:a\s+)?timer)\b", lower):
        parsed = parse_reminder_time(cmd)
        if parsed:
            due_ts, title = parsed
            add_reminder(title, due_ts)
            due_str = datetime.fromtimestamp(due_ts).strftime("%I:%M %p")
            return f"Got it — I'll remind you: **{title}** at **{due_str}**."

    # Preferences: "remember that my <key> is <value>"
    pref_m = re.match(r"^remember\s+(?:that\s+)?(?:my\s+)?(.+?)\s+(?:is|are)\s+(.+)$", cmd, re.I)
    if pref_m:
        k, v = pref_m.group(1).strip(), pref_m.group(2).strip().rstrip(".")
        set_preference(k, v)
        return f"Saved preference: **{k}** → `{v}`."

    # Clipboard quick check
    if re.fullmatch(r"(?:what'?s|show|check)\s+(?:on\s+)?(?:my\s+)?clipboard\??", lower):
        items = list_clipboard_history()
        if not items:
            return "Your clipboard history is currently empty."
        latest = items[0]
        return f"Latest clipboard ({latest['kind']}):\n\n```\n{latest['content'][:600]}\n```"

    # Window Controls (Snap left/right, Minimize)
    if re.fullmatch(r"snap\s+(?:this\s+)?window\s+left", lower):
        execute_system_action("snap_left")
        return "🪟 Snapped the active window to the left half."
    if re.fullmatch(r"snap\s+(?:this\s+)?window\s+right", lower):
        execute_system_action("snap_right")
        return "🪟 Snapped the active window to the right half."
    if re.fullmatch(r"minimize\s+(?:all\s+)?windows", lower):
        execute_system_action("minimize_all")
        return "🪟 Minimized open windows."

    # Focus Mode Timer
    focus_m = re.match(r"^(?:start\s+)?(?:a\s+)?(\d+)\s*(?:min|minute|minutes)\s+focus(?:\s+mode)?$", lower)
    if focus_m:
        mins = max(1, min(int(focus_m.group(1)), 180))
        add_reminder(f"Focus session ({mins} min) completed!", time.time() + mins * 60)
        execute_system_action("dnd_toggle")
        return f"⏱️ Started **{mins}-minute Focus Mode** and toggled Do Not Disturb. You'll get a toast when time's up!"

    # Laptop Performance Doctor
    if re.search(r"\b(?:why\s+is\s+my\s+(?:pc|laptop)\s+lagging|system\s+health|ram\s+usage|performance\s+doctor)\b", lower):
        from nova_agents.power_tools import get_system_health_and_doctor
        doc = get_system_health_and_doctor(include_processes=True)
        procs = doc.get("top_processes") or []
        labels = [str(p.get("ProcessName") or "") for p in procs]
        values = [float(p.get("MB") or 0) for p in procs]
        chart_block = ""
        if labels:
            chart_block = "\n\n```chart\n" + json.dumps({
                "type": "bar",
                "title": "Top RAM Usage by Process (MB)",
                "labels": labels,
                "values": values,
            }) + "\n```"
        advice_lines = "\n".join(f"- {a}" for a in doc.get("advice", []))
        return (
            f"## 🩺 Laptop Performance Doctor\n\n"
            f"- **RAM**: {doc['ram_percent']}% used ({doc['free_gb']} GB free of {doc['total_gb']} GB)\n"
            f"- **Power**: {'Plugged In ⚡' if doc['on_ac_power'] else 'On Battery 🔋'}"
            + (f" ({doc['battery_percent']}%)" if doc.get("battery_percent") is not None else "")
            + f"\n{advice_lines}{chart_block}\n\n"
            f"**Summary:** System pressure is **{doc['pressure']}**."
        )

    # Git Status / Diff Summary
    if re.fullmatch(r"(?:git\s+status|summarize\s+(?:my\s+)?(?:uncommitted\s+)?(?:changes|diff))", lower):
        from nova_agents.power_tools import git_status_summary
        gs = git_status_summary()
        if not gs.get("ok"):
            return f"⚠️ {gs.get('error')}"
        files_md = "\n".join(f"- `{f}`" for f in gs.get("changed_files", [])[:15]) or "- Clean working tree"
        return (
            f"## 🔀 Git Workspace (`{gs['branch']}`)\n\n"
            f"- **Modified / Untracked**: {gs['changed_count']} file(s)\n"
            f"- **Suggested Commit**: `{gs['suggested_commit_message']}`\n\n"
            f"{files_md}\n\n"
            f"**Summary:** Branch `{gs['branch']}` has {gs['changed_count']} uncommitted change(s)."
        )

    # Undo Last Reversible Action
    if re.fullmatch(r"undo\s+(?:that\s+)?(?:last\s+)?action", lower):
        from nova_agents.power_tools import undo_action
        res = undo_action()
        return f"↩️ {res.get('message')}" if res.get("ok") else f"⚠️ {res.get('error')}"

    return None


# =====================================================================
# 9. HTTP API ROUTER ADAPTERS (CALLED BY api.py)
# =====================================================================

def handle_features_get(route_path: str) -> tuple[int, dict] | None:
    init_features_db()
    if route_path == "/api/reminders":
        return 200, {"ok": True, "reminders": list_reminders()}
    if route_path == "/api/clipboard":
        return 200, {"ok": True, "items": list_clipboard_history()}
    if route_path == "/api/notes":
        return 200, {"ok": True, "notes": list_notes()}
    if route_path == "/api/calendar":
        return 200, {"ok": True, "events": list_calendar_events()}
    if route_path == "/api/routines":
        return 200, {"ok": True, "routines": list_routines()}
    if route_path == "/api/preferences":
        return 200, {"ok": True, "preferences": list_preferences()}
    if route_path == "/api/notifications/pending":
        return 200, {"ok": True, "notifications": pop_pending_notifications()}
    if route_path == "/api/desktop/config":
        cfg_file = PROJECT_ROOT / "nova_desktop_config.json"
        cfg = {"size_preset": "small", "avatar": "logo", "always_on_top": True, "mini_width": 440, "mini_height": 640}
        if cfg_file.is_file():
            try:
                loaded = json.loads(cfg_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    cfg.update(loaded)
            except Exception:
                pass
        return 200, {"ok": True, "config": cfg}
    return None


def handle_features_post(route_path: str, body: dict) -> tuple[int, dict] | None:
    init_features_db()
    if route_path == "/api/reminders":
        title = str(body.get("title") or "").strip()
        due_ts = body.get("due_ts")
        if due_ts is None and body.get("natural_time"):
            parsed = parse_reminder_time(str(body["natural_time"]))
            if parsed:
                due_ts, parsed_title = parsed
                title = title or parsed_title
        if not title or due_ts is None:
            return 400, {"ok": False, "error": "title and due_ts (or natural_time) are required"}
        return 200, {"ok": True, "reminder": add_reminder(title, float(due_ts), str(body.get("recurrence") or ""))}

    if route_path == "/api/clipboard/copy":
        txt = str(body.get("content") or "")
        if not txt:
            return 400, {"ok": False, "error": "content is required"}
        write_windows_clipboard(txt)
        return 200, {"ok": True}

    if route_path == "/api/screen/capture":
        try:
            return 200, capture_screen_base64()
        except Exception as exc:
            return 500, {"ok": False, "error": str(exc)}

    if route_path == "/api/docs/extract":
        res = extract_document_text(
            file_path=str(body.get("file_path") or ""),
            raw_text=str(body.get("raw_text") or ""),
        )
        return (200 if res.get("ok") else 400), res

    if route_path == "/api/notes":
        note = save_note(
            title=str(body.get("title") or "Untitled Note"),
            content=str(body.get("content") or ""),
            note_id=str(body.get("id") or ""),
            pinned=bool(body.get("pinned", False)),
        )
        return 200, {"ok": True, "note": note}

    if route_path == "/api/calendar":
        title = str(body.get("title") or "").strip()
        event_date = str(body.get("event_date") or "").strip()
        if not title or not event_date:
            return 400, {"ok": False, "error": "title and event_date are required"}
        evt = add_calendar_event(title, event_date, str(body.get("event_time") or ""), str(body.get("notes") or ""))
        return 200, {"ok": True, "event": evt}

    if route_path == "/api/routines":
        name = str(body.get("name") or "").strip()
        if not name:
            return 400, {"ok": False, "error": "name is required"}
        steps = body.get("steps") if isinstance(body.get("steps"), list) else []
        return 200, {"ok": True, "routine": save_routine(name, str(body.get("description") or ""), steps)}

    if route_path == "/api/routines/run":
        rid = str(body.get("id") or body.get("name") or "").strip()
        res = run_routine(rid)
        return (200 if res.get("ok") else 404), res

    if route_path == "/api/preferences":
        k = str(body.get("key") or "").strip()
        v = str(body.get("value") or "").strip()
        if not k:
            return 400, {"ok": False, "error": "key is required"}
        return 200, {"ok": True, "preference": set_preference(k, v)}

    if route_path == "/api/system/action":
        act = str(body.get("action") or "").strip()
        res = execute_system_action(act)
        return (200 if res.get("ok") else 400), res

    if route_path == "/api/assistant/quick":
        cmd = str(body.get("command") or "").strip()
        reply = try_fast_assistant_command(cmd)
        return 200, {"ok": True, "handled": reply is not None, "reply": reply or ""}

    if route_path == "/api/desktop/config":
        cfg_file = PROJECT_ROOT / "nova_desktop_config.json"
        cfg = {"size_preset": "small", "avatar": "logo", "always_on_top": True, "mini_width": 440, "mini_height": 640}
        if cfg_file.is_file():
            try:
                loaded = json.loads(cfg_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    cfg.update(loaded)
            except Exception:
                pass
        for k in ("size_preset", "avatar", "always_on_top", "mini_width", "mini_height", "theme", "accent"):
            if k in body:
                cfg[k] = body[k]
        try:
            cfg_file.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        except Exception as exc:
            return 500, {"ok": False, "error": str(exc)}
        return 200, {"ok": True, "config": cfg}

    return None


def handle_features_delete(route_path: str) -> tuple[int, dict] | None:
    init_features_db()
    if route_path.startswith("/api/reminders/"):
        rid = route_path.rsplit("/", 1)[-1]
        return 200, {"ok": delete_reminder(rid)}
    if route_path == "/api/clipboard":
        clear_clipboard_history()
        return 200, {"ok": True}
    if route_path.startswith("/api/notes/"):
        nid = route_path.rsplit("/", 1)[-1]
        return 200, {"ok": delete_note(nid)}
    if route_path.startswith("/api/calendar/"):
        eid = route_path.rsplit("/", 1)[-1]
        return 200, {"ok": delete_calendar_event(eid)}
    if route_path.startswith("/api/routines/"):
        rid = route_path.rsplit("/", 1)[-1]
        return 200, {"ok": delete_routine(rid)}
    if route_path.startswith("/api/preferences/"):
        from urllib.parse import unquote
        key = unquote(route_path.rsplit("/", 1)[-1])
        return 200, {"ok": delete_preference(key)}
    return None

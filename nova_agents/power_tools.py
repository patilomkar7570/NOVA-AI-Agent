"""NOVA Power Tools — Tier 1 & Tier 2 Desktop, Export, Diagnostics & Productivity Engine.

Provides hardware-friendly, zero-GPU capabilities for Windows 11/10 (Ryzen 5 + 16 GB RAM):
1. Chat & Report Exporters (PDF via reportlab, DOCX via python-docx, PPTX via python-pptx, Markdown, HTML)
2. Action Undo Ledger (reversible filesystem moves & workspace actions)
3. Smart File Organizer & Disk Space Analyzer
4. Git & GitHub Copilot helpers
5. Smart Battery & RAM Guard + Laptop Performance Doctor
6. YouTube & Article Digest
7. Web Change / Price / Release Watchers
8. Email Draft Composer & Cloud Image/SVG Synthesis Hook
9. Secure Local Wi-Fi Phone Remote PIN Bridge
"""
from __future__ import annotations

import ctypes
from datetime import datetime
import hashlib
import html
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from typing import Any

_TOOLS_LOCK = threading.Lock()
_DEFAULT_DB: Path | None = None
_PIN_FAIL_LOCK = threading.Lock()
_PIN_FAIL_STATE: dict[str, Any] = {"count": 0, "locked_until": 0.0}
_PIN_MAX_ATTEMPTS = 5
_PIN_LOCKOUT_SECONDS = 60.0

_ORGANIZER_CATEGORIES: dict[str, set[str]] = {
    "Documents": {".pdf", ".docx", ".doc", ".txt", ".md", ".rtf", ".xlsx", ".xls", ".csv", ".pptx", ".ppt"},
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico"},
    "Installers": {".exe", ".msi", ".msix", ".bat"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Media": {".mp3", ".wav", ".flac", ".mp4", ".mkv", ".mov", ".webm"},
    "Code": {".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".json", ".sql"},
}


def _resolve_default_tools_db() -> Path:
    global _DEFAULT_DB
    if _DEFAULT_DB is None:
        from .security_helpers import resolve_runtime_db
        _DEFAULT_DB = resolve_runtime_db("nova_power_tools.sqlite3", Path(__file__).resolve().parent.parent)
    return _DEFAULT_DB


def _get_conn(db_path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path or _resolve_default_tools_db()), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_power_tools_db(db_path: Path | None = None) -> None:
    with _TOOLS_LOCK:
        conn = _get_conn(db_path)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS undo_ledger (
                    id TEXT PRIMARY KEY,
                    action_type TEXT NOT NULL,
                    description TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT DEFAULT 'active',
                    created_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS web_watchers (
                    id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    url TEXT NOT NULL,
                    last_hash TEXT,
                    last_snippet TEXT,
                    last_checked REAL,
                    changed INTEGER DEFAULT 0,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS remote_pairing (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    pin TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.commit()
        finally:
            conn.close()


# ============================================================================
# 1. FULL CHAT EXPORTER (PDF, DOCX, PPTX, MARKDOWN, HTML)
# ============================================================================

def _strip_markdown_plain(text: str) -> str:
    clean = re.sub(r"```[\s\S]*?```", lambda m: "\n" + m.group(0).strip("`").strip() + "\n", text or "")
    clean = re.sub(r"`([^`]+)`", r"\1", clean)
    clean = re.sub(r"\*\*([^*]+)\*\*", r"\1", clean)
    clean = re.sub(r"^#{1,6}\s+", "", clean, flags=re.M)
    return clean.strip()


def export_chat_bytes(chat: dict[str, Any], fmt: str = "pdf") -> tuple[bytes, str, str]:
    """Export an entire chat conversation to pdf, docx, pptx, md, or html."""
    fmt_clean = (fmt or "pdf").strip().lower().lstrip(".")
    title = str(chat.get("title") or "NOVA Conversation").strip()
    messages = list(chat.get("messages") or [])
    safe_slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", title).strip("_")[:48] or "nova_chat"
    exported_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    if fmt_clean == "md":
        lines = [f"# {title}", f"*Exported from NOVA on {exported_at}*", ""]
        for msg in messages:
            role = "User" if msg.get("role") == "user" else "NOVA"
            lines.append(f"## {role}")
            lines.append(str(msg.get("content") or ""))
            lines.append("")
        return "\n".join(lines).encode("utf-8"), "text/markdown; charset=utf-8", f"{safe_slug}.md"

    if fmt_clean == "html":
        blocks = []
        for msg in messages:
            role = "You" if msg.get("role") == "user" else "NOVA"
            cls = "user" if msg.get("role") == "user" else "assistant"
            body = html.escape(str(msg.get("content") or "")).replace("\n", "<br>")
            blocks.append(f'<article class="msg {cls}"><header>{role}</header><div class="body">{body}</div></article>')
        doc_html = (
            "<!DOCTYPE html><html lang='en'><head><meta charset='UTF-8'>"
            f"<title>{html.escape(title)}</title>"
            "<style>body{font-family:system-ui,sans-serif;max-width:840px;margin:40px auto;padding:0 20px;background:#0e1217;color:#f1f5f9;line-height:1.6}"
            "h1{margin-bottom:4px}.meta{color:#94a3b8;font-size:13px;margin-bottom:28px}"
            ".msg{padding:16px 20px;border-radius:12px;margin-bottom:14px;border:1px solid rgba(255,255,255,.1);background:#151b23}"
            ".msg.user{background:#1b2634}.msg header{font-weight:700;font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:#93c5fd;margin-bottom:8px}</style>"
            f"</head><body><h1>{html.escape(title)}</h1><div class='meta'>Exported from NOVA · {exported_at} · {len(messages)} messages</div>"
            + "".join(blocks)
            + "</body></html>"
        )
        return doc_html.encode("utf-8"), "text/html; charset=utf-8", f"{safe_slug}.html"

    if fmt_clean == "docx":
        from docx import Document
        doc = Document()
        doc.add_heading(title, level=0)
        doc.add_paragraph(f"Exported from NOVA on {exported_at} ({len(messages)} messages)")
        for msg in messages:
            role_label = "You" if msg.get("role") == "user" else "NOVA"
            doc.add_heading(role_label, level=2)
            doc.add_paragraph(_strip_markdown_plain(str(msg.get("content") or "")))
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", f"{safe_slug}.docx"

    if fmt_clean == "pptx":
        from pptx import Presentation
        from pptx.util import Inches, Pt
        prs = Presentation()
        cover = prs.slides.add_slide(prs.slide_layouts[0])
        cover.shapes.title.text = title
        cover.placeholders[1].text = f"Exported from NOVA • {exported_at} • {len(messages)} messages"

        for idx, msg in enumerate(messages, start=1):
            slide = prs.slides.add_slide(prs.slide_layouts[1])
            role_label = "Prompt" if msg.get("role") == "user" else "NOVA Response"
            slide.shapes.title.text = f"#{idx} — {role_label}"
            body = slide.placeholders[1].text_frame
            body.word_wrap = True
            text = _strip_markdown_plain(str(msg.get("content") or ""))[:1400]
            lines = [ln for ln in text.splitlines() if ln.strip()][:14]
            if lines:
                body.text = lines[0]
                for ln in lines[1:]:
                    p = body.add_paragraph()
                    p.text = ln
                    p.font.size = Pt(14)
            else:
                body.text = "(Empty message)"
        buf = io.BytesIO()
        prs.save(buf)
        return buf.getvalue(), "application/vnd.openxmlformats-officedocument.presentationml.presentation", f"{safe_slug}.pptx"

    if fmt_clean == "pdf":
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib import colors
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=48, rightMargin=48, topMargin=48, bottomMargin=48)
        styles = getSampleStyleSheet()
        role_style = ParagraphStyle(
            "NovaRole", parent=styles["Heading3"], textColor=colors.HexColor("#2f5d50"), spaceAfter=4, spaceBefore=10
        )
        body_style = ParagraphStyle(
            "NovaBody", parent=styles["Normal"], fontSize=10.5, leading=14.5, spaceAfter=8
        )
        story = [
            Paragraph(html.escape(title), styles["Title"]),
            Paragraph(f"Exported from NOVA • {exported_at} • {len(messages)} messages", styles["Italic"]),
            Spacer(1, 14),
        ]
        for msg in messages:
            role_label = "You" if msg.get("role") == "user" else "NOVA Assistant"
            story.append(Paragraph(role_label, role_style))
            plain = html.escape(_strip_markdown_plain(str(msg.get("content") or ""))).replace("\n", "<br/>")
            story.append(Paragraph(plain or "(No text)", body_style))
        doc.build(story)
        return buf.getvalue(), "application/pdf", f"{safe_slug}.pdf"

    raise ValueError(f"Unsupported export format: {fmt}")


# ============================================================================
# 2. ACTION UNDO LEDGER
# ============================================================================

def record_undoable_action(action_type: str, description: str, payload: dict[str, Any], db_path: Path | None = None) -> str:
    init_power_tools_db(db_path)
    aid = f"undo_{int(time.time() * 1000)}_{secrets.token_hex(3)}"
    with _TOOLS_LOCK:
        conn = _get_conn(db_path)
        try:
            conn.execute(
                "INSERT INTO undo_ledger (id, action_type, description, payload_json, status, created_at) VALUES (?, ?, ?, ?, 'active', ?)",
                (aid, action_type, description, json.dumps(payload), time.time()),
            )
            conn.commit()
        finally:
            conn.close()
    return aid


def list_undo_actions(limit: int = 10, db_path: Path | None = None) -> list[dict[str, Any]]:
    init_power_tools_db(db_path)
    with _TOOLS_LOCK:
        conn = _get_conn(db_path)
        try:
            rows = conn.execute(
                "SELECT id, action_type, description, status, created_at FROM undo_ledger ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def _is_safe_filesystem_path(path_obj: Path) -> bool:
    """Reject root drives and protected operating system directories."""
    resolved = path_obj.resolve()
    if resolved == Path(resolved.anchor):
        return False
    lower = str(resolved).lower().replace("/", "\\")
    blocked_prefixes = (
        "c:\\windows",
        "c:\\program files",
        "c:\\program files (x86)",
        "c:\\recovery",
        "\\etc",
        "\\bin",
        "\\sbin",
        "\\usr\\bin",
        "\\usr\\sbin",
    )
    return not any(lower.startswith(prefix) for prefix in blocked_prefixes)


def undo_action(action_id: str | None = None, db_path: Path | None = None) -> dict[str, Any]:
    """Revert the given (or most recent) undoable action."""
    init_power_tools_db(db_path)
    with _TOOLS_LOCK:
        conn = _get_conn(db_path)
        try:
            if action_id:
                row = conn.execute("SELECT * FROM undo_ledger WHERE id = ? AND status = 'active'", (action_id,)).fetchone()
            else:
                row = conn.execute("SELECT * FROM undo_ledger WHERE status = 'active' ORDER BY created_at DESC LIMIT 1").fetchone()
            if not row:
                return {"ok": False, "error": "No reversible action found to undo."}

            payload = json.loads(row["payload_json"])
            reverted = 0
            if row["action_type"] == "file_moves":
                for move in reversed(payload.get("moves", [])):
                    src = Path(move["src"])
                    dst = Path(move["dst"])
                    if not (_is_safe_filesystem_path(src) and _is_safe_filesystem_path(dst)):
                        continue
                    if dst.exists():
                        src.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(dst), str(src))
                        reverted += 1
            elif row["action_type"] == "file_writes":
                for fp in payload.get("paths", []):
                    p = Path(fp)
                    if not _is_safe_filesystem_path(p):
                        continue
                    if p.exists() and p.is_file():
                        p.unlink()
                        reverted += 1

            conn.execute("UPDATE undo_ledger SET status = 'undone' WHERE id = ?", (row["id"],))
            conn.commit()
            return {
                "ok": True,
                "action_id": row["id"],
                "description": row["description"],
                "reverted_count": reverted,
                "message": f"Reverted: {row['description']} ({reverted} item(s) restored).",
            }
        finally:
            conn.close()


# ============================================================================
# 3. SMART FILE ORGANIZER & DISK SPACE ANALYZER
# ============================================================================

def analyze_directory(folder_path: str | Path | None = None) -> dict[str, Any]:
    """Scan disk usage by category and detect large / duplicate files without mutating disk."""
    target = Path(folder_path or (Path.home() / "Downloads")).expanduser().resolve()
    if not _is_safe_filesystem_path(target):
        return {"ok": False, "error": "Cannot organize protected system or root directories."}
    if not target.exists() or not target.is_dir():
        return {"ok": False, "error": f"Directory not found: {target}"}
    if not _is_safe_filesystem_path(target):
        return {"ok": False, "error": "Cannot inspect protected OS system or drive-root directories."}

    category_sizes: dict[str, int] = {}
    large_files: list[dict[str, Any]] = []
    size_buckets: dict[int, list[Path]] = {}
    total_bytes = 0
    file_count = 0

    for item in target.iterdir():
        if not item.is_file():
            continue
        try:
            sz = item.stat().st_size
        except OSError:
            continue
        file_count += 1
        total_bytes += sz
        ext = item.suffix.lower()
        cat = next((c for c, exts in _ORGANIZER_CATEGORIES.items() if ext in exts), "Other")
        category_sizes[cat] = category_sizes.get(cat, 0) + sz
        large_files.append({"name": item.name, "size_mb": round(sz / (1024 * 1024), 2), "category": cat})
        if sz > 0:
            size_buckets.setdefault(sz, []).append(item)

    large_files.sort(key=lambda x: x["size_mb"], reverse=True)
    duplicates: list[list[str]] = []
    for sz, paths in size_buckets.items():
        if len(paths) < 2 or sz > 50 * 1024 * 1024:
            continue
        hashes: dict[str, list[str]] = {}
        for p in paths:
            try:
                digest = hashlib.md5(p.read_bytes()[:262144]).hexdigest()
                hashes.setdefault(digest, []).append(p.name)
            except OSError:
                pass
        for names in hashes.values():
            if len(names) > 1:
                duplicates.append(names)

    return {
        "ok": True,
        "path": str(target),
        "file_count": file_count,
        "total_mb": round(total_bytes / (1024 * 1024), 2),
        "categories_mb": {k: round(v / (1024 * 1024), 2) for k, v in category_sizes.items()},
        "largest_files": large_files[:10],
        "potential_duplicates": duplicates[:10],
    }


def organize_folder(folder_path: str | Path | None = None, dry_run: bool = True, db_path: Path | None = None) -> dict[str, Any]:
    """Group loose files in a folder into typed subfolders with full Undo support."""
    target = Path(folder_path or (Path.home() / "Downloads")).expanduser().resolve()
    if not _is_safe_filesystem_path(target):
        return {"ok": False, "error": "Cannot organize protected system or root directories."}
    if not target.exists() or not target.is_dir():
        return {"ok": False, "error": f"Directory not found: {target}"}

    # Refuse critical system directories
    target_lower = str(target).lower()
    if any(target_lower.startswith(p) for p in ("c:\\windows", "c:\\program files", "c:\\recovery")):
        return {"ok": False, "error": "Cannot organize protected Windows system directories."}

    planned_moves: list[dict[str, str]] = []
    for item in target.iterdir():
        if not item.is_file() or item.name.startswith("."):
            continue
        ext = item.suffix.lower()
        cat = next((c for c, exts in _ORGANIZER_CATEGORIES.items() if ext in exts), "Other")
        dst = target / cat / item.name
        if dst == item:
            continue
        planned_moves.append({"src": str(item), "dst": str(dst), "category": cat, "name": item.name})

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "path": str(target),
            "planned_count": len(planned_moves),
            "moves": planned_moves[:50],
        }

    executed: list[dict[str, str]] = []
    for mv in planned_moves:
        src_p = Path(mv["src"])
        dst_p = Path(mv["dst"])
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        if dst_p.exists():
            dst_p = dst_p.with_stem(f"{dst_p.stem}_{int(time.time())}")
        shutil.move(str(src_p), str(dst_p))
        executed.append({"src": str(src_p), "dst": str(dst_p), "category": mv["category"]})

    undo_id = ""
    if executed:
        undo_id = record_undoable_action(
            "file_moves",
            f"Organized {len(executed)} files in {target.name}",
            {"moves": executed},
            db_path=db_path,
        )

    return {
        "ok": True,
        "dry_run": False,
        "path": str(target),
        "moved_count": len(executed),
        "undo_id": undo_id,
    }


# ============================================================================
# 4. GIT & GITHUB COPILOT HELPERS
# ============================================================================

def git_status_summary(repo_dir: str | Path | None = None) -> dict[str, Any]:
    root = Path(repo_dir or Path.cwd()).resolve()
    try:
        status_proc = subprocess.run(["git", "status", "--short"], cwd=str(root), capture_output=True, text=True, timeout=6)
        if status_proc.returncode != 0:
            return {"ok": False, "error": status_proc.stderr.strip() or "Not a git repository."}
        diff_stat = subprocess.run(["git", "diff", "--stat"], cwd=str(root), capture_output=True, text=True, timeout=6)
        branch_proc = subprocess.run(["git", "branch", "--show-current"], cwd=str(root), capture_output=True, text=True, timeout=6)
        log_proc = subprocess.run(["git", "log", "-n", "5", "--oneline"], cwd=str(root), capture_output=True, text=True, timeout=6)

        changed_files = [ln.strip() for ln in status_proc.stdout.splitlines() if ln.strip()]
        branch = branch_proc.stdout.strip() or "main"
        suggested_msg = f"chore({branch}): update {len(changed_files)} workspace file(s)" if changed_files else "chore: clean working tree"
        return {
            "ok": True,
            "branch": branch,
            "changed_count": len(changed_files),
            "changed_files": changed_files[:40],
            "diff_stat": diff_stat.stdout.strip(),
            "recent_commits": log_proc.stdout.strip().splitlines(),
            "suggested_commit_message": suggested_msg,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ============================================================================
# 5. BATTERY & RAM GUARD + LAPTOP PERFORMANCE DOCTOR
# ============================================================================

class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


def get_system_health_and_doctor(include_processes: bool = True) -> dict[str, Any]:
    """Low-overhead RAM, Battery, and Process telemetry for Ryzen 5 + 16 GB Windows laptops."""
    ram_percent = 0
    total_gb = 16.0
    free_gb = 8.0
    battery_percent: int | None = None
    on_ac_power = True
    battery_saver = False

    if os.name == "nt":
        try:
            mem = _MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                ram_percent = int(mem.dwMemoryLoad)
                total_gb = round(mem.ullTotalPhys / (1024 ** 3), 2)
                free_gb = round(mem.ullAvailPhys / (1024 ** 3), 2)
        except Exception:
            pass

        try:
            pwr = _SYSTEM_POWER_STATUS()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(pwr)):
                on_ac_power = pwr.ACLineStatus == 1
                if pwr.BatteryLifePercent <= 100:
                    battery_percent = int(pwr.BatteryLifePercent)
                battery_saver = bool(pwr.SystemStatusFlag & 1)
        except Exception:
            pass

    top_processes: list[dict[str, Any]] = []
    if include_processes and os.name == "nt":
        try:
            ps = (
                "Get-Process | Sort-Object WorkingSet64 -Descending | "
                "Select-Object -First 6 ProcessName, @{N='MB';E={[math]::Round($_.WorkingSet64/1MB,1)}} | "
                "ConvertTo-Json -Compress"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True, text=True, timeout=4,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if res.stdout.strip():
                parsed = json.loads(res.stdout.strip())
                top_processes = parsed if isinstance(parsed, list) else [parsed]
        except Exception:
            pass

    pressure = "high" if ram_percent >= 84 else ("moderate" if ram_percent >= 70 else "healthy")
    recommend_light_model = pressure == "high" or (not on_ac_power and battery_percent is not None and battery_percent <= 25) or battery_saver
    advice = []
    if ram_percent >= 84:
        advice.append(f"RAM usage is high ({ram_percent}%). Recommend lightweight chat/cloud model instead of heavy 8B inference.")
    if battery_saver or (not on_ac_power and battery_percent is not None and battery_percent <= 25):
        advice.append("Laptop is on low battery / battery saver — NOVA shifts heavy workloads to fast routes.")
    if not advice:
        advice.append(f"System healthy: {free_gb} GB / {total_gb} GB RAM available.")

    return {
        "ok": True,
        "ram_percent": ram_percent,
        "total_gb": total_gb,
        "free_gb": free_gb,
        "on_ac_power": on_ac_power,
        "battery_percent": battery_percent,
        "battery_saver": battery_saver,
        "pressure": pressure,
        "recommend_light_model": recommend_light_model,
        "top_processes": top_processes,
        "advice": advice,
    }


# ============================================================================
# 6. YOUTUBE & ARTICLE DIGEST
# ============================================================================

def _is_safe_public_url(url: str) -> tuple[bool, str]:
    """Block SSRF against loopback, private LAN, link-local, or cloud metadata IPs."""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return False, "Invalid URL format."
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False, "Only public http(s) URLs are allowed."
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        return False, "Access to local/internal hostnames is blocked."
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False, "Could not resolve hostname."
    for info in infos:
        ip_str = info[4][0].split("%", 1)[0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_multicast
                or ip_obj.is_reserved
                or ip_obj.is_unspecified
            ):
                return False, "Access to private or loopback IP addresses is blocked."
        except ValueError:
            return False, "Invalid resolved IP."
    return True, "ok"


def fetch_and_digest_url(url: str) -> dict[str, Any]:
    """Fetch a webpage or YouTube URL and extract a clean structured digest."""
    target = (url or "").strip()
    if not target.startswith(("http://", "https://")):
        return {"ok": False, "error": "Please provide a valid http(s) URL."}
    safe_url, safe_reason = _is_safe_public_url(target)
    if not safe_url:
        return {"ok": False, "error": safe_reason}
    try:
        req = urllib.request.Request(
            target,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NOVA-Agent/1.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8", errors="replace")

        title_m = re.search(r"<title[^>]*>([\s\S]*?)</title>", raw, re.I)
        title = html.unescape(re.sub(r"\s+", " ", title_m.group(1))).strip() if title_m else target

        desc_m = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']', raw, re.I)
        description = html.unescape(desc_m.group(1).strip()) if desc_m else ""

        cleaned = re.sub(r"<(script|style|noscript|svg)[^>]*>[\s\S]*?</\1>", " ", raw, flags=re.I)
        headings = [
            html.unescape(re.sub(r"<[^>]+>", "", h)).strip()
            for h in re.findall(r"<h[1-3][^>]*>([\s\S]*?)</h[1-3]>", cleaned, re.I)
        ]
        headings = [h for h in headings if 3 <= len(h) <= 120][:8]

        text = html.unescape(re.sub(r"<[^>]+>", " ", cleaned))
        text = re.sub(r"\s+", " ", text).strip()
        excerpt = text[:2400]

        is_yt = "youtube.com" in target.lower() or "youtu.be" in target.lower()
        return {
            "ok": True,
            "url": target,
            "kind": "youtube" if is_yt else "article",
            "title": title,
            "description": description,
            "headings": headings,
            "excerpt": excerpt,
            "digest_markdown": (
                f"### {'🎬 YouTube Digest' if is_yt else '📰 Web Article Digest'}: {title}\n\n"
                + (f"> {description}\n\n" if description else "")
                + ("**Key Sections:**\n" + "\n".join(f"- {h}" for h in headings) + "\n\n" if headings else "")
                + f"**Content Preview:**\n{excerpt[:900]}{'…' if len(excerpt) > 900 else ''}"
            ),
        }
    except Exception as exc:
        return {"ok": False, "error": f"Could not fetch URL: {exc}"}


# ============================================================================
# 7. WEB CHANGE / PRICE / RELEASE WATCHERS
# ============================================================================

def add_watcher(label: str, url: str, db_path: Path | None = None) -> dict[str, Any]:
    init_power_tools_db(db_path)
    wid = f"watch_{secrets.token_hex(4)}"
    initial_hash = ""
    initial_snippet = ""
    res = fetch_and_digest_url(url)
    if res.get("ok"):
        initial_snippet = (res.get("title") or "") + " | " + (res.get("excerpt") or "")[:200]
        initial_hash = hashlib.sha256(initial_snippet.encode("utf-8", errors="ignore")).hexdigest()

    now = time.time()
    with _TOOLS_LOCK:
        conn = _get_conn(db_path)
        try:
            conn.execute(
                "INSERT INTO web_watchers (id, label, url, last_hash, last_snippet, last_checked, changed, created_at) VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                (wid, label.strip(), url.strip(), initial_hash, initial_snippet, now, now),
            )
            conn.commit()
        finally:
            conn.close()
    return {"id": wid, "label": label.strip(), "url": url.strip(), "last_hash": initial_hash, "changed": False}


def list_watchers(db_path: Path | None = None) -> list[dict[str, Any]]:
    init_power_tools_db(db_path)
    with _TOOLS_LOCK:
        conn = _get_conn(db_path)
        try:
            rows = conn.execute("SELECT * FROM web_watchers ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def delete_watcher(wid: str, db_path: Path | None = None) -> bool:
    init_power_tools_db(db_path)
    with _TOOLS_LOCK:
        conn = _get_conn(db_path)
        try:
            cur = conn.execute("DELETE FROM web_watchers WHERE id = ?", (wid,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def check_watchers_once(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Poll registered web watchers and return any that detected content changes."""
    watchers = list_watchers(db_path)
    changed_items: list[dict[str, Any]] = []
    for w in watchers:
        res = fetch_and_digest_url(w["url"])
        if not res.get("ok"):
            continue
        snippet = (res.get("title") or "") + " | " + (res.get("excerpt") or "")[:200]
        digest = hashlib.sha256(snippet.encode("utf-8", errors="ignore")).hexdigest()
        has_changed = bool(w["last_hash"] and digest != w["last_hash"])
        with _TOOLS_LOCK:
            conn = _get_conn(db_path)
            try:
                conn.execute(
                    "UPDATE web_watchers SET last_hash = ?, last_snippet = ?, last_checked = ?, changed = ? WHERE id = ?",
                    (digest, snippet, time.time(), 1 if has_changed else 0, w["id"]),
                )
                conn.commit()
            finally:
                conn.close()
        if has_changed:
            changed_items.append({"id": w["id"], "label": w["label"], "url": w["url"], "snippet": snippet})
    return changed_items


# ============================================================================
# 8. EMAIL DRAFT COMPOSER & PHONE REMOTE BRIDGE PIN
# ============================================================================

def compose_email_draft(to: str = "", subject: str = "", body: str = "") -> dict[str, Any]:
    params = urllib.parse.urlencode({"subject": subject, "body": body})
    mailto_url = f"mailto:{urllib.parse.quote(to)}?{params}"
    gmail_url = f"https://mail.google.com/mail/?view=cm&fs=1&to={urllib.parse.quote(to)}&su={urllib.parse.quote(subject)}&body={urllib.parse.quote(body)}"
    return {
        "ok": True,
        "to": to,
        "subject": subject,
        "body": body,
        "mailto_url": mailto_url,
        "gmail_url": gmail_url,
    }


def get_or_create_remote_pin(rotate: bool = False, db_path: Path | None = None) -> dict[str, Any]:
    init_power_tools_db(db_path)
    with _TOOLS_LOCK:
        conn = _get_conn(db_path)
        try:
            row = conn.execute("SELECT pin, created_at FROM remote_pairing WHERE id = 1").fetchone()
            if row and not rotate:
                return {"ok": True, "pin": row["pin"], "created_at": row["created_at"]}
            pin = f"{secrets.randbelow(900000) + 100000}"
            now = time.time()
            conn.execute("INSERT OR REPLACE INTO remote_pairing (id, pin, created_at) VALUES (1, ?, ?)", (pin, now))
            conn.commit()
            return {"ok": True, "pin": pin, "created_at": now}
        finally:
            conn.close()


def get_remote_lockout_remaining() -> int:
    with _PIN_FAIL_LOCK:
        rem = float(_PIN_FAIL_STATE.get("locked_until", 0.0)) - time.time()
        return max(0, int(rem + 0.999)) if rem > 0 else 0


def reset_remote_pin_rate_limit() -> None:
    with _PIN_FAIL_LOCK:
        _PIN_FAIL_STATE["count"] = 0
        _PIN_FAIL_STATE["locked_until"] = 0.0


def verify_remote_pin(pin: str, db_path: Path | None = None) -> bool:
    with _PIN_FAIL_LOCK:
        now = time.time()
        if float(_PIN_FAIL_STATE.get("locked_until", 0.0)) > now:
            return False
    info = get_or_create_remote_pin(rotate=False, db_path=db_path)
    matched = secrets.compare_digest(str(pin or "").strip(), str(info["pin"]))
    with _PIN_FAIL_LOCK:
        if matched:
            _PIN_FAIL_STATE["count"] = 0
            _PIN_FAIL_STATE["locked_until"] = 0.0
        else:
            cnt = int(_PIN_FAIL_STATE.get("count", 0)) + 1
            _PIN_FAIL_STATE["count"] = cnt
            if cnt >= _PIN_MAX_ATTEMPTS:
                _PIN_FAIL_STATE["locked_until"] = time.time() + _PIN_LOCKOUT_SECONDS
    return matched


def generate_vector_art_svg(prompt: str, accent: str = "#58776c") -> dict[str, Any]:
    """Generate clean scalable SVG illustration/diagram locally (zero GPU fallback for Cloud Image)."""
    safe_label = html.escape((prompt or "NOVA Concept Visual")[:64])
    safe_accent = accent if re.fullmatch(r"#[0-9a-fA-F]{3,8}", str(accent or "")) else "#58776c"
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" width="640" height="360">'
        "<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>"
        f"<stop offset='0%' stop-color='{safe_accent}' stop-opacity='0.9'/>"
        "<stop offset='100%' stop-color='#0f172a' stop-opacity='0.95'/></linearGradient></defs>"
        "<rect width='640' height='360' rx='20' fill='url(#g)'/>"
        "<circle cx='500' cy='100' r='90' fill='rgba(255,255,255,0.08)'/>"
        "<circle cx='140' cy='270' r='70' fill='rgba(255,255,255,0.06)'/>"
        "<rect x='48' y='120' width='544' height='120' rx='16' fill='rgba(15,23,42,0.55)' stroke='rgba(255,255,255,0.22)'/>"
        f"<text x='320' y='175' text-anchor='middle' fill='#f8fafc' font-family='system-ui,sans-serif' font-size='22' font-weight='700'>{safe_label}</text>"
        "<text x='320' y='208' text-anchor='middle' fill='#cbd5e1' font-family='system-ui,sans-serif' font-size='13'>NOVA Vector Visual · Configure Gemini key in Settings for Imagen Cloud photorealism</text>"
        "</svg>"
    )
    return {"ok": True, "kind": "svg", "svg": svg, "prompt": prompt}


# ============================================================================
# 9. LIVE PREVIEW FILE SERVER & HTTP ADAPTERS
# ============================================================================

_PREVIEW_MIME = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
}

_CONSOLE_BRIDGE_SCRIPT = (
    "<script>(function(){"
    "function report(msg){try{window.parent.postMessage({type:'nova-preview-error',message:String(msg)},'*')}catch(e){}}"
    "window.addEventListener('error',function(ev){report(ev.message||'Runtime error')});"
    "var origErr=console.error;console.error=function(){report([].slice.call(arguments).join(' '));return origErr.apply(console,arguments)};"
    "})();</script>"
)


def get_preview_info(workspace_root: Path | None = None) -> dict[str, Any]:
    root = Path(workspace_root or Path.cwd()).resolve()
    site_dir = root / "generated_website"
    files: list[dict[str, Any]] = []
    if site_dir.exists() and site_dir.is_dir():
        for p in sorted(site_dir.iterdir()):
            if p.is_file():
                files.append({
                    "name": p.name,
                    "size_bytes": p.stat().st_size,
                    "mtime": p.stat().st_mtime,
                })
    has_index = any(f["name"] == "index.html" for f in files)
    return {
        "ok": True,
        "available": has_index,
        "files": files,
        "entry_url": "/api/preview/index.html" if has_index else "",
    }


def serve_preview_file(rel_path: str, workspace_root: Path | None = None) -> tuple[int, bytes, str]:
    root = Path(workspace_root or Path.cwd()).resolve()
    site_dir = (root / "generated_website").resolve()
    clean_rel = (rel_path or "index.html").lstrip("/").split("?", 1)[0] or "index.html"
    target = (site_dir / clean_rel).resolve()
    try:
        target.relative_to(site_dir)
    except ValueError:
        return 403, b"Forbidden", "text/plain; charset=utf-8"

    if not target.exists() or not target.is_file():
        return 404, b"Preview file not found. Ask Coder Agent to create a website first.", "text/plain; charset=utf-8"

    mime = _PREVIEW_MIME.get(target.suffix.lower(), "application/octet-stream")
    raw = target.read_bytes()
    if target.suffix.lower() in {".html", ".htm"}:
        text = raw.decode("utf-8", errors="replace")
        if "nova-preview-error" not in text:
            if "</body>" in text:
                text = text.replace("</body>", _CONSOLE_BRIDGE_SCRIPT + "</body>", 1)
            else:
                text = text + _CONSOLE_BRIDGE_SCRIPT
        raw = text.encode("utf-8")
    return 200, raw, mime


def render_mobile_remote_html() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>NOVA Phone Remote</title>
<style>
  body{font-family:system-ui,-apple-system,sans-serif;background:#0b1016;color:#f1f5f9;margin:0;padding:20px;max-width:480px;margin-inline:auto}
  .card{background:#151c26;border:1px solid rgba(255,255,255,.12);border-radius:16px;padding:18px;margin-bottom:14px}
  h1{font-size:1.25rem;margin:0 0 6px} .muted{color:#94a3b8;font-size:.85rem;margin:0 0 14px}
  input,textarea{width:100%;box-sizing:border-box;padding:11px 12px;border-radius:10px;border:1px solid rgba(255,255,255,.15);background:#0d131b;color:#fff;font-size:15px;margin-bottom:10px}
  button{width:100%;padding:12px;border:none;border-radius:10px;background:#58776c;color:#fff;font-weight:700;font-size:15px;cursor:pointer}
  .grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:8px}
  .btn-sm{background:#1f2937;font-size:13px;padding:10px}
  pre{white-space:pre-wrap;font-size:13px;color:#cbd5e1;margin:10px 0 0}
</style>
</head>
<body>
  <div class="card">
    <h1>NOVA Mobile Remote</h1>
    <p class="muted">Enter your 6-digit Pairing PIN from NOVA Settings to control your PC.</p>
    <input id="pin" type="password" inputmode="numeric" placeholder="6-digit Pairing PIN">
    <textarea id="cmd" rows="3" placeholder="Tell NOVA what to do on your PC..."></textarea>
    <button onclick="sendCmd()">Send Command</button>
    <div class="grid">
      <button class="btn-sm" onclick="sysAction('play_pause')">Play / Pause</button>
      <button class="btn-sm" onclick="sysAction('minimize_all')">Minimize All</button>
      <button class="btn-sm" onclick="checkHealth()">PC Health</button>
      <button class="btn-sm" onclick="sysAction('dnd_toggle')">Toggle DND</button>
    </div>
    <pre id="out"></pre>
  </div>
<script>
async function sendCmd(){
  const pin=document.getElementById('pin').value.trim();
  const cmd=document.getElementById('cmd').value.trim();
  const res=await fetch('/api/remote/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pin,command:cmd})});
  const data=await res.json();
  document.getElementById('out').textContent=JSON.stringify(data,null,2);
}
async function sysAction(action){
  const pin=document.getElementById('pin').value.trim();
  const res=await fetch('/api/remote/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pin,system_action:action})});
  document.getElementById('out').textContent=JSON.stringify(await res.json(),null,2);
}
async function checkHealth(){
  const res=await fetch('/api/system/doctor');
  document.getElementById('out').textContent=JSON.stringify(await res.json(),null,2);
}
</script>
</body></html>"""


def handle_power_tools_get(route_path: str, query: dict[str, list[str]]) -> tuple[int, Any] | None:
    if route_path == "/api/preview/info":
        return 200, get_preview_info()
    if route_path == "/api/system/doctor":
        return 200, get_system_health_and_doctor(include_processes=True)
    if route_path == "/api/git/status":
        return 200, git_status_summary()
    if route_path == "/api/actions/undo":
        return 200, {"ok": True, "actions": list_undo_actions()}
    if route_path == "/api/watchers":
        return 200, {"ok": True, "watchers": list_watchers()}
    if route_path == "/api/remote/pin":
        return 200, get_or_create_remote_pin(rotate=False)
    if route_path == "/api/code/search":
        from .code_indexer import search_codebase
        q = str((query.get("q") or [""])[0]).strip()
        return 200, {"ok": True, "query": q, "results": search_codebase(q)}
    return None


def handle_power_tools_post(route_path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
    if route_path == "/api/code/index":
        from .code_indexer import index_workspace
        return 200, index_workspace(body.get("path"))
    if route_path == "/api/files/analyze":
        res = analyze_directory(body.get("path"))
        return (200 if res.get("ok") else 400), res
    if route_path == "/api/files/organize":
        res = organize_folder(body.get("path"), dry_run=bool(body.get("dry_run", True)))
        return (200 if res.get("ok") else 400), res
    if route_path == "/api/actions/undo":
        res = undo_action(body.get("action_id"))
        return (200 if res.get("ok") else 404), res
    if route_path == "/api/digest":
        res = fetch_and_digest_url(str(body.get("url") or ""))
        return (200 if res.get("ok") else 400), res
    if route_path == "/api/watchers":
        url = str(body.get("url") or "").strip()
        label = str(body.get("label") or url or "Watched Page").strip()
        if not url:
            return 400, {"ok": False, "error": "url is required"}
        return 200, {"ok": True, "watcher": add_watcher(label, url)}
    if route_path == "/api/watchers/check":
        return 200, {"ok": True, "changed": check_watchers_once()}
    if route_path == "/api/email/draft":
        return 200, compose_email_draft(
            to=str(body.get("to") or ""),
            subject=str(body.get("subject") or ""),
            body=str(body.get("body") or ""),
        )
    if route_path == "/api/media/generate-image":
        return 200, generate_vector_art_svg(str(body.get("prompt") or "NOVA Visual"), str(body.get("accent") or "#58776c"))
    if route_path == "/api/remote/pin":
        return 200, get_or_create_remote_pin(rotate=True)
    return None


def handle_power_tools_delete(route_path: str) -> tuple[int, dict[str, Any]] | None:
    if route_path.startswith("/api/watchers/"):
        wid = route_path.split("/api/watchers/", 1)[1].strip()
        return 200, {"ok": delete_watcher(wid)}
    return None

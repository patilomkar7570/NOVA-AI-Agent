"""
NOVA Web Watchers, Macros, Domain Rules, Bookmarks, Cron Jobs, MCP Connectors & Focus Analytics
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import threading
import time
import urllib.request
import uuid

from .db import DB_LOCK, get_conn, init_platform_db
from .rag_engine import scan_rag_folder
from .security_ops import log_audit

_PLATFORM_DAEMON_STARTED = False


def _strip_html(raw: str) -> str:
    txt = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()


def fetch_article_reader(url: str) -> dict:
    """Clean article/page text extractor & bookmark saver (#24, #36)."""
    req = urllib.request.Request(url.strip(), headers={"User-Agent": "NOVA-Reader/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            m_title = re.search(r"<title[^>]*>(.*?)</title>", raw, flags=re.S | re.I)
            title = _strip_html(m_title.group(1)) if m_title else url
            clean = _strip_html(raw)[:12000]
            return {"ok": True, "url": url, "title": title[:160], "text": clean}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def save_bookmark(url: str, title: str = "", excerpt: str = "") -> dict:
    init_platform_db()
    bid = f"bmk-{uuid.uuid4().hex[:10]}"
    now = time.time()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute(
                "INSERT INTO bookmarks (id, url, title, excerpt, created_ts) VALUES (?, ?, ?, ?, ?)",
                (bid, url.strip(), (title or url).strip()[:160], excerpt[:500], now),
            )
            conn.commit()
        finally:
            conn.close()
    return {"id": bid, "url": url, "title": title or url}


def list_bookmarks() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM bookmarks ORDER BY created_ts DESC LIMIT 50").fetchall()]
        finally:
            conn.close()


def add_web_watcher(name: str, url: str, interval_min: int = 30) -> dict:
    init_platform_db()
    wid = f"watch-{uuid.uuid4().hex[:8]}"
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute(
                "INSERT INTO web_watchers (id, name, url, interval_min, last_checked_ts, enabled) VALUES (?, ?, ?, ?, 0, 1)",
                (wid, name.strip(), url.strip(), max(5, int(interval_min))),
            )
            conn.commit()
        finally:
            conn.close()
    return check_web_watcher(wid)


def check_web_watcher(wid: str) -> dict:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM web_watchers WHERE id = ?", (wid,)).fetchone()
            if not row:
                return {"ok": False, "error": "Watcher not found."}
            row_d = dict(row)
        finally:
            conn.close()

    res = fetch_article_reader(row_d["url"])
    if not res.get("ok"):
        return res
    new_hash = hashlib.sha256(res["text"].encode("utf-8", errors="ignore")).hexdigest()[:16]
    changed = bool(row_d["last_hash"] and row_d["last_hash"] != new_hash)
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute(
                "UPDATE web_watchers SET last_hash = ?, last_excerpt = ?, last_checked_ts = ? WHERE id = ?",
                (new_hash, res["text"][:240], time.time(), wid),
            )
            conn.commit()
        finally:
            conn.close()
    if changed:
        try:
            import nova_desktop_features as ndf
            ndf.push_notification("NOVA Page Watcher", f"Change detected on {row_d['name']}!", kind="info")
        except Exception:
            pass
    return {"ok": True, "id": wid, "changed": changed, "hash": new_hash, "excerpt": res["text"][:240]}


def list_web_watchers() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM web_watchers ORDER BY name ASC").fetchall()]
        finally:
            conn.close()


def delete_web_watcher(wid: str) -> bool:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            cur = conn.execute("DELETE FROM web_watchers WHERE id = ?", (wid,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def list_mcp_connectors() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM mcp_connectors ORDER BY name ASC").fetchall()]
        finally:
            conn.close()


def toggle_mcp_connector(cid: str, enabled: bool) -> dict:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute("UPDATE mcp_connectors SET enabled = ? WHERE id = ?", (1 if enabled else 0, cid))
            conn.commit()
        finally:
            conn.close()
    log_audit("mcp", "toggle_connector", f"{cid} -> {'enabled' if enabled else 'disabled'}")
    return {"ok": True, "id": cid, "enabled": enabled}


def list_cron_jobs() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM cron_jobs ORDER BY created_ts DESC").fetchall()]
        finally:
            conn.close()


def add_cron_job(name: str, schedule_expr: str, prompt: str) -> dict:
    init_platform_db()
    jid = f"cron-{uuid.uuid4().hex[:8]}"
    now = time.time()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute(
                "INSERT INTO cron_jobs (id, name, schedule_expr, prompt, enabled, last_run_ts, created_ts) VALUES (?, ?, ?, ?, 1, 0, ?)",
                (jid, name.strip(), schedule_expr.strip(), prompt.strip(), now),
            )
            conn.commit()
        finally:
            conn.close()
    return {"id": jid, "name": name.strip(), "schedule_expr": schedule_expr.strip(), "prompt": prompt.strip()}


def delete_cron_job(jid: str) -> bool:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            cur = conn.execute("DELETE FROM cron_jobs WHERE id = ?", (jid,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def list_domain_rules() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM domain_rules ORDER BY domain ASC").fetchall()]
        finally:
            conn.close()


def set_domain_rule(domain: str, rule: str) -> dict:
    init_platform_db()
    d = domain.strip().lower()
    r = "block" if rule.strip().lower() == "block" else "allow"
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute("INSERT OR REPLACE INTO domain_rules (domain, rule, updated_ts) VALUES (?, ?, ?)", (d, r, time.time()))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True, "domain": d, "rule": r}


def list_chat_meta() -> dict[str, dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            rows = conn.execute("SELECT * FROM chat_meta").fetchall()
            return {r["chat_id"]: dict(r) for r in rows}
        finally:
            conn.close()


def update_chat_meta(chat_id: str, pinned: bool | None = None, folder: str | None = None, summary: str | None = None) -> dict:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            existing = conn.execute("SELECT * FROM chat_meta WHERE chat_id = ?", (chat_id,)).fetchone()
            cur_pinned = bool(existing["pinned"]) if existing else False
            cur_folder = existing["folder"] if existing else ""
            cur_summary = existing["summary"] if existing else ""
            new_p = int(pinned) if pinned is not None else int(cur_pinned)
            new_f = folder if folder is not None else cur_folder
            new_s = summary if summary is not None else cur_summary
            conn.execute(
                "INSERT OR REPLACE INTO chat_meta (chat_id, pinned, folder, summary, updated_ts) VALUES (?, ?, ?, ?, ?)",
                (chat_id, new_p, new_f, new_s, time.time()),
            )
            conn.commit()
            return {"ok": True, "chat_id": chat_id, "pinned": bool(new_p), "folder": new_f, "summary": new_s}
        finally:
            conn.close()


def record_focus_session(label: str, minutes: int) -> dict:
    init_platform_db()
    fid = f"foc-{uuid.uuid4().hex[:8]}"
    now = time.time()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute("INSERT INTO focus_sessions (id, label, minutes, completed_ts) VALUES (?, ?, ?, ?)", (fid, label, int(minutes), now))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True, "id": fid, "label": label, "minutes": int(minutes)}


def list_focus_sessions() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM focus_sessions ORDER BY completed_ts DESC LIMIT 30").fetchall()]
        finally:
            conn.close()


def start_platform_daemon() -> None:
    global _PLATFORM_DAEMON_STARTED
    if _PLATFORM_DAEMON_STARTED:
        return
    init_platform_db()
    _PLATFORM_DAEMON_STARTED = True

    def _bg_loop():
        while True:
            try:
                now = time.time()
                # Check due web watchers
                for w in list_web_watchers():
                    if w["enabled"] and (now - w["last_checked_ts"]) >= w["interval_min"] * 60:
                        check_web_watcher(w["id"])
                # Refresh RAG folders periodically (every 10 min)
                with DB_LOCK:
                    conn = get_conn()
                    folders = [r["path"] for r in conn.execute("SELECT path, last_scan_ts FROM rag_folders").fetchall() if (now - r["last_scan_ts"]) >= 600]
                    conn.close()
                for fp in folders:
                    scan_rag_folder(fp)
            except Exception:
                pass
            time.sleep(30)

    threading.Thread(target=_bg_loop, daemon=True, name="NOVA-PlatformDaemon").start()

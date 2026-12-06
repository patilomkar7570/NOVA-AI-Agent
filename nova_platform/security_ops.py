"""
NOVA Security, DPAPI Vault, Permissions, Audit Trail & Backup/Restore (#95-#99)
"""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import os
import shutil
import time
import uuid
import zipfile
from pathlib import Path

from .db import DB_LOCK, PROJECT_ROOT, get_conn, init_platform_db


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _dpapi_protect(raw: bytes) -> bytes:
    if os.name != "nt" or not raw:
        return base64.b64encode(raw)
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = (ctypes.c_byte * len(raw)).from_buffer_copy(raw)
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(in_blob), "NOVA-Vault", None, None, None, 0, ctypes.byref(out_blob)):
        raise RuntimeError("DPAPI CryptProtectData failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(enc: bytes) -> bytes:
    if os.name != "nt" or not enc:
        return base64.b64decode(enc)
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = (ctypes.c_byte * len(enc)).from_buffer_copy(enc)
    in_blob = _DATA_BLOB(len(enc), buf)
    out_blob = _DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise RuntimeError("DPAPI CryptUnprotectData failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def vault_set(key: str, secret: str) -> dict:
    init_platform_db()
    enc = _dpapi_protect(secret.encode("utf-8"))
    b64 = base64.b64encode(enc).decode("ascii")
    now = time.time()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute("INSERT OR REPLACE INTO vault_secrets (key, encrypted_b64, updated_ts) VALUES (?, ?, ?)", (key.strip(), b64, now))
            conn.commit()
        finally:
            conn.close()
    log_audit("vault", "set_secret", f"Updated secret key '{key.strip()}'")
    return {"ok": True, "key": key.strip(), "updated_ts": now}


def vault_get(key: str) -> str | None:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            row = conn.execute("SELECT encrypted_b64 FROM vault_secrets WHERE key = ?", (key.strip(),)).fetchone()
            if not row:
                return None
            return _dpapi_unprotect(base64.b64decode(row["encrypted_b64"])).decode("utf-8")
        finally:
            conn.close()


def vault_list_keys() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT key, updated_ts FROM vault_secrets ORDER BY key ASC").fetchall()]
        finally:
            conn.close()


def vault_delete(key: str) -> bool:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            cur = conn.execute("DELETE FROM vault_secrets WHERE key = ?", (key.strip(),))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def list_permissions() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT tool_name, policy, updated_ts FROM tool_permissions ORDER BY tool_name ASC").fetchall()]
        finally:
            conn.close()


def set_permission(tool_name: str, policy: str) -> dict:
    init_platform_db()
    pol = policy.strip().lower()
    if pol not in ("allow", "ask", "block"):
        pol = "ask"
    now = time.time()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute("INSERT OR REPLACE INTO tool_permissions (tool_name, policy, updated_ts) VALUES (?, ?, ?)", (tool_name.strip(), pol, now))
            conn.commit()
        finally:
            conn.close()
    log_audit("security", "set_permission", f"{tool_name} -> {pol}")
    return {"ok": True, "tool_name": tool_name.strip(), "policy": pol}


def log_audit(category: str, action: str, detail: str = "", status: str = "ok") -> None:
    init_platform_db()
    aid = f"aud-{uuid.uuid4().hex[:10]}"
    now = time.time()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute(
                "INSERT INTO audit_log (id, category, action, detail, status, created_ts) VALUES (?, ?, ?, ?, ?, ?)",
                (aid, category, action, detail[:1000], status, now),
            )
            conn.execute("DELETE FROM audit_log WHERE id NOT IN (SELECT id FROM audit_log ORDER BY created_ts DESC LIMIT 200)")
            conn.commit()
        finally:
            conn.close()


def list_audit_log(limit: int = 50) -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM audit_log ORDER BY created_ts DESC LIMIT ?", (limit,)).fetchall()]
        finally:
            conn.close()


def create_backup_archive() -> dict:
    backup_dir = PROJECT_ROOT / "runtime" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    zip_path = backup_dir / f"nova_backup_{ts}.zip"
    targets = [
        "nova_shared_memory.sqlite3",
        "nova_desktop_memory.sqlite3",
        "nova_website_memory.sqlite3",
        "nova_assistant_features.sqlite3",
        "nova_platform.sqlite3",
        "nova_desktop_config.json",
    ]
    included = []
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in targets:
            p = PROJECT_ROOT / name
            if p.is_file():
                zf.write(p, arcname=name)
                included.append(name)
    log_audit("backup", "create_backup", f"{zip_path.name} ({len(included)} files)")
    return {"ok": True, "path": str(zip_path), "filename": zip_path.name, "files": included}


def list_backups() -> list[dict]:
    backup_dir = PROJECT_ROOT / "runtime" / "backups"
    if not backup_dir.is_dir():
        return []
    items = []
    for p in sorted(backup_dir.glob("nova_backup_*.zip"), reverse=True):
        st = p.stat()
        items.append({"filename": p.name, "path": str(p), "size_kb": round(st.st_size / 1024, 1), "created_ts": st.st_mtime})
    return items[:20]


def check_for_updates(manifest_url: str = "") -> dict:
    """Checks current NOVA version against an optional release manifest URL (#100)."""
    import json
    import urllib.request
    pkg = PROJECT_ROOT / "frontend" / "package.json"
    current_ver = "0.6.0-beta"
    try:
        if pkg.is_file():
            current_ver = str(json.loads(pkg.read_text(encoding="utf-8")).get("version") or current_ver)
    except Exception:
        pass
    url = (manifest_url or os.environ.get("NOVA_UPDATE_MANIFEST_URL", "")).strip()
    if not url:
        return {"ok": True, "current_version": current_ver, "latest_version": current_ver, "update_available": False, "source": "local"}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "NOVA-Updater"}), timeout=4) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            latest = str(data.get("version") or current_ver)
            return {"ok": True, "current_version": current_ver, "latest_version": latest, "update_available": latest != current_ver, "download_url": str(data.get("url") or "")}
    except Exception as exc:
        return {"ok": True, "current_version": current_ver, "latest_version": current_ver, "update_available": False, "note": str(exc)}

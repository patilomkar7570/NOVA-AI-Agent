"""Security, Runtime Path, Port Probe, and Static Asset Helpers for NOVA."""
from __future__ import annotations

import mimetypes
import secrets
import shutil
import socket
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

API_SESSION_TOKEN: str = secrets.token_urlsafe(24)
LOOPBACK_HOSTS: set[str] = {"localhost", "127.0.0.1", "::1"}

_STATIC_MIME: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".map": "application/json; charset=utf-8",
}


def resolve_runtime_db(filename: str, legacy_root: Path, runtime_dir: Path | None = None) -> Path:
    """Place runtime SQLite databases inside `runtime/` and migrate any legacy root file once."""
    rt_dir = (runtime_dir or (legacy_root / "runtime")).resolve()
    rt_dir.mkdir(parents=True, exist_ok=True)
    target = rt_dir / filename
    legacy = legacy_root.resolve() / filename

    if not target.exists() and legacy.is_file():
        for suffix in ("", "-wal", "-shm"):
            src = Path(f"{legacy}{suffix}")
            dst = Path(f"{target}{suffix}")
            if src.is_file() and not dst.exists():
                try:
                    shutil.move(str(src), str(dst))
                except OSError:
                    try:
                        shutil.copy2(str(src), str(dst))
                    except OSError:
                        pass
    return target


def is_loopback_origin_url(url_value: str) -> bool:
    """Return True iff `url_value` parses to an http/https loopback URL."""
    raw = str(url_value or "").strip()
    if not raw:
        return False
    try:
        parsed = urlsplit(raw)
        return parsed.scheme in {"http", "https"} and (parsed.hostname or "").lower() in LOOPBACK_HOSTS
    except ValueError:
        return False


def is_loopback_host_header(host_header: str) -> bool:
    """Guard against DNS-rebinding by ensuring Host header resolves to loopback."""
    raw = str(host_header or "").strip().lower()
    if not raw:
        return True
    if raw.startswith("["):
        host = raw.split("]", 1)[0].lstrip("[")
    else:
        host = raw.split(":", 1)[0]
    return host in LOOPBACK_HOSTS


def check_local_request_security(method: str, route_path: str, headers: Any) -> tuple[bool, int, str]:
    """Validate loopback origin, anti-CSRF headers, and optional session token on local API calls."""
    # Mobile remote PIN endpoint accepts LAN phone requests directly (enforces 6-digit PIN + rate limit)
    if route_path in {"/remote", "/api/remote/command"}:
        return True, 200, ""

    host_hdr = headers.get("Host", "") if headers else ""
    if host_hdr and not is_loopback_host_header(host_hdr):
        return False, 403, "Forbidden: non-loopback Host header rejected."

    origin = headers.get("Origin", "") if headers else ""
    if origin and not is_loopback_origin_url(origin):
        return False, 403, "Forbidden: external browser Origin rejected."

    referer = headers.get("Referer", "") if headers else ""
    if not origin and referer and not is_loopback_origin_url(referer):
        return False, 403, "Forbidden: external Referer rejected."

    sec_fetch_site = str(headers.get("Sec-Fetch-Site", "") if headers else "").strip().lower()
    if not origin and not referer and sec_fetch_site == "cross-site":
        return False, 403, "Forbidden: cross-site request rejected."

    supplied_token = str(headers.get("X-NOVA-Token", "") if headers else "").strip()
    if supplied_token and not secrets.compare_digest(supplied_token, API_SESSION_TOKEN):
        return False, 401, "Invalid local NOVA session token."

    # Block simple browser CSRF POSTs (e.g. HTML form/text/plain) when Origin is present
    if method.upper() in {"POST", "DELETE"} and origin:
        ctype = str(headers.get("Content-Type", "") if headers else "").lower()
        if method.upper() == "POST" and not supplied_token and "application/json" not in ctype and "multipart/form-data" not in ctype and "audio/" not in ctype:
            return False, 415, "CSRF guard: JSON Content-Type or X-NOVA-Token required."

    return True, 200, ""


def probe_port_open(host: str = "127.0.0.1", port: int = 17493, timeout: float = 0.08) -> bool:
    """Fast non-blocking TCP probe to detect whether a local sidecar (e.g., Voicebox) is listening."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def serve_static_dist_file(route_path: str, dist_dir: Path) -> tuple[int, bytes, str, str] | None:
    """Serve production `frontend/dist` assets and SPA fallback cleanly with path traversal guard."""
    if not dist_dir.is_dir():
        return None
    index_file = dist_dir / "index.html"
    if not index_file.is_file():
        return None

    rel = (route_path or "/").split("?", 1)[0].lstrip("/")
    if not rel:
        rel = "index.html"

    dist_resolved = dist_dir.resolve()
    target = (dist_resolved / rel).resolve()
    try:
        target.relative_to(dist_resolved)
    except ValueError:
        return 403, b"Forbidden", "text/plain; charset=utf-8", "no-store"

    # Never swallow missing /assets/* files with index.html
    if not target.is_file():
        if rel.startswith("assets/") or "." in Path(rel).name:
            return 404, b"Asset not found", "text/plain; charset=utf-8", "no-store"
        target = index_file

    suffix = target.suffix.lower()
    mime = _STATIC_MIME.get(suffix) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
    raw = target.read_bytes()
    cache_ctrl = "public, max-age=31536000, immutable" if "/assets/" in str(target).replace("\\", "/") else "no-store"
    return 200, raw, mime, cache_ctrl

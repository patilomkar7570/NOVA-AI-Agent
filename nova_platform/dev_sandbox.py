"""
NOVA Developer Sandbox, Git Inspector, Symbol Indexer & API Tester (#53-#62)
"""

from __future__ import annotations

import base64
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from .db import PROJECT_ROOT
from .security_ops import log_audit


def run_sandboxed_python(code: str, timeout_sec: int = 10) -> dict:
    """Executes Python code inside an isolated runtime/sandbox directory (#53)."""
    sandbox_dir = PROJECT_ROOT / "runtime" / "sandbox"
    sandbox_dir.mkdir(parents=True, exist_ok=True)
    script_path = sandbox_dir / "run_snippet.py"
    script_path.write_text(code, encoding="utf-8")

    py_exe = str(PROJECT_ROOT / ".venv" / "Scripts" / "python.exe")
    if not Path(py_exe).is_file():
        py_exe = sys.executable

    t0 = time.time()
    try:
        res = subprocess.run(
            [py_exe, str(script_path)],
            cwd=str(sandbox_dir),
            capture_output=True,
            text=True,
            timeout=max(2, min(30, timeout_sec)),
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        elapsed_ms = int((time.time() - t0) * 1000)
        images = []
        for img_p in sorted(sandbox_dir.glob("*.png"))[:4]:
            b64 = base64.b64encode(img_p.read_bytes()).decode("ascii")
            images.append({"name": img_p.name, "data_url": f"data:image/png;base64,{b64}"})
            img_p.unlink(missing_ok=True)
        log_audit("sandbox", "run_python", f"exit={res.returncode}, {elapsed_ms}ms")
        return {
            "ok": res.returncode == 0,
            "returncode": res.returncode,
            "stdout": res.stdout[:8000],
            "stderr": res.stderr[:4000],
            "elapsed_ms": elapsed_ms,
            "images": images,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Execution timed out after {timeout_sec}s."}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def get_git_overview() -> dict:
    """Returns git branch, status, and recent diff summary (#54)."""
    try:
        br = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=4)
        st = subprocess.run(["git", "status", "--short"], cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=4)
        df = subprocess.run(["git", "diff", "--stat"], cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=4)
        return {
            "ok": True,
            "branch": br.stdout.strip(),
            "status": st.stdout.strip()[:4000],
            "diff_stat": df.stdout.strip()[:2000],
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def index_codebase_symbols(query: str = "") -> dict:
    """Fast AST/regex symbol map across Python & JS/JSX files (#58)."""
    q = query.strip().lower()
    symbols = []
    pat = re.compile(r"^(?:def|class|async\s+def|function|export\s+(?:default\s+)?function)\s+([A-Za-z_][A-Za-z0-9_]*)", re.M)
    for ext in ("*.py", "*.js", "*.jsx"):
        for p in PROJECT_ROOT.rglob(ext):
            if any(skip in p.parts for skip in (".venv", "node_modules", "dist", "installer", "__pycache__")):
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
                for m in pat.finditer(txt):
                    sym = m.group(1)
                    if q and q not in sym.lower() and q not in p.name.lower():
                        continue
                    line_no = txt[:m.start()].count("\n") + 1
                    symbols.append({"symbol": sym, "file": str(p.relative_to(PROJECT_ROOT)), "line": line_no})
                    if len(symbols) >= 120:
                        return {"ok": True, "symbols": symbols}
            except Exception:
                pass
    return {"ok": True, "symbols": symbols}


def test_http_endpoint(method: str, url: str, body_json: str = "") -> dict:
    """Mini REST API tester (#59)."""
    m = method.strip().upper()
    if m not in {"GET", "POST", "PUT", "DELETE", "PATCH"}:
        return {"ok": False, "error": f"Unsupported method: {m}"}
    if not re.match(r"^https?://", url.strip(), re.I):
        return {"ok": False, "error": "URL must start with http:// or https://"}
    data = body_json.encode("utf-8") if (body_json and m in {"POST", "PUT", "PATCH"}) else None
    headers = {"User-Agent": "NOVA-API-Tester"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url.strip(), data=data, headers=headers, method=m)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return {"ok": True, "status": resp.status, "elapsed_ms": int((time.time() - t0) * 1000), "body": raw[:6000]}
    except Exception as exc:
        return {"ok": False, "elapsed_ms": int((time.time() - t0) * 1000), "error": str(exc)}


def test_regex_pattern(pattern: str, sample_text: str) -> dict:
    """Live Regex playground (#61)."""
    try:
        compiled = re.compile(pattern)
        matches = [{"match": m.group(0), "span": list(m.span()), "groups": list(m.groups())} for m in compiled.finditer(sample_text)]
        return {"ok": True, "count": len(matches), "matches": matches[:50]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def run_test_suite(target: str = "tests/python/test_browser_reply.py") -> dict:
    """Runs Python unittest target (#57)."""
    py_exe = str(PROJECT_ROOT / ".venv" / "Scripts" / "python.exe")
    if not Path(py_exe).is_file():
        py_exe = sys.executable
    safe_target = str((PROJECT_ROOT / target).resolve())
    if not safe_target.startswith(str(PROJECT_ROOT.resolve())):
        return {"ok": False, "error": "Invalid test path."}
    try:
        res = subprocess.run([py_exe, "-m", "unittest", safe_target], cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        return {"ok": res.returncode == 0, "returncode": res.returncode, "output": (res.stdout + "\n" + res.stderr).strip()[:6000]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

def review_git_diff() -> dict:
    """Analyzes current git diff for PR/code review (#30)."""
    try:
        diff_res = subprocess.run(["git", "diff", "--unified=2"], cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=6)
        stat_res = subprocess.run(["git", "diff", "--numstat"], cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=4)
        files = []
        total_add = 0
        total_del = 0
        for line in stat_res.stdout.strip().splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                a = int(parts[0]) if parts[0].isdigit() else 0
                d = int(parts[1]) if parts[1].isdigit() else 0
                total_add += a
                total_del += d
                files.append({"file": parts[2], "added": a, "deleted": d})
        return {
            "ok": True,
            "changed_files": len(files),
            "total_added": total_add,
            "total_deleted": total_del,
            "files": files[:30],
            "diff_preview": diff_res.stdout[:6000],
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

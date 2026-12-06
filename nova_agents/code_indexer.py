"""Lightweight SQLite FTS5 + AST Codebase Indexer for NOVA.

Indexes Python, JavaScript, TypeScript, JSX, CSS, and HTML files in milliseconds
with zero heavy vector embedding models, keeping 16 GB RAM free for local LLMs.
"""
from __future__ import annotations

import ast
import os
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

_INDEX_LOCK = threading.Lock()
_DEFAULT_DB: Path | None = None
_SKIP_DIRS = {
    "node_modules", ".git", ".venv", "venv", "__pycache__", "dist",
    "build", ".next", ".cache", "site-packages", "coverage",
}
_INDEX_EXTS = {".py", ".js", ".jsx", ".ts", ".tsx", ".css", ".html", ".json", ".md"}


def _resolve_default_index_db() -> Path:
    global _DEFAULT_DB
    if _DEFAULT_DB is None:
        from .security_helpers import resolve_runtime_db
        _DEFAULT_DB = resolve_runtime_db("nova_code_index.sqlite3", Path(__file__).resolve().parent.parent)
    return _DEFAULT_DB


def _get_conn(db_path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path or _resolve_default_index_db()), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_code_index_db(db_path: Path | None = None) -> None:
    with _INDEX_LOCK:
        conn = _get_conn(db_path)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS code_files (
                    path TEXT PRIMARY KEY,
                    mtime REAL,
                    line_count INTEGER,
                    symbols TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS code_fts
                USING fts5(path, symbols, snippet, tokenize='porter unicode61')
                """
            )
            conn.commit()
        finally:
            conn.close()


def _extract_symbols(path: Path, text: str) -> list[str]:
    symbols: list[str] = []
    suffix = path.suffix.lower()
    if suffix == ".py":
        try:
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    symbols.append(f"{node.name}@L{node.lineno}")
        except SyntaxError:
            for m in re.finditer(r"^(?:def|class|async\s+def)\s+([a-zA-Z0-9_]+)", text, re.M):
                symbols.append(m.group(1))
    elif suffix in {".js", ".jsx", ".ts", ".tsx"}:
        patterns = [
            r"(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([a-zA-Z0-9_]+)",
            r"(?:const|let|var)\s+([a-zA-Z0-9_]+)\s*=\s*(?:async\s*)?\(",
            r"class\s+([a-zA-Z0-9_]+)",
        ]
        for pat in patterns:
            for m in re.finditer(pat, text):
                symbols.append(m.group(1))
    elif suffix == ".css":
        for m in re.finditer(r"^\s*([.#][a-zA-Z0-9_\-]+)\s*\{", text, re.M):
            symbols.append(m.group(1))
    # Deduplicate preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for sym in symbols:
        if sym not in seen:
            seen.add(sym)
            unique.append(sym)
    return unique[:60]


def index_workspace(root_dir: Path | str | None = None, db_path: Path | None = None, max_files: int = 800) -> dict[str, Any]:
    """Incrementally index workspace source files using SQLite FTS5."""
    init_code_index_db(db_path)
    root = Path(root_dir or Path.cwd()).resolve()
    t0 = time.perf_counter()
    indexed_count = 0
    skipped_count = 0
    total_symbols = 0

    candidates: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        for fname in filenames:
            p = Path(dirpath) / fname
            if p.suffix.lower() in _INDEX_EXTS:
                candidates.append(p)
                if len(candidates) >= max_files:
                    break
        if len(candidates) >= max_files:
            break

    with _INDEX_LOCK:
        conn = _get_conn(db_path)
        try:
            existing = {
                row["path"]: row["mtime"]
                for row in conn.execute("SELECT path, mtime FROM code_files").fetchall()
            }
            for p in candidates:
                try:
                    stat = p.stat()
                    if stat.st_size > 400_000:
                        skipped_count += 1
                        continue
                    rel = str(p.relative_to(root)).replace("\\", "/")
                    if existing.get(rel) == stat.st_mtime:
                        skipped_count += 1
                        continue
                    text = p.read_text(encoding="utf-8", errors="replace")
                    syms = _extract_symbols(p, text)
                    sym_str = ", ".join(syms)
                    snippet = "\n".join(text.splitlines()[:80])[:4000]
                    conn.execute(
                        "INSERT OR REPLACE INTO code_files(path, mtime, line_count, symbols) VALUES (?, ?, ?, ?)",
                        (rel, stat.st_mtime, len(text.splitlines()), sym_str),
                    )
                    conn.execute("DELETE FROM code_fts WHERE path = ?", (rel,))
                    conn.execute(
                        "INSERT INTO code_fts(path, symbols, snippet) VALUES (?, ?, ?)",
                        (rel, sym_str, snippet),
                    )
                    indexed_count += 1
                    total_symbols += len(syms)
                except Exception:
                    skipped_count += 1
            conn.commit()
        finally:
            conn.close()

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    return {
        "ok": True,
        "indexed_files": indexed_count,
        "skipped_unchanged": skipped_count,
        "total_scanned": len(candidates),
        "symbols_extracted": total_symbols,
        "elapsed_ms": elapsed_ms,
    }


def search_codebase(query: str, limit: int = 10, db_path: Path | None = None) -> list[dict[str, Any]]:
    """Fast FTS5 symbol & content lookup across indexed workspace files."""
    init_code_index_db(db_path)
    tokens = [re.sub(r"[^a-zA-Z0-9_]", "", t) for t in (query or "").split()]
    tokens = [t for t in tokens if len(t) >= 2]
    if not tokens:
        return []
    fts_query = " OR ".join(f"{tok}*" for tok in tokens[:6])

    with _INDEX_LOCK:
        conn = _get_conn(db_path)
        try:
            rows = conn.execute(
                """
                SELECT cf.path, cf.line_count, cf.symbols, bm25(code_fts) AS rank
                FROM code_fts
                JOIN code_files cf ON cf.path = code_fts.path
                WHERE code_fts MATCH ?
                ORDER BY rank ASC
                LIMIT ?
                """,
                (fts_query, max(1, min(int(limit), 30))),
            ).fetchall()
            return [
                {
                    "path": r["path"],
                    "line_count": r["line_count"],
                    "symbols": [s.strip() for s in (r["symbols"] or "").split(",") if s.strip()][:12],
                }
                for r in rows
            ]
        except sqlite3.OperationalError:
            return []
        finally:
            conn.close()

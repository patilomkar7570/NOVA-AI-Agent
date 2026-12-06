"""
NOVA Local Folder Semantic RAG, CSV Query Engine & Chat Importer (#16-#25)
"""

from __future__ import annotations

import csv
import json
import math
import re
import sqlite3
import time
import uuid
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from .db import DB_LOCK, get_conn, init_platform_db
from .security_ops import log_audit

SUPPORTED_EXTS = {".txt", ".md", ".csv", ".json", ".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".pdf", ".docx"}
_STOPWORDS = {"the", "a", "an", "is", "are", "was", "were", "in", "on", "at", "to", "for", "of", "and", "or", "with", "this", "that"}


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9_]{2,}", text.lower()) if t not in _STOPWORDS]


def _extract_file_chunks(path: Path) -> list[tuple[str, str]]:
    """Returns list of (location_label, chunk_text)."""
    ext = path.suffix.lower()
    chunks: list[tuple[str, str]] = []
    try:
        if ext == ".pdf":
            try:
                import pypdf  # type: ignore
                reader = pypdf.PdfReader(str(path))
                for idx, page in enumerate(reader.pages, 1):
                    txt = (page.extract_text() or "").strip()
                    if txt:
                        for i in range(0, len(txt), 900):
                            chunks.append((f"page {idx}", txt[i:i + 900]))
            except Exception:
                return []
        elif ext == ".docx":
            with zipfile.ZipFile(path) as zf:
                root = ET.fromstring(zf.read("word/document.xml"))
                txt = "\n".join("".join(el.itertext()) for el in root.iter() if el.tag.endswith("}p"))
                for i in range(0, len(txt), 900):
                    chunks.append((f"section {i // 900 + 1}", txt[i:i + 900]))
        else:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
            step = 28
            for i in range(0, len(lines), step):
                block = "\n".join(lines[i:i + step]).strip()
                if block:
                    chunks.append((f"lines {i + 1}-{min(len(lines), i + step)}", block[:1400]))
    except Exception:
        return []
    return chunks


def add_rag_folder(folder_path: str) -> dict:
    init_platform_db()
    p = Path(folder_path.strip().strip('"'))
    if not p.is_dir():
        return {"ok": False, "error": f"Folder not found: {p}"}
    now = time.time()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute("INSERT OR REPLACE INTO rag_folders (path, added_ts, last_scan_ts) VALUES (?, ?, ?)", (str(p), now, 0))
            conn.commit()
        finally:
            conn.close()
    res = scan_rag_folder(str(p))
    log_audit("rag", "add_folder", f"Indexed {p} ({res.get('indexed_docs', 0)} docs)")
    return res


def scan_rag_folder(folder_path: str) -> dict:
    init_platform_db()
    root = Path(folder_path)
    if not root.is_dir():
        return {"ok": False, "error": "Folder missing"}
    indexed_docs = 0
    indexed_chunks = 0
    with DB_LOCK:
        conn = get_conn()
        try:
            for file_path in root.rglob("*"):
                if not file_path.is_file() or file_path.suffix.lower() not in SUPPORTED_EXTS:
                    continue
                if any(part in {"node_modules", ".venv", ".git", "dist", "__pycache__"} for part in file_path.parts):
                    continue
                mtime = file_path.stat().st_mtime
                existing = conn.execute("SELECT id, mtime FROM rag_docs WHERE path = ?", (str(file_path),)).fetchone()
                if existing and abs(existing["mtime"] - mtime) < 0.01:
                    continue
                chunks = _extract_file_chunks(file_path)
                if not chunks:
                    continue
                doc_id = existing["id"] if existing else f"doc-{uuid.uuid4().hex[:10]}"
                conn.execute("DELETE FROM rag_chunks WHERE doc_id = ?", (doc_id,))
                total_chars = sum(len(c[1]) for c in chunks)
                conn.execute(
                    "INSERT OR REPLACE INTO rag_docs (id, path, title, kind, mtime, char_count) VALUES (?, ?, ?, ?, ?, ?)",
                    (doc_id, str(file_path), file_path.name, file_path.suffix.lower().lstrip("."), mtime, total_chars),
                )
                for idx, (loc, txt) in enumerate(chunks):
                    conn.execute(
                        "INSERT INTO rag_chunks (id, doc_id, chunk_index, location, text) VALUES (?, ?, ?, ?, ?)",
                        (f"chk-{uuid.uuid4().hex[:10]}", doc_id, idx, loc, txt),
                    )
                    indexed_chunks += 1
                indexed_docs += 1
                if indexed_docs >= 250:
                    break
            conn.execute("UPDATE rag_folders SET last_scan_ts = ? WHERE path = ?", (time.time(), str(root)))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True, "folder": str(root), "indexed_docs": indexed_docs, "indexed_chunks": indexed_chunks}


_EMBED_MODEL_AVAILABLE: bool | None = None


def _has_embedding_model(model: str = "nomic-embed-text") -> bool:
    global _EMBED_MODEL_AVAILABLE
    if _EMBED_MODEL_AVAILABLE is not None:
        return _EMBED_MODEL_AVAILABLE
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=0.5) as resp:
            names = [str(m.get("name") or "") for m in json.loads(resp.read().decode("utf-8")).get("models", [])]
            _EMBED_MODEL_AVAILABLE = any(model in n for n in names)
    except Exception:
        _EMBED_MODEL_AVAILABLE = False
    return _EMBED_MODEL_AVAILABLE


def _get_ollama_embedding(text: str, model: str = "nomic-embed-text") -> list[float] | None:
    """Optional dense neural embedding via local Ollama when an embedding model is available (#58)."""
    if not _has_embedding_model(model):
        return None
    import urllib.request
    try:
        payload = json.dumps({"model": model, "prompt": text[:1500]}).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:11434/api/embeddings", data=payload, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            vec = data.get("embedding")
            return vec if isinstance(vec, list) and vec else None
    except Exception:
        return None


def _cosine_sim(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return (dot / (na * nb)) if (na > 0 and nb > 0) else 0.0


def search_rag(query: str, top_k: int = 5) -> list[dict]:
    init_platform_db()
    q_tokens = _tokenize(query)
    if not q_tokens:
        return []
    q_set = set(q_tokens)
    q_vec = _get_ollama_embedding(query)
    with DB_LOCK:
        conn = get_conn()
        try:
            rows = conn.execute(
                """
                SELECT c.text, c.location, d.path, d.title, d.kind
                FROM rag_chunks c JOIN rag_docs d ON c.doc_id = d.id
                """
            ).fetchall()
        finally:
            conn.close()

    scored = []
    for r in rows:
        tokens = _tokenize(r["text"])
        if not tokens:
            continue
        tf = Counter(tokens)
        overlap = sum(tf[t] for t in q_set if t in tf)
        if overlap == 0 and q_vec is None:
            continue
        unique_hits = sum(1 for t in q_set if t in tf)
        bm25_score = (unique_hits * 2.5 + overlap) / math.sqrt(len(tokens) + 8)
        dense_bonus = 0.0
        if q_vec is not None and len(scored) < 25:
            c_vec = _get_ollama_embedding(r["text"])
            if c_vec is not None:
                dense_bonus = max(0.0, _cosine_sim(q_vec, c_vec)) * 4.0
        total = bm25_score + dense_bonus
        if total <= 0:
            continue
        scored.append({
            "score": round(total, 3),
            "title": r["title"],
            "path": r["path"],
            "location": r["location"],
            "kind": r["kind"],
            "excerpt": r["text"][:420],
        })
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]


def list_rag_status() -> dict:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            folders = [dict(r) for r in conn.execute("SELECT * FROM rag_folders ORDER BY added_ts DESC").fetchall()]
            doc_count = conn.execute("SELECT COUNT(*) FROM rag_docs").fetchone()[0]
            chunk_count = conn.execute("SELECT COUNT(*) FROM rag_chunks").fetchone()[0]
            return {"folders": folders, "doc_count": doc_count, "chunk_count": chunk_count}
        finally:
            conn.close()


def remove_rag_folder(folder_path: str) -> bool:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            cur = conn.execute("DELETE FROM rag_folders WHERE path = ?", (folder_path,))
            docs = conn.execute("SELECT id FROM rag_docs WHERE path LIKE ?", (f"{folder_path}%",)).fetchall()
            for d in docs:
                conn.execute("DELETE FROM rag_chunks WHERE doc_id = ?", (d["id"],))
                conn.execute("DELETE FROM rag_docs WHERE id = ?", (d["id"],))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def query_csv_sql(file_path: str, sql_query: str = "") -> dict:
    """Loads a CSV into an in-memory SQLite table `data` and runs a safe SELECT query."""
    p = Path(file_path.strip().strip('"'))
    if not p.is_file():
        return {"ok": False, "error": f"CSV not found: {p}"}
    with open(p, "r", encoding="utf-8", errors="ignore", newline="") as f:
        reader = csv.reader(f)
        rows = list(reader)
    if not rows:
        return {"ok": False, "error": "CSV is empty"}
    headers = [re.sub(r"[^a-zA-Z0-9_]", "_", h.strip() or f"col_{i}") for i, h in enumerate(rows[0])]
    conn = sqlite3.connect(":memory:")
    try:
        cols_def = ", ".join(f'"{h}" TEXT' for h in headers)
        conn.execute(f'CREATE TABLE data ({cols_def})')
        placeholders = ", ".join("?" for _ in headers)
        for r in rows[1:5000]:
            padded = (r + [""] * len(headers))[:len(headers)]
            conn.execute(f"INSERT INTO data VALUES ({placeholders})", padded)
        q = (sql_query or "SELECT * FROM data LIMIT 20").strip()
        if not q.lower().startswith("select"):
            return {"ok": False, "error": "Only SELECT queries are permitted."}
        cur = conn.execute(q)
        out_cols = [d[0] for d in cur.description] if cur.description else headers
        out_rows = cur.fetchall()[:100]
        return {"ok": True, "columns": out_cols, "rows": out_rows, "total_csv_rows": len(rows) - 1}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def import_external_chats(raw_json: str) -> dict:
    """Imports ChatGPT conversations.json or Claude JSON export into NOVA chat format."""
    try:
        data = json.loads(raw_json)
    except Exception as exc:
        return {"ok": False, "error": f"Invalid JSON: {exc}"}
    imported = []
    items = data if isinstance(data, list) else data.get("conversations", [])
    for conv in items[:50]:
        if not isinstance(conv, dict):
            continue
        title = str(conv.get("title") or conv.get("name") or "Imported Chat")[:80]
        msgs = []
        mapping = conv.get("mapping")
        if isinstance(mapping, dict):
            for node in mapping.values():
                msg = (node or {}).get("message") or {}
                role = (msg.get("author") or {}).get("role")
                parts = (msg.get("content") or {}).get("parts") or []
                txt = "\n".join(str(x) for x in parts if isinstance(x, str)).strip()
                if role in ("user", "assistant") and txt:
                    msgs.append({"role": "you" if role == "user" else "nova", "content": txt})
        elif isinstance(conv.get("chat_messages"), list):
            for m in conv["chat_messages"]:
                role = "you" if m.get("sender") == "human" else "nova"
                txt = str(m.get("text") or "").strip()
                if txt:
                    msgs.append({"role": role, "content": txt})
        if msgs:
            imported.append({"id": f"imp-{uuid.uuid4().hex[:8]}", "title": title, "messages": msgs})
    log_audit("rag", "import_chats", f"Imported {len(imported)} conversations")
    return {"ok": True, "count": len(imported), "chats": imported}

"""
NOVA Platform SQLite Store
==========================
Isolated database (nova_platform.sqlite3) for RAG, watchers, macros, undo log,
cron jobs, encrypted vault, permissions, audit trail, chat metadata, MCP connectors,
telemetry, and personas. Never touches NOVA's existing memory databases.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PLATFORM_DB_PATH = PROJECT_ROOT / "nova_platform.sqlite3"
DB_LOCK = threading.Lock()


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(PLATFORM_DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_platform_db() -> None:
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS rag_folders (
                    path TEXT PRIMARY KEY,
                    added_ts REAL NOT NULL,
                    last_scan_ts REAL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS rag_docs (
                    id TEXT PRIMARY KEY,
                    path TEXT NOT NULL,
                    title TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    mtime REAL NOT NULL,
                    char_count INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS rag_chunks (
                    id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    location TEXT NOT NULL,
                    text TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS web_watchers (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    selector TEXT DEFAULT '',
                    last_hash TEXT DEFAULT '',
                    last_excerpt TEXT DEFAULT '',
                    interval_min INTEGER DEFAULT 30,
                    last_checked_ts REAL DEFAULT 0,
                    enabled INTEGER DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS web_macros (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    domain TEXT DEFAULT '',
                    steps_json TEXT NOT NULL,
                    created_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS file_undo_log (
                    id TEXT PRIMARY KEY,
                    action TEXT NOT NULL,
                    src_path TEXT NOT NULL,
                    dst_path TEXT NOT NULL,
                    created_ts REAL NOT NULL,
                    reverted INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS cron_jobs (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    schedule_expr TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    enabled INTEGER DEFAULT 1,
                    last_run_ts REAL DEFAULT 0,
                    created_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS vault_secrets (
                    key TEXT PRIMARY KEY,
                    encrypted_b64 TEXT NOT NULL,
                    updated_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tool_permissions (
                    tool_name TEXT PRIMARY KEY,
                    policy TEXT NOT NULL,
                    updated_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    action TEXT NOT NULL,
                    detail TEXT DEFAULT '',
                    status TEXT DEFAULT 'ok',
                    created_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chat_meta (
                    chat_id TEXT PRIMARY KEY,
                    pinned INTEGER DEFAULT 0,
                    folder TEXT DEFAULT '',
                    summary TEXT DEFAULT '',
                    updated_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS mcp_connectors (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    command TEXT DEFAULT '',
                    enabled INTEGER DEFAULT 0,
                    config_json TEXT DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS telemetry_log (
                    id TEXT PRIMARY KEY,
                    model TEXT NOT NULL,
                    agent TEXT NOT NULL,
                    latency_ms INTEGER DEFAULT 0,
                    tokens_est INTEGER DEFAULT 0,
                    confidence REAL DEFAULT 0.9,
                    created_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS personas (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    system_prompt TEXT NOT NULL,
                    is_active INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS domain_rules (
                    domain TEXT PRIMARY KEY,
                    rule TEXT NOT NULL,
                    updated_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS agent_models (
                    agent TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    updated_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS bookmarks (
                    id TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    excerpt TEXT DEFAULT '',
                    created_ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS focus_sessions (
                    id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    minutes INTEGER NOT NULL,
                    completed_ts REAL NOT NULL
                );
                """
            )
            _seed_defaults(conn)
            conn.commit()
        finally:
            conn.close()


def _seed_defaults(conn: sqlite3.Connection) -> None:
    now = time.time()
    if conn.execute("SELECT COUNT(*) FROM tool_permissions").fetchone()[0] == 0:
        defaults = [
            ("browser", "allow", now),
            ("shell", "ask", now),
            ("file_write", "ask", now),
            ("clipboard", "allow", now),
            ("screen_capture", "allow", now),
            ("media_controls", "allow", now),
        ]
        conn.executemany("INSERT INTO tool_permissions (tool_name, policy, updated_ts) VALUES (?, ?, ?)", defaults)

    if conn.execute("SELECT COUNT(*) FROM personas").fetchone()[0] == 0:
        personas = [
            ("concise", "Concise Assistant", "Be crisp, structured, and direct. Lead with the answer.", 1),
            ("engineer", "Senior Engineer", "Think in architecture, edge cases, clean code, and verification.", 0),
            ("tutor", "Study Tutor", "Explain concepts step-by-step with analogies and quick self-check questions.", 0),
            ("analyst", "Research Analyst", "Prioritize evidence, comparisons, tables, and clear citations.", 0),
        ]
        conn.executemany("INSERT INTO personas (id, name, system_prompt, is_active) VALUES (?, ?, ?, ?)", personas)

    if conn.execute("SELECT COUNT(*) FROM mcp_connectors").fetchone()[0] == 0:
        connectors = [
            ("github", "GitHub MCP", "Issues, PRs, repo search, and code reviews.", "npx -y @modelcontextprotocol/server-github", 0, "{}"),
            ("gdrive", "Google Drive & Docs", "Search and read Drive documents.", "npx -y @modelcontextprotocol/server-gdrive", 0, "{}"),
            ("gcal", "Google Calendar", "Two-way calendar events & scheduling.", "gcal-mcp", 0, "{}"),
            ("gmail", "Gmail Connector", "Summarize unread threads & draft replies.", "gmail-mcp", 0, "{}"),
            ("notion", "Notion Workspace", "Sync notes and databases with Notion.", "npx -y @notionhq/notion-mcp-server", 0, "{}"),
            ("slack", "Slack Messages", "Read channels and draft team updates.", "npx -y @modelcontextprotocol/server-slack", 0, "{}"),
        ]
        conn.executemany("INSERT INTO mcp_connectors (id, name, description, command, enabled, config_json) VALUES (?, ?, ?, ?, ?, ?)", connectors)

    if conn.execute("SELECT COUNT(*) FROM agent_models").fetchone()[0] == 0:
        models = [
            ("chat", "ollama", "qwen3:8b", now),
            ("coder", "ollama", "qwen3:8b", now),
            ("research", "ollama", "qwen3:8b", now),
            ("browser", "ollama", "qwen3:8b", now),
            ("computer", "ollama", "qwen3:8b", now),
        ]
        conn.executemany("INSERT INTO agent_models (agent, provider, model, updated_ts) VALUES (?, ?, ?, ?)", models)

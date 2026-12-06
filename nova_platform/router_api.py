"""
Unified HTTP Router Adapter for NOVA Platform APIs (mounted in api.py)
"""

from __future__ import annotations

from urllib.parse import unquote

from . import connectors_watch as cw
from . import dev_sandbox as ds
from . import intelligence_router as ir
from . import os_automation as oa
from . import rag_engine as rag
from . import security_ops as sec
from .db import init_platform_db


def handle_platform_get(route_path: str) -> tuple[int, dict] | None:
    init_platform_db()
    if route_path == "/api/platform/rag":
        return 200, {"ok": True, **rag.list_rag_status()}
    if route_path == "/api/platform/os/active-window":
        return 200, oa.get_active_window_context()
    if route_path == "/api/platform/os/windows":
        return 200, {"ok": True, "windows": oa.list_open_windows()}
    if route_path == "/api/platform/os/diagnostics":
        return 200, oa.get_battery_and_startup_diagnostics()
    if route_path == "/api/platform/os/undo":
        return 200, {"ok": True, "items": oa.list_undo_log()}
    if route_path == "/api/platform/dev/git":
        return 200, ds.get_git_overview()
    if route_path == "/api/platform/dev/review":
        return 200, ds.review_git_diff()
    if route_path == "/api/platform/updates":
        return 200, sec.check_for_updates()
    if route_path == "/api/platform/vault":
        return 200, {"ok": True, "keys": sec.vault_list_keys()}
    if route_path == "/api/platform/permissions":
        return 200, {"ok": True, "permissions": sec.list_permissions()}
    if route_path == "/api/platform/audit":
        return 200, {"ok": True, "events": sec.list_audit_log()}
    if route_path == "/api/platform/backups":
        return 200, {"ok": True, "backups": sec.list_backups()}
    if route_path == "/api/platform/personas":
        return 200, {"ok": True, "personas": ir.list_personas()}
    if route_path == "/api/platform/agent-models":
        return 200, {"ok": True, "models": ir.list_agent_models()}
    if route_path == "/api/platform/telemetry":
        return 200, {"ok": True, "items": ir.list_telemetry()}
    if route_path == "/api/platform/watchers":
        return 200, {"ok": True, "watchers": cw.list_web_watchers()}
    if route_path == "/api/platform/mcp":
        return 200, {"ok": True, "connectors": cw.list_mcp_connectors()}
    if route_path == "/api/platform/cron":
        return 200, {"ok": True, "jobs": cw.list_cron_jobs()}
    if route_path == "/api/platform/domains":
        return 200, {"ok": True, "rules": cw.list_domain_rules()}
    if route_path == "/api/platform/bookmarks":
        return 200, {"ok": True, "bookmarks": cw.list_bookmarks()}
    if route_path == "/api/platform/chat-meta":
        return 200, {"ok": True, "meta": cw.list_chat_meta()}
    if route_path == "/api/platform/focus":
        return 200, {"ok": True, "sessions": cw.list_focus_sessions()}
    return None


def handle_platform_post(route_path: str, body: dict) -> tuple[int, dict] | None:
    init_platform_db()
    if route_path == "/api/platform/rag/folder":
        return 200, rag.add_rag_folder(str(body.get("path") or ""))
    if route_path == "/api/platform/rag/search":
        return 200, {"ok": True, "results": rag.search_rag(str(body.get("query") or ""), int(body.get("top_k") or 5))}
    if route_path == "/api/platform/rag/csv":
        return 200, rag.query_csv_sql(str(body.get("path") or ""), str(body.get("sql") or ""))
    if route_path == "/api/platform/chats/import":
        return 200, rag.import_external_chats(str(body.get("raw_json") or ""))

    if route_path == "/api/platform/os/organize-downloads":
        return 200, oa.organize_downloads(dry_run=bool(body.get("dry_run", True)))
    if route_path == "/api/platform/os/duplicates":
        return 200, oa.find_duplicate_files(str(body.get("path") or ""))
    if route_path == "/api/platform/os/spotlight":
        return 200, oa.spotlight_search(str(body.get("query") or ""))
    if route_path == "/api/platform/os/setting":
        return 200, oa.toggle_windows_setting(str(body.get("setting") or ""))
    if route_path == "/api/platform/os/snip":
        return 200, oa.launch_windows_snip()
    if route_path == "/api/platform/os/ocr":
        return 200, oa.ocr_image_windows(str(body.get("path") or ""))
    if route_path == "/api/platform/os/undo":
        return 200, oa.undo_file_action(str(body.get("id") or ""))

    if route_path == "/api/platform/dev/python":
        return 200, ds.run_sandboxed_python(str(body.get("code") or ""), int(body.get("timeout") or 10))
    if route_path == "/api/platform/dev/symbols":
        return 200, ds.index_codebase_symbols(str(body.get("query") or ""))
    if route_path == "/api/platform/dev/http":
        return 200, ds.test_http_endpoint(str(body.get("method") or "GET"), str(body.get("url") or ""), str(body.get("body") or ""))
    if route_path == "/api/platform/dev/regex":
        return 200, ds.test_regex_pattern(str(body.get("pattern") or ""), str(body.get("text") or ""))
    if route_path == "/api/platform/dev/test":
        return 200, ds.run_test_suite(str(body.get("target") or "tests/python/test_browser_reply.py"))

    if route_path == "/api/platform/vault":
        return 200, sec.vault_set(str(body.get("key") or ""), str(body.get("secret") or ""))
    if route_path == "/api/platform/permissions":
        return 200, sec.set_permission(str(body.get("tool_name") or ""), str(body.get("policy") or "ask"))
    if route_path == "/api/platform/backups":
        return 200, sec.create_backup_archive()

    if route_path == "/api/platform/personas":
        return 200, ir.set_active_persona(str(body.get("id") or "concise"))
    if route_path == "/api/platform/agent-models":
        return 200, ir.set_agent_model(str(body.get("agent") or "chat"), str(body.get("provider") or "ollama"), str(body.get("model") or "qwen3:8b"))
    if route_path == "/api/platform/tone":
        return 200, ir.rewrite_tone(str(body.get("text") or ""), str(body.get("tone") or "professional"))
    if route_path == "/api/platform/compress":
        msgs = body.get("messages") if isinstance(body.get("messages"), list) else []
        return 200, ir.compress_conversation_history(msgs, int(body.get("keep_recent") or 8))
    if route_path == "/api/platform/tts/sentences":
        return 200, {"ok": True, "sentences": ir.split_speakable_sentences(str(body.get("text") or ""))}
    if route_path == "/api/platform/context":
        return 200, ir.build_enriched_context(str(body.get("prompt") or ""))
    if route_path == "/api/platform/chat":
        from .model_adapter import unified_chat
        prompt = ir.expand_slash_command(str(body.get("prompt") or ""))
        ctx = ir.build_enriched_context(prompt)
        msgs = []
        if ctx.get("system_context"):
            msgs.append({"role": "system", "content": ctx["system_context"]})
        if isinstance(body.get("messages"), list):
            msgs.extend(body["messages"])
        if prompt:
            msgs.append({"role": "user", "content": prompt})
        return 200, unified_chat(msgs, agent_name=str(body.get("agent") or "chat"), prefer_cloud=bool(body.get("prefer_cloud", True)))

    if route_path == "/api/platform/watchers":
        return 200, cw.add_web_watcher(str(body.get("name") or ""), str(body.get("url") or ""), int(body.get("interval_min") or 30))
    if route_path == "/api/platform/watchers/check":
        return 200, cw.check_web_watcher(str(body.get("id") or ""))
    if route_path == "/api/platform/mcp/toggle":
        return 200, cw.toggle_mcp_connector(str(body.get("id") or ""), bool(body.get("enabled", False)))
    if route_path == "/api/platform/cron":
        return 200, {"ok": True, "job": cw.add_cron_job(str(body.get("name") or ""), str(body.get("schedule_expr") or "daily"), str(body.get("prompt") or ""))}
    if route_path == "/api/platform/domains":
        return 200, cw.set_domain_rule(str(body.get("domain") or ""), str(body.get("rule") or "allow"))
    if route_path == "/api/platform/reader":
        return 200, cw.fetch_article_reader(str(body.get("url") or ""))
    if route_path == "/api/platform/bookmarks":
        return 200, {"ok": True, "bookmark": cw.save_bookmark(str(body.get("url") or ""), str(body.get("title") or ""), str(body.get("excerpt") or ""))}
    if route_path == "/api/platform/chat-meta":
        return 200, cw.update_chat_meta(str(body.get("chat_id") or ""), body.get("pinned"), body.get("folder"), body.get("summary"))
    if route_path == "/api/platform/focus":
        return 200, cw.record_focus_session(str(body.get("label") or "Focus"), int(body.get("minutes") or 25))
    return None


def handle_platform_delete(route_path: str) -> tuple[int, dict] | None:
    init_platform_db()
    if route_path.startswith("/api/platform/vault/"):
        return 200, {"ok": sec.vault_delete(unquote(route_path.rsplit("/", 1)[-1]))}
    if route_path.startswith("/api/platform/watchers/"):
        return 200, {"ok": cw.delete_web_watcher(route_path.rsplit("/", 1)[-1])}
    if route_path.startswith("/api/platform/cron/"):
        return 200, {"ok": cw.delete_cron_job(route_path.rsplit("/", 1)[-1])}
    if route_path.startswith("/api/platform/rag/folder"):
        return 200, {"ok": rag.remove_rag_folder(unquote(route_path.split("path=")[-1]))} if "path=" in route_path else (400, {"ok": False})
    return None

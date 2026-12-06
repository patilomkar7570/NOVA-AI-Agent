"""
NOVA Intelligence Router, Personas, Slash Templates, Tone Rewriter & Telemetry (#1-#15, #79, #82)
"""

from __future__ import annotations

import json
import time
import urllib.request
import uuid

from .db import DB_LOCK, get_conn, init_platform_db
from .security_ops import vault_get

SLASH_TEMPLATES = {
    "/summarize": "Summarize the following clearly in 3-5 concise bullet points with key takeaways:\n\n",
    "/fix": "Find and fix any bugs or errors in the following code/text, and explain the root cause briefly:\n\n",
    "/email": "Draft a clear, polite, well-structured email for the following request:\n\n",
    "/explain": "Explain this step-by-step in simple, clear language with an example:\n\n",
    "/diagram": "Explain this workflow and include a ```mermaid flowchart TD diagram:\n\n",
}


def expand_slash_command(text: str) -> str:
    s = text.strip()
    for cmd, prefix in SLASH_TEMPLATES.items():
        if s.lower().startswith(cmd + " ") or s.lower() == cmd:
            rest = s[len(cmd):].strip()
            return prefix + rest
    return text


def list_personas() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM personas ORDER BY id ASC").fetchall()]
        finally:
            conn.close()


def set_active_persona(persona_id: str) -> dict:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute("UPDATE personas SET is_active = 0")
            cur = conn.execute("UPDATE personas SET is_active = 1 WHERE id = ?", (persona_id,))
            conn.commit()
            return {"ok": cur.rowcount > 0, "active_persona": persona_id}
        finally:
            conn.close()


def list_agent_models() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM agent_models ORDER BY agent ASC").fetchall()]
        finally:
            conn.close()


def set_agent_model(agent_name: str, provider: str, model: str) -> dict:
    init_platform_db()
    now = time.time()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO agent_models (agent, provider, model, updated_ts) VALUES (?, ?, ?, ?)",
                (agent_name.strip().lower(), provider.strip().lower(), model.strip(), now),
            )
            conn.commit()
        finally:
            conn.close()
    return {"ok": True, "agent": agent_name, "provider": provider, "model": model}


def record_telemetry(model: str, agent: str, latency_ms: int, tokens_est: int, confidence: float = 0.9) -> None:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.execute(
                "INSERT INTO telemetry_log (id, model, agent, latency_ms, tokens_est, confidence, created_ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (f"tel-{uuid.uuid4().hex[:10]}", model, agent, latency_ms, tokens_est, confidence, time.time()),
            )
            conn.execute("DELETE FROM telemetry_log WHERE id NOT IN (SELECT id FROM telemetry_log ORDER BY created_ts DESC LIMIT 100)")
            conn.commit()
        finally:
            conn.close()


def list_telemetry() -> list[dict]:
    init_platform_db()
    with DB_LOCK:
        conn = get_conn()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM telemetry_log ORDER BY created_ts DESC LIMIT 40").fetchall()]
        finally:
            conn.close()


def rewrite_tone(text: str, tone: str = "professional") -> dict:
    """Rewrites text in requested tone using local Ollama (or cloud Gemini key from Vault if configured) (#82)."""
    prompt = f"Rewrite the following message in a {tone} tone. Return ONLY the rewritten text:\n\n{text.strip()}"
    gemini_key = vault_get("GEMINI_API_KEY")
    t0 = time.time()
    if gemini_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
            payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                out = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                record_telemetry("gemini-2.0-flash", "tone_rewriter", int((time.time() - t0) * 1000), len(out.split()), 0.95)
                return {"ok": True, "provider": "gemini", "rewritten": out}
        except Exception:
            pass

    try:
        payload = json.dumps({"model": "qwen3:8b", "prompt": prompt, "stream": False}).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:11434/api/generate", data=payload, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            out = str(data.get("response") or "").strip()
            record_telemetry("qwen3:8b", "tone_rewriter", int((time.time() - t0) * 1000), len(out.split()), 0.88)
            return {"ok": True, "provider": "ollama", "rewritten": out}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def compress_conversation_history(messages: list[dict], keep_recent: int = 8) -> dict:
    """Compresses older conversation turns into a compact summary while preserving recent turns (#3)."""
    if len(messages) <= keep_recent:
        return {"ok": True, "compressed": False, "summary": "", "messages": messages}
    older = messages[:-keep_recent]
    recent = messages[-keep_recent:]
    bullets = []
    for m in older[-20:]:
        role = "User" if m.get("role") in ("you", "user") else "NOVA"
        txt = str(m.get("content") or "").replace("\n", " ").strip()[:140]
        if txt:
            bullets.append(f"- {role}: {txt}")
    summary = "Earlier context summary:\n" + "\n".join(bullets)
    return {"ok": True, "compressed": True, "summary": summary, "kept_recent": len(recent), "archived_turns": len(older)}


def split_speakable_sentences(text: str) -> list[str]:
    """Splits a reply into clean speakable chunks for low-latency sentence-by-sentence TTS (#69)."""
    import re
    cleaned = re.sub(r"```[\s\S]*?```", " Code block omitted. ", str(text or ""))
    cleaned = re.sub(r"[*_`#>-]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [p.strip() for p in parts if len(p.strip()) > 1]


def parse_json_resilient(raw_text: str) -> dict | list | None:
    """Extracts and repairs JSON from LLM responses wrapped in markdown fences or trailing commas."""
    import re
    txt = str(raw_text or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt, re.I)
    if fence:
        txt = fence.group(1).strip()
    try:
        return json.loads(txt)
    except Exception:
        pass
    # Strip trailing commas before } or ]
    repaired = re.sub(r",\s*([}\]])", r"\1", txt)
    m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", repaired)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            return None
    return None


def build_enriched_context(prompt: str) -> dict:
    """Builds compact, relevant system context (persona, prefs, RAG hits, active window, clipboard) before inference."""
    sections = []
    lower = (prompt or "").lower()

    # 1. Active Persona
    active_p = next((p for p in list_personas() if p.get("is_active")), None)
    if active_p:
        sections.append(f"[Persona: {active_p['name']}] {active_p['system_prompt']}")

    # 2. Personal Preferences & Latest Clipboard (if referenced)
    try:
        import nova_desktop_features as ndf
        prefs = ndf.list_preferences()
        if prefs:
            sections.append("[User Preferences] " + "; ".join(f"{p['key']}={p['value']}" for p in prefs[:8]))
        if any(k in lower for k in ("clipboard", "copied", "paste", "traceback", "this error")):
            clips = ndf.list_clipboard_history()
            if clips:
                sections.append(f"[Latest Clipboard ({clips[0]['kind']})] {clips[0]['content'][:500]}")
    except Exception:
        pass

    # 3. Active Window Context (if user refers to current app/window)
    if any(k in lower for k in ("this window", "this app", "on my screen", "active window")):
        try:
            from .os_automation import get_active_window_context
            win = get_active_window_context()
            if win.get("title"):
                sections.append(f"[Active Window] {win.get('process', '')}: {win['title']}")
        except Exception:
            pass

    # 4. Local Folder RAG citations (when relevant)
    try:
        from .rag_engine import search_rag
        hits = search_rag(prompt, top_k=3)
        if hits:
            cited = "\n".join(f"- {h['title']} ({h['location']}): {h['excerpt'][:220]}" for h in hits)
            sections.append(f"[Relevant Local Files]\n{cited}")
    except Exception:
        pass

    return {"ok": True, "system_context": "\n\n".join(sections), "sections_count": len(sections)}

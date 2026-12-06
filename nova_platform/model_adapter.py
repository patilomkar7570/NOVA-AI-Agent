"""
NOVA Universal Model Adapter
============================
Unified chat-completion layer supporting:
- Local Ollama (qwen3:8b or any configured model)
- Google Gemini (GEMINI_API_KEY in DPAPI Vault)
- OpenAI / OpenAI-compatible (OPENAI_API_KEY in DPAPI Vault)
- Anthropic Claude (ANTHROPIC_API_KEY in DPAPI Vault)

Automatically routes based on per-agent model config, falls back cleanly
to local Ollama if cloud is unavailable/offline, and logs telemetry.
"""

from __future__ import annotations

import json
import time
import urllib.request

from .intelligence_router import list_agent_models, record_telemetry
from .security_ops import vault_get


def _call_ollama(model: str, messages: list[dict], timeout: int = 120) -> str:
    payload = json.dumps({"model": model, "messages": messages, "stream": False}).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return str((data.get("message") or {}).get("content") or "").strip()


def _call_gemini(api_key: str, model: str, messages: list[dict], timeout: int = 30) -> str:
    sys_parts = [m["content"] for m in messages if m.get("role") == "system" and m.get("content")]
    contents = []
    for m in messages:
        if m.get("role") == "system":
            continue
        role = "model" if m.get("role") in ("assistant", "nova") else "user"
        contents.append({"role": role, "parts": [{"text": str(m.get("content") or "")}]})
    body: dict = {"contents": contents}
    if sys_parts:
        body["systemInstruction"] = {"parts": [{"text": "\n".join(sys_parts)}]}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def _call_openai(api_key: str, model: str, messages: list[dict], timeout: int = 30) -> str:
    norm = [{"role": ("assistant" if m.get("role") == "nova" else ("user" if m.get("role") == "you" else m.get("role", "user"))), "content": str(m.get("content") or "")} for m in messages]
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps({"model": model, "messages": norm}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"].strip()


def _call_anthropic(api_key: str, model: str, messages: list[dict], timeout: int = 30) -> str:
    sys_txt = "\n".join(str(m.get("content") or "") for m in messages if m.get("role") == "system").strip()
    norm = [{"role": ("assistant" if m.get("role") in ("assistant", "nova") else "user"), "content": str(m.get("content") or "")} for m in messages if m.get("role") != "system"]
    body: dict = {"model": model, "max_tokens": 2048, "messages": norm}
    if sys_txt:
        body["system"] = sys_txt
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-api-key": api_key, "anthropic-version": "2023-06-01"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return data["content"][0]["text"].strip()


def unified_chat(messages: list[dict], agent_name: str = "chat", prefer_cloud: bool = True) -> dict:
    """Routes completion to configured cloud/local provider with automatic Ollama fallback."""
    cfg = next((m for m in list_agent_models() if m["agent"] == agent_name), {"provider": "ollama", "model": "qwen3:8b"})
    provider = cfg["provider"]
    model = cfg["model"]
    t0 = time.time()

    # Try configured cloud provider or auto-escalate if prefer_cloud and key exists
    candidates: list[tuple[str, str]] = [(provider, model)]
    if prefer_cloud and provider == "ollama":
        if vault_get("GEMINI_API_KEY"):
            candidates.insert(0, ("gemini", "gemini-2.0-flash"))
        elif vault_get("ANTHROPIC_API_KEY"):
            candidates.insert(0, ("anthropic", "claude-3-7-sonnet-latest"))
        elif vault_get("OPENAI_API_KEY"):
            candidates.insert(0, ("openai", "gpt-4o-mini"))
    if ("ollama", "qwen3:8b") not in candidates:
        candidates.append(("ollama", "qwen3:8b"))

    last_err = ""
    for prov, mod in candidates:
        try:
            text = ""
            if prov == "gemini":
                key = vault_get("GEMINI_API_KEY")
                if key:
                    text = _call_gemini(key, mod, messages)
            elif prov == "openai":
                key = vault_get("OPENAI_API_KEY")
                if key:
                    text = _call_openai(key, mod, messages)
            elif prov == "anthropic":
                key = vault_get("ANTHROPIC_API_KEY")
                if key:
                    text = _call_anthropic(key, mod, messages)
            elif prov == "ollama":
                text = _call_ollama(mod, messages)

            if text:
                ms = int((time.time() - t0) * 1000)
                record_telemetry(mod, agent_name, ms, len(text.split()), 0.94 if prov != "ollama" else 0.87)
                return {"ok": True, "provider": prov, "model": mod, "latency_ms": ms, "reply": text}
        except Exception as exc:
            last_err = f"{prov}:{exc}"
            continue

    return {"ok": False, "error": last_err or "No model provider responded."}

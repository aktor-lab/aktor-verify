"""Minimal OpenAI-compatible client (standard library only).

Streaming and timing follow the recipe repos' speed_receipt.py: time to first token is the first
content or reasoning delta, decode tok/s = (completion_tokens - 1) / (wall - ttft).
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlparse

# Usual ports: Basalt / llama.cpp 8080, vLLM 8000, SGLang 30000, LM Studio 1234,
# Ollama 11434, oMLX / mlx-lm 8080 or 10240, TabbyAPI 5000.
COMMON_PORTS = (8080, 8000, 30000, 1234, 11434, 10240, 5000, 8001)
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "[::1]"}


class ServerError(RuntimeError):
    pass


def api_key() -> str | None:
    return os.environ.get("AKTOR_API_KEY") or os.environ.get("OPENAI_API_KEY") or None


def _headers() -> dict[str, str]:
    h = {"Content-Type": "application/json", "User-Agent": "aktor-verify"}
    key = api_key()
    if key:
        h["Authorization"] = f"Bearer {key}"
    return h


def normalize_base(url: str) -> str:
    """'localhost:8080' -> 'http://localhost:8080/v1'; keeps an explicit path."""
    url = url.strip()
    if "://" not in url:
        url = "http://" + url
    p = urlparse(url)
    path = p.path.rstrip("/")
    if path in ("", "/"):
        path = "/v1"
    for tail in ("/models", "/chat/completions"):
        if path.endswith(tail):
            path = path[: -len(tail)]
    return f"{p.scheme}://{p.netloc}{path}"


def is_local(base: str) -> bool:
    host = (urlparse(base).hostname or "").lower()
    return host in LOCAL_HOSTS or host.startswith("127.")


def get_json(url: str, timeout: float = 5.0) -> Any:
    req = urllib.request.Request(url, headers=_headers(), method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def list_models(base: str, timeout: float = 5.0) -> list[str]:
    data = get_json(f"{base}/models", timeout)
    items = data.get("data") if isinstance(data, dict) else data
    out = []
    for it in items or []:
        mid = it.get("id") if isinstance(it, dict) else it
        if mid:
            out.append(str(mid))
    return out


def _ctx_of(item: dict[str, Any]) -> int | None:
    for src in (item, item.get("meta") or {}, item.get("metadata") or {}):
        for k in ("n_ctx", "max_model_len", "context_length", "max_context_length", "context_window"):
            v = src.get(k)
            if isinstance(v, (int, float)) and v > 0:
                return int(v)
    return None


def model_info(base: str, model: str | None = None, timeout: float = 10.0) -> dict[str, Any]:
    """id, status and context length of one served model (first one if model is None)."""
    data = get_json(f"{base}/models", timeout)
    items = data.get("data") if isinstance(data, dict) else data
    items = [it for it in items or [] if isinstance(it, dict)]
    pick = next((it for it in items if model and it.get("id") == model), items[0] if items else {})
    status = pick.get("status") or (pick.get("meta") or {}).get("status")
    if isinstance(status, dict):
        status = status.get("value") or status.get("state")
    return {"id": pick.get("id"), "status": status, "n_ctx": _ctx_of(pick)}


def wait_loaded(base: str, model: str | None, emit=print, max_wait_s: float = 900.0) -> dict[str, Any]:
    """Wait while the server reports the model as loading (e.g. Basalt: status 'loading', n_ctx 0)."""
    t0 = time.monotonic()
    while True:
        info = model_info(base, model)
        st = str(info.get("status") or "").lower()
        if st not in ("loading", "starting", "initializing", "pending"):
            return info
        if time.monotonic() - t0 > max_wait_s:
            raise ServerError(f"model still '{st}' after {int(max_wait_s)} s")
        emit(f"server says '{st}', waiting ...")
        time.sleep(5)


_VER_KEYS = ("engine_version", "version", "build_info", "build", "git_commit", "commit", "git_sha")


def _find_version(obj: Any) -> str | None:
    if isinstance(obj, dict):
        for k in _VER_KEYS:
            v = obj.get(k)
            if isinstance(v, (str, int, float)) and str(v).strip():
                return str(v).strip()[:80]
            if isinstance(v, dict):
                inner = _find_version(v)
                if inner:
                    return inner
        for k in ("meta", "metadata", "server", "engine", "default_generation_settings"):
            if isinstance(obj.get(k), dict):
                inner = _find_version(obj[k])
                if inner:
                    return inner
    return None


def engine_version(base: str, model: str | None = None, timeout: float = 3.0) -> tuple[str | None, str | None]:
    """Version the running server reports about itself, and where it came from.

    Tries /v1/models (item meta), /version (vLLM, SGLang), /props (llama.cpp build_info),
    /health and /v1/version, then response headers. Returns (None, None) if nothing is exposed.
    """
    root = base[: -len("/v1")] if base.endswith("/v1") else base
    try:
        data = get_json(f"{base}/models", timeout)
        items = data.get("data") if isinstance(data, dict) else data
        for it in items or []:
            if isinstance(it, dict) and (model is None or str(it.get("id", "")).lower() == model.lower()):
                v = _find_version({k: it.get(k) for k in ("meta", "metadata", "engine", "version", "build_info")})
                if v:
                    return v, "/v1/models"
    except Exception:
        pass
    for path in ("/version", "/props", "/health", "/v1/version", "/api/version"):
        try:
            req = urllib.request.Request(root + path, headers=_headers(), method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                hdr = resp.headers.get("x-engine-version") or resp.headers.get("x-server-version")
                body = resp.read(65536).decode("utf-8", errors="replace")
            try:
                v = _find_version(json.loads(body))
            except ValueError:
                v = None
            if v:
                return v, path
            if hdr:
                return hdr.strip()[:80], f"{path} header"
        except Exception:
            continue
    return None, None


def resolve_model(served: list[str], wanted: list[str]) -> tuple[str | None, bool]:
    """Served id to use and whether it matched one of the wanted ids or aliases (case-insensitive).

    One served model: use it (matched=True, nothing to choose)."""
    if len(served) == 1:
        return served[0], True
    low = {m.lower(): m for m in served}
    for w in wanted:
        if w and w.lower() in low:
            return low[w.lower()], True
    return (served[0] if served else None), False


def autodetect(timeout: float = 1.0) -> str | None:
    for port in COMMON_PORTS:
        base = f"http://127.0.0.1:{port}/v1"
        try:
            if list_models(base, timeout):
                return base
        except Exception:
            continue
    return None


def reasoning_tokens(usage: dict[str, Any]) -> int | None:
    """Reasoning tokens as the server reports them; 0 stays 0, None only when no field is there.
    Looks in completion_tokens_details (OpenAI, TensorFold, vLLM), output_tokens_details and usage itself."""
    for holder in (usage.get("completion_tokens_details"), usage.get("output_tokens_details"), usage):
        if isinstance(holder, dict) and isinstance(holder.get("reasoning_tokens"), (int, float)):
            return int(holder["reasoning_tokens"])
    return None


def chat(
    base: str,
    model: str,
    prompt: str,
    max_tokens: int,
    *,
    extra: dict[str, Any] | None = None,
    timeout: float = 600.0,
) -> dict[str, Any]:
    """One greedy streaming chat request; returns timing, token counts and text."""
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": int(max_tokens),
        "temperature": 0.0,
        "seed": 42,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if extra:
        payload.update(extra)
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers=_headers(),
        method="POST",
    )
    t0 = time.perf_counter()
    ttft = None
    content: list[str] = []
    reasoning: list[str] = []
    usage: dict[str, Any] = {}
    finish = None
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:300]
        raise ServerError(f"HTTP {e.code} from server: {body}") from None
    with resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if body == "[DONE]":
                break
            try:
                obj = json.loads(body)
            except ValueError:
                continue
            if obj.get("usage"):
                usage = obj["usage"]
            for ch in obj.get("choices") or []:
                delta = ch.get("delta") or {}
                c = delta.get("content") or ""
                r = delta.get("reasoning_content") or delta.get("reasoning") or ""
                if (c or r) and ttft is None:
                    ttft = time.perf_counter() - t0
                if c:
                    content.append(c)
                if r:
                    reasoning.append(r)
                if ch.get("finish_reason"):
                    finish = ch["finish_reason"]
    wall = time.perf_counter() - t0
    if ttft is None:
        ttft = wall
    text = "".join(content)
    rtext = "".join(reasoning)
    usage_ok = bool(usage.get("completion_tokens")) and bool(usage.get("prompt_tokens"))
    out_tok = int(usage.get("completion_tokens") or max(1, (len(text) + len(rtext)) // 4))
    in_tok = int(usage.get("prompt_tokens") or max(1, len(prompt) // 4))
    decode_s = max(wall - ttft, 1e-4)
    return {
        "prompt_tokens": in_tok,
        "completion_tokens": out_tok,
        "reasoning_tokens": reasoning_tokens(usage),
        "tokens_estimated": not usage_ok,
        "ttft_s": ttft,
        "wall_s": wall,
        "decode_tok_s": max(out_tok - 1, 1) / decode_s,
        "prefill_tok_s": in_tok / ttft if ttft > 0 else 0.0,
        "finish_reason": finish,
        "text": text,
        "reasoning_text": rtext,
    }

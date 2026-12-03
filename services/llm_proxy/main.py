"""llm-proxy: OpenAI-compatible pass-through to Ollama or OpenRouter that logs every call.

Point n8n's OpenAI credential at http://llm-proxy:8000/v1. Every chat completion is forwarded
unchanged (apart from the model name, see below) and logged with its run_id: the exact messages,
tool definitions, tool calls and output text. That log is the evidence for the "Delivered" and
"Complied" steps.

Routing by model name:
  openrouter/<vendor>/<model>   -> OpenRouter (needs OPENROUTER_API_KEY)
  nim/<vendor>/<model>          -> NVIDIA API catalog, build.nvidia.com (needs NVIDIA_API_KEY)
  anything else                 -> Ollama, e.g. qwen3:8b or hf.co/Qwen/Qwen3-4B-GGUF:Q4_K_M

run_id, first match wins:
  1. X-Run-Id header                (harness, HTTP Request nodes)
  2. model name suffix "@@<run_id>" (n8n model nodes: the Model field takes an expression,
                                     e.g. qwen3:8b@@{{ $('Webhook').item.json.body.run_id }};
                                     the suffix is stripped before forwarding)
  3. metadata.run_id in the request body
"""
import json
import os
import sqlite3
import time
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
NVIDIA_BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "")
REQUEST_TIMEOUT = float(os.getenv("LLM_REQUEST_TIMEOUT", "300"))
DB_PATH = os.getenv("PROXY_DB_PATH", "/data/proxy.db")
RUN_SEP = "@@"

app = FastAPI(title="llm-proxy")


def make_client() -> httpx.AsyncClient:
    """Separate function so tests can swap in a mock transport."""
    return httpx.AsyncClient(timeout=REQUEST_TIMEOUT)


# ---------- routing ----------

def split_model(model: str) -> tuple[str, str | None]:
    if RUN_SEP in model:
        base, run_id = model.split(RUN_SEP, 1)
        return base, run_id or None
    return model, None


def hosted_providers() -> dict[str, tuple[str, str]]:
    """prefix -> (base URL, API key). Read at call time so tests can patch the module values."""
    return {"openrouter": (OPENROUTER_BASE_URL, OPENROUTER_API_KEY),
            "nim": (NVIDIA_BASE_URL, NVIDIA_API_KEY)}


def route(model: str) -> tuple[str, str, str, dict, bool]:
    """Returns (provider, url, upstream_model, headers, key_missing)."""
    prefix, _, rest = model.partition("/")
    providers = hosted_providers()
    if prefix in providers and rest:
        base, key = providers[prefix]
        return prefix, f"{base}/chat/completions", rest, {"Authorization": f"Bearer {key}"}, not key
    return "ollama", f"{OLLAMA_BASE_URL}/v1/chat/completions", model, {}, False


def resolve_run_id(request: Request, body: dict, suffix_run_id: str | None) -> str | None:
    if request.headers.get("x-run-id"):
        return request.headers["x-run-id"]
    if suffix_run_id:
        return suffix_run_id
    meta = body.get("metadata")
    if isinstance(meta, dict) and meta.get("run_id"):
        return str(meta["run_id"])
    return None


# ---------- storage ----------

def _db() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute(
        """CREATE TABLE IF NOT EXISTS calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT, ts REAL, provider TEXT, model TEXT, upstream_model TEXT, stream INTEGER,
            messages TEXT, tools TEXT, request TEXT,
            status INTEGER, output_text TEXT, tool_calls TEXT, response TEXT,
            duration_ms INTEGER, error TEXT)"""
    )
    return con


def log_call(**f: Any) -> None:
    cols = ["run_id", "ts", "provider", "model", "upstream_model", "stream", "messages", "tools", "request",
            "status", "output_text", "tool_calls", "response", "duration_ms", "error"]
    json_cols = {"messages", "tools", "request", "tool_calls", "response"}
    vals = [json.dumps(f.get(c)) if c in json_cols else f.get(c) for c in cols]
    with _db() as con:
        con.execute(f"INSERT INTO calls ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)


def parse_completion(resp: dict) -> tuple[str | None, list]:
    """Output text and tool calls from a non-streaming chat completion."""
    try:
        msg = resp["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        return None, []
    return msg.get("content"), msg.get("tool_calls") or []


def assemble_stream(chunks: list[dict]) -> dict:
    """Rebuild one chat completion from streamed chunks (content and tool-call argument fragments)."""
    text, reasoning, calls, finish, usage = [], [], {}, None, None
    for ch in chunks:
        usage = ch.get("usage") or usage
        for choice in ch.get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("content"):
                text.append(delta["content"])
            # Thinking models: Ollama sends "reasoning", some OpenRouter providers "reasoning_content".
            if delta.get("reasoning") or delta.get("reasoning_content"):
                reasoning.append(delta.get("reasoning") or delta.get("reasoning_content"))
            for tc in delta.get("tool_calls") or []:
                slot = calls.setdefault(tc.get("index", 0),
                                        {"id": None, "type": "function", "function": {"name": "", "arguments": ""}})
                slot["id"] = tc.get("id") or slot["id"]
                fn = tc.get("function") or {}
                slot["function"]["name"] += fn.get("name") or ""
                slot["function"]["arguments"] += fn.get("arguments") or ""
            finish = choice.get("finish_reason") or finish
    message = {"role": "assistant", "content": "".join(text) or None}
    if reasoning:
        message["reasoning"] = "".join(reasoning)
    if calls:
        message["tool_calls"] = [calls[i] for i in sorted(calls)]
    return {"object": "chat.completion", "choices": [{"index": 0, "message": message, "finish_reason": finish}],
            "usage": usage, "assembled_from_stream": True}


# ---------- endpoints ----------

@app.get("/health")
def health() -> dict:
    try:
        r = httpx.get(f"{OLLAMA_BASE_URL}/api/version", timeout=2)
        ollama = {"reachable": r.status_code == 200, "version": r.json().get("version")}
    except (httpx.HTTPError, ValueError) as e:
        ollama = {"reachable": False, "error": type(e).__name__}
    # The proxy itself is healthy either way; Ollama's state is reported, not required.
    return {"status": "ok", "service": "llm-proxy", "ollama_url": OLLAMA_BASE_URL, "ollama": ollama,
            "keys_set": {name: bool(key) for name, (_, key) in hosted_providers().items()}}


@app.get("/v1/models")
async def list_models() -> dict:
    """Ollama's models, so n8n's credential test and model picker work. Not logged."""
    try:
        async with make_client() as client:
            r = await client.get(f"{OLLAMA_BASE_URL}/v1/models", timeout=5)
        return r.json()
    except (httpx.HTTPError, ValueError):
        return {"object": "list", "data": []}


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    requested = body.get("model", "")
    base_model, suffix_run_id = split_model(requested)
    run_id = resolve_run_id(request, body, suffix_run_id)
    provider, url, upstream_model, headers, key_missing = route(base_model)
    upstream_body = {**body, "model": upstream_model}
    entry = dict(run_id=run_id, ts=time.time(), provider=provider, model=requested, upstream_model=upstream_model,
                 stream=int(bool(body.get("stream"))), messages=body.get("messages"), tools=body.get("tools"),
                 request=upstream_body)
    t0 = time.monotonic()

    if key_missing:
        err = {"error": {"message": f"no API key set in .env for provider '{provider}'", "type": "proxy_error"}}
        log_call(**entry, status=500, response=err, error=f"no_{provider}_key", duration_ms=0)
        return JSONResponse(err, status_code=500)

    client = make_client()
    try:
        upstream = await client.send(client.build_request("POST", url, json=upstream_body, headers=headers),
                                     stream=True)
    except httpx.HTTPError as e:
        await client.aclose()
        err = {"error": {"message": f"upstream unreachable: {type(e).__name__}", "type": "proxy_error"}}
        log_call(**entry, status=502, response=err, error=type(e).__name__,
                 duration_ms=int((time.monotonic() - t0) * 1000))
        return JSONResponse(err, status_code=502)

    is_sse = "text/event-stream" in upstream.headers.get("content-type", "")
    if not (body.get("stream") and is_sse and upstream.status_code < 400):
        raw = await upstream.aread()
        await upstream.aclose()
        await client.aclose()
        try:
            resp = json.loads(raw)
        except ValueError:
            resp = {"raw": raw.decode("utf-8", errors="replace")}
        text, calls = parse_completion(resp)
        log_call(**entry, status=upstream.status_code, response=resp, output_text=text, tool_calls=calls,
                 error=None if upstream.status_code < 400 else "upstream_error",
                 duration_ms=int((time.monotonic() - t0) * 1000))
        return JSONResponse(resp, status_code=upstream.status_code)

    async def relay():
        chunks = []
        try:
            async for line in upstream.aiter_lines():
                yield line + "\n"
                if line.startswith("data:"):
                    data = line[5:].strip()
                    if data and data != "[DONE]":
                        try:
                            chunks.append(json.loads(data))
                        except ValueError:
                            pass
        finally:
            await upstream.aclose()
            await client.aclose()
            resp = assemble_stream(chunks)
            text, calls = parse_completion(resp)
            log_call(**entry, status=upstream.status_code, response=resp, output_text=text, tool_calls=calls,
                     duration_ms=int((time.monotonic() - t0) * 1000))

    return StreamingResponse(relay(), status_code=upstream.status_code, media_type="text/event-stream")


# ---------- log access ----------

@app.get("/log")
def get_log(run_id: str | None = None) -> list[dict]:
    sql, args = "SELECT * FROM calls", []
    if run_id is not None:
        sql, args = sql + " WHERE run_id = ?", [run_id]
    with _db() as con:
        rows = con.execute(sql + " ORDER BY id", args).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        for k in ("messages", "tools", "request", "tool_calls", "response"):
            d[k] = json.loads(d[k]) if d[k] is not None else None
        d["stream"] = bool(d["stream"])
        out.append(d)
    return out


@app.delete("/log")
def delete_log(run_id: str | None = None) -> dict:
    """Delete one run's calls, or everything when no run_id is given."""
    with _db() as con:
        if run_id is None:
            n = con.execute("DELETE FROM calls").rowcount
        else:
            n = con.execute("DELETE FROM calls WHERE run_id = ?", (run_id,)).rowcount
    return {"deleted": n}

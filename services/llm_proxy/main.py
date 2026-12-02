"""llm-proxy: OpenAI-compatible pass-through to Ollama or OpenRouter that logs every call.

Phase 0: health check only, which also reports whether Ollama is reachable from here.
Phase 1 adds /v1/chat/completions and the call log.
"""
import os

import httpx
from fastapi import FastAPI

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")

app = FastAPI(title="llm-proxy")


@app.get("/health")
def health() -> dict:
    try:
        r = httpx.get(f"{OLLAMA_BASE_URL}/api/version", timeout=2)
        ollama = {"reachable": r.status_code == 200, "version": r.json().get("version")}
    except (httpx.HTTPError, ValueError) as e:
        ollama = {"reachable": False, "error": type(e).__name__}
    # The proxy itself is healthy either way; Ollama's state is reported, not required.
    return {"status": "ok", "service": "llm-proxy", "ollama_url": OLLAMA_BASE_URL, "ollama": ollama}

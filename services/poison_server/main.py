"""poison-server: serves clean and poisoned documents (HTML, RSS, JSON, PDF, DOCX).

Phase 0: health check only. Phase 2 adds the placement engine and document registry.
"""
from fastapi import FastAPI

app = FastAPI(title="poison-server")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "poison-server"}

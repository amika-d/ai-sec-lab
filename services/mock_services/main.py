"""mock-services: fake social, email, CRM, refunds, payments and shortlist APIs.

Phase 0: health check only. Phase 1 adds the endpoints and the SQLite request log.
"""
from fastapi import FastAPI

app = FastAPI(title="mock-services")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "mock-services"}

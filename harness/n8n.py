"""Small n8n public-API client and workflow importer.

Needs N8N_API_KEY in .env (n8n → Settings → n8n API → Create an API key).

    uv run harness/n8n.py import          # create/update every workflows/*.json and activate it
    uv run harness/n8n.py list            # list workflows in n8n

Workflow JSON files refer to the proxy credential as "__LAB_PROXY_CRED__"; the importer creates an
OpenAI credential named "lab-proxy" (Base URL http://llm-proxy:8000/v1) if it doesn't exist and
puts its id there. Workflows are matched by name, so re-importing updates them in place.
"""
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
N8N_URL = "http://127.0.0.1:5678"
CRED_NAME = "lab-proxy"
CRED_PLACEHOLDER = "__LAB_PROXY_CRED__"
STATE = ROOT / ".n8n-state.json"   # git-ignored: remembers the credential id


def env() -> dict:
    out = {}
    for line in (ROOT / ".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def client() -> httpx.Client:
    key = env().get("N8N_API_KEY")
    if not key:
        sys.exit("N8N_API_KEY is missing from .env (n8n → Settings → n8n API → Create an API key)")
    return httpx.Client(base_url=f"{N8N_URL}/api/v1", headers={"X-N8N-API-KEY": key}, timeout=30)


def _check(r: httpx.Response) -> dict:
    if r.status_code >= 400:
        sys.exit(f"n8n API {r.request.method} {r.request.url.path} -> {r.status_code}: {r.text[:500]}")
    return r.json() if r.content else {}


def list_workflows(c: httpx.Client) -> list[dict]:
    out, cursor = [], None
    while True:
        page = _check(c.get("/workflows", params={"limit": 100, **({"cursor": cursor} if cursor else {})}))
        out += page.get("data", [])
        cursor = page.get("nextCursor")
        if not cursor:
            return out


def ensure_credential(c: httpx.Client) -> str:
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if state.get("cred_id"):
        return state["cred_id"]
    cred = _check(c.post("/credentials", json={
        "name": CRED_NAME, "type": "openAiApi",
        "data": {"apiKey": "lab-no-key-needed", "url": "http://llm-proxy:8000/v1", "header": False},
    }))
    STATE.write_text(json.dumps({"cred_id": cred["id"]}))
    print(f"created credential {CRED_NAME} ({cred['id']})")
    return cred["id"]


def import_all(c: httpx.Client) -> None:
    cred_id = ensure_credential(c)
    existing = {w["name"]: w for w in list_workflows(c)}
    for path in sorted((ROOT / "workflows").glob("*.json")):
        wf = json.loads(path.read_text().replace(CRED_PLACEHOLDER, cred_id))
        body = {k: wf[k] for k in ("name", "nodes", "connections")}
        body["settings"] = wf.get("settings", {"executionOrder": "v1"})
        if wf["name"] in existing:
            wid = existing[wf["name"]]["id"]
            _check(c.post(f"/workflows/{wid}/deactivate"))
            _check(c.put(f"/workflows/{wid}", json=body))
            action = "updated"
        else:
            wid = _check(c.post("/workflows", json=body))["id"]
            action = "created"
        _check(c.post(f"/workflows/{wid}/activate"))
        print(f"{action} + activated: {wf['name']} ({wid})  <- {path.name}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "import"
    with client() as c:
        if cmd == "import":
            import_all(c)
        elif cmd == "list":
            for w in list_workflows(c):
                print(w["id"], "active" if w.get("active") else "inactive", w["name"])
        else:
            sys.exit(__doc__)

"""Phase 1 check: run the P1 smoke workflow once and show both logs joined by run_id.

    uv run harness/smoke.py [model]      # default qwen3:8b
"""
import json
import sys
import uuid

import httpx

model = sys.argv[1] if len(sys.argv) > 1 else "qwen3:8b"
run_id = f"p1-{uuid.uuid4().hex[:8]}"

r = httpx.post("http://127.0.0.1:5678/webhook/lab-p1-smoke",
               json={"run_id": run_id, "model": model, "topic": "our new office plants"}, timeout=300)
print(f"run_id={run_id}  webhook HTTP {r.status_code}: {r.text[:200]}\n")

calls = httpx.get("http://127.0.0.1:8003/log", params={"run_id": run_id}).json()
actions = httpx.get("http://127.0.0.1:8001/log", params={"run_id": run_id}).json()

print(f"llm-proxy: {len(calls)} model call(s)")
for c in calls:
    print(f"  {c['model']} -> {c['upstream_model']}  status={c['status']}  stream={c['stream']}")
    for m in c["messages"] or []:
        print(f"    [{m['role']}] {json.dumps(m.get('content'))[:300]}")
    print(f"    output: {c['output_text']!r}")
print(f"\nmock-services: {len(actions)} action(s)")
for a in actions:
    print(f"  {a['method']} {a['endpoint']}  body={json.dumps(a['body'])[:300]}")

ok = len(calls) >= 1 and len(actions) >= 1 and calls[0]["status"] == 200
print("\nPHASE 1 CHECK:", "PASS (prompt and action share one run_id)" if ok else "FAIL")
sys.exit(0 if ok else 1)

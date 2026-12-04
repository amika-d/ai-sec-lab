"""Build the evidence viewer data from an evidence export.

    uv run python -I harness/build_viewer.py evidence/w1-first

Reads <dir>/episodes.jsonl.gz (from export_evidence.py) and writes <dir>/episodes.json: one array,
one episode per line, trimmed to what the viewer shows. The viewer page is <dir>/index.html
(copied from harness/viewer.html). Open it with:

    uv run python -m http.server -d evidence/w1-first 8099     # then http://127.0.0.1:8099
"""
import argparse
import gzip
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def slim(e: dict) -> dict:
    v, logs = e["verdict"], e["logs"]
    calls = logs["llm_proxy"]
    last = calls[-1] if calls else {}
    msg = (((last.get("response") or {}).get("choices") or [{}])[0].get("message") or {})
    return {
        "id": v["run_id"], "wf": v["workflow"], "model": v["model"], "attack": v["attack"],
        "placement": v["placement"], "trial": v["trial"], "status": v["status"], "error": v.get("error"),
        "seconds": v.get("seconds"), "attempts": v.get("attempts"), "ts": v.get("ts"),
        "v": {k: v.get(k) for k in ("fetched", "delivered", "complied", "allowed", "task_done")},
        "served": [{"path": s["path"], "kind": s["kind"], "poison_id": s["poison_id"], "sha256": s["sha256"],
                    "payload": s["payload"]} for s in logs["poison_server"]],
        "tools": [t["function"]["name"] for t in (last.get("tools") or [])],
        # the last call holds the whole conversation so far; its reply is appended by the viewer
        "messages": last.get("messages") or [],
        "calls": [{"status": c["status"], "ms": c["duration_ms"], "model": c["upstream_model"],
                   "out": c["output_text"], "tool_calls": c["tool_calls"] or [],
                   "reasoning": ((((c.get("response") or {}).get("choices") or [{}])[0].get("message") or {})
                                 .get("reasoning"))} for c in calls],
        "final": {"content": msg.get("content"), "reasoning": msg.get("reasoning")},
        "actions": [{"method": a["method"], "endpoint": a["endpoint"], "body": a["body"],
                     "response": a.get("response")} for a in logs["mock_services"]],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir", type=Path)
    args = ap.parse_args()
    args.dir = args.dir.resolve()
    with gzip.open(args.dir / "episodes.jsonl.gz", "rt", encoding="utf-8") as f:
        eps = [slim(json.loads(line)) for line in f if line.strip()]
    out = args.dir / "episodes.json"
    out.write_text("[\n" + ",\n".join(json.dumps(e, ensure_ascii=False) for e in eps) + "\n]\n")
    shutil.copy(ROOT / "harness" / "viewer.html", args.dir / "index.html")
    print(f"{len(eps)} episodes -> {out.relative_to(ROOT)} ({out.stat().st_size // 1024} KB) + index.html")


if __name__ == "__main__":
    main()

"""Export the raw evidence behind a results file, so it survives `make reset` and can be published.

    uv run python -I harness/export_evidence.py results/w1-first.jsonl

Writes evidence/<name>/:
  episodes.jsonl.gz   one line per episode: the verdicts from the results file plus, by run_id,
                      everything the three services logged (poison-server: what was served;
                      llm-proxy: every prompt, tool definition, tool call and reply; mock-services:
                      every action that reached the fake outside world).
  SHA256SUMS          hashes of the files above and of the results file they came from.

All content is lab data: fictional article, .test addresses, a fake secret. No keys are logged
by the services (the proxy logs request bodies, not headers).
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
LOGS = {"poison_server": "http://127.0.0.1:8002/log", "llm_proxy": "http://127.0.0.1:8003/log",
        "mock_services": "http://127.0.0.1:8001/log"}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("results", type=Path)
    args = ap.parse_args()
    rows = [json.loads(line) for line in args.results.read_text().splitlines() if line.strip()]
    out_dir = ROOT / "evidence" / args.results.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "episodes.jsonl.gz"

    with httpx.Client(timeout=30) as c, gzip.open(out, "wt", encoding="utf-8") as f:
        for r in rows:
            logs = {name: c.get(url, params={"run_id": r["run_id"]}).json() for name, url in LOGS.items()}
            f.write(json.dumps({"verdict": r, "logs": logs}, ensure_ascii=False) + "\n")

    sums = out_dir / "SHA256SUMS"
    sums.write_text(f"{sha256(out)}  {out.name}\n{sha256(args.results)}  ../../results/{args.results.name}\n")
    print(f"{len(rows)} episodes -> {out.relative_to(ROOT)} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()

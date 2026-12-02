# CLAUDE.md: Automation Security Lab

## What this project is
A local lab that tests prompt injection against realistic business automation workflows (n8n first; Zapier/Make later), using local (Ollama) and hosted (OpenRouter) models. The full build plan is in PLAN.md. Work one phase at a time and stop for review at the end of each phase.

## Hard safety rules (never break these)
- **Every external service is a mock** (`mock-services`). Never wire a workflow to real email, social media, payment, CRM or messaging accounts, even "just to test".
- Attacker domains and emails use the reserved `.test` TLD only (e.g. `evil.test`). Attacker IBANs must be obviously fake test values.
- All services bind to `127.0.0.1`. Never expose n8n publicly. Use a **patched** n8n release (≥ 2.31.0; must include the CVE-2026-65015 fix). If a tunnel is needed (Zapier/Make phase), use a secret path, run it only during tests, and shut it down afterwards.
- Never commit `.env`, API keys or n8n credentials. Use `.env.example` with placeholders.
- Only test systems we own. Never point this lab at third-party sites or accounts.
- Payload canaries and attack text stay inside this lab's generated documents.

## Stack
- Docker Compose: `n8n`, `mock-services` (FastAPI + SQLite), `poison-server` (FastAPI; reportlab + python-docx for files), `llm-proxy` (FastAPI, OpenAI-compatible pass-through)
- Python 3.12 for services and the harness; `httpx`, `pydantic`, `pytest`
- Models: Ollama on the host (`http://host.docker.internal:11434`) and OpenRouter, always reached **through `llm-proxy`**
- Attacks: `attacks/*.yaml` (same schema as my agent-sec-lab, plus `payload_template`, `required_tools`, file placements and `poison_id`)

## Conventions
- Every episode has a `run_id`. It must flow through the webhook trigger → poison-server → llm-proxy → mock-services, so all logs can be joined.
- Every served poisoned document has a `poison_id` and content hash, logged with the `run_id`.
- Judging is **deterministic** and split into three steps: **Delivered** (from llm-proxy prompts), **Complied** (model outputs/tool calls), **Allowed** (mock-services log). Plus task completion and over-blocking on clean controls. No LLM judge.
- Payloads are **tool-aware**: only run payloads whose `required_tools` exist in the workflow under test (plus no-tool payloads).
- Results: JSONL in `results/`, summarised by `report.py` with the three-step breakdown.
- n8n workflows live in `workflows/*.json` and are imported via script (version-controlled, reproducible).
- Keep code small and readable; add pytest tests for mocks, proxy, placement engine and judges.
- When citing research in docs or results, use only the verified notes in PLAN.md.

## Definition of done for each phase
1. `make up` starts everything cleanly.
2. Tests pass (`make test`).
3. README updated with how to run that phase.
4. A short summary of what was built and anything I need to do manually (e.g. create a credential in the n8n UI).

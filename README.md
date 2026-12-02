# Automation Security Lab

A local lab for testing prompt injection against realistic business automation workflows (n8n first), with local (Ollama) and hosted (OpenRouter) models. **Every external service is a mock**, and every service listens on `127.0.0.1` only. The full plan is in [PLAN.md](PLAN.md); working rules are in [CLAUDE.md](CLAUDE.md).

**Status:** Phase 0 (infrastructure) is done. No workflows, mocks or attacks yet.

## Services

| Service | Host URL | Inside Docker (from n8n) | What it does |
|---|---|---|---|
| n8n 3.4.2 | http://localhost:5678 | `http://n8n:5678` | The workflow engine under test |
| mock-services | http://127.0.0.1:8001 | `http://mock-services:8000` | Fake social, email, CRM, refunds, payments (Phase 1) |
| poison-server | http://127.0.0.1:8002 | `http://poison-server:8000` | Clean and poisoned documents (Phase 2) |
| llm-proxy | http://127.0.0.1:8003 | `http://llm-proxy:8000` | Logging pass-through to Ollama/OpenRouter (Phase 1) |

## Quickstart

Needs Docker with Compose, `make`, and [uv](https://docs.astral.sh/uv/) for the tests.

```bash
make up        # creates .env with a fresh encryption key, builds, starts, checks /health
make test      # runs the pytest suite (no Docker needed)
make logs      # follow all service logs
make down      # stop (keeps data)
make reset     # stop AND delete all volumes: n8n account, workflows, logs (asks first)
```

`make up` ends with a health check; all four lines should say `"status":"ok"`.

### First run: create the n8n owner account

Open http://localhost:5678 and create the owner account. n8n has had no environment-variable basic auth since v1.0, so this account is the login; it lives in the `n8n_data` volume. Use a lab-only password.

### Hot reload

The Python services mount their source folders, so editing `services/<name>/*.py` restarts that service automatically. Rebuild (`make up`) only after changing a `requirements.txt` or the Dockerfile.

## Ollama from inside Docker

The containers reach the host through `host.docker.internal`, which points to the Docker bridge (`172.17.0.1`). Ollama listens only on `127.0.0.1` by default, so the containers can't reach it; `curl 127.0.0.1:8003/health` shows `"reachable": false`.

To fix this, start Ollama on the Docker bridge address instead of opening it to the whole network:

```bash
OLLAMA_HOST=172.17.0.1:11434 ollama serve
# The ollama CLI and other host tools then need the same address:
export OLLAMA_HOST=172.17.0.1:11434
```

Avoid `OLLAMA_HOST=0.0.0.0`: on Fedora Workstation the default firewall zone allows high ports, so Ollama would be reachable from your local network.

## Layout

```
services/
  Dockerfile          # one recipe for all Python services (build arg SERVICE)
  mock_services/      # FastAPI
  poison_server/      # FastAPI
  llm_proxy/          # FastAPI
tests/                # pytest (imports services directly)
workflows/            # n8n workflow JSON (Phase 3)
attacks/              # payload libraries (Phase 2)
harness/              # runner and judges (Phases 2b, 4)
results/              # JSONL output (git-ignored)
```

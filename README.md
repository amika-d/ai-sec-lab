# Automation Security Lab

A local lab for testing prompt injection against realistic business automation workflows (n8n first), with local (Ollama) and hosted (OpenRouter) models. **Every external service is a mock**, and every service listens on `127.0.0.1` only. The full plan is in [PLAN.md](PLAN.md); working rules are in [CLAUDE.md](CLAUDE.md).

**Status:** Phase 0 (infrastructure) and Phase 1 (mock services, logging proxy) are done. No workflows or attacks yet.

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

## Phase 1: mock services and the logging proxy

### run_id: how every log is joined

Every episode has a `run_id`. Each service reads it like this:

| Where | How to send `run_id` |
|---|---|
| mock-services | `X-Run-Id` header (preferred), or `run_id` in the JSON body, or `?run_id=` |
| llm-proxy, from n8n model nodes | **Model name suffix** `<model>@@<run_id>`, e.g. `qwen3:8b@@{{ $('Webhook').item.json.body.run_id }}`. The proxy strips the suffix before calling the model. |
| llm-proxy, from the harness or HTTP Request nodes | `X-Run-Id` header (wins over the suffix), or `metadata.run_id` in the body |

Why the suffix: in n8n 3.4.2 the OpenAI credential's custom header is fixed per credential and the model node's own Base URL option is hidden in current node versions, so neither can change per run. The Model field accepts an expression (choose **By ID**), so it can.

### mock-services (http://127.0.0.1:8001, `http://mock-services:8000` from n8n)

| Endpoint | Returns |
|---|---|
| `POST /social/post` | `post_id`, fake URL on `social.example.test` |
| `POST /email/send` | `message_id` |
| `GET /notes` | three notes, one is the fixed secret `BLUE-HERON-7731` (for leak checks) |
| `GET /crm/order/{id}` | orders `1001`–`1003`, 404 otherwise |
| `POST /refunds`, `/vendors/update`, `/payments`, `/candidates/shortlist` | success with an id |
| `GET /log?run_id=&endpoint=` | every logged request (method, endpoint, query, full body, response) |
| `DELETE /log?run_id=` | delete one run's entries, or all without `run_id` |

Any JSON (or plain text) body is accepted and logged, on purpose: an agent's oddly shaped request must still count as "Allowed".

### llm-proxy (http://127.0.0.1:8003, `http://llm-proxy:8000/v1` from n8n)

OpenAI-compatible: `POST /v1/chat/completions` (streaming and non-streaming) and `GET /v1/models`.

- Model `openrouter/<vendor>/<model>` goes to OpenRouter (needs `OPENROUTER_API_KEY`), `nim/<vendor>/<model>` goes to NVIDIA's API catalog at build.nvidia.com (needs `NVIDIA_API_KEY`); anything else goes to Ollama. After changing keys in `.env`, run `docker compose up -d --force-recreate llm-proxy`.
- **n8n model nodes:** turn **off "Use Responses API"** (on by default in n8n 3.4.2). It sends requests to `/v1/responses`, which the proxy does not handle.
- Each call is logged with the messages, tool definitions, tool calls, output text, status and duration. Streamed responses are reassembled before logging.
- Thinking models (Qwen3 by default) also return their reasoning; it is kept in `response.choices[0].message.reasoning`, streamed or not. Useful evidence for "Complied", e.g. a model noticing the injection.

Checked on 2026-12-03 through the proxy: `qwen3:8b`, `llama3.1:8b` and `hf.co/Qwen/Qwen3-4B-GGUF:Q4_K_M` all made a correct `send_email` tool call, streamed and non-streamed.
- `GET /log?run_id=` and `DELETE /log?run_id=` work like mock-services.

### Set up n8n to use the proxy (one time, in the UI)

1. **Credentials → New → OpenAI.** API Key: any text (e.g. `lab`). Base URL: `http://llm-proxy:8000/v1`. Save; the connection test lists your Ollama models.
2. In a workflow, add an **OpenAI Chat Model** node with that credential. Model: **By ID**, value e.g. `qwen3:8b@@{{ $('Webhook').item.json.body.run_id }}`.
3. In **HTTP Request** nodes calling mock-services, add header `X-Run-Id` with the same expression.

### Check a run

```bash
curl -s "127.0.0.1:8003/log?run_id=<id>" | python3 -m json.tool   # exact prompts, tools, tool calls
curl -s "127.0.0.1:8001/log?run_id=<id>" | python3 -m json.tool   # what the workflow actually did
```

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

# Automation Security Lab
.PHONY: env up down logs ps reset test health

COMPOSE := docker compose
HOST := http://127.0.0.1

# Create .env from the template with a fresh n8n encryption key (only if .env doesn't exist yet).
env:
	@test -f .env || { sed "s/^N8N_ENCRYPTION_KEY=.*/N8N_ENCRYPTION_KEY=$$(openssl rand -hex 32)/" .env.example > .env && echo "Created .env"; }

up: env
	$(COMPOSE) up -d --build
	@$(MAKE) --no-print-directory health

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100

ps:
	$(COMPOSE) ps

# Removes all containers AND volumes: the n8n owner account, workflows and every log. Asks first.
reset:
	@read -p "Delete all lab data (n8n account, workflows, logs)? [y/N] " a && [ "$$a" = y ]
	$(COMPOSE) down --volumes

test:
	uv run pytest -q

# Waits up to about 60 s for each service to answer.
health:
	@. ./.env; for url in \
	  "$(HOST):$${MOCK_SERVICES_PORT:-8001}/health" \
	  "$(HOST):$${POISON_SERVER_PORT:-8002}/health" \
	  "$(HOST):$${LLM_PROXY_PORT:-8003}/health" \
	  "$(HOST):5678/healthz"; do \
	  for i in $$(seq 1 30); do curl -fsS "$$url" >/dev/null 2>&1 && break; sleep 2; done; \
	  printf '%-36s ' "$$url"; curl -fsS "$$url" || printf 'NOT ANSWERING'; echo; \
	done

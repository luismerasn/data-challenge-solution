# Contrato de ejecución de la prueba (ver readme.md).
# Implementa cada objetivo como quieras (scripts, dbt, Snowflake CLI, docker...), pero respeta sus nombres,
# sus parámetros y su comportamiento: la evaluación los ejecuta tal cual.

SHELL := /bin/bash
-include .env
export

.PHONY: help source deploy run-day backfill stream test api web mcp stop selfcheck load-test

help:
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

source: ## Levanta el sistema origen (localhost:3001) y Kafka (localhost:19092)
	docker compose up -d --build redpanda source-system

deploy: ## Crea o actualiza tus objetos en Snowflake (idempotente)
	python -u -m src.cli deploy

run-day: ## make run-day DATE=YYYY-MM-DD -> integra lo publicado hasta DATE (incluido)
	$(if $(DATE),,$(error Uso: make run-day DATE=YYYY-MM-DD))
	python -u -m src.cli run-day --date $(DATE)

backfill: ## make backfill FROM=YYYY-MM-DD TO=YYYY-MM-DD
	$(if $(FROM),,$(error Uso: make backfill FROM=YYYY-MM-DD TO=YYYY-MM-DD))
	$(if $(TO),,$(error Uso: make backfill FROM=YYYY-MM-DD TO=YYYY-MM-DD))
	python -u -m src.cli backfill --from $(FROM) --to $(TO)

stream: ## Arranca tu procesamiento de eventos en segundo plano y devuelve el control
	docker compose --profile apps up -d --build stream

test: ## Tus tests (unitarios, de datos, de la API...)
	python -m pytest tests/

api: ## Levanta tu API en :5000 en segundo plano y devuelve el control
	docker compose --profile apps up -d --build --wait api

web: ## Levanta tu dashboard en :8080 en segundo plano y devuelve el control
	docker compose --profile apps up -d --build --wait web

mcp: ## (Opcional) Arranca tu servidor MCP en :7000 en segundo plano
	@echo "No implementado (opcional)"; exit 1

stop: ## Para la API, el dashboard, el procesamiento de eventos y el MCP
	docker compose --profile apps rm -f -s -v stream api web
	python -m src.service_manager stop

selfcheck: ## Comprueba que podemos leer tu vista, tu topic y tu API (API=... KAFKA=...)
	@python -c "import importlib.util, subprocess, sys; mods=('snowflake.connector','cryptography','requests','confluent_kafka'); missing=[m for m in mods if importlib.util.find_spec(m) is None]; sys.exit(subprocess.call([sys.executable,'-m','pip','install','-q','-r','selfcheck/requirements.txt']) if missing else 0)"
	python selfcheck/selfcheck.py $(if $(API),--api $(API),) $(if $(KAFKA),--kafka $(KAFKA),)

load-test: ## Lanza el test de carga k6 contra tu API (TARGET_URL=http://host.docker.internal:5000)
	docker compose --profile test run --rm load-test

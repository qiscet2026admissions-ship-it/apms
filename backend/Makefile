PY := .venv/bin/python

.PHONY: setup run test lint check migrate db-init db-start db-stop db-move test-pg eval-live

setup:            ## create venv and install dev dependencies
	python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt

run:              ## development server on http://127.0.0.1:8000
	$(PY) manage.py runserver

migrate:
	$(PY) manage.py migrate

test:
	.venv/bin/pytest

lint:
	.venv/bin/ruff check . && .venv/bin/ruff format --check .

check: lint test  ## everything CI runs
	$(PY) manage.py check
	DJANGO_SECRET_KEY=ci DATABASE_URL=sqlite:///:memory: $(PY) manage.py check --deploy --settings=config.settings.prod --fail-level ERROR

test-pg:          ## the test suite on the local PostgreSQL (make db-start first)
	DATABASE_URL="postgres://apms@$$(pwd | sed 's|/|%2F|g')%2Fvar%2Fpg:5433/apms" .venv/bin/pytest --create-db

db-init:          ## create the project-local PostgreSQL in var/pg (once)
	scripts/devdb.sh init

db-start:         ## start it (no system service; run after a reboot)
	scripts/devdb.sh start

db-stop:
	scripts/devdb.sh stop

db-move:          ## copy var/dev.sqlite3 data into it
	scripts/devdb.sh move-from-sqlite

eval-live:        ## ask the real model every question in the assistant's set; report in var/assistant-eval/
	APMS_EVAL_LIVE=1 .venv/bin/pytest apps/assistant/tests/test_eval.py -m live -s -p no:randomly

ROOT := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
export PATH := $(ROOT).tools/node/bin:$(PATH)
PYTHON ?= python3

.PHONY: help setup setup-backend setup-frontend pretrain backend frontend test typecheck build check

help:
	@printf '%s\n' \
		'make setup       Install backend and frontend dependencies' \
		'make pretrain    Train the local demo model' \
		'make backend     Start the API at http://127.0.0.1:8010' \
		'make frontend    Start the UI at http://127.0.0.1:5173' \
		'make test        Run backend tests with a temporary database' \
		'make typecheck   Check frontend TypeScript' \
		'make build       Type-check and build the frontend' \
		'make check       Run backend tests and frontend build'

setup: setup-backend setup-frontend

setup-backend:
	$(PYTHON) -m venv backend/.venv
	backend/.venv/bin/python -m pip install -r backend/requirements.txt

setup-frontend:
	cd frontend && npm ci

pretrain:
	cd backend && .venv/bin/python -m app.pretrain

backend:
	cd backend && .venv/bin/python -m uvicorn app.main:app $(if $(wildcard backend/.env),--env-file .env,) --host 127.0.0.1 --port 8010

frontend:
	cd frontend && npm run dev

test:
	@tmp_dir=$$(mktemp -d) && trap 'rm -rf "$$tmp_dir"' EXIT && \
		cd backend && CARBONTRACE_DB="$$tmp_dir/test.sqlite" .venv/bin/python -m pytest tests -q

typecheck:
	cd frontend && npm run typecheck

build:
	cd frontend && npm run build

check: test build

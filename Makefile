# Perintah singkat untuk Linux/macOS (Windows: lihat scripts/windows/*.ps1)
.PHONY: help setup dev infra backend worker frontend stop migrate manager users test test-backend test-frontend lint build

help: ## Tampilkan daftar perintah
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-14s %s\n", $$1, $$2}'

setup: ## Setup sekali: dependency, .env, Docker, migrasi, akun Manager
	scripts/linux/setup.sh

dev: ## Jalankan infrastruktur + backend + worker + frontend
	scripts/linux/dev.sh

infra: ## Jalankan PostgreSQL + Redis
	scripts/linux/start-infra.sh

backend: ## Jalankan backend saja
	scripts/linux/start-backend.sh

worker: ## Jalankan worker Celery orkestrasi saja
	scripts/linux/start-worker.sh

frontend: ## Jalankan frontend saja
	scripts/linux/start-frontend.sh

stop: ## Hentikan PostgreSQL + Redis
	scripts/linux/stop.sh

migrate: ## Jalankan migrasi database
	uv run alembic upgrade head

manager: ## Buat akun Manager pertama sendiri (interaktif)
	uv run python -m backend.app.cli setup-manager --interactive

users: ## Tampilkan daftar user
	uv run python -m backend.app.cli list-users

test: ## Semua tes (lint, backend, frontend, build, E2E)
	scripts/linux/run-tests.sh

test-backend: ## Tes backend saja
	uv run pytest

test-frontend: ## Tes frontend saja
	cd apps/web && npm run typecheck && npm test

lint: ## Lint & format check backend
	uv run ruff check . && uv run ruff format --check .

build: ## Build frontend produksi
	cd apps/web && npm run build

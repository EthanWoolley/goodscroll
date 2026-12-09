# GoodScroll developer tasks. Run these from the repo root.
VENV := .venv
BIN  := $(VENV)/bin

.PHONY: install db migrate api api-demo web web-build check test e2e

install:  ## Create the virtualenv and install Python + JavaScript dependencies
	python3 -m venv $(VENV)
	$(BIN)/pip install -r requirements-dev.txt
	cd app && npm install

db:  ## Start PostgreSQL in Docker, reusing the container if it already exists
	docker start scrollapp-db 2>/dev/null || docker run --name scrollapp-db \
	  -e POSTGRES_PASSWORD=password \
	  -e POSTGRES_DB=scrollapp \
	  -p 5432:5432 \
	  -d postgres:16

migrate:  ## Apply database migrations
	$(BIN)/alembic upgrade head

api:  ## Run the API on http://localhost:8000
	$(BIN)/uvicorn backend.main:app --reload

api-demo:  ## Run the API with canned AI answers (no Anthropic calls, any key works)
	GOODSCROLL_FAKE_LLM=1 $(BIN)/uvicorn backend.main:app --reload

web:  ## Run the Expo app in the browser
	cd app && npm run web

web-build:  ## Export the static web build to app/dist
	cd app && npx expo export --platform web --output-dir dist

check:  ## Lint Python and typecheck TypeScript
	$(BIN)/ruff check .
	cd app && npm run typecheck

test:  ## Backend tests (needs PostgreSQL and a scrollapp_test database)
	$(BIN)/pytest

e2e:  ## Walk the web build with Playwright. Start `make api-demo` first; see e2e/README.md
	cd app && npx expo export --platform web --output-dir dist
	node e2e/serve.mjs app/dist 8081 & SERVER=$$!; \
	  node e2e/run.mjs http://127.0.0.1:8081 http://127.0.0.1:8000; STATUS=$$?; \
	  kill $$SERVER; exit $$STATUS

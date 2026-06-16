# CodeBuddy2API — Agent Guide

## Project Overview

FastAPI proxy service that wraps CodeBuddy's official API into an OpenAI-compatible interface (`/v1/chat/completions`). Includes a Web admin UI, OAuth2-based credential auto-acquisition, and hot-reloadable config.

## Run / Dev

```bash
# Install (uses uv, not pip directly)
uv sync --extra dev

# Run dev server (Hypercorn ASGI)
python web.py

# Run via Docker
docker compose up --build
```

Entry point is `web.py`. It creates the FastAPI app and runs `hypercorn` in-process. There is no separate dev/watch mode — just restart.

## Verify (run after every change)

```bash
ruff check .          # lint
mypy .                # type check (mypy)
pyright               # type check (pyright)
pytest                # tests
```

## Config

- Multi-layered: in-memory hot-settings > `config/config.json` > `.env` > hardcoded defaults
- `CODEBUDDY_PASSWORD` is **required** — service returns 500 if unset
- Default API endpoint is `codebuddy.cn` (not `.ai` as README suggests — code wins)
- Credentials stored as JSON files in `.codebuddy_creds/`; token manager auto-rotates them
- Settings changes via Web UI persist to `config/config.json` and hot-reload without restart

## Architecture

```
web.py              → FastAPI app, lifespan, mounts all routers
config.py           → Config loading/hot-reload/save (singleton module, auto-loads on import)
src/
  auth.py           → Bearer token auth (password == CODEBUDDY_PASSWORD)
  models.py         → Pydantic request/response models
  codebuddy_router.py    → Core /v1/chat/completions + /v1/models + /v1/credentials
  codebuddy_api_client.py → HTTP client to CodeBuddy backend (httpx, async)
  codebuddy_token_manager.py → Credential loading, rotation, state persistence
  codebuddy_auth_router.py → OAuth2 PKCE flow for auto-acquiring CodeBuddy tokens
  keyword_replacer.py    → Replaces competitor names in responses (Claude→CodeBuddy etc.)
  frontend_router.py     → Serves frontend/admin.html
  settings_router.py     → GET/POST /api/settings, /api/stats
  usage_stats_manager.py → Singleton, in-memory thread-safe counters
frontend/admin.html      → Single-file Web UI
```

## Key Gotchas

- **No requirements.txt** — deps are in `pyproject.toml` + `uv.lock`. Use `uv sync`, not `pip install -r requirements.txt`
- **No test suite currently** — pytest is installed but no test files exist yet
- **No linter/formatter config** — no ruff config, pre-commit hooks, or pyproject.toml tool sections yet
- **No .gitignore** — `.codebuddy_creds/`, `config/`, `.venv/`, `__pycache__/` are not excluded from git
- `config.py` imports `dotenv` at module load; `python-dotenv` must be installed before any module that reads config
- Router modules use **lazy imports** from `config` (e.g. `from config import get_available_models` inside functions) to avoid circular-import issues at startup — follow this pattern when adding new config-dependent code
- `codebuddy_router.py` is 845 lines and handles both streaming and non-streaming proxy logic; the `lifecycle_manager` it exports manages the httpx client pool lifecycle
- CodeBuddy's API is stream-only; non-stream requests are assembled by buffering SSE chunks in `codebuddy_router.py`
- `keyword_replacer.py` mutates responses to swap competitor names — be aware when debugging response content issues

## Docker

- Dockerfile uses `hypercorn web:app` as CMD; `entrypoint.sh` fixes volume ownership then drops to non-root `appuser` via `gosu`
- Volume mounts: `./config:/app/config` and `./codebuddy_creds:/app/.codebuddy_creds`
- `config/config.json` must exist as a file (even empty `{}`) before Docker first run, otherwise the mount creates a directory instead

## API Routes

| Route | Auth | Purpose |
|---|---|---|
| `POST /codebuddy/v1/chat/completions` | Bearer (password) | Core chat proxy |
| `GET /codebuddy/v1/models` | None | List configured models |
| `GET /codebuddy/v1/credentials` | Bearer | List loaded credentials |
| `POST /codebuddy/v1/credentials/delete` | Bearer | Delete credential by index |
| `GET /codebuddy/auth/start` | None | Begin OAuth2 flow |
| `GET /codebuddy/auth/poll` | None | Poll auth status |
| `GET /api/settings` | Bearer | Read config |
| `POST /api/settings` | Bearer | Update + persist + hot-reload config |
| `GET /api/stats` | Bearer | Usage counters |
| `GET /health` | None | Health check |
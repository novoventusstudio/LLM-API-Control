# LLM API Control & Failover Gateway

A lightweight, production-minded LLM API gateway built with **FastAPI** and the **OpenAI Python SDK (v1.x+)**. Provides OpenAI-compatible chat completion endpoints with automatic sequential failover across multiple providers, per-model priority ordering, and a zero-build HTML control console.

## Key Features

- **OpenAI-compatible endpoints**: `GET /v1/models`, `POST /v1/chat/completions` (JSON + SSE streaming), `GET /health`
- **Per-model priority ordering**: Each model has its own ordered provider list; dragging priorities for Model A does not affect Model B
- **Automatic sequential failover**: Iterates providers from lowest to highest priority; on connection, auth, rate-limit, or quota errors, falls back to the next provider
- **Atomic JSON persistence**: `models.json` and `server_config.json` are written atomically (temp file + `os.replace`) with locking
- **Zero-build HTML console**: Single-file `static/index.html` served directly by FastAPI — no Node.js, npm, or build step required
- **Client connection pooling**: `AsyncOpenAI` clients cached by `(api_key, base_url)`; all clients closed gracefully on shutdown
- **Server runtime config**: `port` and `localhost_only` persisted in `server_config.json`, overridable via CLI flags on `run.py`

## Project Structure

```
free_model/
├── app/
│   ├── __init__.py
│   ├── config_manager.py    # models.json loading, validation, atomic persistence, priority reconciliation
│   ├── main.py              # FastAPI app, all REST routes, lifespan, exception handlers
│   ├── router.py            # Model resolution, per-model priority failover, AsyncOpenAI client caching
│   └── server_config.py     # server_config.json loading, validation, atomic persistence
├── static/
│   └── index.html           # Zero-build control console (Providers CRUD, Priorities drag-drop, Playground)
├── tests/
│   ├── check_models.py      # Model availability verification
│   ├── e2e_crud.py          # CRUD + priority mutation end-to-end test
│   ├── e2e_final.py         # Final end-to-end verification
│   ├── verify_autorefresh.py# UI auto-refresh verification
│   ├── verify_priorities_filter.py  # Stale model exclusion from Priorities UI
│   ├── verify_pruning.py    # Orphaned model key pruning verification
│   ├── verify_read_purity.py # Read endpoints do not trigger disk writes
│   └── verify_refresh.py    # HTML string verification (refresh calls, listener counts)
├── models.example.json      # Sanitized template — copy to models.json and fill in real keys
├── run.py                   # Entry point (uvicorn launcher with CLI overrides)
├── requirements.txt         # Pinned dependencies
└── .gitignore               # Ignores venv/, models.json, server_config.json, etc.
```

> **Security**: `models.json` and `server_config.json` are gitignored. Never commit real API keys. Copy `models.example.json` to `models.json` and fill in your credentials before running.

## Installation

### Prerequisites

- Python 3.9+
- `pip` (bundled with Python)

### Setup

```bash
# Clone the repository
git clone <your-repo-url>
cd free_model

# Create and activate a virtual environment
python -m venv venv

# Windows (PowerShell):
venv\Scripts\Activate.ps1

# Unix/macOS:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

## Configuration

### 1. Configure Providers (`models.json`)

Copy the example template and fill in your real credentials:

```bash
cp models.example.json models.json
```

Edit `models.json` with your actual provider details:

```json
[
  {
    "id": 1,
    "name": "gemini-primary",
    "api_key": "sk-your-real-api-key",
    "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "models": ["gemini-3.1-flash-lite", "deepseek-4.1-flash"]
  },
  {
    "id": 2,
    "name": "deepseek-backup",
    "api_key": "sk-your-second-key",
    "base_url": "https://api.deepseek.com/v1",
    "models": ["deepseek-4.1-flash"]
  }
]
```

- `id` must be a unique positive integer (lower = higher priority)
- `api_key` is stored in plaintext in `models.json` — this file is gitignored
- `models` is a list of model name strings hosted by that provider
- If `models.json` is missing, it is auto-created with default placeholder values

### 2. Server Runtime Settings (`server_config.json`)

`server_config.json` controls the bind host and port. It is auto-created with defaults (`port: 8000`, `localhost_only: true`) on first startup if missing.

You can view and update it via the API:

```bash
# View current settings
curl http://localhost:8000/api/server-config

# Update port and bind address (server restart required to apply)
curl -X PUT http://localhost:8000/api/server-config \
  -H "Content-Type: application/json" \
  -d '{"port": 8080, "localhost_only": false}'
```

- `localhost_only: true` → binds to `127.0.0.1` (localhost only)
- `localhost_only: false` → binds to `0.0.0.0` (all interfaces)
- Changes require a server restart to take effect on the socket binding

## Startup

### Using the entry point (recommended)

```bash
python run.py
```

CLI overrides:

```bash
# Override port
python run.py --port 8080

# Override host
python run.py --host 0.0.0.0

# Force localhost-only binding
python run.py --localhost-only

# Force binding to all interfaces
python run.py --no-localhost-only
```

### Using uvicorn directly

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open the control console at **http://127.0.0.1:8000/**.

## API Reference

### OpenAI-Compatible Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `GET /` | — | Serves the HTML control console (`static/index.html`) |
| `GET /v1/models` | — | Lists all available models (deduplicated, OpenAI List Models schema) |
| `POST /v1/chat/completions` | — | Chat completions with sequential failover; supports `stream: true` for SSE |
| `GET /health` | — | Gateway status, provider count, model count |

### Configuration & Management Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `GET /api/config` | — | Returns providers (masked keys) and per-model priority orders |
| `POST /api/providers` | — | Create a new provider entry |
| `PUT /api/providers/{id}` | — | Update an existing provider |
| `DELETE /api/providers/{id}` | — | Delete a provider (prunes from all priority lists) |
| `PUT /api/model-priorities/{model}` | — | Set custom provider priority order for a specific model |
| `GET /api/server-config` | — | Returns port, localhost_only, resolved host |
| `PUT /api/server-config` | — | Update server runtime settings (restart required) |
| `POST /api/reload` | — | Hot-reload `models.json` without restarting FastAPI |

### Streaming (`stream: true`)

When `stream: true` is set in the request body, the endpoint returns `text/event-stream` with SSE-formatted chunks and a final `data: [DONE]` message. The `X-Provider-Id` header indicates which provider served the stream.

## Control Console (`static/index.html`)

The zero-build console is served at `http://127.0.0.1:8000/` and includes three tabs:

1. **Providers** — Add, edit, and delete providers with masked API key display
2. **Priorities** — Per-model drag-and-drop priority matrix; save order per model independently
3. **Playground** — Quick chat test with model selector, temperature, max tokens, and provider attribution

## Verification Scripts

Run these against a live server to validate behavior:

```bash
# Auto-initialization, CRUD, priority pruning
python tests/e2e_final.py

# Create/update/delete providers and verify priorities
python tests/e2e_crud.py

# Verify read endpoints don't trigger disk writes
python tests/verify_read_purity.py

# Verify stale models are excluded from Priorities UI
python tests/verify_priorities_filter.py

# Verify model availability across providers
python tests/check_models.py
```

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.

## Security Notes

- `models.json` contains plaintext API keys — never commit it to version control (gitignored)
- `server_config.json` contains runtime binding settings — gitignored by default
- There is no authentication or authorization on management endpoints (`POST /api/providers`, `PUT /api/providers/{id}`, etc.). Deploy behind a reverse proxy or internal network if exposing beyond localhost.

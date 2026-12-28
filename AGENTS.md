# AGENTS.md

Guidelines for AI coding agents working on **GitHub MCP Server v3**.

## Project Overview

- **Stack:** Python 3.11+, FastAPI, FastMCP (`streamable-http` transport), SQLAlchemy, SQLite (dev) / PostgreSQL (prod).
- **Entry point:** `app.main:api` (run locally via `python -m app.main` or `uvicorn app.main:api --reload`).
- **Auth:** OAuth 2.1 Authorization Code Flow with PKCE (`S256`), Dynamic Client Registration (`/register`), encrypted per-user GitHub access tokens, JWT browser sessions, and optional personal/shared API keys.
- **Deployment:** Render (`render.yaml` Blueprint), health check at `GET /health`.

## Key Commands

```bash
# Install dependencies
pip install -r requirements.txt
pip install pytest httpx

# Run locally
python -m app.main

# Run smoke tests (always invoke via python -m)
python -m pytest tests/test_smoke.py -v
```

## Architecture & Important Files

- `app/main.py` — FastAPI app, `mcp_key_middleware`, OAuth endpoints (`/authorize`, `/token`, `/register`), `/health`, `/mcp-info`, `/tools`, and MCP mount at `/mcp`.
- `app/config.py` — Pydantic settings (`mcp_server_version = "3.0.0"`, `agentforce_no_auth`, DB & OAuth config).
- `app/auth.py` — GitHub OAuth login flow and `verify_mcp_request()`.
- `app/tools.py` — All 27 registered FastMCP GitHub tools.
- `app/database.py` — Database models and token/client persistence helpers.
- `app/user_context.py` — Request-scoped contextvar (`set_current_login` / `clear_current_login`).
- `tests/test_smoke.py` — CI smoke tests verifying `/health`, `/mcp-info`, and `401` on unauthenticated `/mcp`.
- `.github/workflows/ci.yml` — GitHub Actions CI triggered on `master`.

## Conventions & Rules

1. **Preserve Auth Isolation:** Never bypass `mcp_key_middleware` or hardcode `auth_required: False`. Keep `AGENTFORCE_NO_AUTH=False` in production and tests.
2. **Version Sync:** Keep `settings.mcp_server_version` in `app/config.py` synced with `README.md` and `tests/test_smoke.py` (`3.0.0`).
3. **Database Compatibility:** Ensure queries and models work on both SQLite (local/CI) and PostgreSQL (production).
4. **Tool Additions:** When adding or removing an MCP tool in `app/tools.py`, update the **Available MCP Tools** table in `README.md`.
5. **Secrets:** Never commit `.env`, API keys, tokens, or `*.db` files. Update `.env.example` when introducing new environment variables.
6. **Before Finishing:** Run `python -m pytest tests/test_smoke.py -v` and confirm all checks pass.

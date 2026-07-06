"""
main.py — Application entry point.

Fixes applied:
- Problem 1: the two identically-named `mcp_auth_middleware` functions are
  renamed (`jwt_context_middleware` and `mcp_key_middleware`) so the second
  no longer silently overwrites the first.
- Problem 2: mcp_key_middleware now accepts JWT sessions, personal API keys,
  AND the shared MCP_API_KEY, instead of only the shared key (which rejected
  every JWT request).
"""

from __future__ import annotations

import sys
import time
import uvicorn
from fastapi import FastAPI, HTTPException, Request,Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from loguru import logger

from app.config import get_settings
from app.auth import router as auth_router, verify_mcp_request
from app.tools import mcp
from app.user_context import set_current_login, clear_current_login
from app.oauth_discovery import router as oauth_discovery_router
import base64
import hashlib
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlencode
from pydantic import BaseModel
from typing import List, Optional

from fastapi import Form
from fastapi.responses import RedirectResponse

from app.database import (
    get_db,
    save_oauth_request,
    consume_oauth_code,
    save_oauth_access_token,
    save_oauth_client,
    get_oauth_client,
)

from app.database import create_tables

create_tables()

settings = get_settings()

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logger.remove()
logger.add(
    sys.stdout,
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {message}",
    level="DEBUG" if settings.app_env == "development" else "INFO",
)

# ---------------------------------------------------------------------------
# Rate limiter
# ---------------------------------------------------------------------------

limiter = Limiter(key_func=get_remote_address)

# ---------------------------------------------------------------------------
# MCP APP FIRST (IMPORTANT — lifespan must be wired into FastAPI below)
# ---------------------------------------------------------------------------

mcp_app = mcp.http_app(path="/", transport="streamable-http")

# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

api = FastAPI(
    title="GitHub MCP Server",
    description="""
## GitHub MCP Server v2

A production-ready MCP server exposing GitHub operations as AI-callable tools.

### Connecting Claude
1. Authenticate via `/auth/login` (GitHub OAuth), or
2. Generate a personal API key via `POST /auth/api-keys` and use it directly
3. Use MCP endpoint: `<your-domain>/mcp`
4. Pass `Authorization: Bearer <session-token-or-api-key>`
    """,
    version=settings.mcp_server_version,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=mcp_app.lifespan,  # required for MCP 1.27+
)

# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

api.state.limiter = limiter
api.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------

api.add_middleware(
    CORSMiddleware,
    allow_origins=settings.get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Request logging
# ---------------------------------------------------------------------------

@api.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    elapsed = round((time.time() - start) * 1000, 1)
    logger.info(
        f"{request.method} {request.url.path} -> {response.status_code} ({elapsed}ms)"
    )
    return response


# ---------------------------------------------------------------------------
# MCP authentication + user-context middleware  (Problem 1 + Problem 2 fix)
#
# Single middleware, single pass, no duplicate function names. Resolves the
# login from JWT session OR personal API key OR shared MCP_API_KEY, then sets
# the request-scoped contextvar so tools can call resolve_token() without an
# explicit `login` argument: API_KEY -> GitHub Login -> tool execution.
# ---------------------------------------------------------------------------

@api.middleware("http")
async def mcp_key_middleware(request: Request, call_next):
    if request.url.path == "/mcp" or request.url.path.startswith("/mcp/"):

        auth_header = request.headers.get("Authorization")

        print(
            f"MCP AUTH HEADER: {auth_header}",
            flush=True,
        )

        # Agentforce No Authentication mode
        # Only enabled when AGENTFORCE_NO_AUTH=true and GITHUB_TOKEN exists.
        # Claude/ChatGPT requests with Authorization headers still use normal auth.
        if (
            not auth_header
            and getattr(settings, "agentforce_no_auth", False)
            and settings.github_token
        ):
            print(
                "MCP AGENTFORCE NO-AUTH MODE: using server GITHUB_TOKEN",
                flush=True,
            )

            set_current_login(None)

            try:
                response = await call_next(request)
            finally:
                clear_current_login()

            return response

        try:
            login = verify_mcp_request(request)
        except Exception as exc:
            status = getattr(exc, "status_code", 401)
            detail = getattr(exc, "detail", str(exc))

            print(f"MCP AUTH FAILED: {detail}", flush=True)

            headers = {}

            if status == 401:
                headers["WWW-Authenticate"] = (
                    'Bearer resource_metadata="https://github-mcp-server-2.onrender.com/.well-known/oauth-protected-resource"'
                )

            return JSONResponse(
                status_code=status,
                content={"detail": detail},
                headers=headers,
            )

        print(f"MCP LOGIN: {login}", flush=True)

        set_current_login(login)

        try:
            response = await call_next(request)
        finally:
            clear_current_login()

        return response

    return await call_next(request)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

api.include_router(auth_router)
api.include_router(oauth_discovery_router)

# ---------------------------------------------------------------------------
# Mount MCP
# ---------------------------------------------------------------------------

api.mount("/mcp", mcp_app)

# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

@api.on_event("startup")
def on_startup():
    try:
        print("######## STARTUP EXECUTED ########")
        create_tables()
        logger.info("DATABASE TABLES CREATED")
    except Exception as e:
        logger.exception(f"DATABASE ERROR: {e}")
        raise

    db_type = (
        "PostgreSQL"
        if settings.database_url.startswith("postgres")
        else "SQLite"
    )

    logger.info(
        f"GitHub MCP Server v{settings.mcp_server_version} — {db_type}"
    )

# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

from fastapi import Response

@api.api_route("/", methods=["GET", "HEAD"])
@limiter.limit("60/minute")
def root(request: Request):
    if request.method == "HEAD":
        return Response(status_code=200)

    return {
        "service": settings.mcp_server_name,
        "version": settings.mcp_server_version,
        "status": "running",
        "docs": "/docs",
        "mcp_endpoint": "/mcp",
        "auth": "/auth/login",
    }

@api.get("/health")
def health():
    return {"status": "ok", "version": settings.mcp_server_version}
    

@api.get("/mcp-info")
def mcp_info():
    return {
        "name": settings.mcp_server_name,
        "version": settings.mcp_server_version,
        "transport": "streamable-http",
        "endpoint": "/mcp",
        "auth_required": False,
        "auth_methods": [
            "none_for_agentforce_with_server_github_token",
            "oauth_bearer_token",
            "jwt_session",
            "personal_api_key",
            "shared_mcp_api_key",
        ],
    }

@api.get("/tools", tags=["mcp"])
async def list_tools():
    """List all registered MCP tools."""
    try:
        registered_tools = await mcp.list_tools()
        tools = [getattr(t, "name", str(t)) for t in registered_tools]
        return {"count": len(tools), "tools": tools}
    except Exception as e:
        return {"error": str(e)}



# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------

def run_mcp_stdio():
    mcp.run()


def run_http():
    uvicorn.run(
        "app.main:api",
        host="0.0.0.0",
        port=settings.app_port,
        reload=(settings.app_env == "development"),
    )

@api.get("/authorize")
def authorize(
    client_id: str,
    redirect_uri: str,
    response_type: str,
    state: str,
    code_challenge: str,
    code_challenge_method: str = "S256",
):
    if response_type != "code":
        raise HTTPException(status_code=400, detail="Only authorization_code is supported")

    if code_challenge_method != "S256":
        raise HTTPException(status_code=400, detail="Only S256 PKCE is supported")

    request_id = secrets.token_urlsafe(32)

    with get_db() as db:
        save_oauth_request(
            db=db,
            request_id=request_id,
            client_id=client_id,
            redirect_uri=redirect_uri,
            state=state,
            code_challenge=code_challenge,
            method=code_challenge_method,
        )

    return RedirectResponse(url=f"/auth/login?{urlencode({'oauth_request': request_id})}")

def verify_pkce(code_verifier: str, code_challenge: str) -> bool:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    calculated = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return calculated == code_challenge


def get_basic_auth_client_credentials(request: Request):
    auth = request.headers.get("Authorization", "")

    if not auth.startswith("Basic "):
        return None, None

    encoded = auth.replace("Basic ", "").strip()

    try:
        decoded = base64.b64decode(encoded).decode("utf-8")
        client_id, client_secret = decoded.split(":", 1)
        return client_id, client_secret
    except Exception:
        return None, None

@api.post("/token")
def token(
    request: Request,
    grant_type: Optional[str] = Form(None),
    code: Optional[str] = Form(None),
    redirect_uri: Optional[str] = Form(None),
    client_id: Optional[str] = Form(None),
    code_verifier: Optional[str] = Form(None),
    client_secret: Optional[str] = Form(None),
):
    basic_client_id, basic_client_secret = get_basic_auth_client_credentials(request)

    if basic_client_id:
        client_id = basic_client_id
        client_secret = basic_client_secret

    if not client_id:
        raise HTTPException(status_code=400, detail="Missing client_id")

    with get_db() as db:
        client = get_oauth_client(db, client_id)

        if not client:
            raise HTTPException(status_code=401, detail="Invalid client")

        if client.token_endpoint_auth_method != "none":
            if not client_secret or client.client_secret != client_secret:
                raise HTTPException(status_code=401, detail="Invalid client_secret")

        if grant_type == "client_credentials":
            access_token = secrets.token_urlsafe(48)
            expires_at = datetime.utcnow() + timedelta(hours=8)

            save_oauth_access_token(
                db=db,
                access_token=access_token,
                refresh_token=None,
                login="agentforce_service",
                expires_at=expires_at,
            )

            return {
                "access_token": access_token,
                "token_type": "Bearer",
                "expires_in": 8 * 60 * 60,
            }

        if grant_type != "authorization_code":
            raise HTTPException(status_code=400, detail="Unsupported grant_type")

        if not code or not redirect_uri or not code_verifier:
            raise HTTPException(status_code=400, detail="Missing authorization_code fields")

        oauth_code = consume_oauth_code(
            db=db,
            code=code,
            client_id=client_id,
            redirect_uri=redirect_uri,
        )

        if not oauth_code:
            raise HTTPException(status_code=400, detail="Invalid or expired authorization code")

        if not verify_pkce(code_verifier, oauth_code.code_challenge):
            raise HTTPException(status_code=400, detail="Invalid PKCE code_verifier")

        access_token = secrets.token_urlsafe(48)
        expires_at = datetime.utcnow() + timedelta(hours=8)

        save_oauth_access_token(
            db=db,
            access_token=access_token,
            refresh_token=None,
            login=oauth_code.github_login,
            expires_at=expires_at,
        )

    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": 8 * 60 * 60,
    }
class RegisterRequest(BaseModel):
    redirect_uris: List[str]
    client_name: Optional[str] = None

    # Supported:
    # - none (Claude/Desktop)
    # - client_secret_post (Agentforce)
    # - client_secret_basic (future compatibility)
    token_endpoint_auth_method: str = "none"

    grant_types: Optional[List[str]] = ["authorization_code"]
    response_types: Optional[List[str]] = ["code"]


@api.post("/register")
def register_client(req: RegisterRequest):
    supported_methods = {
        "none",
        "client_secret_post",
        "client_secret_basic",
    }

    if req.token_endpoint_auth_method not in supported_methods:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported token_endpoint_auth_method. Supported: {', '.join(sorted(supported_methods))}",
        )

    client_id = secrets.token_urlsafe(32)

    # Public clients don't get a secret.
    client_secret = None

    if req.token_endpoint_auth_method != "none":
        client_secret = secrets.token_urlsafe(48)

    with get_db() as db:
        save_oauth_client(
            db=db,
            client_id=client_id,
            client_secret=client_secret,
            client_name=req.client_name,
            redirect_uris=req.redirect_uris,
            token_endpoint_auth_method=req.token_endpoint_auth_method,
        )

    response = {
        "client_id": client_id,
        "client_id_issued_at": int(time.time()),
        "redirect_uris": req.redirect_uris,
        "grant_types": ["authorization_code"],
        "response_types": ["code"],
        "token_endpoint_auth_method": req.token_endpoint_auth_method,
    }

    if client_secret:
        response["client_secret"] = client_secret

    return response
if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "stdio":
        run_mcp_stdio()
    else:
        run_http()
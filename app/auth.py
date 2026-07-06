"""
auth.py — GitHub OAuth 2.0 helpers and FastAPI router.
"""

from __future__ import annotations

import secrets
import requests
from datetime import datetime, timedelta
from fastapi import APIRouter, HTTPException, Request, Cookie
from fastapi.responses import RedirectResponse, JSONResponse
from typing import Optional
from urllib.parse import urlencode

from app.config import get_settings
from app.database import (
    ApiKey,
    get_db,
    upsert_token,
    get_encrypted_token,
    store_oauth_state,
    consume_oauth_state,
    cleanup_expired_states,
    save_session,
    validate_session,
    revoke_session,
    create_api_key,
    list_api_keys,
    revoke_api_key,
    resolve_api_key,
    get_oauth_request,
    delete_oauth_request,
    save_oauth_code,
    validate_oauth_access_token,
)
from app.security import (
    encrypt_token,
    decrypt_token,
    create_jwt,
    generate_api_key,
    hash_api_key,
)
from app.github import get_authenticated_user

settings = get_settings()
router = APIRouter(prefix="/auth", tags=["auth"])

GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"


def resolve_login_from_request(request: Request) -> Optional[str]:
    auth_header = request.headers.get("Authorization", "")
    api_key_header = request.headers.get("X-API-Key", "")

    token = (
        auth_header.replace("Bearer ", "").strip()
        if auth_header.startswith("Bearer ")
        else ""
    )

    candidate = token or api_key_header.strip()

    if not candidate:
        return None

    with get_db() as db:
        login = validate_session(db, candidate)
        if login:
            return login

        login = validate_oauth_access_token(db, candidate)
        if login:
            return login

        if candidate.startswith("umk_"):
            key_hash = hash_api_key(candidate)
            login = resolve_api_key(db, key_hash)
            if login:
                return login

    return None


def verify_mcp_request(request: Request) -> Optional[str]:
    auth_header = request.headers.get("Authorization", "")
    token = (
        auth_header.replace("Bearer ", "").strip()
        if auth_header.startswith("Bearer ")
        else ""
    )

    login = resolve_login_from_request(request)
    if login:
        return login

    if settings.mcp_api_key and token == settings.mcp_api_key:
        return None

    if not settings.mcp_api_key:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Provide a session token, OAuth token, or API key.",
        )

    raise HTTPException(status_code=401, detail="Invalid or missing credentials")


def verify_mcp_key(request: Request) -> None:
    verify_mcp_request(request)


def get_current_login(session_token: Optional[str] = Cookie(default=None)) -> Optional[str]:
    if not session_token:
        return None

    with get_db() as db:
        return validate_session(db, session_token)


def require_login(session_token: Optional[str] = Cookie(default=None)) -> str:
    login = get_current_login(session_token=session_token)
    if not login:
        raise HTTPException(status_code=401, detail="Not authenticated. Visit /auth/login")
    return login


@router.get("/login", summary="Redirect to GitHub OAuth")
def login(oauth_request: Optional[str] = None):
    if not settings.github_client_id:
        raise HTTPException(status_code=500, detail="GITHUB_CLIENT_ID not configured")

    state = secrets.token_urlsafe(32)

    if oauth_request:
        state = f"{state}|oauth_request:{oauth_request}"

    with get_db() as db:
        cleanup_expired_states(db)
        store_oauth_state(db, state, ttl_seconds=600)

    params = {
        "client_id": settings.github_client_id,
        "redirect_uri": settings.oauth_redirect_uri,
        "scope": "repo,read:user,user:email",
        "state": state,
    }

    return RedirectResponse(url=f"{GITHUB_AUTHORIZE_URL}?{urlencode(params)}")


@router.get("/callback", summary="GitHub OAuth callback")
def oauth_callback(code: str, state: str):
    with get_db() as db:
        valid = consume_oauth_state(db, state)

    if not valid:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")

    token_resp = requests.post(
        GITHUB_TOKEN_URL,
        headers={"Accept": "application/json"},
        data={
            "client_id": settings.github_client_id,
            "client_secret": settings.github_client_secret,
            "code": code,
            "redirect_uri": settings.oauth_redirect_uri,
        },
        timeout=15,
    )

    if token_resp.status_code != 200:
        raise HTTPException(status_code=502, detail="Failed to exchange code with GitHub")

    token_data = token_resp.json()
    access_token = token_data.get("access_token")

    if not access_token:
        error = token_data.get("error_description", "Unknown error")
        raise HTTPException(status_code=400, detail=f"GitHub OAuth error: {error}")

    scope = token_data.get("scope", "")
    user = get_authenticated_user(access_token)

    try:
        encrypted = encrypt_token(access_token)
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))

    with get_db() as db:
        upsert_token(db, user.login, encrypted, scope)

    jwt_token = create_jwt(user.login)
    expires_at = datetime.utcnow() + timedelta(minutes=settings.jwt_expire_minutes)

    with get_db() as db:
        save_session(db, user.login, jwt_token, expires_at)

    oauth_request_id = None
    if "|oauth_request:" in state:
        _, oauth_request_id = state.split("|oauth_request:", 1)

    if oauth_request_id:
        with get_db() as db:
            oauth_req = get_oauth_request(db, oauth_request_id)

            if not oauth_req:
                raise HTTPException(status_code=400, detail="Invalid or expired OAuth request")

            oauth_code = secrets.token_urlsafe(48)

            save_oauth_code(
                db=db,
                code=oauth_code,
                login=user.login,
                oauth_req=oauth_req,
                expires_at=datetime.utcnow() + timedelta(minutes=10),
            )

            redirect_uri = oauth_req.redirect_uri
            original_state = oauth_req.state

            delete_oauth_request(db, oauth_request_id)

        separator = "&" if "?" in redirect_uri else "?"
        return RedirectResponse(
            url=f"{redirect_uri}{separator}{urlencode({'code': oauth_code, 'state': original_state})}"
        )

    response = JSONResponse(
        {
            "message": "Authentication successful",
            "github_login": user.login,
            "scope": scope,
        }
    )

    response.set_cookie(
        key="session_token",
        value=jwt_token,
        httponly=True,
        secure=(settings.app_env == "production"),
        samesite="lax",
        max_age=settings.jwt_expire_minutes * 60,
    )

    return response


@router.get("/status", summary="Check auth status for a login")
def auth_status(login: str):
    with get_db() as db:
        token = get_encrypted_token(db, login)

    return {"login": login, "authenticated": token is not None}


@router.post("/logout", summary="Clear session cookie and revoke session")
def logout(session_token: Optional[str] = Cookie(default=None)):
    if session_token:
        with get_db() as db:
            revoke_session(db, session_token)

    response = JSONResponse({"message": "Logged out"})
    response.delete_cookie("session_token")
    return response


@router.post("/api-keys", summary="Generate a new personal API key")
def create_new_api_key(
    name: str = "",
    session_token: Optional[str] = Cookie(default=None),
):
    current_login = get_current_login(session_token=session_token)

    if not current_login:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated. Visit /auth/login first.",
        )

    full_key, key_hash, prefix = generate_api_key()

    with get_db() as db:
        create_api_key(
            db,
            key_hash=key_hash,
            key_prefix=prefix,
            login=current_login,
            name=name,
        )

    return {
        "api_key": full_key,
        "prefix": prefix,
        "github_login": current_login,
        "message": "Save this key now — it will not be shown again. Use it as: Authorization: Bearer <api_key>",
    }


@router.get("/api-keys", summary="List your active API keys")
def get_api_keys(session_token: Optional[str] = Cookie(default=None)):
    current_login = get_current_login(session_token=session_token)

    if not current_login:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated. Visit /auth/login first.",
        )

    with get_db() as db:
        keys = list_api_keys(db, current_login)

        return {
            "keys": [
                {
                    "id": k.id,
                    "prefix": k.key_prefix,
                    "name": k.name,
                    "created_at": k.created_at.isoformat(),
                    "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
                }
                for k in keys
            ]
        }


@router.delete("/api-keys/{key_id}", summary="Revoke an API key")
def delete_api_key(key_id: int, session_token: Optional[str] = Cookie(default=None)):
    current_login = get_current_login(session_token=session_token)

    if not current_login:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated. Visit /auth/login first.",
        )

    with get_db() as db:
        ok = revoke_api_key(db, current_login, key_id)

    if not ok:
        raise HTTPException(status_code=404, detail="API key not found")

    return {"status": "revoked", "id": key_id}


@router.get("/debug-api-key")
def debug_api_key(key: str):
    with get_db() as db:
        key_hash = hash_api_key(key)

        record = (
            db.query(ApiKey)
            .filter_by(key_hash=key_hash, revoked=False)
            .first()
        )

        if not record:
            return {"found": False}

        return {
            "found": True,
            "login": record.github_login,
            "prefix": record.key_prefix,
        }


@router.get("/debug-auth")
def debug_auth(request: Request):
    return {
        "authorization": request.headers.get("Authorization"),
        "x_api_key": request.headers.get("X-API-Key"),
    }


@router.get("/auth-test")
def auth_test(request: Request):
    login = resolve_login_from_request(request)
    return {"login": login}


def get_user_token(db, login: str) -> str:
    encrypted = get_encrypted_token(db, login)

    if not encrypted:
        raise RuntimeError(f"No GitHub token stored for {login}")

    return decrypt_token(encrypted)


def resolve_token(login: str | None = None) -> str:
    if login:
        with get_db() as db:
            token = get_user_token(db, login)
            if token:
                return token

    from app.user_context import get_current_login as get_ctx_login

    ctx_login = get_ctx_login()

    if ctx_login:
        with get_db() as db:
            token = get_user_token(db, ctx_login)
            if token:
                return token

    # Agentforce / non-interactive MCP clients fallback
    if settings.github_token:
        return settings.github_token

    raise RuntimeError(
        "No GitHub token available. Authenticate via /auth/login, pass a personal API key, or set GITHUB_TOKEN in .env"
    )
    
    
@router.get("/debug-token")
def debug_token(login: str):
    with get_db() as db:
        try:
            token = get_user_token(db, login)

            return {
                "login": login,
                "token_exists": True,
                "token_length": len(token),
                "token_prefix": token[:10],
            }

        except Exception as e:
            return {
                "login": login,
                "token_exists": False,
                "error": str(e),
            }


@router.get("/debug-github")
def debug_github(login: str):
    with get_db() as db:
        token = get_user_token(db, login)

    r = requests.get(
        "https://api.github.com/user",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        },
        timeout=15,
    )

    return {
        "status": r.status_code,
        "body": r.text[:1000],
    }
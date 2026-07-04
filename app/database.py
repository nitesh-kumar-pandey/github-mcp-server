"""
database.py — SQLAlchemy engine, session factory, and ORM models.
Supports both SQLite (dev) and PostgreSQL (production).
"""
from __future__ import annotations
from datetime import datetime, timedelta
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Text, Boolean
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session
from contextlib import contextmanager

from app.config import get_settings

settings = get_settings()
print("=" * 50)
print("DATABASE_URL =", settings.database_url)
print("=" * 50)

import os

print("Current Working Directory:", os.getcwd())
print("DATABASE_URL from env:", os.getenv("DATABASE_URL"))
print("DATABASE_URL from settings:", settings.database_url)

# ---------------------------------------------------------------------------
# Engine — PostgreSQL in production, SQLite for local dev
# ---------------------------------------------------------------------------
_connect_args = {}
_pool_kwargs = {}
if settings.database_url.startswith("sqlite"):
    _connect_args = {"check_same_thread": False}
else:
    # Problem 8: proper PostgreSQL pool settings for Render
    _pool_kwargs = {
        "pool_size": 10,
        "max_overflow": 20,
        "pool_recycle": 300,
    }

DATABASE_URL = settings.database_url  # ✅ FIXED (correct attribute)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args=_connect_args,
    **_pool_kwargs
)
print("=" * 50)
print("SQLAlchemy Engine:", engine.url)
print("=" * 50)
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)


# ---------------------------------------------------------------------------
# Base & Models
# ---------------------------------------------------------------------------

class Base(DeclarativeBase):
    pass


class TokenStore(Base):
    """Persists encrypted GitHub OAuth tokens keyed by GitHub login."""

    __tablename__ = "token_store"

    id = Column(Integer, primary_key=True, index=True)
    github_login = Column(String(255), unique=True, nullable=False, index=True)
    encrypted_token = Column(Text, nullable=False)   # P1/P4: encrypted storage
    scope = Column(String(512), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class OAuthState(Base):
    """Database-backed OAuth state store (replaces in-memory dict). P2"""

    __tablename__ = "oauth_states"

    id = Column(Integer, primary_key=True, index=True)
    state = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False)


class UserSession(Base):
    """JWT session tracking table. P3"""

    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, index=True)
    github_login = Column(String(255), nullable=False, index=True)
    session_token = Column(String(512), unique=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    revoked = Column(Boolean, default=False)


class ApiKey(Base):
    """Per-user API keys: API_KEY -> GitHub login mapping."""

    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, index=True)
    key_hash = Column(String(128), unique=True, nullable=False, index=True)
    key_prefix = Column(String(16), nullable=False)  # shown to user for identification, e.g. "umk_ab12"
    github_login = Column(String(255), nullable=False, index=True)
    name = Column(String(255), default="")            # optional label, e.g. "laptop", "ci"
    created_at = Column(DateTime, default=datetime.utcnow)
    last_used_at = Column(DateTime, nullable=True)
    revoked = Column(Boolean, default=False)


class AuditLog(Base):
    """Lightweight audit trail of MCP tool calls. P10"""

    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, index=True)
    github_login = Column(String(255), nullable=False, index=True)
    tool_name = Column(String(255), nullable=False)
    params = Column(Text, default="")
    result_summary = Column(Text, default="")
    execution_ms = Column(Integer, default=0)
    success = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class OAuthRequest(Base):
    __tablename__ = "oauth_requests"

    id = Column(Integer, primary_key=True)
    request_id = Column(String(255), unique=True, index=True, nullable=False)
    client_id = Column(String(512), nullable=False)
    redirect_uri = Column(Text, nullable=False)
    state = Column(String(512), nullable=True)
    code_challenge = Column(String(512), nullable=False)
    code_challenge_method = Column(String(20), default="S256")
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class OAuthCode(Base):
    __tablename__ = "oauth_codes"

    id = Column(Integer, primary_key=True)
    code = Column(String(255), unique=True, index=True, nullable=False)
    github_login = Column(String(255), nullable=False, index=True)
    client_id = Column(String(512), nullable=False)
    redirect_uri = Column(Text, nullable=False)
    state = Column(String(512), nullable=True)
    code_challenge = Column(String(512), nullable=False)
    code_challenge_method = Column(String(20), default="S256")
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class OAuthAccessToken(Base):
    __tablename__ = "oauth_access_tokens"

    id = Column(Integer, primary_key=True)
    access_token = Column(String(512), unique=True, index=True, nullable=False)
    refresh_token = Column(String(512), unique=True, index=True, nullable=True)
    github_login = Column(String(255), nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    revoked = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    
class OAuthClient(Base):
    __tablename__ = "oauth_clients"

    id = Column(Integer, primary_key=True)
    client_id = Column(String(255), unique=True, index=True, nullable=False)
    client_secret = Column(String(255), nullable=True)
    client_name = Column(String(512), nullable=True)
    redirect_uris = Column(Text, nullable=False)
    token_endpoint_auth_method = Column(String(50), default="none")
    created_at = Column(DateTime, default=datetime.utcnow)


def save_oauth_client(
    db,
    client_id,
    client_secret,
    client_name,
    redirect_uris,
    token_endpoint_auth_method,
):
    obj = OAuthClient(
        client_id=client_id,
        client_secret=client_secret,
        client_name=client_name,
        redirect_uris=",".join(redirect_uris),
        token_endpoint_auth_method=token_endpoint_auth_method,
    )
    db.add(obj)
    db.flush()
    return obj


def get_oauth_client(db, client_id):
    return db.query(OAuthClient).filter_by(client_id=client_id).first()
    
    
# ---------------------------------------------------------------------------
# OAuth helpers
# ---------------------------------------------------------------------------
def save_oauth_request(
    db,
    request_id,
    client_id,
    redirect_uri,
    state,
    code_challenge,
    method,
):
    obj = OAuthRequest(
        request_id=request_id,
        client_id=client_id,
        redirect_uri=redirect_uri,
        state=state,
        code_challenge=code_challenge,
        code_challenge_method=method,
        expires_at=datetime.utcnow() + timedelta(minutes=10),
    )

    db.add(obj)
    db.flush()
    return obj


def get_oauth_request(db, request_id):
    obj = (
        db.query(OAuthRequest)
        .filter_by(request_id=request_id)
        .first()
    )

    if not obj:
        return None

    if obj.expires_at < datetime.utcnow():
        return None

    return obj


def delete_oauth_request(db, request_id):
    db.query(OAuthRequest).filter_by(request_id=request_id).delete()
    db.flush()


def save_oauth_code(db, code, login, oauth_req, expires_at):
    obj = OAuthCode(
        code=code,
        github_login=login,
        client_id=oauth_req.client_id,
        redirect_uri=oauth_req.redirect_uri,
        state=oauth_req.state,
        code_challenge=oauth_req.code_challenge,
        code_challenge_method=oauth_req.code_challenge_method,
        expires_at=expires_at,
    )
    db.add(obj)
    db.flush()
    return obj


def consume_oauth_code(db, code, client_id, redirect_uri):
    obj = db.query(OAuthCode).filter_by(code=code, used=False).first()

    if not obj:
        return None

    if obj.expires_at < datetime.utcnow():
        return None

    if obj.client_id != client_id:
        return None

    if obj.redirect_uri != redirect_uri:
        return None

    obj.used = True
    db.flush()
    return obj


def save_oauth_access_token(db, access_token, refresh_token, login, expires_at):
    obj = OAuthAccessToken(
        access_token=access_token,
        refresh_token=refresh_token,
        github_login=login,
        expires_at=expires_at,
    )
    db.add(obj)
    db.flush()
    return obj


def validate_oauth_access_token(db, token):
    obj = db.query(OAuthAccessToken).filter_by(access_token=token, revoked=False).first()

    if not obj:
        return None

    if obj.expires_at < datetime.utcnow():
        return None

    return obj.github_login


def create_tables() -> None:
    """Create all tables (idempotent)."""
    print("=" * 50)
    print("CREATING TABLES...")
    print("=" * 50)
    Base.metadata.create_all(bind=engine)
    Base.metadata.create_all(bind=engine)


@contextmanager
def get_db() -> Session:  # type: ignore[misc]
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# --- Token store (with encryption) ---

def upsert_token(db: Session, login: str, encrypted_token: str, scope: str = "") -> TokenStore:
    record = db.query(TokenStore).filter_by(github_login=login).first()
    if record:
        record.encrypted_token = encrypted_token
        record.scope = scope
        record.updated_at = datetime.utcnow()
    else:
        record = TokenStore(github_login=login, encrypted_token=encrypted_token, scope=scope)
        db.add(record)
    db.flush()
    return record


def get_encrypted_token(db: Session, login: str) -> str | None:
    record = db.query(TokenStore).filter_by(github_login=login).first()
    return record.encrypted_token if record else None


# --- OAuth state (DB-backed) ---

def store_oauth_state(db: Session, state: str, ttl_seconds: int = 600) -> None:
    expires = datetime.utcnow() + timedelta(seconds=ttl_seconds)
    db.add(OAuthState(state=state, expires_at=expires))
    db.flush()


def consume_oauth_state(db: Session, state: str) -> bool:
    """Return True and mark used if state is valid and unexpired."""
    record = db.query(OAuthState).filter_by(state=state, used=False).first()
    if not record:
        return False
    if record.expires_at < datetime.utcnow():
        return False
    record.used = True
    db.flush()
    return True


def cleanup_expired_states(db: Session) -> None:
    db.query(OAuthState).filter(OAuthState.expires_at < datetime.utcnow()).delete()
    db.flush()


# --- User sessions (DB-backed, Problem 3) ---

def save_session(db: Session, login: str, token: str, expires_at: datetime) -> UserSession:
    record = UserSession(github_login=login, session_token=token, expires_at=expires_at)
    db.add(record)
    db.flush()
    return record


def validate_session(db: Session, token: str) -> str | None:
    """Return the login for a valid, non-revoked, non-expired session token — else None. (Problem 4)"""
    session = db.query(UserSession).filter_by(session_token=token, revoked=False).first()
    if not session:
        return None
    if session.expires_at < datetime.utcnow():
        return None
    return session.github_login


def revoke_session(db: Session, token: str) -> bool:
    session = db.query(UserSession).filter_by(session_token=token).first()
    if not session:
        return False
    session.revoked = True
    db.flush()
    return True


# --- API keys (per-user API_KEY -> GitHub login) ---

def create_api_key(db: Session, key_hash: str, key_prefix: str, login: str, name: str = "") -> ApiKey:
    record = ApiKey(key_hash=key_hash, key_prefix=key_prefix, github_login=login, name=name)
    db.add(record)
    db.flush()
    return record


def resolve_api_key(db: Session, key_hash: str) -> str | None:
    """Return the GitHub login for a valid, non-revoked API key hash — else None."""
    record = db.query(ApiKey).filter_by(key_hash=key_hash, revoked=False).first()
    if not record:
        return None
    record.last_used_at = datetime.utcnow()
    db.flush()
    return record.github_login


def list_api_keys(db: Session, login: str) -> list[ApiKey]:
    return (
        db.query(ApiKey)
        .filter_by(github_login=login, revoked=False)
        .order_by(ApiKey.created_at.desc())
        .all()
    )


def revoke_api_key(db: Session, login: str, key_id: int) -> bool:
    record = db.query(ApiKey).filter_by(id=key_id, github_login=login).first()
    if not record:
        return False
    record.revoked = True
    db.flush()
    return True


# --- Audit log ---

def log_tool_call(
    db: Session,
    login: str,
    tool_name: str,
    params: str = "",
    result_summary: str = "",
    execution_ms: int = 0,
    success: bool = True,
) -> None:
    db.add(
        AuditLog(
            github_login=login,
            tool_name=tool_name,
            params=params,
            result_summary=result_summary,
            execution_ms=execution_ms,
            success=success,
        )
    )
    db.flush()
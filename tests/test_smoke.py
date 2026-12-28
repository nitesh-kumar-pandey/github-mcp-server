import os
from fastapi.testclient import TestClient

# Safe test defaults before importing app.main
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_github_mcp.db")
os.environ.setdefault("AGENTFORCE_NO_AUTH", "False")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-key-for-ci")
os.environ.setdefault("ENCRYPTION_KEY", "test-encryption-key-for-ci")

from app.main import api  # noqa: E402

client = TestClient(api)


def test_health():
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["version"] == "3.0.0"


def test_mcp_info_auth_required():
    res = client.get("/mcp-info")
    assert res.status_code == 200
    body = res.json()
    assert body["version"] == "3.0.0"
    assert body["auth_required"] is True
    assert "none_for_agentforce_with_server_github_token" not in body["auth_methods"]


def test_mcp_requires_auth():
    res = client.get("/mcp")
    assert res.status_code == 401

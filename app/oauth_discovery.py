from fastapi import APIRouter
from app.config import get_settings

settings = get_settings()
router = APIRouter()

BASE = settings.public_base_url.rstrip("/")


@router.api_route("/.well-known/oauth-authorization-server", methods=["GET", "POST"])
def oauth_authorization_server():
    return {
        "issuer": BASE,
        "authorization_endpoint": f"{BASE}/authorize",
        "token_endpoint": f"{BASE}/token",
        "registration_endpoint": f"{BASE}/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token", "client_credentials"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": [
            "client_secret_post",
            "client_secret_basic",
            "none",
        ],
        "scopes_supported": ["repo", "read:user", "user:email"],
    }


@router.api_route("/.well-known/oauth-protected-resource", methods=["GET", "POST"])
def oauth_protected_resource():
    return {
        "resource": f"{BASE}/mcp",
        "authorization_servers": [BASE],
    }


@router.api_route("/.well-known/openid-configuration", methods=["GET", "POST"])
def openid_configuration():
    return {
        "issuer": BASE,
        "authorization_endpoint": f"{BASE}/authorize",
        "token_endpoint": f"{BASE}/token",
        "registration_endpoint": f"{BASE}/register",
        "response_types_supported": ["code"],
        "grant_types_supported": [ "authorization_code","client_credentials","refresh_token",],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": [
            "client_secret_post",
            "client_secret_basic",
            "none",
        ],
        "scopes_supported": ["repo", "read:user", "user:email"],
    }
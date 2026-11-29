"""Module core : configuration, securite, rate limiting et base de donnees."""
from backend.core.config import settings
from backend.core.database import Base, engine, get_db
from backend.core.rate_limiter import get_redis_client, rate_limit
from backend.core.security import (
    ROLE_ADMIN,
    ROLE_JOUEUR,
    create_access_token,
    decode_access_token,
    get_password_hash,
    is_valid_flag_format,
    verify_password,
)

__all__ = [
    "settings",
    "Base",
    "engine",
    "get_db",
    "ROLE_ADMIN",
    "ROLE_JOUEUR",
    "create_access_token",
    "decode_access_token",
    "get_password_hash",
    "verify_password",
    "is_valid_flag_format",
    "rate_limit",
    "get_redis_client",
]

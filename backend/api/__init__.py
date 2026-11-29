"""Module API : routes et endpoints FastAPI."""
from backend.api import (
    deps,
    routes_admin,
    routes_auth,
    routes_challenges,
    routes_instances,
    routes_scoreboard,
)

__all__ = [
    "deps",
    "routes_admin",
    "routes_auth",
    "routes_challenges",
    "routes_instances",
    "routes_scoreboard",
]

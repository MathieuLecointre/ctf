import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from typing import Any, Dict, Iterable
from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api import (
    routes_admin,
    routes_auth,
    routes_challenges,
    routes_instances,
    routes_scoreboard,
)
from backend.core.config import settings
from backend.core.database import engine, get_db
from backend.models.db_models import Instance
from backend.services.cleanup_service import cleanup_worker_loop
from backend.services.websocket_mgr import scoreboard_ws_manager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ctf.backend")


def build_traefik_dynamic_config(instances: Iterable[Instance]) -> Dict[str, Any]:
    """
    Construit la configuration dynamique JSON au format Traefik HTTP Provider
    pour router chaque instance active (https://<id>.<INSTANCE_BASE_DOMAIN> -> http://<VM2_IP>:<port>).
    """
    routers: Dict[str, Any] = {}
    services: Dict[str, Any] = {}

    for inst in instances:
        if not inst.port:
            continue
        router_name = f"chal-{inst.id_instance}"
        service_name = f"svc-chal-{inst.id_instance}"
        hostname = f"{inst.id_instance}.{settings.INSTANCE_BASE_DOMAIN}"

        router_cfg: Dict[str, Any] = {
            "rule": f"Host(`{hostname}`)",
            "entryPoints": [settings.TRAEFIK_ENTRYPOINT],
            "service": service_name,
        }
        if settings.TRAEFIK_TLS_ENABLED:
            router_cfg["tls"] = {}

        routers[router_name] = router_cfg
        services[service_name] = {
            "loadBalancer": {
                "servers": [{"url": f"http://{settings.VM2_WIREGUARD_IP}:{inst.port}"}]
            }
        }

    if not routers:
        return {}

    return {"http": {"routers": routers, "services": services}}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Gestionnaire du cycle de vie de l'application FastAPI.
    - Refuse de démarrer en production/remote avec les secrets par défaut.
    - Valide la configuration mTLS en mode remote.
    - Démarre le worker de nettoyage automatique des instances expirées.
    """
    logger.info("Démarrage de l'API CTF Platform...")
    settings.validate_production_secrets()

    if settings.ORCHESTRATOR_MODE == "remote":
        from backend.services.docker_manager import docker_manager
        docker_manager.validate_mtls_config()
        logger.info(f"Configuration mTLS validée pour {settings.ORCHESTRATOR_URL}")

    cleanup_task = asyncio.create_task(
        cleanup_worker_loop(interval_seconds=settings.CLEANUP_INTERVAL_SECONDS)
    )

    yield

    logger.info("Arrêt de l'API CTF Platform...")
    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass

    try:
        await engine.dispose()
    except Exception:
        pass


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="API Backend de la Plateforme CTF Self-Hosted - BUT Informatique S5",
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
)

# Configuration CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Endpoints de santé pour Traefik, Docker et Prometheus
@app.get("/health", tags=["Monitoring"])
@app.get("/api/health", tags=["Monitoring"])
@app.get(f"{settings.API_V1_STR}/health", tags=["Monitoring"])
async def health_check():
    """Endpoint de santé pour Traefik, Docker et Prometheus."""
    return {
        "status": "ok",
        "project": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "orchestrator_mode": settings.ORCHESTRATOR_MODE,
    }


# Provider HTTP dynamique interne pour Traefik (VM 1 sur net_core uniquement)
@app.get("/internal/traefik", include_in_schema=False)
async def traefik_dynamic_provider(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """
    Exposé uniquement en interne sur net_core pour le HTTP Provider de Traefik.
    Retourne les routes des instances en ligne (non expirées) vers VM 2.
    """
    now = datetime.now(timezone.utc)
    query = select(Instance).where(
        Instance.statut == "en_ligne",
        Instance.port.is_not(None),
        Instance.date_expiration > now,
    )
    active_instances = (await db.execute(query)).scalars().all()
    return build_traefik_dynamic_config(active_instances)


# Inclusion des routes API (/api et /api/v1)
for prefix in ["/api", settings.API_V1_STR]:
    app.include_router(routes_auth.router, prefix=prefix)
    app.include_router(routes_challenges.router, prefix=prefix)
    app.include_router(routes_instances.router, prefix=prefix)
    app.include_router(routes_scoreboard.router, prefix=prefix)
    app.include_router(routes_admin.router, prefix=prefix)


# WebSocket pour le Scoreboard temps réel et notifications (/ws et /ws/scoreboard)
@app.websocket("/ws")
@app.websocket("/ws/scoreboard")
async def websocket_scoreboard_endpoint(websocket: WebSocket):
    """Endpoint WebSocket utilisé par wsService.js et ScoreboardView.vue."""
    await scoreboard_ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        scoreboard_ws_manager.disconnect(websocket)

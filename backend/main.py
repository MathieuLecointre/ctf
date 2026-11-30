import asyncio
from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from backend.api import (
    routes_admin,
    routes_auth,
    routes_challenges,
    routes_instances,
    routes_scoreboard,
)
from backend.core.config import settings
from backend.core.database import Base, engine
from backend.services.cleanup_service import (
    cleanup_expired_instances,
    cleanup_worker_loop,
)
from backend.services.websocket_mgr import scoreboard_ws_manager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ctf.backend")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Gestionnaire du cycle de vie de l'application FastAPI.
    Demarre le worker de nettoyage d'instances et libere les ressources a l'arret.
    """
    logger.info("Demarrage de l'API CTF Platform...")
    # Lancement du worker d'arriere-plan pour detruire les conteneurs apres 60 min (CdC 3.4)
    cleanup_task = asyncio.create_task(cleanup_worker_loop(interval_seconds=60))

    yield

    logger.info("Arret de l'API CTF Platform...")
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
    docs_url="/docs",
    redoc_url="/redoc"
)

# Configuration CORS pour permettre les requetes depuis le Frontend Vue 3
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Endpoint de verification de l'etat de l'API (accessible sur /health, /api/health et /api/v1/health)
@app.get("/health", tags=["Monitoring"])
@app.get("/api/health", tags=["Monitoring"])
@app.get(f"{settings.API_V1_STR}/health", tags=["Monitoring"])
async def health_check():
    """Endpoint de sanite pour Traefik, Docker et Prometheus."""
    return {
        "status": "ok",
        "project": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "orchestrator_mode": settings.ORCHESTRATOR_MODE
    }


# Inclusion des routes avec prefixe /api et /api/v1 (compatibilite totale front Vue 3)
for prefix in ["/api", settings.API_V1_STR]:
    app.include_router(routes_auth.router, prefix=prefix)
    app.include_router(routes_challenges.router, prefix=prefix)
    app.include_router(routes_instances.router, prefix=prefix)
    app.include_router(routes_scoreboard.router, prefix=prefix)
    app.include_router(routes_admin.router, prefix=prefix)


# WebSocket pour le Scoreboard temps reel et notifications (accessible sur /ws et /ws/scoreboard)
@app.websocket("/ws")
@app.websocket("/ws/scoreboard")
async def websocket_scoreboard_endpoint(websocket: WebSocket):
    """Endpoint WebSocket utilise par wsService.js et ScoreboardView.vue."""
    await scoreboard_ws_manager.connect(websocket)
    try:
        while True:
            # Ecoute les pings/messages eventuels des clients (keep-alive)
            await websocket.receive_text()
    except WebSocketDisconnect:
        scoreboard_ws_manager.disconnect(websocket)

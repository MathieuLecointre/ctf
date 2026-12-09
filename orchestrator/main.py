import asyncio
from contextlib import asynccontextmanager
import logging
from typing import List, Optional
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from orchestrator.config import settings
from orchestrator.service import (
    OrchestratorCapacityError,
    OrchestratorConflictError,
    orchestrator_service,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ctf.orchestrator")


async def _cleanup_loop():
    """Tâche de fond nettoyant les conteneurs expirés toutes les 60 secondes."""
    while True:
        try:
            await asyncio.sleep(settings.CLEANUP_INTERVAL_SECONDS)
            cleaned = await orchestrator_service.cleanup_expired_instances()
            if cleaned > 0:
                logger.info(f"[VM2 Cleanup] {cleaned} conteneur(s) expiré(s) détruit(s).")
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"[VM2 Cleanup] Erreur boucle nettoyage : {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Nettoie les conteneurs orphelins/expirés au démarrage puis lance la boucle 60 s."""
    try:
        orphan_cleaned = await orchestrator_service.cleanup_expired_instances()
        if orphan_cleaned > 0:
            logger.info(f"[VM2 Startup] {orphan_cleaned} conteneur(s) orphelin(s) expiré(s) nettoyé(s).")
    except Exception as e:
        logger.warning(f"[VM2 Startup] Échec nettoyage initial : {e}")

    task = asyncio.create_task(_cleanup_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Agent d'orchestration dynamique Docker sur VM 2 - CTF BUT5",
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url=None,
    lifespan=lifespan,
)


# ==============================================================================
# Schemas des requetes / reponses
# ==============================================================================

class StartInstanceRequest(BaseModel):
    id_utilisateur: int = Field(..., gt=0, examples=[1])
    id_challenge: int = Field(..., gt=0, examples=[1])
    flag: str = Field(..., min_length=1, max_length=255)
    ttl_minutes: int = Field(60, ge=5, le=180)
    port_interne: Optional[int] = Field(8080, ge=1, le=65535)
    image_docker: Optional[str] = None  # Ignoré pour le choix d'image (challenges.yml fait foi)


class InstanceActionResponse(BaseModel):
    status: str
    container_id: str
    container_name: Optional[str] = None
    host: Optional[str] = None
    port: Optional[int] = None
    target_url: Optional[str] = None
    runtime: Optional[str] = None
    expires_at: Optional[str] = None


class ExtendInstanceRequest(BaseModel):
    minutes: int = Field(30, ge=5, le=60)


class OrchestratorInstanceInfo(BaseModel):
    container_id: str
    container_name: str
    id_utilisateur: int
    id_challenge: int
    port: Optional[int] = None
    status: str
    created_at: Optional[str] = None
    expires_at: Optional[str] = None


# ==============================================================================
# Middleware de securite (Cle secrete optionnelle en plus du mTLS)
# ==============================================================================

async def verify_orchestrator_auth(x_orchestrator_key: Optional[str] = Header(None)):
    """Vérifie la clé d'API secrète si elle est configurée en défense en profondeur."""
    if settings.API_SECRET_KEY and x_orchestrator_key != settings.API_SECRET_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Clé secrète d'orchestration invalide"
        )


# ==============================================================================
# Endpoints
# ==============================================================================

@app.get("/health", tags=["Monitoring"])
async def health_check():
    """Santé de l'orchestrateur VM 2 et vérification du runtime gVisor."""
    runtimes = orchestrator_service.get_available_runtimes()
    gvisor_ok = "runsc" in runtimes
    return {
        "status": "ok" if (not settings.REQUIRE_GVISOR or gvisor_ok) else "degraded",
        "service": settings.PROJECT_NAME,
        "docker_connected": orchestrator_service.client is not None,
        "available_runtimes": runtimes,
        "gvisor_available": gvisor_ok,
        "require_gvisor": settings.REQUIRE_GVISOR,
        "runtime": "runsc" if gvisor_ok else ("runc" if "runc" in runtimes else "unknown"),
    }


@app.get(
    "/instances",
    response_model=List[OrchestratorInstanceInfo],
    dependencies=[Depends(verify_orchestrator_auth)],
    tags=["Instances"]
)
async def list_instances():
    """Liste les conteneurs gérés par l'orchestrateur (label ctf.player_id) pour resynchronisation."""
    return await orchestrator_service.list_instances()


@app.post(
    "/instances/start",
    response_model=InstanceActionResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_orchestrator_auth)],
    tags=["Instances"]
)
async def start_instance(req: StartInstanceRequest):
    """
    Crée et démarre une instance de challenge isolée pour un joueur sur la VM 2.
    """
    try:
        result = await orchestrator_service.start_challenge_instance(
            id_utilisateur=req.id_utilisateur,
            id_challenge=req.id_challenge,
            flag=req.flag,
            ttl_minutes=req.ttl_minutes,
            port_interne=req.port_interne,
        )
        return result
    except OrchestratorCapacityError as ce:
        logger.warning(f"Capacité/gVisor refus : {ce}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(ce))
    except TimeoutError as te:
        logger.warning(f"Timeout disponibilité conteneur (user={req.id_utilisateur}, chal={req.id_challenge}): {te}")
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(te))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        logger.error(f"Echec création instance (user={req.id_utilisateur}, chal={req.id_challenge}): {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erreur interne d'orchestration Docker"
        )


@app.post(
    "/instances/{container_id}/extend",
    dependencies=[Depends(verify_orchestrator_auth)],
    tags=["Instances"]
)
async def extend_instance(container_id: str, body: Optional[ExtendInstanceRequest] = None):
    """Prolonge le timeout d'une instance CTF (+30 min, plafond 3h depuis la création)."""
    add_minutes = body.minutes if body else 30
    try:
        res = await orchestrator_service.extend_challenge_instance(container_id, add_minutes=add_minutes)
    except OrchestratorConflictError as oce:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(oce))

    if not res:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conteneur CTF introuvable"
        )
    return res


@app.delete(
    "/instances/{container_id}",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_orchestrator_auth)],
    tags=["Instances"]
)
async def stop_instance(container_id: str):
    """
    Détruit un conteneur CTF actif et libère le port, les ressources et son réseau vide.
    """
    success = await orchestrator_service.stop_challenge_instance(container_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conteneur CTF introuvable ou déjà supprimé"
        )
    return {"status": "stopped", "container_id": container_id}


@app.get(
    "/instances/{container_id}/status",
    dependencies=[Depends(verify_orchestrator_auth)],
    tags=["Instances"]
)
async def get_status(container_id: str):
    """
    Vérifie si le conteneur CTF est toujours en vie.
    """
    status_str = await orchestrator_service.get_instance_status(container_id)
    if status_str is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conteneur CTF introuvable"
        )
    return {"container_id": container_id, "status": status_str}

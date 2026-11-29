from datetime import datetime, timezone
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import get_current_admin, get_current_user
from backend.core.config import settings
from backend.core.database import get_db
from backend.core.rate_limiter import rate_limit
from backend.models.db_models import Challenge, Instance, Utilisateur
from backend.models.schemas import InstanceResponse
from backend.services.docker_manager import docker_manager

router = APIRouter(tags=["Instances"])


@router.post(
    "/challenges/{challenge_id}/instance/start",
    dependencies=[Depends(rate_limit(max_requests=5, window_seconds=60, action="instance_start"))],
    summary="Demarrer une instance de challenge dediee"
)
async def start_challenge_instance(
    challenge_id: int,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Lance un conteneur isole pour le joueur :
    - Bloque si le quota de 2 instances actives est atteint (409 Conflict).
    - Verifie si une instance existe deja pour ce defi (idempotence).
    - Demarre le conteneur via docker_manager (mTLS VM 2 ou Docker SDK local).
    - Retourne les coordonnees de connexion au defi.
    """
    # 1. Verification de l'existence du defi
    challenge = await db.get(Challenge, challenge_id)
    if not challenge:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Défi introuvable."
        )

    # 2. Verification si le joueur a deja une instance active pour ce challenge specifique
    existing_instance_query = select(Instance).where(
        Instance.id_utilisateur == current_user.id_utilisateur,
        Instance.id_challenge == challenge_id,
        Instance.statut == "running"
    )
    existing_instance = (await db.execute(existing_instance_query)).scalar_one_or_none()
    if existing_instance:
        now = datetime.now(timezone.utc)
        elapsed = (now - existing_instance.date_lancement.replace(tzinfo=timezone.utc)).total_seconds()
        remaining = max(0, int(settings.INSTANCE_TIMEOUT_SECONDS - elapsed))
        return {
            "status": "running",
            "id_instance": existing_instance.id_instance,
            "targetUrl": existing_instance.url_cible,
            "url_cible": existing_instance.url_cible,
            "expires_in": remaining,
            "message": "Instance déjà active."
        }

    # 3. Verification stricte du quota (2 instances max par joueur - CdC & Hamza)
    active_instances_count_query = select(func.count(Instance.id_instance)).where(
        Instance.id_utilisateur == current_user.id_utilisateur,
        Instance.statut == "running"
    )
    active_count = (await db.execute(active_instances_count_query)).scalar() or 0

    if active_count >= settings.MAX_INSTANCES_PER_USER:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Limite atteinte : {settings.MAX_INSTANCES_PER_USER} instances actives maximum par joueur. Veuillez arrêter une instance avant d'en démarrer une nouvelle."
        )

    # 4. Reservation prealable en BDD pour obtenir l'id_instance unique
    temp_instance = Instance(
        id_utilisateur=current_user.id_utilisateur,
        id_challenge=challenge_id,
        url_cible="http://pending.ctf.local",
        statut="starting"
    )
    db.add(temp_instance)
    await db.commit()
    await db.refresh(temp_instance)

    # 5. Instanciation du conteneur (mTLS vers VM 2 ou Docker local)
    try:
        docker_res = await docker_manager.start_instance(
            id_utilisateur=current_user.id_utilisateur,
            id_challenge=challenge_id,
            image_docker=challenge.image_docker,
            id_instance_temp=temp_instance.id_instance
        )
        url_cible = docker_res.get("target_url") or docker_res.get("url_cible") or f"http://{temp_instance.id_instance}.chal.ctf.local"
        temp_instance.url_cible = url_cible
        temp_instance.statut = "running"
        await db.commit()
    except Exception as e:
        temp_instance.statut = "error"
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Échec du démarrage de l'environnement : {e}"
        )

    return {
        "status": "running",
        "id_instance": temp_instance.id_instance,
        "targetUrl": temp_instance.url_cible,
        "url_cible": temp_instance.url_cible,
        "expires_in": settings.INSTANCE_TIMEOUT_SECONDS,
        "container_id": docker_res.get("container_id")
    }


@router.post(
    "/challenges/{challenge_id}/instance/stop",
    summary="Arreter une instance de challenge active"
)
async def stop_challenge_instance(
    challenge_id: int,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Arrete et detruit le conteneur du defi pour ce joueur."""
    query = select(Instance).where(
        Instance.id_utilisateur == current_user.id_utilisateur,
        Instance.id_challenge == challenge_id,
        Instance.statut == "running"
    )
    instance = (await db.execute(query)).scalar_one_or_none()
    if not instance:
        return {"status": "stopped", "message": "Aucune instance active trouvée."}

    instance.statut = "stopped"
    await db.commit()

    # Destruction du conteneur
    try:
        await docker_manager.stop_instance(instance.url_cible)
    except Exception:
        pass

    return {
        "status": "stopped",
        "id_instance": instance.id_instance,
        "message": "Instance arrêtée et détruite avec succès."
    }


@router.post(
    "/instances/{instance_id}/extend",
    summary="Prolonger la duree de vie d'une instance (+30 min)"
)
async def extend_instance_duration(
    instance_id: int,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Prolonge le conteneur de +30 minutes (1800s).
    Bloque avec 409 Conflict si le plafond max de 3h (10800s) est depasse.
    """
    instance = await db.get(Instance, instance_id)
    if not instance or instance.id_utilisateur != current_user.id_utilisateur or instance.statut != "running":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Instance active introuvable."
        )

    now = datetime.now(timezone.utc)
    elapsed = (now - instance.date_lancement.replace(tzinfo=timezone.utc)).total_seconds()
    current_remaining = max(0, int(settings.INSTANCE_TIMEOUT_SECONDS - elapsed))

    # Verification plafond max (3h / 10800s)
    if current_remaining + 1800 > settings.MAX_INSTANCE_DURATION_SECONDS:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Durée maximale de prolongation atteinte (plafond de 3 heures)."
        )

    # Mise a jour de la date de reference pour accorder +30 min
    # On decale date_lancement vers le futur de 1800s
    from datetime import timedelta
    instance.date_lancement = instance.date_lancement + timedelta(seconds=1800)
    await db.commit()

    new_remaining = current_remaining + 1800
    return {
        "status": "extended",
        "id_instance": instance.id_instance,
        "expires_in": new_remaining,
        "message": "Instance prolongée de +30 minutes avec succès."
    }


@router.post(
    "/challenges/{challenge_id}/instance/restart",
    summary="Reinitialiser un conteneur crashe par le joueur"
)
async def restart_challenge_instance(
    challenge_id: int,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Bouton 'Reinitialiser' (CdC 3.4) : Supprime le conteneur casse et en recree un neuf."""
    # Stoppe l'ancienne si existante
    await stop_challenge_instance(challenge_id, current_user, db)
    # Relance une nouvelle
    return await start_challenge_instance(challenge_id, current_user, db)


@router.get(
    "/instances/my-instances",
    summary="Liste des instances actives du joueur"
)
async def get_my_active_instances(
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Retourne les conteneurs actuellement en cours d'execution pour le joueur connecte."""
    query = (
        select(Instance, Challenge.titre, Challenge.points)
        .join(Challenge, Instance.id_challenge == Challenge.id_challenge)
        .where(
            Instance.id_utilisateur == current_user.id_utilisateur,
            Instance.statut == "running"
        )
    )
    results = (await db.execute(query)).all()

    now = datetime.now(timezone.utc)
    instances_list = []
    for inst, chal_titre, chal_points in results:
        elapsed = (now - inst.date_lancement.replace(tzinfo=timezone.utc)).total_seconds()
        remaining = max(0, int(settings.INSTANCE_TIMEOUT_SECONDS - elapsed))
        instances_list.append({
            "id_instance": inst.id_instance,
            "id_challenge": inst.id_challenge,
            "challenge_title": chal_titre,
            "targetUrl": inst.url_cible,
            "url_cible": inst.url_cible,
            "date_lancement": inst.date_lancement,
            "expires_in": remaining
        })

    return instances_list


@router.post(
    "/admin/instances/cleanup",
    summary="Admin: Declencher manuellement le nettoyage des instances expirees"
)
async def manual_cleanup_trigger(
    current_admin: Utilisateur = Depends(get_current_admin)
) -> Any:
    """Declenche immediatement la destruction des conteneurs dont la duree de 60 min est depassee."""
    from backend.services.cleanup_service import cleanup_expired_instances
    cleaned_count = await cleanup_expired_instances()
    return {
        "success": True,
        "cleaned_count": cleaned_count,
        "message": f"{cleaned_count} conteneur(s) expiré(s) nettoyé(s) avec succès."
    }


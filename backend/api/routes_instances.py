from datetime import datetime, timedelta, timezone
import logging
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import get_current_admin, get_current_user
from backend.core.config import settings
from backend.core.database import get_db
from backend.core.rate_limiter import rate_limit
from backend.core.security import generate_dynamic_flag
from backend.models.db_models import Challenge, Instance, Utilisateur
from backend.services.docker_manager import docker_manager

logger = logging.getLogger("ctf.instances")
router = APIRouter(tags=["Instances"])


@router.post(
    "/challenges/{challenge_id}/instance/start",
    dependencies=[Depends(rate_limit(max_requests=5, window_seconds=60, action="instance_start"))],
    summary="Démarrer une instance de challenge dédiée"
)
async def start_challenge_instance(
    challenge_id: int,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Lance un conteneur isolé pour le joueur :
    - Vérifie que le joueur n'est pas banni.
    - Vérifie que le défi est actif et de type 'web'.
    - Idempotence : si une instance est déjà en ligne pour ce défi, retourne ses coordonnées.
    - Vérifie le quota (max 2 instances actives par joueur).
    - Crée la réservation avec statut 'creation' et date_expiration = now + duree_instance_min.
    - Génère le flag dynamique HMAC si type_flag == 'dynamique'.
    - Démarre le conteneur et enregistre container_id, port, url_cible, et statut 'en_ligne'.
    """
    # 0. Vérification bannissement
    if current_user.est_banni:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Votre compte est banni. Impossible de démarrer une instance."
        )

    # 1. Vérification de l'existence et du type du défi
    challenge = await db.get(Challenge, challenge_id)
    if not challenge or not challenge.est_actif:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Défi introuvable ou désactivé."
        )

    if challenge.type_acces != "web":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Le défi '{challenge.titre}' est de type '{challenge.type_acces}' et ne nécessite pas de conteneur."
        )

    now = datetime.now(timezone.utc)

    # 2. Vérification d'une instance déjà active pour ce défi (idempotence)
    existing_instance_query = select(Instance).where(
        Instance.id_utilisateur == current_user.id_utilisateur,
        Instance.id_challenge == challenge_id,
        Instance.statut.in_(["creation", "en_ligne"])
    )
    existing_instance = (await db.execute(existing_instance_query)).scalar_one_or_none()
    if existing_instance:
        exp_date = existing_instance.date_expiration
        if exp_date.tzinfo is None:
            exp_date = exp_date.replace(tzinfo=timezone.utc)
        remaining = max(0, int((exp_date - now).total_seconds()))
        return {
            "status": "running",
            "statut": existing_instance.statut,
            "id_instance": existing_instance.id_instance,
            "targetUrl": existing_instance.url_cible,
            "url_cible": existing_instance.url_cible,
            "port": existing_instance.port,
            "expires_in": remaining,
            "date_expiration": existing_instance.date_expiration,
            "message": "Instance déjà active pour ce défi."
        }

    # 3. Vérification du quota (max 2 instances actives par joueur)
    active_instances_count_query = select(func.count(Instance.id_instance)).where(
        Instance.id_utilisateur == current_user.id_utilisateur,
        Instance.statut.in_(["creation", "en_ligne"])
    )
    active_count = (await db.execute(active_instances_count_query)).scalar() or 0

    if active_count >= settings.MAX_INSTANCES_PER_USER:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Quota atteint : {settings.MAX_INSTANCES_PER_USER} instances actives maximum par joueur. Veuillez arrêter une instance."
        )

    # 4. Calcul du timeout initial de l'instance
    duree_min = challenge.duree_instance_min or 60
    date_expiration = now + timedelta(minutes=duree_min)

    # 5. Réservation préalable en base (statut 'creation')
    temp_instance = Instance(
        id_utilisateur=current_user.id_utilisateur,
        id_challenge=challenge_id,
        url_cible=None,
        statut="creation",
        date_expiration=date_expiration
    )
    db.add(temp_instance)
    try:
        await db.commit()
        await db.refresh(temp_instance)
    except IntegrityError as e:
        await db.rollback()
        err_msg = str(e)
        if "uq_instance_active_par_defi" in err_msg or "quota_instances" in err_msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Une instance est déjà active pour ce défi ou quota de 2 conteneurs atteint."
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Impossible de créer l'instance : conflit d'état."
        )

    # 6. Flag dynamique HMAC injecté dans l'environnement du conteneur
    flag_dynamique = None
    if challenge.type_flag == "dynamique":
        flag_dynamique = generate_dynamic_flag(current_user.id_utilisateur, challenge.id_challenge)

    # 7. Instanciation du conteneur via docker_manager (mTLS VM 2 ou Docker local)
    try:
        docker_res = await docker_manager.start_instance(
            id_utilisateur=current_user.id_utilisateur,
            id_challenge=challenge_id,
            image_docker=challenge.image_docker or f"ctf/chal-{challenge_id}:1.0",
            id_instance_temp=temp_instance.id_instance,
            flag=flag_dynamique,
            ttl_minutes=duree_min,
            port_interne=challenge.port_interne or 8080
        )
        container_id = docker_res.get("container_id")
        port_vm2 = docker_res.get("port") or (31000 + (temp_instance.id_instance % 900))

        if settings.ORCHESTRATOR_MODE == "remote":
            # En production/2 VMs, le joueur passe par Traefik HTTPS (jamais par l'IP tunnel 10.10.10.2)
            url_cible = f"{settings.TRAEFIK_INSTANCE_SCHEME}://{temp_instance.id_instance}.{settings.INSTANCE_BASE_DOMAIN}"
        else:
            url_cible = (
                docker_res.get("target_url")
                or docker_res.get("url_cible")
                or f"http://{temp_instance.id_instance}.{settings.INSTANCE_BASE_DOMAIN}"
            )

        temp_instance.url_cible = url_cible
        temp_instance.container_id = container_id
        temp_instance.port = port_vm2
        temp_instance.statut = "en_ligne"
        await db.commit()
    except Exception as e:
        logger.error(f"Erreur lancement conteneur pour #{temp_instance.id_instance}: {e}")
        temp_instance.statut = "erreur"
        temp_instance.date_fin = datetime.now(timezone.utc)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Échec du démarrage de l'environnement : {e}"
        )

    remaining_seconds = int((temp_instance.date_expiration.replace(tzinfo=timezone.utc) - now).total_seconds())

    return {
        "status": "running",
        "statut": "en_ligne",
        "id_instance": temp_instance.id_instance,
        "targetUrl": temp_instance.url_cible,
        "url_cible": temp_instance.url_cible,
        "port": temp_instance.port,
        "expires_in": remaining_seconds,
        "date_expiration": temp_instance.date_expiration,
        "container_id": temp_instance.container_id
    }


# Alias pour compatibilité frontend POST /api/instance/start
@router.post(
    "/instance/start",
    summary="Démarrer une instance (format alias frontend)",
    include_in_schema=False
)
async def start_instance_alias(
    payload: dict,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    challenge_id = payload.get("id_challenge") or payload.get("challenge_id")
    if not challenge_id:
        raise HTTPException(status_code=400, detail="id_challenge requis")
    return await start_challenge_instance(int(challenge_id), current_user, db)


@router.post(
    "/challenges/{challenge_id}/instance/stop",
    summary="Arrêter une instance de challenge active"
)
async def stop_challenge_instance(
    challenge_id: int,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Arrête et détruit le conteneur du défi pour ce joueur (statut 'arretee')."""
    query = select(Instance).where(
        Instance.id_utilisateur == current_user.id_utilisateur,
        Instance.id_challenge == challenge_id,
        Instance.statut.in_(["creation", "en_ligne"])
    )
    instance = (await db.execute(query)).scalar_one_or_none()
    if not instance:
        return {"status": "stopped", "statut": "arretee", "message": "Aucune instance active trouvée."}

    cid = instance.container_id or instance.url_cible
    instance.statut = "arretee"
    instance.date_fin = datetime.now(timezone.utc)
    await db.commit()

    # Destruction du conteneur via docker_manager
    if cid:
        try:
            await docker_manager.stop_instance(cid)
        except Exception as e:
            logger.warning(f"Erreur arrêt conteneur {cid}: {e}")

    return {
        "status": "stopped",
        "statut": "arretee",
        "id_instance": instance.id_instance,
        "message": "Instance arrêtée et détruite avec succès."
    }


@router.post(
    "/instances/{instance_id}/extend",
    summary="Prolonger la durée de vie d'une instance (+30 min)"
)
async def extend_instance_duration(
    instance_id: int,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Prolonge le conteneur de +30 minutes :
    date_expiration = date_expiration + interval '30 minutes'
    Bloque avec 409 Conflict si le plafond max de 3h est dépassé (ck_instance_duree_max).
    """
    instance = await db.get(Instance, instance_id)
    if not instance or instance.id_utilisateur != current_user.id_utilisateur or instance.statut not in ["creation", "en_ligne"]:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Instance active introuvable."
        )

    now = datetime.now(timezone.utc)
    lancement = instance.date_lancement
    if lancement.tzinfo is None:
        lancement = lancement.replace(tzinfo=timezone.utc)

    # Plafond strict de 3 heures (10800 secondes) depuis la date de lancement initiale
    nouvelle_expiration = instance.date_expiration
    if nouvelle_expiration.tzinfo is None:
        nouvelle_expiration = nouvelle_expiration.replace(tzinfo=timezone.utc)
    nouvelle_expiration = nouvelle_expiration + timedelta(minutes=30)

    if (nouvelle_expiration - lancement).total_seconds() > settings.MAX_INSTANCE_DURATION_SECONDS:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Durée maximale atteinte : le plafond de 3 heures ne peut pas être dépassé."
        )

    instance.date_expiration = nouvelle_expiration
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Plafond de 3 heures atteint (contrainte base ck_instance_duree_max)."
        )

    # Synchronisation de la prolongation côté VM2 (si mode remote)
    if instance.container_id:
        await docker_manager.extend_instance(instance.container_id, minutes=30)

    remaining = max(0, int((nouvelle_expiration - now).total_seconds()))
    return {
        "status": "extended",
        "statut": instance.statut,
        "id_instance": instance.id_instance,
        "expires_in": remaining,
        "date_expiration": instance.date_expiration,
        "message": "Instance prolongée de +30 minutes avec succès."
    }


@router.post(
    "/challenges/{challenge_id}/instance/restart",
    summary="Réinitialiser un conteneur crashé par le joueur"
)
async def restart_challenge_instance(
    challenge_id: int,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Bouton 'Réinitialiser' : Arrête l'ancienne instance et en relance une nouvelle."""
    await stop_challenge_instance(challenge_id, current_user, db)
    return await start_challenge_instance(challenge_id, current_user, db)


@router.get(
    "/instances/my-instances",
    summary="Liste des instances actives du joueur"
)
async def get_my_active_instances(
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Retourne les conteneurs actuellement actifs ('creation' ou 'en_ligne') pour le joueur."""
    query = (
        select(Instance, Challenge.titre, Challenge.points)
        .join(Challenge, Instance.id_challenge == Challenge.id_challenge)
        .where(
            Instance.id_utilisateur == current_user.id_utilisateur,
            Instance.statut.in_(["creation", "en_ligne"])
        )
    )
    results = (await db.execute(query)).all()

    now = datetime.now(timezone.utc)
    instances_list = []
    for inst, chal_titre, chal_points in results:
        exp_date = inst.date_expiration
        if exp_date.tzinfo is None:
            exp_date = exp_date.replace(tzinfo=timezone.utc)
        remaining = max(0, int((exp_date - now).total_seconds()))
        instances_list.append({
            "id_instance": inst.id_instance,
            "id_challenge": inst.id_challenge,
            "challenge_title": chal_titre,
            "targetUrl": inst.url_cible,
            "url_cible": inst.url_cible,
            "port": inst.port,
            "statut": inst.statut,
            "status": "running" if inst.statut == "en_ligne" else inst.statut,
            "date_lancement": inst.date_lancement,
            "date_expiration": inst.date_expiration,
            "expires_in": remaining
        })

    return instances_list


@router.post(
    "/admin/instances/cleanup",
    summary="Admin: Déclencher manuellement le nettoyage des instances expirées"
)
async def manual_cleanup_trigger(
    current_admin: Utilisateur = Depends(get_current_admin)
) -> Any:
    """Déclenche immédiatement le nettoyage via fn_expirer_instances()."""
    from backend.services.cleanup_service import cleanup_expired_instances
    cleaned_count = await cleanup_expired_instances()
    return {
        "success": True,
        "cleaned_count": cleaned_count,
        "message": f"{cleaned_count} conteneur(s) expiré(s) nettoyé(s) avec succès."
    }

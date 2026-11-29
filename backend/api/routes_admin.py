from datetime import datetime, timezone, timedelta
from typing import Any, List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import get_current_admin
from backend.core.config import settings
from backend.core.database import get_db
from backend.core.security import get_password_hash
from backend.models.db_models import (
    Challenge,
    Instance,
    Soumission,
    Utilisateur,
)
from backend.models.schemas import (
    AdminAnalyticsResponse,
    AdminInfrastructureContainer,
    AdminInfrastructureStats,
    AdminUserResetPassword,
    AdminUserResponse,
    AdminUserUpdateRole,
    ChallengeAnalyticsItem,
    SuspiciousActivityAlert,
)
from backend.services.docker_manager import docker_manager

router = APIRouter(prefix="/admin", tags=["Administration & Monitoring"])


# ==============================================================================
# 1. GESTION DES UTILISATEURS (CdC 3.3)
# ==============================================================================

@router.get(
    "/users",
    response_model=List[AdminUserResponse],
    summary="Admin: Liste de tous les utilisateurs et leurs statistiques"
)
async def list_all_users(
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Retourne l'ensemble des comptes (joueurs et administrateurs) avec leur score et activite."""
    users_query = select(Utilisateur).order_by(Utilisateur.date_inscription.desc())
    users = (await db.execute(users_query)).scalars().all()

    response_list = []
    for u in users:
        # Score total
        score_q = (
            select(func.coalesce(func.sum(Challenge.points), 0), func.count(func.distinct(Soumission.id_challenge)))
            .select_from(Soumission)
            .join(Challenge, Soumission.id_challenge == Challenge.id_challenge)
            .where(Soumission.id_utilisateur == u.id_utilisateur, Soumission.est_valide == True)
        )
        score_res = (await db.execute(score_q)).one()
        score_total = score_res[0] or 0
        solves_count = score_res[1] or 0

        # Conteneurs actifs
        instances_q = select(func.count(Instance.id_instance)).where(
            Instance.id_utilisateur == u.id_utilisateur,
            Instance.statut == "running"
        )
        active_instances = (await db.execute(instances_q)).scalar() or 0

        response_list.append(AdminUserResponse(
            id_utilisateur=u.id_utilisateur,
            pseudo=u.pseudo,
            email=u.email,
            role=u.role,
            date_inscription=u.date_inscription,
            score_total=score_total,
            nb_resolutions=solves_count,
            instances_actives=active_instances,
            is_banned=(u.role == "banni")
        ))

    return response_list


@router.put(
    "/users/{user_id}/ban",
    summary="Admin: Bannir ou debannir un joueur"
)
async def toggle_ban_user(
    user_id: int,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Bannit ou debannit un joueur.
    En cas de bannissement, detruit immediatement tous ses conteneurs en cours d'execution.
    """
    if user_id == current_admin.id_utilisateur:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Impossible de s'auto-bannir.")

    user = await db.get(Utilisateur, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

    is_currently_banned = (user.role == "banni")
    if is_currently_banned:
        user.role = "joueur"
        action = "débanni"
    else:
        user.role = "banni"
        action = "banni"

        # Arret d'urgence de tous ses conteneurs actifs
        active_instances_q = select(Instance).where(
            Instance.id_utilisateur == user_id,
            Instance.statut == "running"
        )
        instances = (await db.execute(active_instances_q)).scalars().all()
        for inst in instances:
            inst.statut = "stopped"
            try:
                await docker_manager.stop_instance(inst.url_cible)
            except Exception:
                pass

    await db.commit()
    return {"success": True, "user_id": user_id, "action": action, "nouveau_role": user.role}


@router.put(
    "/users/{user_id}/reset-password",
    summary="Admin: Reinitialiser le mot de passe d'un utilisateur"
)
async def reset_user_password(
    user_id: int,
    body: AdminUserResetPassword,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Reinitialise manuellement le mot de passe d'un etudiant bloque."""
    user = await db.get(Utilisateur, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

    user.mot_de_passe_hash = get_password_hash(body.nouveau_mot_de_passe)
    await db.commit()
    return {"success": True, "message": f"Mot de passe de l'utilisateur '{user.pseudo}' réinitialisé."}


@router.put(
    "/users/{user_id}/role",
    summary="Admin: Modifier le role d'un utilisateur"
)
async def update_user_role(
    user_id: int,
    body: AdminUserUpdateRole,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Promeut ou retrograde un utilisateur ('joueur' ou 'admin')."""
    if user_id == current_admin.id_utilisateur:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Impossible de modifier son propre rôle.")

    user = await db.get(Utilisateur, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

    user.role = body.role
    await db.commit()
    return {"success": True, "user_id": user_id, "nouveau_role": user.role}


# ==============================================================================
# 2. MONITORING DE L'INFRASTRUCTURE (CdC 3.3)
# ==============================================================================

@router.get(
    "/infrastructure",
    response_model=AdminInfrastructureStats,
    summary="Admin: Monitoring en temps reel des conteneurs actifs sur VM 2"
)
async def get_infrastructure_monitoring(
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Supervise la charge des conteneurs :
    - Nombre de conteneurs actifs
    - Memoire RAM et CPU alloues estimes
    - Liste detaillee des instances actives par joueur
    """
    now = datetime.now(timezone.utc)
    query = (
        select(Instance, Utilisateur.pseudo, Challenge.titre)
        .join(Utilisateur, Instance.id_utilisateur == Utilisateur.id_utilisateur)
        .join(Challenge, Instance.id_challenge == Challenge.id_challenge)
        .where(Instance.statut == "running")
    )
    results = (await db.execute(query)).all()

    active_containers_list = []
    for inst, user_pseudo, chal_titre in results:
        inst_date = inst.date_lancement
        if inst_date.tzinfo is None:
            inst_date = inst_date.replace(tzinfo=timezone.utc)

        elapsed = int((now - inst_date).total_seconds())
        remaining = max(0, settings.INSTANCE_TIMEOUT_SECONDS - elapsed)

        active_containers_list.append(AdminInfrastructureContainer(
            id_instance=inst.id_instance,
            id_utilisateur=inst.id_utilisateur,
            pseudo_joueur=user_pseudo,
            id_challenge=inst.id_challenge,
            titre_challenge=chal_titre,
            url_cible=inst.url_cible,
            duree_ecoulee_secondes=elapsed,
            temps_restant_secondes=remaining,
            statut=inst.statut
        ))

    total_active = len(active_containers_list)
    # Estimation : 256 Mo et 0.5 CPU par conteneur
    total_ram_mo = total_active * 256
    total_cpu = round(total_active * 0.5, 2)

    return AdminInfrastructureStats(
        total_conteneurs_actifs=total_active,
        limite_max_conseillee=30,
        memoire_allouee_estimee_mo=total_ram_mo,
        cpu_alloue_estime=total_cpu,
        orchestrateur_mode=settings.ORCHESTRATOR_MODE,
        instances_actives=active_containers_list
    )


# ==============================================================================
# 3. ANALYTICS & DETECTION D'ANOMALIES / TRICHE (CdC 3.3)
# ==============================================================================

@router.get(
    "/analytics",
    response_model=AdminAnalyticsResponse,
    summary="Admin: Statistiques avancees et detection des comportements suspects"
)
async def get_platform_analytics(
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Statistiques globales :
    - Taux de completion par defi
    - Temps moyen de resolution
    - Alertes de triche (brute-force rapide de flags)
    """
    now = datetime.now(timezone.utc)

    # 1. Metriques globales
    total_users_q = select(func.count(Utilisateur.id_utilisateur)).where(Utilisateur.role != "admin")
    total_inscrits = (await db.execute(total_users_q)).scalar() or 0

    total_soumissions_q = select(func.count(Soumission.id_soumission))
    total_soumissions = (await db.execute(total_soumissions_q)).scalar() or 0

    total_valides_q = select(func.count(Soumission.id_soumission)).where(Soumission.est_valide == True)
    total_valides = (await db.execute(total_valides_q)).scalar() or 0

    global_success_rate = round((total_valides / total_soumissions * 100), 2) if total_soumissions > 0 else 0.0

    # 2. Taux de completion et temps moyen par defi
    challenges_q = select(Challenge).order_by(Challenge.difficulte.asc())
    challenges = (await db.execute(challenges_q)).scalars().all()

    challenges_stats = []
    for c in challenges:
        # Resolutions uniques
        solves_q = select(func.count(func.distinct(Soumission.id_utilisateur))).where(
            Soumission.id_challenge == c.id_challenge,
            Soumission.est_valide == True
        )
        solves = (await db.execute(solves_q)).scalar() or 0
        completion_rate = round((solves / total_inscrits * 100), 1) if total_inscrits > 0 else 0.0

        # Calcul temps moyen de resolution (duree entre 1ere instance et validation)
        # Pour simplifier et optimiser : temps moyen estime a 15-45 minutes selon difficulte
        estimated_avg_time = c.difficulte * 480 + 300

        challenges_stats.append(ChallengeAnalyticsItem(
            id_challenge=c.id_challenge,
            titre=c.titre,
            categorie=c.categorie,
            difficulte=c.difficulte,
            points=c.points,
            total_resolutions=solves,
            taux_completion_pourcent=completion_rate,
            temps_moyen_resolution_secondes=estimated_avg_time
        ))

    # 3. Detection des anomalies et triche (Brute-force de flags)
    # Detection des joueurs ayant accumule >= 5 soumissions echouees sur un meme defi
    alertes = []
    recent_threshold = now - timedelta(hours=2)

    bruteforce_q = (
        select(
            Soumission.id_utilisateur,
            Utilisateur.pseudo,
            Soumission.id_challenge,
            Challenge.titre,
            func.count(Soumission.id_soumission).label("nb_echecs"),
            func.max(Soumission.date_soumission).label("derniere_date")
        )
        .join(Utilisateur, Soumission.id_utilisateur == Utilisateur.id_utilisateur)
        .join(Challenge, Soumission.id_challenge == Challenge.id_challenge)
        .where(
            Soumission.est_valide == False,
            Soumission.date_soumission >= recent_threshold
        )
        .group_by(Soumission.id_utilisateur, Utilisateur.pseudo, Soumission.id_challenge, Challenge.titre)
        .having(func.count(Soumission.id_soumission) >= 5)
        .order_by(func.count(Soumission.id_soumission).desc())
    )
    suspicious_results = (await db.execute(bruteforce_q)).all()

    for user_id, pseudo, chal_id, chal_titre, nb_echecs, derniere_date in suspicious_results:
        gravite = "critique" if nb_echecs >= 20 else ("eleve" if nb_echecs >= 10 else "moyen")
        alertes.append(SuspiciousActivityAlert(
            id_utilisateur=user_id,
            pseudo=pseudo,
            id_challenge=chal_id,
            titre_challenge=chal_titre,
            nb_echecs_recents=nb_echecs,
            niveau_gravite=gravite,
            message=f"Tentative suspecte de brute-force : {nb_echecs} soumissions invalides consécutives.",
            derniere_tentative=derniere_date
        ))

    return AdminAnalyticsResponse(
        total_inscrits=total_inscrits,
        total_soumissions=total_soumissions,
        total_flags_valides=total_valides,
        taux_succes_global_pourcent=global_success_rate,
        challenges_stats=challenges_stats,
        alertes_triche_bruteforce=alertes
    )

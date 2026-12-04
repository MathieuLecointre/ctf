from datetime import datetime, timezone, timedelta
import logging
from typing import Any, List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, text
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

logger = logging.getLogger("ctf.admin")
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
    """Retourne l'ensemble des comptes avec leur score, statut banni et conteneurs actifs."""
    users_query = select(Utilisateur).order_by(Utilisateur.date_inscription.desc())
    users = (await db.execute(users_query)).scalars().all()

    response_list = []
    for u in users:
        # Score total calculé via soumissions valides
        score_q = (
            select(
                func.coalesce(func.sum(Soumission.points_attribues), 0),
                func.count(func.distinct(Soumission.id_challenge))
            )
            .where(Soumission.id_utilisateur == u.id_utilisateur, Soumission.est_valide == True)
        )
        score_res = (await db.execute(score_q)).one()
        score_total = score_res[0] or 0
        solves_count = score_res[1] or 0

        # Conteneurs actifs
        instances_q = select(func.count(Instance.id_instance)).where(
            Instance.id_utilisateur == u.id_utilisateur,
            Instance.statut.in_(["creation", "en_ligne"])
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
            is_banned=u.est_banni
        ))

    return response_list


@router.put(
    "/users/{user_id}/ban",
    summary="Admin: Bannir ou débannir un joueur"
)
async def toggle_ban_user(
    user_id: int,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Bannit ou débannit un joueur (règle RG4 / est_banni = true).
    En cas de bannissement, détruit immédiatement tous ses conteneurs en cours d'exécution.
    """
    if user_id == current_admin.id_utilisateur:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Impossible de s'auto-bannir.")

    user = await db.get(Utilisateur, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

    now = datetime.now(timezone.utc)
    if user.est_banni:
        # Débannissement : est_banni = false et date_bannissement = NULL (contrainte ck_utilisateur_ban)
        user.est_banni = False
        user.date_bannissement = None
        user.motif_bannissement = None
        action = "débanni"
    else:
        # Bannissement : est_banni = true et date_bannissement obligatoire
        user.est_banni = True
        user.date_bannissement = now
        user.motif_bannissement = "Sanction administrateur (détection d'anomalie ou triche)"
        action = "banni"

        # Arrêt d'urgence de tous ses conteneurs actifs
        active_instances_q = select(Instance).where(
            Instance.id_utilisateur == user_id,
            Instance.statut.in_(["creation", "en_ligne"])
        )
        instances = (await db.execute(active_instances_q)).scalars().all()
        for inst in instances:
            cid = inst.container_id or inst.url_cible
            lancement = inst.date_lancement
            if lancement and lancement.tzinfo is None:
                lancement = lancement.replace(tzinfo=timezone.utc)
            inst.statut = "arretee"
            inst.date_fin = max(now, lancement) if lancement else now
            if cid:
                try:
                    stopped = await docker_manager.stop_instance(cid)
                    if not stopped:
                        logger.warning(
                            f"Ban user #{user_id} : arrêt conteneur {cid} (instance #{inst.id_instance}) retourné False."
                        )
                except Exception as stop_err:
                    logger.warning(
                        f"Ban user #{user_id} : échec arrêt conteneur {cid} (instance #{inst.id_instance}) : {stop_err}"
                    )

    await db.commit()
    return {"success": True, "user_id": user_id, "action": action, "est_banni": user.est_banni}


@router.put(
    "/users/{user_id}/reset-password",
    summary="Admin: Réinitialiser le mot de passe d'un utilisateur"
)
async def reset_user_password(
    user_id: int,
    body: AdminUserResetPassword,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Réinitialise manuellement le mot de passe d'un étudiant bloqué."""
    user = await db.get(Utilisateur, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

    user.mot_de_passe_hash = get_password_hash(body.nouveau_mot_de_passe)
    await db.commit()
    return {"success": True, "message": f"Mot de passe de l'utilisateur '{user.pseudo}' réinitialisé."}


@router.put(
    "/users/{user_id}/role",
    summary="Admin: Modifier le rôle d'un utilisateur"
)
async def update_user_role(
    user_id: int,
    body: AdminUserUpdateRole,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Promeut ou rétrograde un utilisateur ('joueur' ou 'admin')."""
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
    summary="Admin: Monitoring en temps réel des conteneurs actifs sur VM 2"
)
async def get_infrastructure_monitoring(
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Supervise la charge des conteneurs via v_instances_actives (ou fallback ORM) :
    - Nombre de conteneurs actifs
    - Mémoire RAM et CPU alloués estimés
    - Liste détaillée des instances actives par joueur
    """
    now = datetime.now(timezone.utc)
    active_containers_list = []
    total_ram_mo = 0
    total_cpu = 0.0

    try:
        # Essai via vue optimisée PostgreSQL v_instances_actives
        query = text("""
            SELECT id_instance, statut, pseudo, titre, container_id, url_cible,
                   date_lancement, date_expiration, temps_restant, ram_max_mo, cpu_max
            FROM v_instances_actives
        """)
        res = await db.execute(query)
        rows = res.fetchall()
        for r in rows:
            lancement = r[6]
            if lancement and lancement.tzinfo is None:
                lancement = lancement.replace(tzinfo=timezone.utc)
            elapsed = int((now - lancement).total_seconds()) if lancement else 0

            expiration = r[7]
            if expiration and expiration.tzinfo is None:
                expiration = expiration.replace(tzinfo=timezone.utc)
            remaining = max(0, int((expiration - now).total_seconds())) if expiration else 0

            total_ram_mo += int(r[9] or 128)
            total_cpu += float(r[10] or 0.5)

            active_containers_list.append(AdminInfrastructureContainer(
                id_instance=r[0],
                id_utilisateur=0,
                pseudo_joueur=r[2],
                id_challenge=0,
                titre_challenge=r[3],
                url_cible=r[5] or "http://pending.ctf.local",
                duree_ecoulee_secondes=elapsed,
                temps_restant_secondes=remaining,
                statut=r[1]
            ))
    except Exception:
        # Fallback ORM
        fallback_query = (
            select(Instance, Utilisateur.pseudo, Challenge.titre, Challenge.ram_max_mo, Challenge.cpu_max)
            .join(Utilisateur, Instance.id_utilisateur == Utilisateur.id_utilisateur)
            .join(Challenge, Instance.id_challenge == Challenge.id_challenge)
            .where(Instance.statut.in_(["creation", "en_ligne", "running"]))
        )
        results = (await db.execute(fallback_query)).all()
        for inst, user_pseudo, chal_titre, ram_mo, cpu_val in results:
            inst_date = inst.date_lancement
            if inst_date.tzinfo is None:
                inst_date = inst_date.replace(tzinfo=timezone.utc)
            elapsed = int((now - inst_date).total_seconds())

            exp_date = inst.date_expiration
            if exp_date.tzinfo is None:
                exp_date = exp_date.replace(tzinfo=timezone.utc)
            remaining = max(0, int((exp_date - now).total_seconds()))

            total_ram_mo += int(ram_mo or 128)
            total_cpu += float(cpu_val or 0.5)

            active_containers_list.append(AdminInfrastructureContainer(
                id_instance=inst.id_instance,
                id_utilisateur=inst.id_utilisateur,
                pseudo_joueur=user_pseudo,
                id_challenge=inst.id_challenge,
                titre_challenge=chal_titre,
                url_cible=inst.url_cible or "http://pending.ctf.local",
                duree_ecoulee_secondes=elapsed,
                temps_restant_secondes=remaining,
                statut=inst.statut
            ))

    total_active = len(active_containers_list)
    total_cpu = round(total_cpu, 2)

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
    summary="Admin: Statistiques avancées et détection des comportements suspects"
)
async def get_platform_analytics(
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Statistiques globales et anti-triche :
    - Taux de complétion par défi
    - Alertes brute-force (vue v_detection_bruteforce)
    """
    now = datetime.now(timezone.utc)

    # 1. Métriques globales
    total_users_q = select(func.count(Utilisateur.id_utilisateur)).where(Utilisateur.role != "admin")
    total_inscrits = (await db.execute(total_users_q)).scalar() or 0

    total_soumissions_q = select(func.count(Soumission.id_soumission))
    total_soumissions = (await db.execute(total_soumissions_q)).scalar() or 0

    total_valides_q = select(func.count(Soumission.id_soumission)).where(Soumission.est_valide == True)
    total_valides = (await db.execute(total_valides_q)).scalar() or 0

    global_success_rate = round((total_valides / total_soumissions * 100), 2) if total_soumissions > 0 else 0.0

    # 2. Statistiques par défi
    challenges_q = select(Challenge).order_by(Challenge.difficulte.asc())
    challenges = (await db.execute(challenges_q)).scalars().all()

    challenges_stats = []
    for c in challenges:
        solves_q = select(func.count(func.distinct(Soumission.id_utilisateur))).where(
            Soumission.id_challenge == c.id_challenge,
            Soumission.est_valide == True
        )
        solves = (await db.execute(solves_q)).scalar() or 0
        completion_rate = round((solves / total_inscrits * 100), 1) if total_inscrits > 0 else 0.0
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

    # 3. Détection de brute-force (vue v_detection_bruteforce ou fallback)
    alertes = []
    try:
        bf_query = text("""
            SELECT id_utilisateur, pseudo, est_banni, pic_echecs_par_minute,
                   total_echecs, nb_defis_vises, premiere_tentative, derniere_tentative, niveau_alerte
            FROM v_detection_bruteforce
            WHERE niveau_alerte IN ('SUSPECT', 'CRITIQUE')
        """)
        bf_res = await db.execute(bf_query)
        for row in bf_res.fetchall():
            gravite = "critique" if row[8] == "CRITIQUE" else "eleve"
            alertes.append(SuspiciousActivityAlert(
                id_utilisateur=row[0],
                pseudo=row[1],
                id_challenge=0,
                titre_challenge=f"{row[5]} défi(s) ciblé(s)",
                nb_echecs_recents=row[3],
                niveau_gravite=gravite,
                message=f"Alerte {row[8]} : Pic de {row[3]} échecs/min ({row[4]} au total).",
                derniere_tentative=row[7] or now
            ))
    except Exception:
        # Fallback ORM
        recent_threshold = now - timedelta(hours=2)
        fallback_bf = (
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
            .where(Soumission.est_valide == False, Soumission.date_soumission >= recent_threshold)
            .group_by(Soumission.id_utilisateur, Utilisateur.pseudo, Soumission.id_challenge, Challenge.titre)
            .having(func.count(Soumission.id_soumission) >= 5)
        )
        suspicious_results = (await db.execute(fallback_bf)).all()
        for user_id, pseudo, chal_id, chal_titre, nb_echecs, derniere_date in suspicious_results:
            gravite = "critique" if nb_echecs >= 20 else ("eleve" if nb_echecs >= 10 else "moyen")
            alertes.append(SuspiciousActivityAlert(
                id_utilisateur=user_id,
                pseudo=pseudo,
                id_challenge=chal_id,
                titre_challenge=chal_titre,
                nb_echecs_recents=nb_echecs,
                niveau_gravite=gravite,
                message=f"Tentative suspecte de brute-force : {nb_echecs} soumissions invalides.",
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

from datetime import datetime, timezone
import hashlib
import ipaddress
import logging
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import (
    get_current_admin,
    get_current_user,
    oauth2_scheme_optional,
)
from backend.core.database import get_db
from backend.core.rate_limiter import rate_limit
from backend.core.security import decode_access_token, is_valid_flag_format, verify_flag
from backend.models.db_models import (
    Categorie,
    Challenge,
    Instance,
    Soumission,
    Utilisateur,
)
from backend.models.schemas import (
    ChallengeAdmin,
    ChallengeCreate,
    ChallengeUpdate,
)
from backend.services.docker_manager import docker_manager
from backend.services.websocket_mgr import scoreboard_ws_manager

logger = logging.getLogger("ctf.challenges")
router = APIRouter(tags=["Challenges"])


async def get_optional_user(
    token: Optional[str] = Depends(oauth2_scheme_optional),
    db: AsyncSession = Depends(get_db),
) -> Optional[Utilisateur]:
    """Récupère l'utilisateur si un token JWT valide est présent, sinon None (sans erreur 401)."""
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload:
        return None
    try:
        user_id = int(payload.get("sub", 0))
        return await db.get(Utilisateur, user_id)
    except Exception:
        return None


def _sanitize_ip(raw_ip: Optional[str]) -> Optional[str]:
    """Garantit une adresse IP valide pour le type PostgreSQL INET (ou None)."""
    if not raw_ip:
        return None
    candidate = raw_ip.split(",")[0].strip()
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


# ==============================================================================
# ENDPOINTS PUBLICS / JOUEURS
# ==============================================================================

@router.get(
    "/challenges",
    summary="Catalogue des défis CTF (avec statut de résolution)"
)
async def list_challenges(
    category: Optional[str] = Query(None, description="Filtre par catégorie"),
    difficulty: Optional[int] = Query(None, ge=1, le=5, description="Filtre par difficulté (1-5)"),
    current_user: Optional[Utilisateur] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Retourne la liste des défis accessibles aux joueurs (actifs uniquement pour les non-admins).
    Les flags et images Docker sont masqués par sécurité.
    """
    query = select(Challenge).join(Categorie, Challenge.id_categorie == Categorie.id_categorie)

    if not current_user or current_user.role != "admin":
        query = query.where(Challenge.est_actif == True)

    if category and category != "ALL":
        query = query.where(Categorie.nom.ilike(f"%{category}%"))
    if difficulty:
        query = query.where(Challenge.difficulte == difficulty)

    query = query.order_by(Challenge.difficulte.asc(), Challenge.points.asc())
    result = await db.execute(query)
    challenges = result.scalars().all()

    solved_challenge_ids = set()
    if current_user:
        solved_query = select(Soumission.id_challenge).where(
            Soumission.id_utilisateur == current_user.id_utilisateur,
            Soumission.est_valide == True
        )
        solved_res = await db.execute(solved_query)
        solved_challenge_ids = set(solved_res.scalars().all())

    response_list = []
    for c in challenges:
        is_solved = c.id_challenge in solved_challenge_ids
        cat_nom = c.categorie
        response_list.append({
            "id": c.id_challenge,
            "id_challenge": c.id_challenge,
            "title": c.titre,
            "titre": c.titre,
            "description": c.description,
            "category": cat_nom,
            "categorie": cat_nom,
            "difficulty": c.difficulte,
            "difficulte": c.difficulte,
            "points": c.points,
            "type_acces": c.type_acces,
            "type_flag": c.type_flag,
            "fichier_url": c.fichier_url,
            "duree_instance_min": c.duree_instance_min,
            "timeout_minutes": c.duree_instance_min,
            "timeoutMinutes": c.duree_instance_min,
            "is_solved": is_solved,
            "est_resolu": is_solved,
            "est_actif": c.est_actif,
            "is_active": c.est_actif,
            "isActive": c.est_actif,
            "dockerImage": c.image_docker if current_user and current_user.role == "admin" else None,
        })

    return response_list


@router.get(
    "/challenges/{challenge_id}",
    summary="Détails d'un défi spécifique"
)
async def get_challenge_details(
    challenge_id: int,
    current_user: Optional[Utilisateur] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Retourne la fiche détaillée d'un défi."""
    challenge = await db.get(Challenge, challenge_id)
    if not challenge or (not challenge.est_actif and (not current_user or current_user.role != "admin")):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Défi introuvable ou inactif."
        )

    is_solved = False
    if current_user:
        solved_query = select(Soumission).where(
            Soumission.id_utilisateur == current_user.id_utilisateur,
            Soumission.id_challenge == challenge_id,
            Soumission.est_valide == True
        )
        is_solved = (await db.execute(solved_query)).scalar_one_or_none() is not None

    cat_nom = challenge.categorie
    return {
        "id": challenge.id_challenge,
        "id_challenge": challenge.id_challenge,
        "title": challenge.titre,
        "titre": challenge.titre,
        "description": challenge.description,
        "category": cat_nom,
        "categorie": cat_nom,
        "difficulty": challenge.difficulte,
        "difficulte": challenge.difficulte,
        "points": challenge.points,
        "type_acces": challenge.type_acces,
        "type_flag": challenge.type_flag,
        "fichier_url": challenge.fichier_url,
        "duree_instance_min": challenge.duree_instance_min,
        "timeout_minutes": challenge.duree_instance_min,
        "timeoutMinutes": challenge.duree_instance_min,
        "is_solved": is_solved,
        "est_resolu": is_solved,
        "est_actif": challenge.est_actif,
        "is_active": challenge.est_actif,
        "isActive": challenge.est_actif,
        "dockerImage": challenge.image_docker if current_user and current_user.role == "admin" else None
    }


# ==============================================================================
# VALIDATION DE FLAG (SOUMISSION)
# ==============================================================================

async def _stop_active_instance_after_solve(
    db: AsyncSession,
    user_id: int,
    challenge_id: int,
) -> bool:
    """Arrête automatiquement l'instance active du joueur après validation d'un flag correct."""
    active_inst_query = select(Instance).where(
        Instance.id_utilisateur == user_id,
        Instance.id_challenge == challenge_id,
        Instance.statut.in_(["creation", "en_ligne"]),
    )
    active_inst = (await db.execute(active_inst_query)).scalar_one_or_none()
    if not active_inst:
        return False

    cid = active_inst.container_id or active_inst.url_cible
    now = datetime.now(timezone.utc)
    lancement = active_inst.date_lancement
    if lancement and lancement.tzinfo is None:
        lancement = lancement.replace(tzinfo=timezone.utc)
    active_inst.statut = "arretee"
    active_inst.date_fin = max(now, lancement) if lancement else now
    await db.commit()

    if cid:
        try:
            stopped = await docker_manager.stop_instance(cid)
            if not stopped:
                logger.warning(
                    f"Arrêt auto après flag : l'orchestrateur a retourné False pour le conteneur {cid} "
                    f"(instance #{active_inst.id_instance}, user #{user_id})."
                )
        except Exception as stop_err:
            logger.warning(
                f"Arrêt auto après flag : échec DELETE conteneur {cid} "
                f"(instance #{active_inst.id_instance}, user #{user_id}) : {stop_err}"
            )
    return True


@router.post(
    "/challenges/{challenge_id}/flag",
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60, action="flag_submit"))],
    summary="Validation d'un flag pour un défi"
)
async def submit_challenge_flag(
    challenge_id: int,
    payload: dict,
    request: Request,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Soumission et validation d'un flag :
    - Vérifie que le joueur n'est pas banni (403).
    - Vérifie le format Regex CTF{...}.
    - Vérifie le flag via verify_flag() (HMAC si dynamique, SHA-256 si statique) AVANT de vérifier un éventuel doublon.
    - Enregistre dans SOUMISSION avec l'IP réelle (X-Forwarded-For, type INET).
    - En base PostgreSQL, le trigger calcule points_attribues (First Blood + défi du jour) et badges.
    - Arrête automatiquement le conteneur du joueur dès validation d'un flag correct (y compris en re-validation / démo).
    - Notifie en direct le Scoreboard via WebSocket lors de la première validation.
    """
    if current_user.est_banni:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Votre compte est banni. Soumission refusée."
        )

    flag = payload.get("flag") or payload.get("flag_soumis")
    if not flag:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le champ 'flag' est requis."
        )

    clean_flag = flag.strip()

    if not is_valid_flag_format(clean_flag):
        return {
            "is_valid": False,
            "est_valide": False,
            "points_awarded": 0,
            "message": "Format de flag invalide. La syntaxe doit être CTF{...}."
        }

    challenge = await db.get(Challenge, challenge_id)
    if not challenge or not challenge.est_actif:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Défi introuvable ou inactif.")

    # Vérifier le flag AVANT de vérifier s'il a déjà été résolu :
    # un faux flag ne doit JAMAIS être accepté, même si le joueur a déjà validé le défi par le passé.
    is_correct = verify_flag(
        clean_flag,
        challenge.type_flag,
        challenge.flag_hash,
        current_user.id_utilisateur,
        challenge.id_challenge
    )

    already_solved_query = select(Soumission).where(
        Soumission.id_utilisateur == current_user.id_utilisateur,
        Soumission.id_challenge == challenge_id,
        Soumission.est_valide == True
    )
    already_solved = (await db.execute(already_solved_query)).scalar_one_or_none()

    if is_correct and already_solved:
        await _stop_active_instance_after_solve(db, current_user.id_utilisateur, challenge_id)
        return {
            "is_valid": True,
            "est_valide": True,
            "already_solved": True,
            "points_awarded": 0,
            "message": "Flag valide ! Défi déjà résolu (aucun point supplémentaire).",
            "is_first_blood": False
        }

    raw_ip = request.headers.get("X-Forwarded-For") or (request.client.host if request.client else None)
    client_ip = _sanitize_ip(raw_ip)

    soumission = Soumission(
        id_utilisateur=current_user.id_utilisateur,
        id_challenge=challenge_id,
        flag_soumis=clean_flag if not is_correct else None,
        est_valide=is_correct,
        adresse_ip=client_ip
    )
    db.add(soumission)

    try:
        await db.commit()
        await db.refresh(soumission)
    except (IntegrityError, DBAPIError) as exc:
        await db.rollback()
        err_str = str(exc)
        if "uq_soumission_valide" in err_str:
            await _stop_active_instance_after_solve(db, current_user.id_utilisateur, challenge_id)
            return {
                "is_valid": True,
                "est_valide": True,
                "already_solved": True,
                "points_awarded": 0,
                "message": "Flag valide ! Défi déjà résolu (aucun point supplémentaire).",
                "is_first_blood": False
            }
        if "joueur_banni" in err_str:
            raise HTTPException(status_code=403, detail="Joueur banni : soumission refusée.")
        if "defi_inactif" in err_str:
            raise HTTPException(status_code=404, detail="Défi désactivé : soumission refusée.")
        raise HTTPException(status_code=400, detail="Erreur lors de l'enregistrement de la soumission.")

    if not is_correct:
        return {
            "is_valid": False,
            "est_valide": False,
            "points_awarded": 0,
            "message": "Flag incorrect. Analysez attentivement les indices et les requêtes."
        }

    points_awarded = soumission.points_attribues
    if points_awarded == 0:
        points_awarded = challenge.points
        soumission.points_attribues = points_awarded
        await db.commit()

    is_first_blood = points_awarded > challenge.points

    # Arrêt automatique du conteneur du joueur pour libérer les ressources
    await _stop_active_instance_after_solve(db, current_user.id_utilisateur, challenge_id)

    try:
        await scoreboard_ws_manager.notify_flag_solved(
            username=current_user.pseudo,
            challenge_title=challenge.titre,
            points=points_awarded,
            is_first_blood=is_first_blood
        )
    except Exception as ws_err:
        logger.warning(f"Notification WebSocket échouée après validation (user #{current_user.id_utilisateur}) : {ws_err}")

    return {
        "is_valid": True,
        "est_valide": True,
        "already_solved": False,
        "points_awarded": points_awarded,
        "is_first_blood": is_first_blood,
        "message": f"Bravo ! Flag validé avec succès (+{points_awarded} pts) !" + (" [FIRST BLOOD 🩸]" if is_first_blood else "")
    }


# ==============================================================================
# CRUD ADMINISTRATEUR (/admin/challenges)
# ==============================================================================

@router.post(
    "/admin/challenges",
    response_model=ChallengeAdmin,
    status_code=status.HTTP_201_CREATED,
    summary="Admin: Créer un nouveau défi"
)
async def admin_create_challenge(
    chal_in: ChallengeCreate,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Crée un défi en respectant toutes les contraintes CHECK PostgreSQL 16 v1.4."""
    cat_name = chal_in.categorie or "Web"
    cat_query = select(Categorie).where(Categorie.nom.ilike(cat_name))
    cat = (await db.execute(cat_query)).scalar_one_or_none()
    id_cat = cat.id_categorie if cat else 1

    type_acces = chal_in.type_acces or ("web" if cat_name.lower() == "web" else "fichier")
    type_flag = "dynamique" if (type_acces == "web" and chal_in.type_flag == "dynamique") else "statique"

    # Contrainte ck_challenge_flag_coherent : (type_flag = 'statique') = (flag_hash IS NOT NULL)
    flag_hash = None
    if type_flag == "statique":
        if not chal_in.flag_attendu:
            raise HTTPException(status_code=400, detail="Un flag est requis pour un défi statique.")
        flag_hash = hashlib.sha256(chal_in.flag_attendu.strip().encode("utf-8")).hexdigest()

    image_docker = None if type_acces == "fichier" else (chal_in.image_docker.strip() if chal_in.image_docker else None)
    fichier_url = chal_in.fichier_url.strip() if (type_acces == "fichier" and chal_in.fichier_url) else None

    new_chal = Challenge(
        titre=chal_in.titre,
        description=chal_in.description,
        id_categorie=id_cat,
        id_auteur=current_admin.id_utilisateur,
        difficulte=chal_in.difficulte,
        points=chal_in.points,
        type_flag=type_flag,
        flag_hash=flag_hash,
        image_docker=image_docker,
        type_acces=type_acces,
        fichier_url=fichier_url,
        port_interne=8080 if type_acces == "web" else 80,
        duree_instance_min=chal_in.duree_instance_min or 60,
        est_actif=chal_in.est_actif if chal_in.est_actif is not None else True
    )
    db.add(new_chal)
    try:
        await db.commit()
        await db.refresh(new_chal)
    except (IntegrityError, DBAPIError) as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=f"Impossible de créer le défi (conflit ou contrainte) : {exc}")
    return new_chal


@router.put(
    "/admin/challenges/{challenge_id}",
    response_model=ChallengeAdmin,
    summary="Admin: Modifier un défi existant"
)
async def admin_update_challenge(
    challenge_id: int,
    chal_in: ChallengeUpdate,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Met à jour les informations d'un défi."""
    chal = await db.get(Challenge, challenge_id)
    if not chal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Défi introuvable.")

    update_data = chal_in.model_dump(exclude_unset=True)
    if "categorie" in update_data and update_data["categorie"]:
        cat_name = update_data.pop("categorie")
        cat_query = select(Categorie).where(Categorie.nom.ilike(cat_name))
        cat = (await db.execute(cat_query)).scalar_one_or_none()
        if cat:
            chal.id_categorie = cat.id_categorie

    if "flag_attendu" in update_data:
        raw_flag = update_data.pop("flag_attendu")
        if raw_flag and chal.type_flag == "statique":
            chal.flag_hash = hashlib.sha256(raw_flag.strip().encode("utf-8")).hexdigest()

    for field, value in update_data.items():
        if value is not None and hasattr(chal, field) and field not in ("categorie", "flag", "title", "category", "difficulty", "dockerImage", "timeout_minutes", "timeoutMinutes", "is_active", "isActive"):
            setattr(chal, field, value)

    try:
        await db.commit()
        await db.refresh(chal)
    except (IntegrityError, DBAPIError) as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=f"Impossible de modifier le défi : {exc}")
    return chal


@router.patch(
    "/admin/challenges/{challenge_id}/status",
    summary="Admin: Activer ou désactiver un défi (sans supprimer l'historique)"
)
async def admin_toggle_challenge_status(
    challenge_id: int,
    payload: dict,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Active ou masque un défi (règle RG5 / utilisé par AdminChallengesView.vue)."""
    chal = await db.get(Challenge, challenge_id)
    if not chal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Défi introuvable.")

    raw_active = payload.get("is_active")
    if raw_active is None:
        raw_active = payload.get("est_actif")
    if raw_active is None:
        raw_active = payload.get("isActive")
    if raw_active is None:
        raw_active = not chal.est_actif

    chal.est_actif = bool(raw_active)
    await db.commit()
    return {
        "success": True,
        "id": chal.id_challenge,
        "id_challenge": chal.id_challenge,
        "est_actif": chal.est_actif,
        "is_active": chal.est_actif,
        "isActive": chal.est_actif,
    }


@router.delete(
    "/admin/challenges/{challenge_id}",
    summary="Admin: Désactiver un défi"
)
async def admin_delete_challenge(
    challenge_id: int,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Désactive un défi (conforme à la règle RG5 / Abdellah : pas de suppression d'historique)."""
    chal = await db.get(Challenge, challenge_id)
    if not chal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Défi introuvable.")

    chal.est_actif = False
    await db.commit()
    return {"success": True, "message": f"Défi {challenge_id} désactivé avec succès."}

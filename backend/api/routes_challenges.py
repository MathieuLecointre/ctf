from datetime import datetime, timezone
import hashlib
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import get_current_admin, get_current_user, oauth2_scheme
from backend.core.database import get_db
from backend.core.rate_limiter import rate_limit
from backend.core.security import decode_access_token, is_valid_flag_format, verify_flag
from backend.models.db_models import (
    Badge,
    Categorie,
    Challenge,
    Instance,
    ObtentionBadge,
    Soumission,
    Utilisateur,
)
from backend.models.schemas import (
    ChallengeAdmin,
    ChallengeCreate,
    ChallengePublic,
    ChallengeUpdate,
)
from backend.services.docker_manager import docker_manager
from backend.services.websocket_mgr import scoreboard_ws_manager

router = APIRouter(tags=["Challenges"])


async def get_optional_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> Optional[Utilisateur]:
    """Récupère l'utilisateur si un token JWT valide est présent, sinon None."""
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
    # 1. Requête de base
    query = select(Challenge).join(Categorie, Challenge.id_categorie == Categorie.id_categorie)
    
    # Seuls les admins voient les défis désactivés
    if not current_user or current_user.role != "admin":
        query = query.where(Challenge.est_actif == True)

    if category and category != "ALL":
        query = query.where(Categorie.nom.ilike(f"%{category}%"))
    if difficulty:
        query = query.where(Challenge.difficulte == difficulty)

    query = query.order_by(Challenge.difficulte.asc(), Challenge.points.asc())
    result = await db.execute(query)
    challenges = result.scalars().all()

    # 2. Récupération des défis résolus par le joueur connecté
    solved_challenge_ids = set()
    if current_user:
        solved_query = select(Soumission.id_challenge).where(
            Soumission.id_utilisateur == current_user.id_utilisateur,
            Soumission.est_valide == True
        )
        solved_res = await db.execute(solved_query)
        solved_challenge_ids = set(solved_res.scalars().all())

    # 3. Format de réponse compatible Vue 3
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
            "is_solved": is_solved,
            "est_resolu": is_solved,
            "est_actif": c.est_actif,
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
        "is_solved": is_solved,
        "est_resolu": is_solved,
        "est_actif": challenge.est_actif,
        "dockerImage": challenge.image_docker if current_user and current_user.role == "admin" else None
    }


# ==============================================================================
# VALIDATION DE FLAG (SOUMISSION)
# ==============================================================================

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
    - Vérifie le flag via verify_flag() (recalcule HMAC si dynamique, SHA-256 si statique).
    - Enregistre dans SOUMISSION avec l'IP réelle du joueur (via X-Forwarded-For).
    - En base PostgreSQL, le trigger calcule points_attribues (First Blood inclus) et badges automatiques.
    - Arrête automatiquement le conteneur du joueur dès validation.
    - Notifie en direct le Scoreboard via WebSocket.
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

    # 1. Vérification format Regex CTF{...}
    if not is_valid_flag_format(clean_flag):
        return {
            "is_valid": False,
            "est_valide": False,
            "points_awarded": 0,
            "message": "Format de flag invalide. La syntaxe doit être CTF{...}."
        }

    # 2. Récupération du challenge
    challenge = await db.get(Challenge, challenge_id)
    if not challenge or not challenge.est_actif:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Défi introuvable ou inactif.")

    # 3. Vérification si déjà résolu par le joueur (idempotence)
    already_solved_query = select(Soumission).where(
        Soumission.id_utilisateur == current_user.id_utilisateur,
        Soumission.id_challenge == challenge_id,
        Soumission.est_valide == True
    )
    already_solved = (await db.execute(already_solved_query)).scalar_one_or_none()
    if already_solved:
        return {
            "is_valid": True,
            "est_valide": True,
            "points_awarded": 0,
            "message": "Flag déjà validé ! Vous avez déjà obtenu les points pour ce défi.",
            "is_first_blood": False
        }

    # 4. Vérification cryptographique du flag (statique ou dynamique)
    is_correct = verify_flag(
        clean_flag,
        challenge.type_flag,
        challenge.flag_hash,
        current_user.id_utilisateur,
        challenge.id_challenge
    )

    # Récupération IP client réelle (Traefik X-Forwarded-For)
    client_ip = request.headers.get("X-Forwarded-For")
    if client_ip:
        client_ip = client_ip.split(",")[0].strip()
    elif request.client:
        client_ip = request.client.host
    else:
        client_ip = "127.0.0.1"

    # Enregistrement de la soumission
    # Règle RG8 / contrainte ck_soumission_flag_clair : si correct, flag_soumis = NULL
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
    except IntegrityError as exc:
        await db.rollback()
        err_str = str(exc)
        if "uq_soumission_valide" in err_str:
            return {
                "is_valid": True,
                "est_valide": True,
                "points_awarded": 0,
                "message": "Flag déjà validé !",
                "is_first_blood": False
            }
        elif "joueur_banni" in err_str:
            raise HTTPException(status_code=403, detail="Joueur banni : soumission refusée.")
        elif "defi_inactif" in err_str:
            raise HTTPException(status_code=404, detail="Défi désactivé : soumission refusée.")
        raise HTTPException(status_code=400, detail="Erreur lors de l'enregistrement de la soumission.")

    if not is_correct:
        return {
            "is_valid": False,
            "est_valide": False,
            "points_awarded": 0,
            "message": "Flag incorrect. Analysez attentivement les indices et les requêtes."
        }

    # En PostgreSQL, points_attribues (avec First Blood + bonus jour) est calculé par le trigger
    points_awarded = soumission.points_attribues
    # Fallback pour environnement de test SQLite sans triggers
    if points_awarded == 0:
        points_awarded = challenge.points
        soumission.points_attribues = points_awarded
        await db.commit()

    is_first_blood = points_awarded > challenge.points

    # 5. Arrêt automatique du conteneur du joueur pour libérer les ressources
    active_inst_query = select(Instance).where(
        Instance.id_utilisateur == current_user.id_utilisateur,
        Instance.id_challenge == challenge_id,
        Instance.statut.in_(["creation", "en_ligne"])
    )
    active_inst = (await db.execute(active_inst_query)).scalar_one_or_none()
    if active_inst:
        cid = active_inst.container_id or active_inst.url_cible
        active_inst.statut = "arretee"
        active_inst.date_fin = datetime.now(timezone.utc)
        await db.commit()
        if cid:
            try:
                await docker_manager.stop_instance(cid)
            except Exception:
                pass

    # 6. Notification en direct WebSockets
    try:
        await scoreboard_ws_manager.notify_flag_solved(
            username=current_user.pseudo,
            challenge_title=challenge.titre,
            points=points_awarded,
            is_first_blood=is_first_blood
        )
    except Exception:
        pass

    return {
        "is_valid": True,
        "est_valide": True,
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
    """Crée un défi en base avec sa catégorie, son type de flag et son image Docker."""
    # Lookup categorie
    cat_name = chal_in.categorie or "Web"
    cat_query = select(Categorie).where(Categorie.nom.ilike(cat_name))
    cat = (await db.execute(cat_query)).scalar_one_or_none()
    id_cat = cat.id_categorie if cat else 1

    # Calcul flag_hash si flag fourni
    flag_hash = None
    if chal_in.flag_attendu:
        flag_hash = hashlib.sha256(chal_in.flag_attendu.strip().encode("utf-8")).hexdigest()

    new_chal = Challenge(
        titre=chal_in.titre,
        description=chal_in.description,
        id_categorie=id_cat,
        id_auteur=current_admin.id_utilisateur,
        difficulte=chal_in.difficulte,
        points=chal_in.points,
        type_flag="dynamique" if cat_name.lower() == "web" else "statique",
        flag_hash=flag_hash,
        image_docker=chal_in.image_docker.strip() if chal_in.image_docker else None,
        type_acces="web" if cat_name.lower() == "web" else "fichier",
        port_interne=8080 if cat_name.lower() == "web" else 80,
        duree_instance_min=60,
        est_actif=True
    )
    db.add(new_chal)
    await db.commit()
    await db.refresh(new_chal)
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
    if "categorie" in update_data:
        cat_name = update_data.pop("categorie")
        cat_query = select(Categorie).where(Categorie.nom.ilike(cat_name))
        cat = (await db.execute(cat_query)).scalar_one_or_none()
        if cat:
            chal.id_categorie = cat.id_categorie

    if "flag_attendu" in update_data and update_data["flag_attendu"]:
        raw_flag = update_data.pop("flag_attendu")
        chal.flag_hash = hashlib.sha256(raw_flag.strip().encode("utf-8")).hexdigest()

    for field, value in update_data.items():
        if hasattr(chal, field):
            setattr(chal, field, value)

    await db.commit()
    await db.refresh(chal)
    return chal


@router.delete(
    "/admin/challenges/{challenge_id}",
    summary="Admin: Désactiver ou supprimer un défi"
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

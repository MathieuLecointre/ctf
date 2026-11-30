from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import get_current_admin, get_current_user, oauth2_scheme
from backend.core.database import get_db
from backend.core.rate_limiter import rate_limit
from backend.core.security import decode_access_token, is_valid_flag_format
from backend.models.db_models import (
    Badge,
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
    """Recupere l'utilisateur si un token JWT valide est present, sinon None."""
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
    summary="Catalogue des defis CTF (avec statut de resolution)"
)
async def list_challenges(
    category: Optional[str] = Query(None, description="Filtre par categorie"),
    difficulty: Optional[int] = Query(None, ge=1, le=5, description="Filtre par difficulte (1-5)"),
    current_user: Optional[Utilisateur] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Retourne la liste des defis accessibles aux joueurs.
    Les flags attendus et images Docker sont masques par securite.
    Indique 'is_solved = True' si le joueur connecte a deja resolu le defi.
    """
    query = select(Challenge)
    if category and category != "ALL":
        query = query.where(Challenge.categorie.ilike(f"%{category}%"))
    if difficulty:
        query = query.where(Challenge.difficulte == difficulty)

    query = query.order_by(Challenge.difficulte.asc(), Challenge.points.asc())
    result = await db.execute(query)
    challenges = result.scalars().all()

    # Recuperer les IDs des defis resolus par l'utilisateur connecte
    solved_challenge_ids = set()
    if current_user:
        solved_query = (
            select(Soumission.id_challenge)
            .where(
                Soumission.id_utilisateur == current_user.id_utilisateur,
                Soumission.est_valide == True
            )
        )
        solved_res = await db.execute(solved_query)
        solved_challenge_ids = set(solved_res.scalars().all())

    # Format de reponse bilingue (compatible template Vue 3 et conventions backend)
    response_list = []
    for c in challenges:
        is_solved = c.id_challenge in solved_challenge_ids
        response_list.append({
            "id": c.id_challenge,
            "id_challenge": c.id_challenge,
            "title": c.titre,
            "titre": c.titre,
            "description": c.description,
            "category": c.categorie,
            "categorie": c.categorie,
            "difficulty": c.difficulte,
            "difficulte": c.difficulte,
            "points": c.points,
            "is_solved": is_solved,
            "est_resolu": is_solved,
            "dockerImage": c.image_docker if current_user and current_user.role == "admin" else None,
        })

    return response_list


@router.get(
    "/challenges/{challenge_id}",
    summary="Details d'un defi specifique"
)
async def get_challenge_details(
    challenge_id: int,
    current_user: Optional[Utilisateur] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Consulte les details d'un defi specifique."""
    challenge = await db.get(Challenge, challenge_id)
    if not challenge:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Défi introuvable."
        )

    is_solved = False
    if current_user:
        solved_query = select(Soumission).where(
            Soumission.id_utilisateur == current_user.id_utilisateur,
            Soumission.id_challenge == challenge_id,
            Soumission.est_valide == True
        )
        is_solved = (await db.execute(solved_query)).scalar_one_or_none() is not None

    return {
        "id": challenge.id_challenge,
        "id_challenge": challenge.id_challenge,
        "title": challenge.titre,
        "titre": challenge.titre,
        "description": challenge.description,
        "category": challenge.categorie,
        "categorie": challenge.categorie,
        "difficulty": challenge.difficulte,
        "difficulte": challenge.difficulte,
        "points": challenge.points,
        "is_solved": is_solved,
        "est_resolu": is_solved,
        "dockerImage": challenge.image_docker if current_user and current_user.role == "admin" else None
    }


# ==============================================================================
# VALIDATION DE FLAG (SOUMISSION)
# ==============================================================================

@router.post(
    "/challenges/{challenge_id}/flag",
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60, action="flag_submit"))],
    summary="Validation d'un flag pour un defi"
)
async def submit_challenge_flag(
    challenge_id: int,
    payload: dict,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Soumission et validation d'un flag :
    - Verifie le format Regex CTF{...}
    - Empeche la double attribution de points si deja resolu
    - Verifie et accorde le bonus 'First Blood' (top 3)
    - Verifie le deblocage de badges par seuil de points
    - Arrete automatiquement le conteneur du defi des reussite
    - Notifie le Scoreboard en direct via WebSockets
    """
    flag = payload.get("flag") or payload.get("flag_soumis")
    if not flag:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le champ 'flag' est requis."
        )

    clean_flag = flag.strip()

    # 1. Verification format Regex amont
    if not is_valid_flag_format(clean_flag):
        return {
            "is_valid": False,
            "est_valide": False,
            "points_awarded": 0,
            "message": "Format de flag invalide. Le flag doit respecter la syntaxe CTF{...}."
        }

    # 2. Recuperation du challenge
    challenge = await db.get(Challenge, challenge_id)
    if not challenge:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Défi introuvable.")

    # 3. Verification si le joueur a deja resolu ce challenge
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

    # 4. Comparaison du flag
    is_correct = clean_flag == challenge.flag_attendu.strip()

    # Enregistrement de la soumission dans l'historique
    soumission = Soumission(
        id_utilisateur=current_user.id_utilisateur,
        id_challenge=challenge_id,
        flag_soumis=clean_flag,
        est_valide=is_correct
    )
    db.add(soumission)

    if not is_correct:
        await db.commit()
        return {
            "is_valid": False,
            "est_valide": False,
            "points_awarded": 0,
            "message": "Flag incorrect. Analysez attentivement les indices et les requêtes HTTP."
        }

    # 5. Calcul des points + Bonus First Blood (CdC section 3.2)
    # Compter combien de joueurs distincts ont resolu ce challenge avant lui
    previous_solves_query = (
        select(func.count(func.distinct(Soumission.id_utilisateur)))
        .where(
            Soumission.id_challenge == challenge_id,
            Soumission.est_valide == True,
            Soumission.id_utilisateur != current_user.id_utilisateur
        )
    )
    previous_solves_count = (await db.execute(previous_solves_query)).scalar() or 0

    points_awarded = challenge.points
    is_first_blood = False
    if previous_solves_count == 0:
        points_awarded = int(challenge.points * 1.15)  # +15% pour le 1er (First Blood)
        is_first_blood = True
    elif previous_solves_count == 1:
        points_awarded = int(challenge.points * 1.10)  # +10% pour le 2eme
    elif previous_solves_count == 2:
        points_awarded = int(challenge.points * 1.05)  # +5% pour le 3eme

    # 6. Verification deblocage de Badges
    # Calcul du nouveau score total du joueur
    user_score_query = (
        select(func.coalesce(func.sum(Challenge.points), 0))
        .select_from(Soumission)
        .join(Challenge, Soumission.id_challenge == Challenge.id_challenge)
        .where(
            Soumission.id_utilisateur == current_user.id_utilisateur,
            Soumission.est_valide == True
        )
    )
    total_score = (await db.execute(user_score_query)).scalar() or 0
    total_score += points_awarded

    # Verifier les badges disponibles non encore obtenus
    badges_query = select(Badge).where(Badge.seuil_points <= total_score)
    eligible_badges = (await db.execute(badges_query)).scalars().all()
    for b in eligible_badges:
        check_badge = select(ObtentionBadge).where(
            ObtentionBadge.id_utilisateur == current_user.id_utilisateur,
            ObtentionBadge.id_badge == b.id_badge
        )
        if not (await db.execute(check_badge)).scalar_one_or_none():
            db.add(ObtentionBadge(
                id_utilisateur=current_user.id_utilisateur,
                id_badge=b.id_badge
            ))

    # 7. Destruction automatique du conteneur du joueur pour liberer les ressources (CdC 3.1)
    active_inst_query = select(Instance).where(
        Instance.id_utilisateur == current_user.id_utilisateur,
        Instance.id_challenge == challenge_id,
        Instance.statut == "running"
    )
    active_inst = (await db.execute(active_inst_query)).scalar_one_or_none()
    if active_inst:
        active_inst.statut = "stopped"
        try:
            await docker_manager.stop_instance(active_inst.url_cible)
        except Exception:
            pass

    await db.commit()

    # 8. Notification en temps reel du Scoreboard et des toasts Vue 3
    try:
        await scoreboard_ws_manager.notify_flag_solved(
            username=current_user.pseudo,
            challenge_title=challenge.titre,
            points=points_awarded,
            is_first_blood=is_first_blood
        )
    except Exception as ws_err:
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
    summary="Admin: Creer un nouveau defi"
)
async def admin_create_challenge(
    chal_in: ChallengeCreate,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Cree un defi dans la base de donnees avec son image Docker et son flag attendu."""
    new_chal = Challenge(
        titre=chal_in.titre,
        description=chal_in.description,
        categorie=chal_in.categorie,
        difficulte=chal_in.difficulte,
        points=chal_in.points,
        flag_attendu=chal_in.flag_attendu.strip(),
        image_docker=chal_in.image_docker.strip()
    )
    db.add(new_chal)
    await db.commit()
    await db.refresh(new_chal)
    return new_chal


@router.put(
    "/admin/challenges/{challenge_id}",
    response_model=ChallengeAdmin,
    summary="Admin: Modifier un defi existant"
)
async def admin_update_challenge(
    challenge_id: int,
    chal_in: ChallengeUpdate,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Met a jour les informations d'un defi."""
    chal = await db.get(Challenge, challenge_id)
    if not chal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Défi introuvable.")

    update_data = chal_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(chal, field, value)

    await db.commit()
    await db.refresh(chal)
    return chal


@router.delete(
    "/admin/challenges/{challenge_id}",
    summary="Admin: Supprimer un defi"
)
async def admin_delete_challenge(
    challenge_id: int,
    current_admin: Utilisateur = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Supprime un defi et ses enregistrements associes (cascade)."""
    chal = await db.get(Challenge, challenge_id)
    if not chal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Défi introuvable.")

    await db.delete(chal)
    await db.commit()
    return {"success": True, "message": f"Défi {challenge_id} supprimé avec succès."}

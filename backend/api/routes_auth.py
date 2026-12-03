from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import get_current_user
from backend.core.database import get_db
from backend.core.rate_limiter import rate_limit
from backend.core.security import (
    ROLE_JOUEUR,
    create_access_token,
    get_password_hash,
    verify_password,
)
from backend.models.db_models import Categorie, Challenge, Soumission, Utilisateur
from backend.models.schemas import Token, UserCreate, UserLogin, UserResponse

router = APIRouter(prefix="/auth", tags=["Authentification"])


async def _get_user_score_and_rank(db: AsyncSession, user_id: int) -> Tuple[int, Optional[int]]:
    """Lit le score réel et le rang depuis v_scoreboard (avec fallback ORM si SQLite)."""
    try:
        res = await db.execute(
            text("SELECT score, rang FROM v_scoreboard WHERE id_utilisateur = :uid"),
            {"uid": user_id},
        )
        row = res.first()
        if row:
            return int(row[0] or 0), int(row[1]) if row[1] is not None else None
        # Admin ou banni absent de v_scoreboard -> score seul via v_score_joueur
        res2 = await db.execute(
            text("SELECT score FROM v_score_joueur WHERE id_utilisateur = :uid"),
            {"uid": user_id},
        )
        row2 = res2.first()
        return (int(row2[0] or 0) if row2 else 0), None
    except Exception:
        query_score = (
            select(func.coalesce(func.sum(Soumission.points_attribues), 0))
            .where(
                Soumission.id_utilisateur == user_id,
                Soumission.est_valide == True,
            )
        )
        score = (await db.execute(query_score)).scalar() or 0
        return int(score), None


async def _get_user_solved_challenges(db: AsyncSession, user_id: int) -> List[Dict[str, Any]]:
    """Retourne les défis résolus par le joueur pour alimenter la page Profil."""
    query = (
        select(
            Challenge.id_challenge,
            Challenge.titre,
            Categorie.nom,
            Soumission.points_attribues,
            Soumission.date_soumission,
        )
        .join(Challenge, Soumission.id_challenge == Challenge.id_challenge)
        .join(Categorie, Challenge.id_categorie == Categorie.id_categorie)
        .where(
            Soumission.id_utilisateur == user_id,
            Soumission.est_valide == True,
        )
        .order_by(Soumission.date_soumission.desc())
    )
    rows = (await db.execute(query)).all()
    return [
        {
            "id": r[0],
            "id_challenge": r[0],
            "title": r[1],
            "titre": r[1],
            "category": r[2],
            "categorie": r[2],
            "points": r[3],
            "solvedAt": r[4].strftime("%d %b %Y • %H:%M") if r[4] else "",
            "date_soumission": r[4].isoformat() if r[4] else None,
        }
        for r in rows
    ]


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Inscription d'un nouveau joueur"
)
async def register(
    user_in: UserCreate,
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Crée un nouveau compte joueur :
    - Vérifie l'unicité insensible à la casse du pseudo et de l'email (RG13 -> 409 Conflict).
    - Hache le mot de passe avec bcrypt.
    - Assigne le rôle 'joueur' par défaut.
    """
    clean_email = user_in.email.strip().lower()
    clean_pseudo = user_in.pseudo.strip()

    query_email = select(Utilisateur).where(func.lower(Utilisateur.email) == clean_email)
    if (await db.execute(query_email)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cette adresse email est déjà enregistrée."
        )

    query_pseudo = select(Utilisateur).where(func.lower(Utilisateur.pseudo) == clean_pseudo.lower())
    if (await db.execute(query_pseudo)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ce pseudo est déjà utilisé."
        )

    db_user = Utilisateur(
        pseudo=clean_pseudo,
        email=clean_email,
        mot_de_passe_hash=get_password_hash(user_in.mot_de_passe),
        role=ROLE_JOUEUR,
    )
    db.add(db_user)
    try:
        await db.commit()
        await db.refresh(db_user)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ce pseudo ou cette adresse email est déjà utilisé(e) ou invalide."
        )

    joined_str = db_user.date_inscription.strftime("%d %B %Y") if db_user.date_inscription else ""
    return UserResponse(
        id_utilisateur=db_user.id_utilisateur,
        username=db_user.pseudo,
        pseudo=db_user.pseudo,
        email=db_user.email,
        role=db_user.role,
        date_inscription=db_user.date_inscription or datetime.now(timezone.utc),
        joined_at=joined_str,
        score=0,
        rank=None,
        rang=None,
        solved_challenges=[],
    )


async def _build_login_token_response(db: AsyncSession, user: Utilisateur) -> Token:
    user.date_derniere_connexion = datetime.now(timezone.utc)
    await db.commit()

    access_token = create_access_token(
        subject=user.id_utilisateur,
        role=user.role
    )

    user_score, user_rank = await _get_user_score_and_rank(db, user.id_utilisateur)
    solved = await _get_user_solved_challenges(db, user.id_utilisateur)
    joined_str = user.date_inscription.strftime("%d %B %Y") if user.date_inscription else ""

    return Token(
        access_token=access_token,
        token_type="bearer",
        role=user.role,
        id_utilisateur=user.id_utilisateur,
        pseudo=user.pseudo,
        user={
            "id": user.id_utilisateur,
            "username": user.pseudo,
            "pseudo": user.pseudo,
            "email": user.email,
            "role": user.role,
            "score": user_score,
            "rank": user_rank,
            "rang": user_rank,
            "est_banni": user.est_banni,
            "is_banned": user.est_banni,
            "joined_at": joined_str,
            "solved_challenges": solved,
        }
    )


@router.post(
    "/login",
    response_model=Token,
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60, action="auth_login"))],
    summary="Connexion et génération de token JWT (format JSON)"
)
async def login_json(
    credentials: UserLogin,
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Authentifie un joueur ou un administrateur via son email et mot de passe."""
    clean_email = credentials.email.strip().lower()
    query = select(Utilisateur).where(func.lower(Utilisateur.email) == clean_email)
    user = (await db.execute(query)).scalar_one_or_none()

    if not user or not verify_password(credentials.mot_de_passe, user.mot_de_passe_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email ou mot de passe incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return await _build_login_token_response(db, user)


@router.post(
    "/login/oauth",
    response_model=Token,
    include_in_schema=True,
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60, action="auth_login"))],
    summary="Connexion OAuth2 standard (pour Swagger /docs Authorize)"
)
async def login_oauth(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Endpoint compatible avec le bouton 'Authorize' de Swagger UI."""
    identifier = form_data.username.strip().lower()
    query = select(Utilisateur).where(
        (func.lower(Utilisateur.email) == identifier) | (func.lower(Utilisateur.pseudo) == identifier)
    )
    user = (await db.execute(query)).scalar_one_or_none()

    if not user or not verify_password(form_data.password, user.mot_de_passe_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identifiants incorrects.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return await _build_login_token_response(db, user)


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Profil de l'utilisateur connecté"
)
async def read_current_user_profile(
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Retourne le profil complet, le score calculé, le rang et les défis résolus."""
    user_score, user_rank = await _get_user_score_and_rank(db, current_user.id_utilisateur)
    solved = await _get_user_solved_challenges(db, current_user.id_utilisateur)
    joined_str = current_user.date_inscription.strftime("%d %B %Y") if current_user.date_inscription else ""

    return UserResponse(
        id_utilisateur=current_user.id_utilisateur,
        username=current_user.pseudo,
        pseudo=current_user.pseudo,
        email=current_user.email,
        role=current_user.role,
        date_inscription=current_user.date_inscription or datetime.now(timezone.utc),
        joined_at=joined_str,
        score=user_score,
        rank=user_rank,
        rang=user_rank,
        est_banni=current_user.est_banni,
        is_banned=current_user.est_banni,
        bio=current_user.bio,
        avatar_url=current_user.avatar_url,
        github_url=current_user.github_url,
        discord_pseudo=current_user.discord_pseudo,
        solved_challenges=solved,
    )

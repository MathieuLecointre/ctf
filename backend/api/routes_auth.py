from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple, Union
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import get_current_user
from backend.core.config import settings
from backend.core.database import get_db
from backend.core.rate_limiter import rate_limit
from backend.core.security import (
    ROLE_ADMIN,
    ROLE_JOUEUR,
    create_access_token,
    get_password_hash,
    verify_password,
)
from backend.core.totp import (
    build_provisioning_uri,
    consume_login_challenge,
    create_login_challenge,
    decrypt_totp_secret,
    encrypt_totp_secret,
    generate_qr_data_uri,
    generate_totp_secret,
    get_login_challenge,
    mark_totp_step_used,
    record_failed_attempt,
    verify_totp_code,
)
from backend.models.db_models import Categorie, Challenge, Soumission, Utilisateur
from backend.models.schemas import (
    PasswordResetResponse,
    PasswordResetTotpRequest,
    Token,
    TwoFactorChallengeResponse,
    TwoFactorDisableRequest,
    TwoFactorEnableRequest,
    TwoFactorSetupResponse,
    TwoFactorStatusResponse,
    TwoFactorVerifyRequest,
    UserCreate,
    UserLogin,
    UserResponse,
)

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


def _is_totp_setup_required(user: Utilisateur) -> bool:
    """True si l'utilisateur est admin et doit configurer la 2FA TOTP obligatoire."""
    return bool(
        settings.REQUIRE_ADMIN_TOTP
        and user.role == ROLE_ADMIN
        and not getattr(user, "totp_actif", False)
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
    totp_active = bool(getattr(user, "totp_actif", False))
    totp_setup_required = _is_totp_setup_required(user)

    return Token(
        access_token=access_token,
        token_type="bearer",
        requires_2fa=False,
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
            "totp_actif": totp_active,
            "totp_enabled": totp_active,
            "totp_setup_required": totp_setup_required,
            "joined_at": joined_str,
            "solved_challenges": solved,
        }
    )


@router.post(
    "/login",
    response_model=Union[Token, TwoFactorChallengeResponse],
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60, action="auth_login"))],
    summary="Connexion et génération de token JWT ou challenge 2FA TOTP (format JSON)"
)
async def login_json(
    credentials: UserLogin,
    db: AsyncSession = Depends(get_db)
) -> Any:
    """
    Authentifie un joueur ou un administrateur via son email et mot de passe.
    - Si `totp_actif` est faux : renvoie directement le JWT (`requires_2fa: false`).
    - Si `totp_actif` est vrai : ne délivre pas de JWT et renvoie un `temp_token` (TTL 5 min)
      à valider sur `POST /api/auth/2fa/verify`.
    """
    clean_email = credentials.email.strip().lower()
    query = select(Utilisateur).where(func.lower(Utilisateur.email) == clean_email)
    user = (await db.execute(query)).scalar_one_or_none()

    if not user or not verify_password(credentials.mot_de_passe, user.mot_de_passe_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email ou mot de passe incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if getattr(user, "totp_actif", False) and user.totp_secret_chiffre:
        temp_token, expires_in = await create_login_challenge(user.id_utilisateur)
        return TwoFactorChallengeResponse(
            requires_2fa=True,
            temp_token=temp_token,
            expires_in=expires_in,
            message="Code de vérification TOTP requis.",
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
    """Endpoint compatible avec le bouton 'Authorize' de Swagger UI (refuse le contournement 2FA)."""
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

    if getattr(user, "totp_actif", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ce compte est protégé par la 2FA TOTP. Connectez-vous via POST /api/auth/login puis POST /api/auth/2fa/verify.",
        )

    return await _build_login_token_response(db, user)


@router.post(
    "/2fa/setup",
    response_model=TwoFactorSetupResponse,
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60, action="auth_2fa_setup"))],
    summary="Génère un secret TOTP chiffré et son QR code pour l'utilisateur connecté"
)
async def setup_2fa(
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """
    Prépare l'activation de la 2FA TOTP (Google Authenticator / 2FAS).
    Stocke le secret chiffré (Fernet) tant que `totp_actif` reste à False.
    """
    if getattr(current_user, "totp_actif", False):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="L'authentification à deux facteurs est déjà activée sur ce compte.",
        )

    secret = generate_totp_secret()
    current_user.totp_secret_chiffre = encrypt_totp_secret(secret)
    current_user.totp_actif = False
    await db.commit()

    otpauth_uri = build_provisioning_uri(secret, current_user.pseudo)
    qr_code = generate_qr_data_uri(otpauth_uri)
    return TwoFactorSetupResponse(
        secret=secret,
        otpauth_uri=otpauth_uri,
        qr_code=qr_code,
    )


@router.post(
    "/2fa/enable",
    response_model=TwoFactorStatusResponse,
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60, action="auth_2fa_enable"))],
    summary="Valide le premier code TOTP à 6 chiffres et active la 2FA"
)
async def enable_2fa(
    body: TwoFactorEnableRequest,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """Confirme l'enrôlement TOTP avec un code valide à 6 chiffres et passe `totp_actif = true`."""
    if getattr(current_user, "totp_actif", False):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="L'authentification à deux facteurs est déjà activée sur ce compte.",
        )
    if not current_user.totp_secret_chiffre:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Aucune configuration 2FA en cours. Appelez d'abord POST /api/auth/2fa/setup.",
        )

    try:
        secret = decrypt_totp_secret(current_user.totp_secret_chiffre)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Configuration 2FA invalide. Veuillez relancer POST /api/auth/2fa/setup.",
        )

    matched_step = verify_totp_code(secret, body.code)
    if matched_step is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Code TOTP invalide. Vérifiez l'heure de votre appareil et réessayez.",
        )

    await mark_totp_step_used(current_user.id_utilisateur, matched_step)
    current_user.totp_actif = True
    await db.commit()

    return TwoFactorStatusResponse(
        totp_actif=True,
        totp_enabled=True,
        message="Authentification à deux facteurs activée.",
    )


@router.post(
    "/2fa/verify",
    response_model=Token,
    dependencies=[Depends(rate_limit(max_requests=15, window_seconds=60, action="auth_2fa_verify"))],
    summary="Vérifie le code TOTP à la connexion et délivre le JWT"
)
async def verify_2fa_login(
    body: TwoFactorVerifyRequest,
    db: AsyncSession = Depends(get_db),
) -> Any:
    """
    Étape 2 de la connexion : valide le `temp_token` (TTL 5 min, 5 essais max) et le code TOTP
    à 6 chiffres (anti-rejeu Redis) puis délivre le JWT d'accès.
    """
    challenge = await get_login_challenge(body.temp_token)
    if not challenge:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session de vérification expirée ou invalide. Veuillez vous reconnecter.",
        )

    user = await db.get(Utilisateur, int(challenge["user_id"]))
    if not user or not getattr(user, "totp_actif", False) or not user.totp_secret_chiffre:
        await consume_login_challenge(body.temp_token)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session de vérification invalide.",
        )

    try:
        secret = decrypt_totp_secret(user.totp_secret_chiffre)
    except ValueError:
        await consume_login_challenge(body.temp_token)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erreur de vérification 2FA. Contactez un administrateur.",
        )

    matched_step = verify_totp_code(secret, body.code)
    if matched_step is None:
        attempts, locked = await record_failed_attempt(body.temp_token)
        if locked:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Trop de tentatives invalides (5/5). Veuillez vous reconnecter.",
            )
        remaining = max(1, settings.TOTP_MAX_VERIFY_ATTEMPTS - attempts)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Code TOTP invalide ({remaining} essai(s) restant(s)).",
        )

    fresh = await mark_totp_step_used(user.id_utilisateur, matched_step)
    if not fresh:
        attempts, locked = await record_failed_attempt(body.temp_token)
        if locked:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Trop de tentatives invalides. Veuillez vous reconnecter.",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Ce code TOTP a déjà été utilisé. Patientez jusqu'au prochain code.",
        )

    consumed = await consume_login_challenge(body.temp_token)
    if not consumed:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session de vérification déjà utilisée ou expirée.",
        )

    return await _build_login_token_response(db, user)


@router.post(
    "/2fa/disable",
    response_model=TwoFactorStatusResponse,
    dependencies=[Depends(rate_limit(max_requests=5, window_seconds=60, action="auth_2fa_disable"))],
    summary="Désactive la 2FA TOTP (joueurs uniquement, mot de passe requis)"
)
async def disable_2fa(
    body: TwoFactorDisableRequest,
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """
    Désactive la 2FA TOTP pour un joueur après vérification de son mot de passe (et du code si fourni).
    Refusé en 403 pour les comptes administrateur lorsque REQUIRE_ADMIN_TOTP=true.
    """
    if not getattr(current_user, "totp_actif", False):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="L'authentification à deux facteurs n'est pas activée sur ce compte.",
        )

    if current_user.role == ROLE_ADMIN and settings.REQUIRE_ADMIN_TOTP:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La double authentification est obligatoire pour les comptes administrateur et ne peut pas être désactivée.",
        )

    if not verify_password(body.password, current_user.mot_de_passe_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Mot de passe incorrect.",
        )

    if body.code:
        if not current_user.totp_secret_chiffre:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Secret TOTP introuvable.",
            )
        secret = decrypt_totp_secret(current_user.totp_secret_chiffre)
        if verify_totp_code(secret, body.code) is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Code TOTP invalide.",
            )

    current_user.totp_actif = False
    current_user.totp_secret_chiffre = None
    await db.commit()

    return TwoFactorStatusResponse(
        totp_actif=False,
        totp_enabled=False,
        message="Authentification à deux facteurs désactivée.",
    )


@router.post(
    "/password-reset/totp",
    response_model=PasswordResetResponse,
    dependencies=[Depends(rate_limit(max_requests=5, window_seconds=600, action="auth_pwd_reset"))],
    summary="Réinitialisation autonome du mot de passe via code 2FA TOTP"
)
async def reset_password_with_totp(
    body: PasswordResetTotpRequest,
    db: AsyncSession = Depends(get_db),
) -> Any:
    """
    Permet à un utilisateur ayant activé la 2FA TOTP de réinitialiser son mot de passe
    sans serveur mail externe.
    - Rate-limité à 5 essais par 10 minutes.
    - Message d'erreur uniforme (anti-énumération de comptes / statut 2FA).
    - Anti-rejeu Redis sur le code TOTP utilisé.
    """
    generic_error = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=(
            "Impossible de réinitialiser le mot de passe : vérifiez l'adresse email, "
            "le code TOTP à 6 chiffres et que la double authentification est bien activée sur ce compte."
        ),
    )

    clean_email = body.email.strip().lower()
    query = select(Utilisateur).where(func.lower(Utilisateur.email) == clean_email)
    user = (await db.execute(query)).scalar_one_or_none()

    if (
        not user
        or user.est_banni
        or not getattr(user, "totp_actif", False)
        or not user.totp_secret_chiffre
    ):
        raise generic_error

    try:
        secret = decrypt_totp_secret(user.totp_secret_chiffre)
    except ValueError:
        raise generic_error

    matched_step = verify_totp_code(secret, body.code)
    if matched_step is None:
        raise generic_error

    fresh = await mark_totp_step_used(user.id_utilisateur, matched_step)
    if not fresh:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ce code TOTP a déjà été utilisé. Patientez jusqu'au prochain code.",
        )

    user.mot_de_passe_hash = get_password_hash(body.new_password)
    await db.commit()

    return PasswordResetResponse(
        message="Mot de passe réinitialisé avec succès. Vous pouvez maintenant vous connecter."
    )


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Profil de l'utilisateur connecté"
)
async def read_current_user_profile(
    current_user: Utilisateur = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Retourne le profil complet, le score calculé, le rang, l'état 2FA et les défis résolus."""
    user_score, user_rank = await _get_user_score_and_rank(db, current_user.id_utilisateur)
    solved = await _get_user_solved_challenges(db, current_user.id_utilisateur)
    joined_str = current_user.date_inscription.strftime("%d %B %Y") if current_user.date_inscription else ""
    totp_active = bool(getattr(current_user, "totp_actif", False))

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
        totp_actif=totp_active,
        totp_enabled=totp_active,
        totp_setup_required=_is_totp_setup_required(current_user),
        solved_challenges=solved,
    )

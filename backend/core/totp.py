"""
Module de gestion de la double authentification TOTP (RFC 6238 — Google Authenticator / 2FAS).
- Chiffrement authentifié Fernet (AES-128-CBC + HMAC-SHA256) des secrets TOTP au repos.
- Génération de QR codes PNG en base64 pur Python (segno, aucune dépendance système).
- Stockage des sessions de challenge temporaires (temp_token, TTL 5 min, 5 essais max)
  et protection anti-rejeu dans Redis (avec repli mémoire local si Redis est indisponible).
"""
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from typing import Any, Dict, Optional, Tuple

from cryptography.fernet import Fernet, InvalidToken
import pyotp
import segno

from backend.core.config import settings
from backend.core.rate_limiter import get_redis_client

logger = logging.getLogger("ctf.totp")

_CODE_RE = re.compile(r"^\d{6}$")

# Repli mémoire local (tests unitaires ou dev sans Redis)
_mem_challenges: Dict[str, Tuple[Dict[str, Any], float]] = {}
_mem_used_steps: Dict[str, float] = {}


def _get_fernet() -> Fernet:
    """
    Construit l'instance Fernet utilisée pour chiffrer/déchiffrer `utilisateur.totp_secret_chiffre`.
    Utilise TOTP_ENCRYPTION_KEY en priorité ; à défaut dérive une clé distincte depuis JWT_SECRET_KEY.
    """
    raw_key = (settings.TOTP_ENCRYPTION_KEY or "").strip()
    if raw_key:
        try:
            return Fernet(raw_key.encode("utf-8"))
        except Exception:
            derived = hashlib.sha256(b"ctf-upjv-totp-fernet-v1:" + raw_key.encode("utf-8")).digest()
            return Fernet(base64.urlsafe_b64encode(derived))

    derived = hmac.new(
        settings.JWT_SECRET_KEY.encode("utf-8"),
        b"ctf-upjv-totp-encryption-v1",
        hashlib.sha256,
    ).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_totp_secret(secret: str) -> str:
    """Chiffre un secret Base32 TOTP avant stockage en base PostgreSQL."""
    return _get_fernet().encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_totp_secret(encrypted_secret: str) -> str:
    """Déchiffre un secret TOTP stocké en base PostgreSQL."""
    try:
        return _get_fernet().decrypt(encrypted_secret.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        logger.error("Impossible de déchiffrer le secret TOTP (clé TOTP_ENCRYPTION_KEY incohérente ?).")
        raise ValueError("Secret TOTP illisible ou corrompu.") from exc


def generate_totp_secret() -> str:
    """Génère un secret aléatoire Base32 de 160 bits (32 caractères)."""
    return pyotp.random_base32()


def build_provisioning_uri(secret: str, account_name: str) -> str:
    """Construit l'URI standard otpauth://totp/... compatible Google Authenticator / 2FAS."""
    return pyotp.TOTP(secret).provisioning_uri(
        name=account_name,
        issuer_name=settings.TOTP_ISSUER_NAME,
    )


def generate_qr_data_uri(otpauth_uri: str) -> str:
    """Génère une image QR code PNG encodée en Data URI base64 (prête pour <img :src='...'>)."""
    qr = segno.make(otpauth_uri)
    return qr.png_data_uri(scale=6, border=2)


def normalize_totp_code(raw_code: Optional[str]) -> str:
    """Nettoie un code saisi par l'utilisateur (supprime les espaces éventuels)."""
    if not raw_code:
        return ""
    return raw_code.strip().replace(" ", "")


def verify_totp_code(
    secret: str,
    raw_code: Optional[str],
    valid_window: int = 1,
    timestamp: Optional[float] = None,
) -> Optional[int]:
    """
    Vérifie un code TOTP à 6 chiffres avec comparaison en temps constant (tolérance ±30s).
    Retourne le numéro de fenêtre (step = floor(ts / 30)) validé, ou None si invalide.
    """
    clean_code = normalize_totp_code(raw_code)
    if not _CODE_RE.match(clean_code):
        return None

    now = timestamp if timestamp is not None else time.time()
    current_step = int(now // 30)
    totp = pyotp.TOTP(secret)

    # Teste la fenêtre courante puis -1 / +1 (±30s pour absorber une légère dérive d'horloge)
    offsets = [0]
    for delta in range(1, valid_window + 1):
        offsets.extend([-delta, delta])

    for offset in offsets:
        candidate_step = current_step + offset
        if candidate_step < 0:
            continue
        expected = totp.at(candidate_step * 30)
        if hmac.compare_digest(expected, clean_code):
            return candidate_step

    return None


def _token_redis_key(temp_token: str) -> str:
    digest = hashlib.sha256(temp_token.encode("utf-8")).hexdigest()
    return f"ctf:2fa:login:{digest}"


def _prune_mem_caches() -> None:
    now = time.time()
    for k in [k for k, (_, exp) in _mem_challenges.items() if exp <= now]:
        _mem_challenges.pop(k, None)
    for k in [k for k, exp in _mem_used_steps.items() if exp <= now]:
        _mem_used_steps.pop(k, None)


async def mark_totp_step_used(user_id: int, step: int, ttl_seconds: int = 90) -> bool:
    """
    Protection anti-rejeu atomique : marque (user_id, step) comme utilisé pendant 90s.
    Retourne True si le code n'avait jamais été utilisé, False s'il s'agit d'un rejeu.
    """
    key = f"ctf:2fa:used:{user_id}:{step}"
    redis = await get_redis_client()
    if redis:
        try:
            claimed = await redis.set(key, "1", ex=ttl_seconds, nx=True)
            return bool(claimed)
        except Exception as exc:
            logger.debug(f"Redis anti-rejeu TOTP indisponible ({exc}), repli mémoire.")

    _prune_mem_caches()
    now = time.time()
    if key in _mem_used_steps and _mem_used_steps[key] > now:
        return False
    _mem_used_steps[key] = now + ttl_seconds
    return True


async def create_login_challenge(user_id: int) -> Tuple[str, int]:
    """
    Crée un token temporaire opaque (256 bits) stocké haché dans Redis pour l'étape 2 du login.
    Retourne (temp_token, ttl_seconds).
    """
    temp_token = secrets.token_urlsafe(32)
    ttl = int(settings.TOTP_TEMP_TOKEN_TTL_SECONDS)
    key = _token_redis_key(temp_token)
    payload = {"user_id": user_id, "attempts": 0}

    redis = await get_redis_client()
    if redis:
        try:
            await redis.set(key, json.dumps(payload), ex=ttl)
            return temp_token, ttl
        except Exception as exc:
            logger.debug(f"Redis challenge TOTP indisponible ({exc}), repli mémoire.")

    _prune_mem_caches()
    _mem_challenges[key] = (payload, time.time() + ttl)
    return temp_token, ttl


async def get_login_challenge(temp_token: str) -> Optional[Dict[str, Any]]:
    """Lit les métadonnées d'un challenge temporaire (user_id, attempts), ou None si expiré."""
    if not temp_token or len(temp_token) < 16:
        return None
    key = _token_redis_key(temp_token)

    redis = await get_redis_client()
    if redis:
        try:
            raw = await redis.get(key)
            if not raw:
                return None
            return json.loads(raw)
        except Exception as exc:
            logger.debug(f"Redis lecture challenge TOTP indisponible ({exc}), repli mémoire.")

    _prune_mem_caches()
    entry = _mem_challenges.get(key)
    if not entry:
        return None
    data, exp = entry
    if exp <= time.time():
        _mem_challenges.pop(key, None)
        return None
    return dict(data)


async def record_failed_attempt(temp_token: str) -> Tuple[int, bool]:
    """
    Incrémente le compteur d'échecs sur un temp_token.
    Supprime immédiatement le temp_token si le seuil TOTP_MAX_VERIFY_ATTEMPTS est atteint.
    Retourne (attempts, is_locked).
    """
    key = _token_redis_key(temp_token)
    max_attempts = int(settings.TOTP_MAX_VERIFY_ATTEMPTS)

    redis = await get_redis_client()
    if redis:
        try:
            raw = await redis.get(key)
            if not raw:
                return max_attempts, True
            data = json.loads(raw)
            attempts = int(data.get("attempts", 0)) + 1
            if attempts >= max_attempts:
                await redis.delete(key)
                return attempts, True
            remaining_ttl = await redis.ttl(key)
            data["attempts"] = attempts
            await redis.set(key, json.dumps(data), ex=max(1, remaining_ttl))
            return attempts, False
        except Exception as exc:
            logger.debug(f"Redis incrément échec TOTP indisponible ({exc}), repli mémoire.")

    _prune_mem_caches()
    entry = _mem_challenges.get(key)
    if not entry:
        return max_attempts, True
    data, exp = entry
    attempts = int(data.get("attempts", 0)) + 1
    if attempts >= max_attempts:
        _mem_challenges.pop(key, None)
        return attempts, True
    data["attempts"] = attempts
    _mem_challenges[key] = (data, exp)
    return attempts, False


async def consume_login_challenge(temp_token: str) -> bool:
    """
    Consomme de manière atomique un temp_token (usage unique).
    Retourne True si le token a bien été consommé par cet appel, False s'il était déjà utilisé/expiré.
    """
    key = _token_redis_key(temp_token)
    redis = await get_redis_client()
    if redis:
        try:
            deleted = await redis.delete(key)
            return bool(deleted)
        except Exception as exc:
            logger.debug(f"Redis suppression challenge TOTP indisponible ({exc}), repli mémoire.")

    _prune_mem_caches()
    return _mem_challenges.pop(key, None) is not None

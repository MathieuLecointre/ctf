import logging
import time
from typing import Callable, Dict, Optional, Tuple
from fastapi import Depends, HTTPException, Request, status
import redis.asyncio as aioredis

from backend.core.config import settings
from backend.core.security import decode_access_token

logger = logging.getLogger("ctf.rate_limiter")

# Client Redis asynchrone global (initialise a la premiere requete)
_redis_client: Optional[aioredis.Redis] = None
_redis_failed_logged = False

# Fallback memoire locale si Redis est temporairement hors ligne (mode dev sans conteneur Redis)
_in_memory_cache: Dict[str, Tuple[int, float]] = {}


async def get_redis_client() -> Optional[aioredis.Redis]:
    """Recupere ou initialise le client Redis asynchrone."""
    global _redis_client, _redis_failed_logged
    if _redis_client is None:
        try:
            client = aioredis.from_url(
                settings.REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=1.0,
                socket_timeout=1.0
            )
            # Test de connexion rapide
            await client.ping()
            _redis_client = client
            logger.info("Connexion Redis etablie pour le Rate Limiting.")
        except Exception as e:
            if not _redis_failed_logged:
                logger.warning(f"Redis inaccessible ({e}). Activation du Rate Limiter memoire local.")
                _redis_failed_logged = True
            return None
    return _redis_client


def rate_limit(
    max_requests: int = 5,
    window_seconds: int = 60,
    action: str = "default"
) -> Callable:
    """
    Decorateur/Dependance de Rate Limiting (Cahier des charges section 4).
    - Utilise Redis en production (partage entre workers).
    - Repli memoire automatique si Redis n'est pas demarre en dev local.
    - Identifie l'utilisateur via son token JWT ou son adresse IP cliente.
    """
    async def dependency(request: Request):
        # 1. Identification du demandeur (ID utilisateur JWT si connecte, sinon IP)
        identifier = None
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]
            payload = decode_access_token(token)
            if payload:
                identifier = f"user_{payload.get('sub')}"

        if not identifier:
            xff = request.headers.get("X-Forwarded-For")
            if xff:
                client_ip = xff.split(",")[0].strip()
            elif request.client:
                client_ip = request.client.host
            else:
                client_ip = "unknown_client"
            identifier = f"ip_{client_ip}"

        key = f"ctf:rate_limit:{action}:{identifier}"

        # 2. Tentative avec Redis
        redis = await get_redis_client()
        if redis:
            try:
                current = await redis.incr(key)
                if current == 1:
                    await redis.expire(key, window_seconds)

                if current > max_requests:
                    ttl = await redis.ttl(key)
                    retry_after = max(1, ttl)
                    logger.warning(f"[RateLimit] Quota depasse pour {identifier} sur '{action}' ({current}/{max_requests}).")
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=f"Trop de requêtes. Veuillez patienter {retry_after} seconde(s) avant de réessayer.",
                        headers={"Retry-After": str(retry_after)}
                    )
                return
            except HTTPException:
                raise
            except Exception as re_err:
                logger.debug(f"Erreur commande Redis: {re_err}, passage sur fallback memoire.")

        # 3. Fallback memoire local (si Redis est hors ligne)
        now = time.time()
        # Nettoyage simple des cles expirees
        expired_keys = [k for k, (_, exp) in _in_memory_cache.items() if exp < now]
        for k in expired_keys:
            _in_memory_cache.pop(k, None)

        count, expire_at = _in_memory_cache.get(key, (0, now + window_seconds))
        if now > expire_at:
            count = 0
            expire_at = now + window_seconds

        count += 1
        _in_memory_cache[key] = (count, expire_at)

        if count > max_requests:
            remaining_ttl = max(1, int(expire_at - now))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Trop de requêtes. Veuillez patienter {remaining_ttl} seconde(s) avant de réessayer.",
                headers={"Retry-After": str(remaining_ttl)}
            )

    return dependency

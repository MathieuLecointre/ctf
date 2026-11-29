import asyncio
from datetime import datetime, timezone
import logging
from sqlalchemy import select

from backend.core.config import settings
from backend.core.database import AsyncSessionLocal
from backend.models.db_models import Instance
from backend.services.docker_manager import docker_manager

logger = logging.getLogger("ctf.cleanup")


async def cleanup_expired_instances() -> int:
    """
    Scanne la base de donnees a la recherche d'instances dont le timeout est depasse.
    Detruit les conteneurs correspondants via docker_manager et met a jour leur statut en BDD.
    Gere le cas limite CdC 3.4 (fermeture de l'onglet par le joueur).
    
    Retourne le nombre d'instances nettoyees.
    """
    cleaned_count = 0
    now = datetime.now(timezone.utc)

    try:
        async with AsyncSessionLocal() as session:
            # Recuperation de toutes les instances considerees comme actives
            query = select(Instance).where(Instance.statut == "running")
            result = await session.execute(query)
            running_instances = result.scalars().all()

            for inst in running_instances:
                # Calcul de la duree ecoulee
                inst_date = inst.date_lancement
                if inst_date.tzinfo is None:
                    inst_date = inst_date.replace(tzinfo=timezone.utc)

                elapsed_seconds = (now - inst_date).total_seconds()

                if elapsed_seconds >= settings.INSTANCE_TIMEOUT_SECONDS:
                    logger.info(
                        f"[Cleanup] Instance #{inst.id_instance} (User #{inst.id_utilisateur}, "
                        f"Challenge #{inst.id_challenge}) expiree ({int(elapsed_seconds)}s >= {settings.INSTANCE_TIMEOUT_SECONDS}s). Destruction..."
                    )

                    # 1. Destruction du conteneur Docker (mTLS VM 2 ou Docker local)
                    try:
                        await docker_manager.stop_instance(inst.url_cible)
                    except Exception as dock_err:
                        logger.warning(f"[Cleanup] Erreur arret conteneur pour #{inst.id_instance}: {dock_err}")

                    # 2. Mise a jour du statut en base
                    inst.statut = "stopped"
                    cleaned_count += 1

            if cleaned_count > 0:
                await session.commit()
                logger.info(f"[Cleanup] Cycle termine : {cleaned_count} instance(s) expiree(s) nettoyee(s).")

    except Exception as e:
        logger.error(f"[Cleanup] Erreur lors du cycle de nettoyage : {e}")

    return cleaned_count


async def cleanup_worker_loop(interval_seconds: int = 60):
    """
    Tache d'arriere-plan periodique qui declenche le nettoyage toutes les X secondes.
    S'execute de maniere non bloquante pendant toute la duree de vie de l'API.
    """
    logger.info(f"[Cleanup] Demarrage du worker de nettoyage automatique (intervalle: {interval_seconds}s).")
    try:
        while True:
            await asyncio.sleep(interval_seconds)
            await cleanup_expired_instances()
    except asyncio.CancelledError:
        logger.info("[Cleanup] Arret propre du worker de nettoyage.")

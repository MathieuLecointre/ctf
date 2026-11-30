import asyncio
from datetime import datetime, timezone
import logging
from sqlalchemy import select, text

from backend.core.database import AsyncSessionLocal
from backend.models.db_models import Instance
from backend.services.docker_manager import docker_manager

logger = logging.getLogger("ctf.cleanup")


async def cleanup_expired_instances() -> int:
    """
    Nettoie les instances expirées :
    1. Exécute la fonction PostgreSQL `SELECT * FROM fn_expirer_instances();` qui bascule
       atomiquement les instances en 'expiree' et renvoie (id_instance, container_id).
    2. En cas de fallback (ex: SQLite de test), scanne Instance.date_expiration < now.
    3. Détruit les conteneurs Docker associés via docker_manager.stop_instance(container_id).
    """
    cleaned_count = 0
    now = datetime.now(timezone.utc)

    try:
        async with AsyncSessionLocal() as session:
            expired_containers = []

            # 1. Tentative d'exécution de la fonction stockée PostgreSQL
            try:
                res = await session.execute(text("SELECT id_instance, container_id FROM fn_expirer_instances();"))
                rows = res.fetchall()
                for row in rows:
                    if row[1]:  # container_id
                        expired_containers.append((row[0], row[1]))
                await session.commit()
            except Exception as pg_err:
                await session.rollback()
                logger.debug(f"[Cleanup] fn_expirer_instances indisponible (mode SQLite/test), utilisation du fallback ORM: {pg_err}")
                
                # 2. Fallback ORM
                query = select(Instance).where(
                    Instance.statut.in_(["creation", "en_ligne", "starting", "running"]),
                    Instance.date_expiration < now
                )
                result = await session.execute(query)
                expired_instances = result.scalars().all()

                for inst in expired_instances:
                    cid = inst.container_id or inst.url_cible
                    expired_containers.append((inst.id_instance, cid))
                    inst.statut = "expiree"
                    inst.date_fin = now

                if expired_instances:
                    await session.commit()

            # 3. Destruction des conteneurs Docker
            for id_inst, cid in expired_containers:
                if cid:
                    try:
                        logger.info(f"[Cleanup] Destruction du conteneur expiré {cid} (Instance #{id_inst})...")
                        await docker_manager.stop_instance(cid)
                    except Exception as dock_err:
                        logger.warning(f"[Cleanup] Erreur destruction conteneur {cid}: {dock_err}")
                cleaned_count += 1

            if cleaned_count > 0:
                logger.info(f"[Cleanup] Cycle terminé : {cleaned_count} instance(s) expirée(s) nettoyée(s).")

    except Exception as e:
        logger.error(f"[Cleanup] Erreur lors du cycle de nettoyage : {e}")

    return cleaned_count


async def cleanup_worker_loop(interval_seconds: int = 45):
    """
    Tâche de fond périodique qui déclenche le nettoyage toutes les 45 secondes (CdC / contrat AGEA).
    """
    logger.info(f"[Cleanup] Démarrage du worker de nettoyage automatique (intervalle: {interval_seconds}s).")
    try:
        while True:
            await asyncio.sleep(interval_seconds)
            await cleanup_expired_instances()
    except asyncio.CancelledError:
        logger.info("[Cleanup] Arrêt propre du worker de nettoyage.")

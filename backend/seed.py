"""
Script de seed de secours pour développement local rapide hors Docker.
En production ou sous Docker, l'initialisation des tables et des données de test
est gérée directement par les scripts SQL de database/init/ (Abdellah - AGEA).
"""
import asyncio
import logging
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.database import AsyncSessionLocal, engine
from backend.core.security import ROLE_ADMIN, get_password_hash
from backend.models.db_models import Categorie, Challenge, Utilisateur

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ctf.seed")


async def seed_data():
    """Vérifie la présence de comptes et de catégories si nécessaire."""
    logger.info("Vérification de la base de données...")
    try:
        async with AsyncSessionLocal() as session:
            # Vérification des utilisateurs
            users_exist = (await session.execute(select(func.count(Utilisateur.id_utilisateur)))).scalar()
            if not users_exist:
                logger.info("Création d'un compte administrateur de secours (admin / Password123!)...")
                session.add(Utilisateur(
                    pseudo="admin",
                    email="admin@ctf-upjv.test",
                    mot_de_passe_hash=get_password_hash("Password123!"),
                    role=ROLE_ADMIN
                ))
                await session.commit()
                logger.info("Compte administrateur créé.")
            else:
                logger.info(f"Base de données déjà alimentée ({users_exist} utilisateurs existants).")

    except Exception as e:
        logger.warning(f"Vérification BDD impossible : {e}")


if __name__ == "__main__":
    asyncio.run(seed_data())

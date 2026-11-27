import asyncio
import logging
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.database import AsyncSessionLocal, Base, engine
from backend.core.security import ROLE_ADMIN, ROLE_JOUEUR, get_password_hash
from backend.models.db_models import Badge, Challenge, Utilisateur

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ctf.seed")

DEFAULT_BADGES = [
    {"nom_badge": "Premier Pas (1er Flag)", "seuil_points": 20},
    {"nom_badge": "Initié Web (100 pts)", "seuil_points": 100},
    {"nom_badge": "Hacker Confirmé (250 pts)", "seuil_points": 250},
    {"nom_badge": "Expert Vulnérabilités (500 pts)", "seuil_points": 500},
    {"nom_badge": "Légende du CTF (1000 pts)", "seuil_points": 1000},
]

DEFAULT_CHALLENGES = [
    {
        "titre": "SQL Injection — Blind (Boolean & Time-Based)",
        "categorie": "Web - Injection",
        "difficulte": 3,
        "points": 35,
        "flag_attendu": "CTF{bl1nd_sql1_b00l34n_3xf1ltr4t10n}",
        "image_docker": "ctf/web-sqli-blind:1.0",
        "description": "Une interface d'authentification vulnérable filtre mal les entrées utilisateur sur le paramètre 'username'. En exploitant une technique d'injection SQL aveugle (inférence booléenne ou temporelle), extrayez le mot de passe de l'administrateur dans la table 'secret_vault'."
    },
    {
        "titre": "XSS Stockée — Cookie Stealing & Session Hijacking",
        "categorie": "Web - Client-Side",
        "difficulte": 2,
        "points": 25,
        "flag_attendu": "CTF{st0r3d_xss_c00k13_h1j4ck_succ3ss}",
        "image_docker": "ctf/web-xss-stored:1.0",
        "description": "Le module de commentaires de l'intranet étudiant permet de publier des avis publics. Un bot simulant le modérateur consulte chaque nouveau message. Construisez un payload capable d'exfiltrer le cookie de session 'ADMIN_TOKEN'."
    },
    {
        "titre": "IDOR — Broken Object Level Authorization",
        "categorie": "Web - API & Auth",
        "difficulte": 1,
        "points": 20,
        "flag_attendu": "CTF{1d0r_us3r_pr0f1l3_unpr0t3ct3d}",
        "image_docker": "ctf/web-idor-profile:1.0",
        "description": "L'API REST du portail étudiant expose les fiches de renseignements des inscrits via des identifiants numériques séquentiels. En modifiant la référence d'objet, accédez au profil confidentiel du doyen de l'université."
    },
    {
        "titre": "SSRF — Cloud Metadata & Internal Port Scanning",
        "categorie": "Web - Server-Side",
        "difficulte": 4,
        "points": 50,
        "flag_attendu": "CTF{ssrf_cl0ud_m3t4d4t4_l34k_v1}",
        "image_docker": "ctf/web-ssrf-metadata:1.0",
        "description": "Un service de génération de vignettes PDF permet de convertir une URL web fournie par l'utilisateur. En manipulant l'URL cible, contournez le filtre d'adresses privées et interrogez le service de métadonnées interne."
    },
    {
        "titre": "JWT Signature Bypass — Algorithm Confusion",
        "categorie": "Web - Cryptographie",
        "difficulte": 3,
        "points": 40,
        "flag_attendu": "CTF{jwt_k3y_c0nfus10n_rs4_h5256}",
        "image_docker": "ctf/web-jwt-bypass:1.0",
        "description": "Une application SaaS sécurise ses sessions à l'aide de jetons JSON Web Token (JWT) signés initialement avec une clé asymétrique RSA (RS256). Exploitez la confusion d'algorithme pour forger un jeton administrateur valide."
    },
    {
        "titre": "Command Injection — Image Processing Service",
        "categorie": "Web - Injection",
        "difficulte": 2,
        "points": 30,
        "flag_attendu": "CTF{c0mm4nd_1nj3ct10n_3x3c_sh3ll}",
        "image_docker": "ctf/web-cmdi-converter:1.0",
        "description": "Une application de conversion d'images invoque un binaire système en arrière-plan sans assainissement suffisant des noms de fichiers. Injectez une commande arbitraire pour lire le fichier /flag.txt."
    },
    {
        "titre": "Path Traversal & Arbitrary File Read",
        "categorie": "Web - Server-Side",
        "difficulte": 1,
        "points": 15,
        "flag_attendu": "CTF{d1r3ct0ry_tr4v3rs4l_3tc_p4sswd}",
        "image_docker": "ctf/web-lfi-traversal:1.0",
        "description": "Un point de terminaison de téléchargement de documents prend en paramètre le chemin d'un fichier statique. Exploitez une séquence de traversée de répertoires pour récupérer les fichiers sensibles du serveur."
    }
]


async def seed_data():
    """Initialise la base de donnees avec les tables et des defis de base si elle est vide."""
    logger.info("Creation des tables si necessaires...")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    except Exception as e:
        logger.warning(f"Connexion BDD impossible: {e}")
        return

    async with AsyncSessionLocal() as session:
        # 1. Verification / Creation des badges
        badges_exist = (await session.execute(select(func.count(Badge.id_badge)))).scalar()
        if not badges_exist:
            logger.info("Injection des badges par defaut...")
            for b in DEFAULT_BADGES:
                session.add(Badge(**b))
            await session.commit()

        # 2. Verification / Creation des defis
        chals_exist = (await session.execute(select(func.count(Challenge.id_challenge)))).scalar()
        if not chals_exist:
            logger.info("Injection des 7 defis Web par defaut...")
            for c in DEFAULT_CHALLENGES:
                session.add(Challenge(**c))
            await session.commit()

        # 3. Creation d'un compte admin par defaut (root@u-picardie.fr / password123)
        admin_query = select(Utilisateur).where(Utilisateur.email == "root@u-picardie.fr")
        admin_user = (await session.execute(admin_query)).scalar_one_or_none()
        if not admin_user:
            logger.info("Creation du compte administrateur de demonstration...")
            session.add(Utilisateur(
                pseudo="darkhack3r",
                email="root@u-picardie.fr",
                mot_de_passe_hash=get_password_hash("password123"),
                role=ROLE_ADMIN
            ))
            await session.commit()

    logger.info("Seed de donnees termine avec succes !")


if __name__ == "__main__":
    asyncio.run(seed_data())

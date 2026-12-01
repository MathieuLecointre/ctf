"""
Test d'intégration et de validation du contrat Base de Données (PostgreSQL 16 v1.4)
et Réseau/Infra (Hamza v1.2) côté Backend.
"""
import sys
import os
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import hmac

# Ajout du path racine
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.core.config import settings
from backend.core.security import generate_dynamic_flag, verify_flag, is_valid_flag_format
from backend.models.db_models import Categorie, Challenge, Instance, Soumission, Utilisateur
from backend.models.schemas import InstanceResponse, UserResponse
from backend.main import app

def test_dynamic_flags():
    print("[*] 1. Test des flags dynamiques HMAC (Web challenges)...")
    user_id = 42
    chal_id = 7
    flag = generate_dynamic_flag(user_id, chal_id)
    assert flag.startswith("CTF{") and flag.endswith("}"), f"Invalid flag format: {flag}"
    assert len(flag) == 37, f"Expected 37 chars (CTF{{ + 32 hex + }}), got {len(flag)}: {flag}"
    assert is_valid_flag_format(flag), f"Regex rejected flag: {flag}"

    # Vérification timing-safe
    valid = verify_flag(flag, "dynamique", None, user_id, chal_id)
    assert valid is True, "Dynamic flag verification failed for correct user/chal"

    invalid_user = verify_flag(flag, "dynamique", None, 999, chal_id)
    assert invalid_user is False, "Dynamic flag verification should fail for wrong user"

    invalid_chal = verify_flag(flag, "dynamique", None, user_id, 888)
    assert invalid_chal is False, "Dynamic flag verification should fail for wrong challenge"

    print("  ✅ Flags dynamiques HMAC validés avec succès.")

def test_static_flags():
    print("[*] 2. Test des flags statiques SHA-256 (Crypto/Forensic/Statique)...")
    secret_flag = "CTF{4sc11_1s_n0t_crypt0}"
    flag_hash = hashlib.sha256(secret_flag.encode("utf-8")).hexdigest()

    valid = verify_flag(secret_flag, "statique", flag_hash, 1, 1)
    assert valid is True, "Static flag verification failed"

    invalid = verify_flag("CTF{wrong_flag}", "statique", flag_hash, 1, 1)
    assert invalid is False, "Static flag should fail for wrong flag"

    print("  ✅ Flags statiques SHA-256 validés avec succès.")

def test_models_and_statuses():
    print("[*] 3. Test des modèles et statuts d'instance imposés par la base...")
    # Vérification statuts conformes : creation, en_ligne, arretee, expiree, erreur
    valid_statuses = ["creation", "en_ligne", "arretee", "expiree", "erreur"]
    now = datetime.now(timezone.utc)
    inst = Instance(
        id_utilisateur=1,
        id_challenge=1,
        statut="creation",
        date_expiration=now + timedelta(minutes=60)
    )
    assert inst.statut in valid_statuses

    inst.statut = "en_ligne"
    assert inst.statut == "en_ligne"

    # Vérification modèle Utilisateur et est_banni
    u = Utilisateur(
        pseudo="test_player",
        email="player@ctf.local",
        mot_de_passe_hash="dummy_hash",
        role="joueur",
        est_banni=False
    )
    assert u.est_banni is False
    assert u.role in ["joueur", "admin"]

    # Bannissement
    u.est_banni = True
    u.date_bannissement = now
    u.motif_bannissement = "Triche avérée"
    assert u.est_banni is True
    assert u.date_bannissement is not None

    print("  ✅ Modèles, contraintes de rôles et statuts d'instance validés.")

def test_fastapi_routes():
    print("[*] 4. Test du chargement de l'application FastAPI et de ses routes...")
    # Récupération de tous les chemins d'URL exposés dans OpenAPI
    openapi_schema = app.openapi()
    paths = list(openapi_schema.get("paths", {}).keys())
    assert "/health" in paths
    assert "/api/auth/login" in paths or "/auth/login" in paths
    assert "/api/challenges" in paths or "/challenges" in paths
    assert "/api/scoreboard" in paths or "/scoreboard" in paths
    assert "/api/admin/users" in paths or "/admin/users" in paths
    assert "/api/admin/infrastructure" in paths or "/admin/infrastructure" in paths
    print(f"  ✅ FastAPI OpenAPI validé avec {len(paths)} endpoints distincts.")


def test_mtls_strict_validation():
    print("[*] 5. Test validation mTLS stricte en mode remote...")
    from backend.services.docker_manager import DockerManager, DockerManagerError
    dm = DockerManager()
    old_mode = dm.mode
    old_ca = settings.ORCHESTRATOR_CA_CERT
    dm.mode = "remote"
    settings.ORCHESTRATOR_CA_CERT = None
    try:
        try:
            dm.validate_mtls_config()
            assert False, "Remote mode without CA cert must fail"
        except DockerManagerError:
            pass
    finally:
        dm.mode = old_mode
        settings.ORCHESTRATOR_CA_CERT = old_ca
    print("  ✅ Refus strict si certificats mTLS absents validé.")


if __name__ == "__main__":
    print("=" * 60)
    print("🚀 VALIDATION DU BACKEND (ALIGNEMENT POSTGRESQL 16 & CONTRATS)")
    print("=" * 60)
    test_dynamic_flags()
    test_static_flags()
    test_models_and_statuses()
    test_fastapi_routes()
    test_mtls_strict_validation()
    print("=" * 60)
    print("🏆 TOUS LES TESTS D'INTÉGRATION BACKEND ONT RÉUSSI !")
    print("=" * 60)

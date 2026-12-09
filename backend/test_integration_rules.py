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
from backend.models.schemas import InstanceResponse, UserCreate, UserResponse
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
    from backend.api.deps import oauth2_scheme_optional
    assert oauth2_scheme_optional.auto_error is False, "oauth2_scheme_optional must have auto_error=False"
    openapi_schema = app.openapi()
    paths = list(openapi_schema.get("paths", {}).keys())
    assert "/health" in paths
    assert "/api/health" in paths
    assert "/api/auth/login" in paths
    assert "/api/challenges" in paths
    assert "/api/instances" in paths
    assert "get" in openapi_schema["paths"]["/api/instances"], "GET /api/instances required by frontend challengeService.getInstances()"
    assert "post" in openapi_schema["paths"]["/api/instances"], "POST /api/instances required by frontend challengeService.startInstance()"
    assert "/api/instances/{instance_id}/stop" in paths
    assert "/api/instances/{instance_id}/extend" in paths
    assert "/api/admin/challenges/{challenge_id}/status" in paths
    assert "/api/scoreboard" in paths
    assert "/api/admin/users" in paths
    assert "/api/admin/infrastructure" in paths
    all_route_paths = [getattr(r, "path", None) for r in app.routes]
    assert "/internal/traefik" in all_route_paths, "/internal/traefik route missing"
    print(f"  ✅ FastAPI OpenAPI validé avec {len(paths)} endpoints distincts (+ /internal/traefik & routes front).")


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


def test_default_secrets_rejected_in_prod():
    print("[*] 6. Test refus de démarrage avec secrets par défaut en production...")
    from backend.core.config import Settings
    prod_default = Settings(ENVIRONMENT="production", DEBUG=False)
    try:
        prod_default.validate_production_secrets()
        assert False, "Default secrets should be rejected in production"
    except RuntimeError as e:
        assert "JWT_SECRET_KEY" in str(e) and "FLAG_SECRET" in str(e)

    prod_valid = Settings(
        ENVIRONMENT="production",
        DEBUG=False,
        JWT_SECRET_KEY="a8f29e0c1b7d4a5f6c3e2d1b0a9f8e7d6c5b4a3f",
        FLAG_SECRET="9f8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b2a1f0e",
    )
    prod_valid.validate_production_secrets()

    cors_parsed = Settings.parse_cors_origins("https://ctf.10-1-136-58.nip.io, http://localhost:5173")
    assert cors_parsed == ["https://ctf.10-1-136-58.nip.io", "http://localhost:5173"]
    print("  ✅ Refus secrets par défaut et parsing CORS validés.")


def test_traefik_provider_config():
    print("[*] 7. Test génération JSON du HTTP Provider /internal/traefik...")
    from backend.main import build_traefik_dynamic_config
    now = datetime.now(timezone.utc)
    inst = Instance(
        id_utilisateur=1,
        id_challenge=5,
        port=31001,
        statut="en_ligne",
        date_expiration=now + timedelta(minutes=30),
    )
    inst.id_instance = 42

    cfg = build_traefik_dynamic_config([inst])
    assert "http" in cfg
    routers = cfg["http"]["routers"]
    services = cfg["http"]["services"]
    assert "chal-42" in routers
    assert routers["chal-42"]["rule"] == f"Host(`42.{settings.INSTANCE_BASE_DOMAIN}`)"
    assert routers["chal-42"]["entryPoints"] == [settings.TRAEFIK_ENTRYPOINT]
    assert "tls" in routers["chal-42"]
    assert services["svc-chal-42"]["loadBalancer"]["servers"][0]["url"] == f"http://{settings.VM2_WIREGUARD_IP}:31001"

    empty_cfg = build_traefik_dynamic_config([])
    assert empty_cfg == {}, f"Expected empty dict {{}} for Traefik, got {empty_cfg}"
    print("  ✅ Configuration dynamique /internal/traefik validée.")


def test_register_password_confirmation_and_mtls_timeout():
    print("[*] 8. Test confirmation mot de passe à l'inscription et timeout mTLS (45s)...")
    from pydantic import ValidationError
    from unittest.mock import MagicMock, patch
    from backend.services.docker_manager import DockerManager

    # Compatibilité descendante (sans champ de confirmation)
    u_compat = UserCreate(username="alice", email="alice@ctf.local", password="Password123!")
    assert u_compat.pseudo == "alice" and u_compat.mot_de_passe == "Password123!"

    # Confirmation identique (FR & EN)
    u_ok1 = UserCreate(
        username="alice",
        email="alice@ctf.local",
        password="Password123!",
        confirm_password="Password123!",
    )
    assert u_ok1.mot_de_passe == "Password123!"

    u_ok2 = UserCreate(
        pseudo="bob",
        email="bob@ctf.local",
        mot_de_passe="Password123!",
        confirmation_mot_de_passe="Password123!",
    )
    assert u_ok2.mot_de_passe == "Password123!"

    # Confirmation différente ou vide -> rejetée (422)
    for bad_kwargs in (
        {"confirm_password": "Different123!"},
        {"confirmPassword": "Different123!"},
        {"password_confirmation": "Different123!"},
        {"confirmation_mot_de_passe": "Different123!"},
        {"mot_de_passe_confirmation": ""},
    ):
        try:
            UserCreate(
                username="mallory",
                email="mallory@ctf.local",
                password="Password123!",
                **bad_kwargs,
            )
            assert False, f"Mismatched confirmation must fail: {bad_kwargs}"
        except ValidationError as ve:
            assert "ne correspondent pas" in str(ve)

    # Vérification du timeout mTLS (>= 45s pour laisser la sonde VM2 de 30s se terminer)
    dm = DockerManager()
    with patch.object(dm, "validate_mtls_config"), patch("backend.services.docker_manager.ssl.create_default_context", return_value=MagicMock()):
        client = dm._get_mtls_client()
        try:
            assert client.timeout.read >= 45.0, f"Expected read timeout >= 45s, got {client.timeout.read}"
            assert client.timeout.connect <= 15.0
        finally:
            asyncio.run(client.aclose())

    print("  ✅ Validation confirmation mot de passe et timeout mTLS 45s validés.")


if __name__ == "__main__":
    print("=" * 60)
    print("🚀 VALIDATION DU BACKEND (ALIGNEMENT POSTGRESQL 16 & CONTRATS)")
    print("=" * 60)
    test_dynamic_flags()
    test_static_flags()
    test_models_and_statuses()
    test_fastapi_routes()
    test_mtls_strict_validation()
    test_default_secrets_rejected_in_prod()
    test_traefik_provider_config()
    test_register_password_confirmation_and_mtls_timeout()
    print("=" * 60)
    print("🏆 TOUS LES TESTS D'INTÉGRATION BACKEND ONT RÉUSSI !")
    print("=" * 60)

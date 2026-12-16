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
    assert "/api/auth/2fa/setup" in paths
    assert "/api/auth/2fa/enable" in paths
    assert "/api/auth/2fa/verify" in paths
    assert "/api/auth/2fa/disable" in paths
    assert "/api/auth/password-reset/totp" in paths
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


def test_totp_2fa_full_flow():
    print("[*] 9. Test complet 2FA TOTP (chiffrement Fernet, QR PNG, anti-rejeu, 5 essais, admin)...")
    import base64
    from fastapi import HTTPException
    import pyotp
    from unittest.mock import AsyncMock, MagicMock, patch
    from backend.api.deps import get_current_admin
    from backend.api.routes_auth import disable_2fa, enable_2fa, login_json, setup_2fa, verify_2fa_login
    from backend.core.security import get_password_hash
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
    from backend.models.schemas import (
        TwoFactorDisableRequest,
        TwoFactorEnableRequest,
        TwoFactorVerifyRequest,
        UserLogin,
    )

    # 9a. Chiffrement Fernet + QR code PNG base64
    secret = generate_totp_secret()
    encrypted = encrypt_totp_secret(secret)
    assert encrypted != secret and secret not in encrypted
    assert decrypt_totp_secret(encrypted) == secret

    uri = build_provisioning_uri(secret, "alice")
    assert uri.startswith("otpauth://totp/") and "CTF%20UPJV" in uri
    qr_uri = generate_qr_data_uri(uri)
    assert qr_uri.startswith("data:image/png;base64,")
    png_bytes = base64.b64decode(qr_uri.split(",", 1)[1])
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"

    # 9b. Vérification TOTP (code valide avec espace + code invalide)
    valid_code = pyotp.TOTP(secret).now()
    step = verify_totp_code(secret, f"{valid_code[:3]} {valid_code[3:]}")
    assert step is not None
    assert verify_totp_code(secret, "000000" if valid_code != "000000" else "999999") is None
    assert verify_totp_code(secret, "abcdef") is None

    async def _run_async_totp_checks():
        with patch("backend.core.totp.get_redis_client", new=AsyncMock(return_value=None)):
            # 9c. Anti-rejeu atomique
            assert await mark_totp_step_used(999, 123456) is True
            assert await mark_totp_step_used(999, 123456) is False

            # 9d. Challenge temporaire + blocage après 5 échecs + usage unique
            tok1, ttl1 = await create_login_challenge(42)
            assert ttl1 == settings.TOTP_TEMP_TOKEN_TTL_SECONDS
            ch = await get_login_challenge(tok1)
            assert ch["user_id"] == 42 and ch["attempts"] == 0
            for i in range(1, settings.TOTP_MAX_VERIFY_ATTEMPTS):
                attempts, locked = await record_failed_attempt(tok1)
                assert attempts == i and locked is False
            attempts, locked = await record_failed_attempt(tok1)
            assert attempts == settings.TOTP_MAX_VERIFY_ATTEMPTS and locked is True
            assert await get_login_challenge(tok1) is None

            tok2, _ = await create_login_challenge(42)
            assert await consume_login_challenge(tok2) is True
            assert await consume_login_challenge(tok2) is False

            # 9e. Parcours complet des handlers API (setup -> enable -> login -> verify -> disable)
            pwd_plain = "SuperSecret123!"
            player = Utilisateur(
                id_utilisateur=77,
                pseudo="alice_2fa",
                email="alice2fa@ctf.local",
                mot_de_passe_hash=get_password_hash(pwd_plain),
                role="joueur",
                est_banni=False,
                totp_actif=False,
                totp_secret_chiffre=None,
                date_inscription=datetime.now(timezone.utc),
            )
            fake_db = AsyncMock()
            fake_db.commit = AsyncMock()

            # Setup
            setup_res = await setup_2fa(current_user=player, db=fake_db)
            assert setup_res.qr_code.startswith("data:image/png;base64,")
            assert player.totp_actif is False
            assert player.totp_secret_chiffre is not None and setup_res.secret not in player.totp_secret_chiffre

            # Enable avec mauvais code -> 400
            try:
                await enable_2fa(
                    body=TwoFactorEnableRequest(code="000000" if pyotp.TOTP(setup_res.secret).now() != "000000" else "999999"),
                    current_user=player,
                    db=fake_db,
                )
                assert False, "Wrong TOTP code must fail enable_2fa"
            except HTTPException as exc:
                assert exc.status_code == 400

            # Enable avec bon code -> totp_actif = True
            good_setup_code = pyotp.TOTP(setup_res.secret).now()
            enable_res = await enable_2fa(
                body=TwoFactorEnableRequest(code=good_setup_code),
                current_user=player,
                db=fake_db,
            )
            assert enable_res.totp_actif is True and player.totp_actif is True

            # Login avec 2FA active -> renvoie requires_2fa=True sans JWT
            exec_res = MagicMock()
            exec_res.scalar_one_or_none.return_value = player
            fake_db.execute = AsyncMock(return_value=exec_res)
            login_res = await login_json(
                credentials=UserLogin(email="alice2fa@ctf.local", password=pwd_plain),
                db=fake_db,
            )
            assert getattr(login_res, "requires_2fa", False) is True
            assert hasattr(login_res, "temp_token") and not hasattr(login_res, "access_token")

            # Rejeu du même code TOTP sur /2fa/verify -> rejeté 401
            fake_db.get = AsyncMock(return_value=player)
            try:
                await verify_2fa_login(
                    body=TwoFactorVerifyRequest(temp_token=login_res.temp_token, code=good_setup_code),
                    db=fake_db,
                )
                assert False, "Replayed TOTP code must be rejected"
            except HTTPException as exc:
                assert exc.status_code == 401

            # Vérification réussie avec un code d'une fenêtre fraîche -> JWT délivré
            next_step_code = pyotp.TOTP(setup_res.secret).at((int(__import__("time").time() // 30) + 1) * 30)
            with patch("backend.api.routes_auth._get_user_score_and_rank", new=AsyncMock(return_value=(150, 3))), \
                 patch("backend.api.routes_auth._get_user_solved_challenges", new=AsyncMock(return_value=[])):
                token_res = await verify_2fa_login(
                    body=TwoFactorVerifyRequest(temp_token=login_res.temp_token, code=next_step_code),
                    db=fake_db,
                )
            assert token_res.access_token and token_res.requires_2fa is False
            assert token_res.user["totp_actif"] is True

            # Disable joueur : mauvais mdp -> 401, bon mdp -> totp_actif = False
            try:
                await disable_2fa(
                    body=TwoFactorDisableRequest(password="WrongPass!"),
                    current_user=player,
                    db=fake_db,
                )
                assert False, "Wrong password must fail disable_2fa"
            except HTTPException as exc:
                assert exc.status_code == 401

            dis_res = await disable_2fa(
                body=TwoFactorDisableRequest(password=pwd_plain),
                current_user=player,
                db=fake_db,
            )
            assert dis_res.totp_actif is False and player.totp_secret_chiffre is None

            # 9f. Politique admin : 2FA obligatoire (get_current_admin + refus disable)
            admin_user = Utilisateur(
                id_utilisateur=1,
                pseudo="admin_ctf",
                email="admin@ctf.local",
                mot_de_passe_hash=get_password_hash(pwd_plain),
                role="admin",
                est_banni=False,
                totp_actif=False,
                totp_secret_chiffre=None,
            )
            old_req = settings.REQUIRE_ADMIN_TOTP
            settings.REQUIRE_ADMIN_TOTP = True
            try:
                try:
                    await get_current_admin(current_user=admin_user)
                    assert False, "Admin without 2FA must be blocked when REQUIRE_ADMIN_TOTP=True"
                except HTTPException as exc:
                    assert exc.status_code == 403

                admin_user.totp_actif = True
                admin_user.totp_secret_chiffre = encrypted
                assert await get_current_admin(current_user=admin_user) is admin_user

                try:
                    await disable_2fa(
                        body=TwoFactorDisableRequest(password=pwd_plain),
                        current_user=admin_user,
                        db=fake_db,
                    )
                    assert False, "Admin must not disable mandatory 2FA"
                except HTTPException as exc:
                    assert exc.status_code == 403
            finally:
                settings.REQUIRE_ADMIN_TOTP = old_req

    asyncio.run(_run_async_totp_checks())
    print("  ✅ Parcours complet 2FA TOTP (chiffrement, QR, anti-rejeu, 5 essais, politique admin) validé.")


def test_password_reset_with_totp():
    print("[*] 10. Test réinitialisation autonome du mot de passe via 2FA TOTP...")
    from fastapi import HTTPException
    from pydantic import ValidationError
    import pyotp
    from unittest.mock import AsyncMock, MagicMock, patch
    from backend.api.routes_auth import reset_password_with_totp
    from backend.core.security import get_password_hash, verify_password
    from backend.core.totp import encrypt_totp_secret, generate_totp_secret
    from backend.models.schemas import PasswordResetTotpRequest

    # Validation schéma : confirmation différente -> 422
    try:
        PasswordResetTotpRequest(
            email="alice@ctf.local",
            code="123456",
            new_password="NewPassword123!",
            confirm_password="OtherPassword123!",
        )
        assert False, "Mismatched password confirmation must fail"
    except ValidationError as ve:
        assert "ne correspondent pas" in str(ve)

    async def _run_reset_checks():
        with patch("backend.core.totp.get_redis_client", new=AsyncMock(return_value=None)):
            secret = generate_totp_secret()
            user = Utilisateur(
                id_utilisateur=88,
                pseudo="reset_player",
                email="reset@ctf.local",
                mot_de_passe_hash=get_password_hash("OldPassword123!"),
                role="joueur",
                est_banni=False,
                totp_actif=True,
                totp_secret_chiffre=encrypt_totp_secret(secret),
            )
            fake_db = AsyncMock()
            fake_db.commit = AsyncMock()
            exec_res = MagicMock()
            exec_res.scalar_one_or_none.return_value = user
            fake_db.execute = AsyncMock(return_value=exec_res)

            # Mauvais code TOTP -> 400 générique
            valid_code = pyotp.TOTP(secret).now()
            wrong_code = "000000" if valid_code != "000000" else "999999"
            try:
                await reset_password_with_totp(
                    body=PasswordResetTotpRequest(
                        email="reset@ctf.local",
                        code=wrong_code,
                        new_password="NewPassword123!",
                        confirm_password="NewPassword123!",
                    ),
                    db=fake_db,
                )
                assert False, "Wrong TOTP code must be rejected"
            except HTTPException as exc:
                assert exc.status_code == 400

            # Bon code TOTP -> mot de passe mis à jour
            res = await reset_password_with_totp(
                body=PasswordResetTotpRequest(
                    email="reset@ctf.local",
                    code=valid_code,
                    new_password="NewPassword123!",
                    confirm_password="NewPassword123!",
                ),
                db=fake_db,
            )
            assert "réinitialisé" in res.message.lower()
            assert verify_password("NewPassword123!", user.mot_de_passe_hash)
            assert not verify_password("OldPassword123!", user.mot_de_passe_hash)

            # Rejeu du même code TOTP -> rejeté 400
            try:
                await reset_password_with_totp(
                    body=PasswordResetTotpRequest(
                        email="reset@ctf.local",
                        code=valid_code,
                        new_password="AnotherPassword123!",
                        confirm_password="AnotherPassword123!",
                    ),
                    db=fake_db,
                )
                assert False, "Replayed TOTP code must be rejected"
            except HTTPException as exc:
                assert exc.status_code == 400

            # Compte sans 2FA -> rejeté 400 générique
            user.totp_actif = False
            next_code = pyotp.TOTP(secret).at((int(__import__("time").time() // 30) + 1) * 30)
            try:
                await reset_password_with_totp(
                    body=PasswordResetTotpRequest(
                        email="reset@ctf.local",
                        code=next_code,
                        new_password="AnotherPassword123!",
                        confirm_password="AnotherPassword123!",
                    ),
                    db=fake_db,
                )
                assert False, "Account without active 2FA must be rejected"
            except HTTPException as exc:
                assert exc.status_code == 400

    asyncio.run(_run_reset_checks())
    print("  ✅ Réinitialisation autonome du mot de passe via 2FA TOTP validée.")


def test_flag_validation_on_already_solved_challenge():
    print("[*] 11. Test validation de flag sur défi déjà résolu (rejet faux flag + arrêt auto si vrai flag)...")
    from unittest.mock import AsyncMock, MagicMock, patch
    from backend.api.routes_challenges import submit_challenge_flag

    async def _run_flag_checks():
        player = Utilisateur(
            id_utilisateur=12,
            pseudo="mathieu_demo",
            email="mathieu@ctf.local",
            mot_de_passe_hash="dummy",
            role="joueur",
            est_banni=False,
        )
        chal = Challenge(
            id_challenge=5,
            titre="IDOR — API REST Étudiante",
            description="Test",
            id_categorie=1,
            difficulte=1,
            points=50,
            type_flag="dynamique",
            flag_hash=None,
            type_acces="web",
            est_actif=True,
        )
        prev_solve = Soumission(
            id_utilisateur=12,
            id_challenge=5,
            est_valide=True,
            points_attribues=50,
        )
        active_inst = Instance(
            id_utilisateur=12,
            id_challenge=5,
            container_id="cid_demo_idor",
            url_cible="https://42.chal.10-1-136-58.nip.io",
            statut="en_ligne",
            date_lancement=datetime.now(timezone.utc) - timedelta(minutes=2),
            date_expiration=datetime.now(timezone.utc) + timedelta(minutes=58),
        )
        active_inst.id_instance = 42

        fake_request = MagicMock()
        fake_request.headers = {"X-Forwarded-For": "10.1.136.10"}
        fake_request.client = MagicMock(host="172.20.0.250")

        # 11a. Faux flag sur un défi DÉJÀ résolu -> DOIT être rejeté et NE PAS couper l'instance
        fake_db_wrong = AsyncMock()
        fake_db_wrong.get = AsyncMock(return_value=chal)
        fake_db_wrong.add = MagicMock()
        fake_db_wrong.commit = AsyncMock()
        fake_db_wrong.refresh = AsyncMock()
        solved_res = MagicMock()
        solved_res.scalar_one_or_none.return_value = prev_solve
        fake_db_wrong.execute = AsyncMock(return_value=solved_res)

        with patch("backend.api.routes_challenges.docker_manager.stop_instance", new=AsyncMock(return_value=True)) as stop_mock:
            res_wrong = await submit_challenge_flag(
                challenge_id=5,
                payload={"flag": "CTF{00000000000000000000000000000000}"},
                request=fake_request,
                current_user=player,
                db=fake_db_wrong,
            )
            assert res_wrong["is_valid"] is False, f"Wrong flag on solved challenge must be rejected: {res_wrong}"
            assert stop_mock.await_count == 0, "Instance must NOT be stopped on wrong flag"
            assert active_inst.statut == "en_ligne"

        # 11b. Vrai flag sur un défi DÉJÀ résolu (ex: démo) -> accepté (0 pt, already_solved=True) ET coupe l'instance
        fake_db_right = AsyncMock()
        fake_db_right.get = AsyncMock(return_value=chal)
        fake_db_right.add = MagicMock()
        fake_db_right.commit = AsyncMock()
        inst_res = MagicMock()
        inst_res.scalar_one_or_none.return_value = active_inst
        fake_db_right.execute = AsyncMock(side_effect=[solved_res, inst_res])

        good_flag = generate_dynamic_flag(player.id_utilisateur, chal.id_challenge)
        with patch("backend.api.routes_challenges.docker_manager.stop_instance", new=AsyncMock(return_value=True)) as stop_mock:
            res_right = await submit_challenge_flag(
                challenge_id=5,
                payload={"flag": good_flag},
                request=fake_request,
                current_user=player,
                db=fake_db_right,
            )
            assert res_right["is_valid"] is True
            assert res_right["already_solved"] is True
            assert res_right["points_awarded"] == 0
            assert fake_db_right.add.call_count == 0, "No duplicate valid submission should be inserted"
            assert stop_mock.await_count == 1, "Active instance MUST be stopped when re-validating a correct flag"
            stop_mock.assert_awaited_once_with("cid_demo_idor")
            assert active_inst.statut == "arretee"

    asyncio.run(_run_flag_checks())
    print("  ✅ Validation de flag sur défi déjà résolu (rejet faux flag + arrêt auto) validée.")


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
    test_totp_2fa_full_flow()
    test_password_reset_with_totp()
    test_flag_validation_on_already_solved_challenge()
    print("=" * 60)
    print("🏆 TOUS LES TESTS D'INTÉGRATION BACKEND ONT RÉUSSI !")
    print("=" * 60)

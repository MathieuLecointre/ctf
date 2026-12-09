"""
Tests unitaires de l'Agent Orchestrateur (VM 2) avec mock du démon Docker.
Valide : challenges.yml, refus sans gVisor, no-pull, flag env, port_interne 8080,
cap_drop/pids_limit/read_only, blocage DELETE non-CTF, extend (plafond 3h), cleanup et réseaux vides.
"""
import asyncio
from datetime import datetime, timedelta, timezone
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from orchestrator.config import settings
from orchestrator.service import (
    OrchestratorCapacityError,
    OrchestratorConflictError,
    OrchestratorService,
)


def make_mock_service(runtimes=None, skip_readiness=True):
    svc = OrchestratorService.__new__(OrchestratorService)
    svc._lock = __import__("threading").Lock()
    svc._expirations = {}
    svc.client = MagicMock()
    svc._available_runtimes = runtimes if runtimes is not None else ["runsc", "runc"]
    svc.client.info.return_value = {"Runtimes": {r: {} for r in svc._available_runtimes}}
    svc.client.containers.list.return_value = []
    svc.client.images.get.return_value = MagicMock()
    mock_net = MagicMock()
    mock_net.name = "net_joueur1"
    mock_net.containers = []
    svc.client.networks.get.side_effect = __import__("docker.errors").errors.NotFound("not found")
    svc.client.networks.create.return_value = mock_net
    svc.client.containers.get.side_effect = __import__("docker.errors").errors.NotFound("not found")

    fake_container = MagicMock()
    fake_container.id = "deadbeef1234567890"
    fake_container.name = "chal_u1_c5"
    fake_container.status = "running"
    svc.client.containers.run.return_value = fake_container
    if skip_readiness:
        svc._wait_for_container_ready = MagicMock()
    return svc


def test_gvisor_required():
    print("[*] 1. Test refus 503 si gVisor (runsc) est absent...")
    svc = make_mock_service(runtimes=["runc"])
    old_req = settings.REQUIRE_GVISOR
    settings.REQUIRE_GVISOR = True
    try:
        try:
            asyncio.run(svc.start_challenge_instance(1, 1, flag="CTF{abc}"))
            assert False, "Should have raised OrchestratorCapacityError"
        except OrchestratorCapacityError as e:
            assert "runsc" in str(e)
    finally:
        settings.REQUIRE_GVISOR = old_req
    print("  ✅ Refus sans gVisor validé.")


def test_whitelist_and_no_pull():
    print("[*] 2. Test whitelist challenges.yml et interdiction d'auto-pull...")
    svc = make_mock_service()
    # ID inconnu
    try:
        asyncio.run(svc.start_challenge_instance(1, 999, flag="CTF{abc}"))
        assert False, "Unknown challenge should raise ValueError"
    except ValueError as e:
        assert "challenges.yml" in str(e)

    # Image absente localement
    svc.client.images.get.side_effect = __import__("docker.errors").errors.ImageNotFound("missing")
    try:
        asyncio.run(svc.start_challenge_instance(1, 1, flag="CTF{abc}"))
        assert False, "Missing local image should raise ValueError"
    except ValueError as e:
        assert "auto-pull interdit" in str(e)
    print("  ✅ Whitelist challenges.yml et no-pull validés.")


def test_hardened_container_launch():
    print("[*] 3. Test lancement durci (FLAG env, port 8080, pids_limit, read_only, expires_at)...")
    svc = make_mock_service()
    res = asyncio.run(svc.start_challenge_instance(1, 5, flag="CTF{secret_hmac_flag}", ttl_minutes=45))
    assert res["port"] == 31001 or res["port"] >= settings.PORT_RANGE_START
    assert res["runtime"] == "runsc"

    call_kwargs = svc.client.containers.run.call_args.kwargs
    assert call_kwargs["environment"] == {"FLAG": "CTF{secret_hmac_flag}"}
    assert "8080/tcp" in call_kwargs["ports"]
    assert call_kwargs["pids_limit"] == 128
    assert call_kwargs["mem_limit"] == "128m"
    assert call_kwargs["read_only"] is True
    assert "/tmp" in call_kwargs["tmpfs"]
    assert call_kwargs["cap_drop"] == ["ALL"]
    assert "ctf.expires_at" in call_kwargs["labels"]
    assert "ctf.created_at" in call_kwargs["labels"]
    assert call_kwargs["labels"]["ctf.player_id"] == "1"
    print("  ✅ Paramètres de durcissement et injection FLAG validés.")


def test_non_ctf_container_protected():
    print("[*] 4. Test protection DELETE/status contre les conteneurs non-CTF (cAdvisor...)...")
    svc = make_mock_service()
    cadvisor = MagicMock()
    cadvisor.labels = {"com.docker.compose.service": "cadvisor"}
    svc.client.containers.get.side_effect = None
    svc.client.containers.get.return_value = cadvisor

    stopped = asyncio.run(svc.stop_challenge_instance("cadvisor"))
    assert stopped is False, "Non-CTF container must NEVER be stopped"
    cadvisor.remove.assert_not_called()

    status_res = asyncio.run(svc.get_instance_status("cadvisor"))
    assert status_res is None, "Non-CTF container status must return None (404)"
    print("  ✅ Conteneurs non-CTF strictement protégés.")


def test_extend_and_expiration_cleanup():
    print("[*] 5. Test prolongation (+30 min, plafond 3h) et nettoyage expirés + réseau vide...")
    svc = make_mock_service()
    now = datetime.now(timezone.utc)
    c_id = "ctf_container_1"
    c = MagicMock()
    c.id = c_id
    c.name = "chal_u1_c1"
    c.labels = {
        "ctf.player_id": "1",
        "ctf.challenge_id": "1",
        "ctf.created_at": now.isoformat(),
        "ctf.expires_at": (now + timedelta(minutes=60)).isoformat(),
    }
    c.attrs = {"NetworkSettings": {"Networks": {"net_joueur1": {}}}}
    svc.client.containers.get.side_effect = None
    svc.client.containers.get.return_value = c

    # 1ere prolongation (+30m) OK
    ext1 = asyncio.run(svc.extend_challenge_instance(c_id, add_minutes=30))
    assert ext1["status"] == "extended"

    # Forcer expiration proche du plafond 3h et verifier blocage 409
    svc._expirations[c_id] = (now + timedelta(hours=2, minutes=50)).isoformat()
    try:
        asyncio.run(svc.extend_challenge_instance(c_id, add_minutes=30))
        assert False, "Exceeding 3h ceiling should raise OrchestratorConflictError"
    except OrchestratorConflictError:
        pass

    # Test cleanup sur conteneur expiré + suppression réseau vide
    svc._expirations[c_id] = (now - timedelta(seconds=10)).isoformat()
    svc.client.containers.list.return_value = [c]
    mock_net = MagicMock()
    mock_net.containers = []
    svc.client.networks.get.side_effect = None
    svc.client.networks.get.return_value = mock_net

    cleaned = asyncio.run(svc.cleanup_expired_instances())
    assert cleaned == 1
    c.remove.assert_called_once_with(force=True)
    mock_net.remove.assert_called_once()
    print("  ✅ Prolongation (plafond 3h), cleanup et suppression réseau vide validés.")


def test_readiness_probe_and_failure_cleanup():
    print("[*] 6. Test sonde de disponibilité HTTP (retry, crash précoce et timeout + nettoyage)...")
    old_timeout = settings.CONTAINER_READY_TIMEOUT_SECONDS
    old_interval = settings.CONTAINER_READY_POLL_INTERVAL_SECONDS
    settings.CONTAINER_READY_TIMEOUT_SECONDS = 0.25
    settings.CONTAINER_READY_POLL_INTERVAL_SECONDS = 0.05
    try:
        # 6a. Succès au 2e essai HTTP (après ConnectionRefusedError initial pendant le boot gVisor)
        svc = make_mock_service(skip_readiness=False)
        attempts = {"count": 0}

        class FakeConn:
            def __init__(self, host, port, timeout=None):
                pass

            def request(self, method, path):
                attempts["count"] += 1
                if attempts["count"] == 1:
                    raise ConnectionRefusedError("booting")

            def getresponse(self):
                resp = MagicMock()
                resp.status = 200
                resp.read.return_value = b"ok"
                return resp

            def close(self):
                pass

        with patch("orchestrator.service.http.client.HTTPConnection", FakeConn):
            res = asyncio.run(svc.start_challenge_instance(1, 5, flag="CTF{ready_ok}"))
        assert res["status"] == "running"
        assert attempts["count"] == 2

        # 6b. Arrêt prématuré du conteneur (status='exited') -> abort immédiat + nettoyage conteneur & réseau
        svc_crash = make_mock_service(skip_readiness=False)
        fake_c = svc_crash.client.containers.run.return_value
        fake_c.status = "exited"
        mock_net = svc_crash.client.networks.create.return_value
        svc_crash.client.networks.get.side_effect = [
            __import__("docker.errors").errors.NotFound("not found"),
            mock_net,
        ]
        try:
            asyncio.run(svc_crash.start_challenge_instance(1, 5, flag="CTF{crash}"))
            assert False, "Crashed container must raise RuntimeError"
        except RuntimeError as e:
            assert "exited" in str(e)
        fake_c.remove.assert_called_once_with(force=True)
        assert fake_c.id not in svc_crash._expirations
        mock_net.remove.assert_called_once()

        # 6c. Timeout de disponibilité -> TimeoutError + nettoyage conteneur & réseau
        svc_timeout = make_mock_service(skip_readiness=False)
        fake_c2 = svc_timeout.client.containers.run.return_value
        mock_net2 = svc_timeout.client.networks.create.return_value
        svc_timeout.client.networks.get.side_effect = [
            __import__("docker.errors").errors.NotFound("not found"),
            mock_net2,
        ]

        class AlwaysRefusedConn:
            def __init__(self, host, port, timeout=None):
                pass

            def request(self, method, path):
                raise ConnectionRefusedError("still booting")

            def close(self):
                pass

        with patch("orchestrator.service.http.client.HTTPConnection", AlwaysRefusedConn):
            try:
                asyncio.run(svc_timeout.start_challenge_instance(1, 5, flag="CTF{timeout}"))
                assert False, "Unresponsive container must raise TimeoutError"
            except TimeoutError:
                pass
        fake_c2.remove.assert_called_once_with(force=True)
        assert fake_c2.id not in svc_timeout._expirations
        mock_net2.remove.assert_called_once()
    finally:
        settings.CONTAINER_READY_TIMEOUT_SECONDS = old_timeout
        settings.CONTAINER_READY_POLL_INTERVAL_SECONDS = old_interval
    print("  ✅ Sonde HTTP de disponibilité et nettoyage automatique validés.")


if __name__ == "__main__":
    print("=" * 60)
    print("🚀 VALIDATION DE L'ORCHESTRATEUR VM 2 (CONTRAT RÉSEAU v1.2)")
    print("=" * 60)
    test_gvisor_required()
    test_whitelist_and_no_pull()
    test_hardened_container_launch()
    test_non_ctf_container_protected()
    test_extend_and_expiration_cleanup()
    test_readiness_probe_and_failure_cleanup()
    print("=" * 60)
    print("🏆 TOUS LES TESTS DE L'ORCHESTRATEUR ONT RÉUSSI !")
    print("=" * 60)

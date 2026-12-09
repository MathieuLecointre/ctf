import asyncio
from datetime import datetime, timedelta, timezone
import http.client
import json
import logging
import os
import re
import socket
import threading
import time
from typing import Any, Dict, List, Optional

import docker
from docker.errors import DockerException, ImageNotFound, NotFound
import yaml

from orchestrator.config import settings

logger = logging.getLogger("orchestrator.service")


class OrchestratorCapacityError(Exception):
    """Levée lorsque VM2 est saturée ou que gVisor (runsc) est requis mais indisponible (HTTP 503)."""
    pass


class OrchestratorConflictError(Exception):
    """Levée lors d'un dépassement du plafond de prolongation 3h (HTTP 409)."""
    pass


def _parse_mem_mb(mem_str: str) -> int:
    """Convertit une chaîne mémoire Docker ('128m', '1g') en mégaoctets."""
    match = re.match(r"^\s*(\d+)\s*([kmgKMG]?)\s*$", str(mem_str))
    if not match:
        return 128
    val = int(match.group(1))
    unit = match.group(2).lower()
    if unit == "g":
        return val * 1024
    if unit == "k":
        return max(1, val // 1024)
    return val


class OrchestratorService:
    """
    Service Docker d'exécution isolée sur la VM 2.
    Gère l'isolation gVisor obligatoire, les réseaux par joueur, la whitelist challenges.yml,
    le verrou d'attribution de ports, et l'expiration automatique à deux niveaux.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._expirations: Dict[str, str] = self._load_expirations()
        try:
            self.client = docker.DockerClient(base_url=settings.DOCKER_HOST)
            self._available_runtimes = self._detect_runtimes()
        except DockerException as e:
            logger.error(f"Erreur d'initialisation Docker sur VM 2: {e}")
            self.client = None
            self._available_runtimes = []

    # ------------------------------------------------------------------
    # Chargement catalogue challenges.yml & persistance des expirations
    # ------------------------------------------------------------------
    def _load_challenges_catalog(self) -> Dict[int, Dict[str, Any]]:
        """Charge le fichier challenges.yml (id_challenge -> config)."""
        candidates = [
            settings.CHALLENGES_CONFIG_PATH,
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "challenges.yml"),
        ]
        for path in candidates:
            if path and os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                raw_chals = data.get("challenges", {})
                return {int(k): v for k, v in raw_chals.items()}
        logger.warning("Aucun fichier challenges.yml trouvé !")
        return {}

    def _load_expirations(self) -> Dict[str, str]:
        try:
            if os.path.exists(settings.EXPIRATIONS_STATE_PATH):
                with open(settings.EXPIRATIONS_STATE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        return data
        except Exception:
            pass
        return {}

    def _save_expirations(self) -> None:
        try:
            with open(settings.EXPIRATIONS_STATE_PATH, "w", encoding="utf-8") as f:
                json.dump(self._expirations, f)
        except Exception:
            pass

    def _detect_runtimes(self) -> List[str]:
        """Détecte les runtimes disponibles sur le démon Docker (ex: runsc, runc)."""
        if not self.client:
            return []
        try:
            info = self.client.info()
            runtimes = info.get("Runtimes", {})
            keys = list(runtimes.keys())
            logger.info(f"Runtimes Docker détectés sur VM 2 : {keys}")
            return keys
        except Exception:
            return ["runc"]

    def get_available_runtimes(self) -> List[str]:
        if self.client and not self._available_runtimes:
            self._available_runtimes = self._detect_runtimes()
        return self._available_runtimes

    def is_gvisor_available(self) -> bool:
        return "runsc" in self.get_available_runtimes()

    # ------------------------------------------------------------------
    # Gestion des ports et des réseaux
    # ------------------------------------------------------------------
    def _find_available_port(self) -> int:
        """Trouve un port libre dans la plage définie (31001-31999). Doit être appelé sous self._lock."""
        used_ports = set()
        for container in self.client.containers.list(all=False):
            ports_dict = container.attrs.get("NetworkSettings", {}).get("Ports", {}) or {}
            for mappings in ports_dict.values():
                if mappings:
                    for m in mappings:
                        host_port = m.get("HostPort")
                        if host_port and host_port.isdigit():
                            used_ports.add(int(host_port))

        for port in range(settings.PORT_RANGE_START, settings.PORT_RANGE_END + 1):
            if port not in used_ports:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(0.1)
                    # Vérifie sur localhost et sur l'IP WireGuard si possible
                    if s.connect_ex(("127.0.0.1", port)) != 0:
                        return port

        raise OrchestratorCapacityError("Aucun port libre disponible dans la plage allouée.")

    def _get_or_create_player_network(self, id_utilisateur: int):
        """
        Crée un bridge Docker isolé par joueur (ex: net_joueur1).
        Aucun sous-réseau codé en dur : Docker daemon.json (default-address-pools) gère les /24.
        """
        network_name = f"{settings.PLAYER_NET_PREFIX}{id_utilisateur}"
        try:
            return self.client.networks.get(network_name)
        except NotFound:
            logger.info(f"Création du réseau isolé {network_name} (via default-address-pools)")
            return self.client.networks.create(
                network_name,
                driver="bridge",
                internal=False,  # Trafic sortant bloqué par nftables sur l'hôte VM 2
                labels={"ctf.player": str(id_utilisateur)},
            )

    def _cleanup_player_network_if_empty(self, network_name: str) -> None:
        """Supprime le réseau du joueur s'il ne contient plus aucun conteneur."""
        if not network_name or not network_name.startswith(settings.PLAYER_NET_PREFIX):
            return
        try:
            net = self.client.networks.get(network_name)
            net.reload()
            if not net.containers:
                net.remove()
                logger.info(f"Réseau joueur vide supprimé : {network_name}")
        except NotFound:
            pass
        except Exception as e:
            logger.warning(f"Impossible de supprimer le réseau {network_name}: {e}")

    def _get_effective_expiration(self, container) -> Optional[datetime]:
        """Retourne l'expiration effective (override JSON si prolongé, sinon label ctf.expires_at)."""
        raw = self._expirations.get(container.id) or (container.labels or {}).get("ctf.expires_at")
        if not raw:
            return None
        try:
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            return None

    def _is_ctf_container(self, container) -> bool:
        """Vérifie strictement que le conteneur appartient à la plateforme CTF."""
        return "ctf.player_id" in (container.labels or {})

    # ------------------------------------------------------------------
    # Démarrage d'instance
    # ------------------------------------------------------------------
    async def start_challenge_instance(
        self,
        id_utilisateur: int,
        id_challenge: int,
        flag: str,
        ttl_minutes: int = 60,
        port_interne: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Instancie le conteneur du défi selon challenges.yml avec gVisor obligatoire,
        durcissement (pids_limit, mem_limit, cap_drop, read_only/tmpfs) et expiration UTC.
        """
        if not self.client:
            raise OrchestratorCapacityError("Démon Docker inaccessible sur VM 2.")

        # 1. Vérification gVisor obligatoire
        runtimes = self.get_available_runtimes()
        if settings.REQUIRE_GVISOR and "runsc" not in runtimes:
            raise OrchestratorCapacityError(
                "Runtime gVisor (runsc) absent : lancement refusé par politique de sécurité."
            )
        chosen_runtime = "runsc" if "runsc" in runtimes else "runc"

        # 2. Recherche dans la whitelist challenges.yml (jamais de image_docker arbitraire)
        catalog = self._load_challenges_catalog()
        if id_challenge not in catalog:
            raise ValueError(f"Défi #{id_challenge} non répertorié dans challenges.yml.")

        chal_cfg = catalog[id_challenge]
        image_name = chal_cfg["image"]
        effective_port = int(chal_cfg.get("port_interne") or port_interne or 8080)
        mem_limit = str(chal_cfg.get("mem_limit") or settings.CONTAINER_MEM_LIMIT)
        cpu_limit = float(chal_cfg.get("cpu_limit") or settings.CONTAINER_CPU_LIMIT)
        pids_limit = int(chal_cfg.get("pids_limit") or settings.CONTAINER_PIDS_LIMIT)
        read_only = bool(chal_cfg.get("read_only", True))
        tmpfs_cfg = chal_cfg.get("tmpfs") or {"/tmp": "rw,noexec,nosuid,size=16m"}

        loop = asyncio.get_running_loop()

        def _sync_start():
            with self._lock:
                # 3. Vérification stricte de présence locale de l'image (JAMAIS de pull)
                try:
                    self.client.images.get(image_name)
                except ImageNotFound:
                    raise ValueError(
                        f"Image '{image_name}' introuvable localement sur VM 2 (auto-pull interdit)."
                    )

                # 4. Vérification du plafond global sur VM 2
                active_ctf = [
                    c for c in self.client.containers.list(filters={"label": "ctf.player_id"})
                ]
                container_name = f"chal_u{id_utilisateur}_c{id_challenge}"
                other_active = [c for c in active_ctf if c.name != container_name]

                if len(other_active) >= settings.MAX_GLOBAL_CONTAINERS:
                    raise OrchestratorCapacityError(
                        f"Capacité VM 2 atteinte ({settings.MAX_GLOBAL_CONTAINERS} conteneurs actifs)."
                    )

                used_ram_mb = sum(
                    _parse_mem_mb((c.labels or {}).get("ctf.mem_limit_mb", "128m"))
                    for c in other_active
                )
                requested_ram_mb = _parse_mem_mb(mem_limit)
                if used_ram_mb + requested_ram_mb > settings.MAX_GLOBAL_RAM_MB:
                    raise OrchestratorCapacityError(
                        f"Mémoire globale VM 2 saturée ({used_ram_mb} Mo / {settings.MAX_GLOBAL_RAM_MB} Mo)."
                    )

                # 5. Nettoyage si un conteneur du même nom existait déjà
                try:
                    existing = self.client.containers.get(container_name)
                    self._expirations.pop(existing.id, None)
                    existing.remove(force=True)
                except NotFound:
                    pass

                # 6. Réseau joueur & port libre sous verrou
                network = self._get_or_create_player_network(id_utilisateur)
                allocated_port = self._find_available_port()

                now = datetime.now(timezone.utc)
                expires_at = now + timedelta(minutes=ttl_minutes)

                # 7. Lancement durci du conteneur (ne jamais logguer `flag`)
                run_kwargs: Dict[str, Any] = {
                    "image": image_name,
                    "name": container_name,
                    "detach": True,
                    "network": network.name,
                    "runtime": chosen_runtime,
                    "environment": {"FLAG": flag},
                    "ports": {f"{effective_port}/tcp": (settings.VM2_WIREGUARD_IP, allocated_port)},
                    "mem_limit": mem_limit,
                    "nano_cpus": int(cpu_limit * 1e9),
                    "pids_limit": pids_limit,
                    "read_only": read_only,
                    "cap_drop": ["ALL"],
                    "security_opt": ["no-new-privileges:true"],
                    "restart_policy": {"Name": "no"},
                    "labels": {
                        "ctf.player_id": str(id_utilisateur),
                        "ctf.challenge_id": str(id_challenge),
                        "ctf.allocated_port": str(allocated_port),
                        "ctf.mem_limit_mb": str(requested_ram_mb),
                        "ctf.created_at": now.isoformat(),
                        "ctf.expires_at": expires_at.isoformat(),
                    },
                }
                if read_only and tmpfs_cfg:
                    run_kwargs["tmpfs"] = tmpfs_cfg

                container = self.client.containers.run(**run_kwargs)
                self._expirations[container.id] = expires_at.isoformat()
                self._save_expirations()
                network_name = network.name

            # 8. Attente hors verrou que l'application dans le conteneur réponde en HTTP
            # (évite d'afficher "EN LIGNE" avant la fin du boot gVisor + serveur web)
            try:
                self._wait_for_container_ready(
                    container=container,
                    host=settings.VM2_WIREGUARD_IP,
                    port=allocated_port,
                    timeout_seconds=settings.CONTAINER_READY_TIMEOUT_SECONDS,
                    poll_interval=settings.CONTAINER_READY_POLL_INTERVAL_SECONDS,
                )
            except Exception as ready_err:
                logger.warning(
                    f"Conteneur {container_name} ({container.id[:12]}) non prêt : {ready_err}. Nettoyage automatique."
                )
                with self._lock:
                    try:
                        container.remove(force=True)
                    except Exception as rm_err:
                        logger.warning(f"Échec suppression conteneur non prêt {container_name}: {rm_err}")
                    self._expirations.pop(container.id, None)
                    self._save_expirations()
                    self._cleanup_player_network_if_empty(network_name)
                raise

            target_url = f"http://{settings.VM2_WIREGUARD_IP}:{allocated_port}"

            return {
                "container_id": container.id,
                "container_name": container_name,
                "host": settings.VM2_WIREGUARD_IP,
                "port": allocated_port,
                "target_url": target_url,
                "runtime": chosen_runtime,
                "status": "running",
                "expires_at": expires_at.isoformat(),
            }

        return await loop.run_in_executor(None, _sync_start)

    def _wait_for_container_ready(
        self,
        container: Any,
        host: str,
        port: int,
        timeout_seconds: float,
        poll_interval: float,
    ) -> None:
        """
        Sonde HTTP périodique sur host:port jusqu'à ce que l'application réponde (< 500).
        Utilise HTTP (GET /health) plutôt qu'un simple connect TCP pour ne pas se faire tromper
        par docker-proxy avant que gunicorn/uvicorn n'écoute réellement dans gVisor.
        Interrompt immédiatement si le conteneur passe en état 'exited' ou 'dead'.
        """
        deadline = time.monotonic() + max(0.1, float(timeout_seconds))
        interval = max(0.05, float(poll_interval))
        last_error: Optional[str] = None

        while True:
            try:
                container.reload()
                c_status = getattr(container, "status", None)
                if c_status in ("exited", "dead"):
                    raise RuntimeError(
                        f"Le conteneur {getattr(container, 'name', '')} s'est arrêté prématurément (status={c_status})."
                    )
            except RuntimeError:
                raise
            except Exception as reload_err:
                last_error = f"reload: {reload_err}"

            conn = None
            try:
                conn = http.client.HTTPConnection(host, port, timeout=1.5)
                conn.request("GET", "/health")
                resp = conn.getresponse()
                resp.read()
                if resp.status < 500:
                    return
                last_error = f"HTTP {resp.status}"
            except (OSError, http.client.HTTPException) as probe_err:
                last_error = str(probe_err)
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"Le conteneur n'a pas répondu sur {host}:{port} sous {timeout_seconds:.0f}s "
                    f"(dernière erreur : {last_error or 'aucune réponse'})."
                )
            time.sleep(min(interval, remaining))

    # ------------------------------------------------------------------
    # Arrêt, statut, prolongation et liste
    # ------------------------------------------------------------------
    async def stop_challenge_instance(self, container_id: str) -> bool:
        """Détruit un conteneur CTF (refuse tout conteneur sans label ctf.player_id) et nettoie son réseau vide."""
        if not self.client:
            return False
        loop = asyncio.get_running_loop()

        def _sync_stop():
            with self._lock:
                try:
                    container = self.client.containers.get(container_id)
                    if not self._is_ctf_container(container):
                        logger.warning(f"Tentative de suppression bloquée sur conteneur non-CTF : {container_id}")
                        return False

                    nets = list((container.attrs.get("NetworkSettings", {}).get("Networks") or {}).keys())
                    container.remove(force=True)
                    self._expirations.pop(container.id, None)
                    self._save_expirations()

                    for net_name in nets:
                        self._cleanup_player_network_if_empty(net_name)
                    return True
                except NotFound:
                    return False
                except Exception as e:
                    logger.error(f"Erreur destruction conteneur {container_id}: {e}")
                    return False

        return await loop.run_in_executor(None, _sync_stop)

    async def get_instance_status(self, container_id: str) -> Optional[str]:
        """Récupère le statut d'un conteneur CTF uniquement."""
        if not self.client:
            return None
        loop = asyncio.get_running_loop()

        def _sync_status():
            try:
                container = self.client.containers.get(container_id)
                if not self._is_ctf_container(container):
                    return None
                return container.status
            except NotFound:
                return None

        return await loop.run_in_executor(None, _sync_status)

    async def extend_challenge_instance(self, container_id: str, add_minutes: int = 30) -> Optional[Dict[str, Any]]:
        """Prolonge l'expiration d'un conteneur CTF de +30 min (plafond 3h depuis la création)."""
        if not self.client:
            return None
        loop = asyncio.get_running_loop()

        def _sync_extend():
            with self._lock:
                try:
                    container = self.client.containers.get(container_id)
                except NotFound:
                    return None

                if not self._is_ctf_container(container):
                    return None

                labels = container.labels or {}
                created_raw = labels.get("ctf.created_at")
                created_at = datetime.fromisoformat(created_raw) if created_raw else datetime.now(timezone.utc)
                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=timezone.utc)

                current_exp = self._get_effective_expiration(container) or (datetime.now(timezone.utc) + timedelta(minutes=60))
                new_exp = current_exp + timedelta(minutes=add_minutes)

                if (new_exp - created_at) > timedelta(hours=3):
                    raise OrchestratorConflictError("Plafond maximal de 3 heures atteint.")

                self._expirations[container.id] = new_exp.isoformat()
                self._save_expirations()

                return {
                    "status": "extended",
                    "container_id": container.id,
                    "expires_at": new_exp.isoformat(),
                }

        return await loop.run_in_executor(None, _sync_extend)

    async def list_instances(self) -> List[Dict[str, Any]]:
        """Liste tous les conteneurs ctf.* actifs sur VM 2 pour resynchronisation backend."""
        if not self.client:
            return []
        loop = asyncio.get_running_loop()

        def _sync_list():
            items = []
            for c in self.client.containers.list(all=True, filters={"label": "ctf.player_id"}):
                labels = c.labels or {}
                exp = self._get_effective_expiration(c)
                items.append({
                    "container_id": c.id,
                    "container_name": c.name,
                    "id_utilisateur": int(labels.get("ctf.player_id", 0)),
                    "id_challenge": int(labels.get("ctf.challenge_id", 0)),
                    "port": int(labels.get("ctf.allocated_port", 0)) if labels.get("ctf.allocated_port") else None,
                    "status": c.status,
                    "created_at": labels.get("ctf.created_at"),
                    "expires_at": exp.isoformat() if exp else None,
                })
            return items

        return await loop.run_in_executor(None, _sync_list)

    async def cleanup_expired_instances(self) -> int:
        """Détruit tous les conteneurs ctf.* dont l'horodatage expires_at est dépassé et nettoie les réseaux vides."""
        if not self.client:
            return 0
        loop = asyncio.get_running_loop()

        def _sync_cleanup():
            cleaned = 0
            now = datetime.now(timezone.utc)
            with self._lock:
                containers = self.client.containers.list(all=True, filters={"label": "ctf.player_id"})
                active_ids = {c.id for c in containers}

                # Purge des entrées obsolètes dans _expirations
                stale_keys = [k for k in self._expirations if k not in active_ids]
                for k in stale_keys:
                    self._expirations.pop(k, None)

                for c in containers:
                    exp = self._get_effective_expiration(c)
                    if exp and exp <= now:
                        logger.info(f"[VM2 Cleanup] Conteneur expiré {c.name} ({c.id[:12]}), suppression...")
                        nets = list((c.attrs.get("NetworkSettings", {}).get("Networks") or {}).keys())
                        try:
                            c.remove(force=True)
                            self._expirations.pop(c.id, None)
                            cleaned += 1
                            for net_name in nets:
                                self._cleanup_player_network_if_empty(net_name)
                        except Exception as e:
                            logger.warning(f"Erreur nettoyage {c.id}: {e}")

                if cleaned > 0 or stale_keys:
                    self._save_expirations()
            return cleaned

        return await loop.run_in_executor(None, _sync_cleanup)


orchestrator_service = OrchestratorService()

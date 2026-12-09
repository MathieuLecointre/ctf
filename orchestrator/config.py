from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class OrchestratorSettings(BaseSettings):
    # Informations de base
    PROJECT_NAME: str = "CTF Orchestrator Agent (VM 2)"
    VERSION: str = "1.2.0"
    DEBUG: bool = False

    # Reseau & Ports de l'agent
    HOST: str = "10.10.10.2"
    PORT: int = 8443

    # Securite mTLS (fichiers dans /opt/ctf/mtls/ sur VM 2)
    SSL_CA_CERT: Optional[str] = "/opt/ctf/mtls/ca.crt"
    SSL_SERVER_CERT: Optional[str] = "/opt/ctf/mtls/server.crt"
    SSL_SERVER_KEY: Optional[str] = "/opt/ctf/mtls/server.key"
    API_SECRET_KEY: Optional[str] = None  # Optionnel en defense en profondeur

    # Configuration Docker sur VM 2
    DOCKER_HOST: str = "unix:///var/run/docker.sock"
    DOCKER_RUNTIME: str = "runsc"          # Runtime gVisor obligatoire par defaut
    REQUIRE_GVISOR: bool = True            # Refus (503) si runsc absent
    PLAYER_NET_PREFIX: str = "net_joueur"  # Prefixe des reseaux isoles (ex: net_joueur1)

    # Plage de ports dynamiques alloues aux challenges
    PORT_RANGE_START: int = 31001
    PORT_RANGE_END: int = 31999
    VM2_WIREGUARD_IP: str = "10.10.10.2"

    # Catalogue & limites de durcissement / capacite VM 2
    CHALLENGES_CONFIG_PATH: str = "orchestrator/challenges.yml"
    EXPIRATIONS_STATE_PATH: str = "/tmp/ctf_orchestrator_expirations.json"
    CONTAINER_MEM_LIMIT: str = "128m"
    CONTAINER_CPU_LIMIT: str = "0.5"
    CONTAINER_PIDS_LIMIT: int = 128
    MAX_GLOBAL_CONTAINERS: int = 15
    MAX_GLOBAL_RAM_MB: int = 2048
    CLEANUP_INTERVAL_SECONDS: int = 60
    CONTAINER_READY_TIMEOUT_SECONDS: float = 30.0
    CONTAINER_READY_POLL_INTERVAL_SECONDS: float = 0.5

    model_config = SettingsConfigDict(
        env_file=".env.orchestrator",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = OrchestratorSettings()

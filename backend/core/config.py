from typing import Any, List, Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_INSECURE_SECRETS = {
    "",
    "changeme",
    "secret-key-change-in-production-ctf-platform-but5",
    "change_this_to_a_long_random_secret_in_production",
    "change_this_to_a_long_random_hmac_secret_in_production",
    "ctf-upjv-secret-key-for-dynamic-hmac-flags-2026",
}


class Settings(BaseSettings):
    # Informations de base de l'API
    PROJECT_NAME: str = "CTF Platform API"
    VERSION: str = "1.2.0"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    # Securite, JWT & 2FA TOTP (RFC 6238)
    JWT_SECRET_KEY: str = "secret-key-change-in-production-ctf-platform-but5"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    FLAG_SECRET: str = "ctf-upjv-secret-key-for-dynamic-hmac-flags-2026"
    TOTP_ISSUER_NAME: str = "CTF UPJV"
    TOTP_ENCRYPTION_KEY: Optional[str] = None
    REQUIRE_ADMIN_TOTP: bool = True
    TOTP_TEMP_TOKEN_TTL_SECONDS: int = 300
    TOTP_MAX_VERIFY_ATTEMPTS: int = 5

    # Base de donnees PostgreSQL (fournie par AGEA)
    DATABASE_URL: str = "postgresql+asyncpg://user:pass@localhost:5432/ctf"

    @property
    def async_database_url(self) -> str:
        """
        Garantit que l'URL utilise le driver asynchrone asyncpg pour SQLAlchemy.
        Si l'URL commence par postgresql://, elle est convertie en postgresql+asyncpg://
        """
        url = self.DATABASE_URL
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url

    # Cache & Pub/Sub Redis (fourni par AGEA)
    REDIS_URL: str = "redis://localhost:6379/0"

    # Orchestration Docker (fournie par RES)
    # Mode "local" (dev sans VM via Docker SDK) ou "remote" (prod 2 VMs via mTLS)
    ORCHESTRATOR_MODE: str = "local"
    ORCHESTRATOR_URL: str = "https://10.10.10.2:8443"
    ORCHESTRATOR_CA_CERT: Optional[str] = None
    ORCHESTRATOR_CLIENT_CERT: Optional[str] = None
    ORCHESTRATOR_CLIENT_KEY: Optional[str] = None
    ORCHESTRATOR_API_KEY: Optional[str] = None

    # Reseau & Traefik (VM 1 <-> VM 2)
    VM2_WIREGUARD_IP: str = "10.10.10.2"
    DOCKER_HOST: str = "unix://var/run/docker.sock"
    DOCKER_NETWORK_PREFIX: str = "ctf_player"
    TRAEFIK_NETWORK: str = "net_core"
    TRAEFIK_DOMAIN: str = "kraken.10-1-136-58.nip.io"
    INSTANCE_BASE_DOMAIN: str = "chal.10-1-136-58.nip.io"
    TRAEFIK_ENTRYPOINT: str = "websecure"
    TRAEFIK_TLS_ENABLED: bool = True
    TRAEFIK_INSTANCE_SCHEME: str = "https"

    # Regles metier & Limites des instances (validees avec Hamza)
    INSTANCE_TIMEOUT_SECONDS: int = 3600  # 60 minutes
    MAX_INSTANCES_PER_USER: int = 2       # 2 instances max par joueur
    MAX_INSTANCE_DURATION_SECONDS: int = 10800  # 3 heures max avec prolongations
    INSTANCE_CPU_LIMIT: str = "0.5"       # 50% d'un CPU max
    INSTANCE_MEM_LIMIT: str = "128m"      # 128 Mo de RAM max par defaut
    CLEANUP_INTERVAL_SECONDS: int = 45
    FLAG_REGEX: str = r"^CTF\{[a-zA-Z0-9_\-\+\=\!\@\#\$\%\^\&\*\?]{4,128}\}$"

    # Configuration CORS (Frontend Vue 3 Vite & Production nip.io)
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://kraken.10-1-136-58.nip.io",
        "https://ctf.10-1-136-58.nip.io",
        "http://ctf.local",
    ]

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: Any) -> List[str]:
        if isinstance(v, str):
            stripped = v.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                import json
                return json.loads(stripped)
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return v

    def validate_production_secrets(self) -> None:
        """
        Refuse le démarrage en production / mode remote si les secrets par défaut
        (JWT_SECRET_KEY ou FLAG_SECRET) n'ont pas été remplacés.
        """
        strict = (
            self.ENVIRONMENT.lower() == "production"
            or not self.DEBUG
            or self.ORCHESTRATOR_MODE == "remote"
        )
        if not strict:
            return

        def _is_weak(secret: str) -> bool:
            s = (secret or "").strip()
            lowered = s.lower()
            return (
                s in DEFAULT_INSECURE_SECRETS
                or len(s) < 16
                or lowered.startswith(("changeme", "change_this", "secret-key-change"))
            )

        bad_keys = []
        if _is_weak(self.JWT_SECRET_KEY):
            bad_keys.append("JWT_SECRET_KEY")
        if _is_weak(self.FLAG_SECRET):
            bad_keys.append("FLAG_SECRET")

        if bad_keys:
            raise RuntimeError(
                f"REFUS DE DÉMARRAGE : secrets par défaut ou trop faibles détectés ({', '.join(bad_keys)}). "
                "Définissez des secrets aléatoires (>= 16 caractères) dans vos variables d'environnement."
            )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )


settings = Settings()

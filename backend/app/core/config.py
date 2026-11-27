"""
backend/app/core/config.py
Configuración centralizada y validación de seguridad por entorno (INIT-001).
"""
from __future__ import annotations

import json
import math
import re
import secrets
from collections import Counter
from pathlib import Path
from typing import Annotated, Any, List, Literal, Optional
from urllib.parse import parse_qs, urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
AWS_REGION_RE = re.compile(r"^[a-z]{2}(?:-[a-z0-9]+)+-[0-9]+$")
S3_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")

INSECURE_SECRETS = frozenset({
    "",
    "secret",
    "secret_key",
    "changeme",
    "password",
    "admin123",
    "cajero123",
    "demo",
    "dummy",
    "elbuenvecino_staff_engineer_production_secret_key_32chars_min",
})
INSECURE_SECRET_PREFIXES = ("fixture-", "ci-fixture", "demo-", "test-", "dev-", "dummy")
DUMMY_DB_HOSTS = frozenset({
    "db.smaogsmcjylbikmcjhzl.supabase.co",
    "smaogsmcjylbikmcjhzl.supabase.co",
    "example.com",
    "example.org",
    "example.invalid",
})
WEAK_DB_PASSWORDS = frozenset({"", "postgres", "password", "admin", "admin123", "cajero123", "123456", "demo"})
DUMMY_BUCKETS = frozenset({
    "buenvecino-backups-bucket",
    "minimarket-local-fixtures",
    "minimarket-local-objects-fixtures",
})


def _shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    length = len(value)
    counts = Counter(value)
    return -sum((count / length) * math.log2(count / length) for count in counts.values())


class Settings(BaseSettings):
    # 1. Entorno y contrato HTTP
    ENVIRONMENT: Literal["development", "test", "production"] = "development"
    PROJECT_NAME: str = "Minimarket El Buen Vecino"
    API_V1_STR: str = "/api/v1"

    # 2. Persistencia PostgreSQL / modo explícito de pruebas
    APP_DB_MODE: Literal["postgres", "memory"] = "postgres"
    DATABASE_URL: str = Field(default="", repr=False)
    DB_CONNECT_TIMEOUT_SECONDS: int = Field(default=3, ge=1, le=30)
    DB_STATEMENT_TIMEOUT_MS: int = Field(default=5000, ge=500, le=60000)

    # 3. Autenticación y JWT propio
    SECRET_KEY: str = Field(default="", repr=False)
    ALGORITHM: Literal["HS256"] = "HS256"
    # Turno operativo estándar de caja: 8 horas (480 min)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=480, ge=5, le=720)
    JWT_ISSUER: str = "minimarket-buenvecino-api"
    JWT_AUDIENCE: str = "minimarket-buenvecino-client"
    AUTH_ENABLE_PUBLIC_REGISTER: Optional[bool] = None
    AUTH_LOGIN_MAX_ATTEMPTS: int = Field(default=5, ge=3, le=20)
    AUTH_LOGIN_WINDOW_SECONDS: int = Field(default=300, ge=30, le=3600)
    AUTH_LOGIN_LOCKOUT_SECONDS: int = Field(default=60, ge=15, le=300)

    # 4. CORS
    ALLOWED_ORIGINS: Annotated[List[str], NoDecode] = [
        "http://localhost:5173",
        "http://localhost:8080",
        "http://127.0.0.1:5173",
    ]

    # 5. Almacenamiento de objetos y respaldos (buckets separados)
    FILE_STORAGE_MODE: Literal["s3", "local", "disabled"] = "s3"
    AWS_REGION: str = "us-east-2"
    AWS_S3_OBJECTS_BUCKET: str = ""
    AWS_S3_BACKUP_BUCKET: str = ""
    AWS_ACCESS_KEY_ID: Optional[str] = Field(default=None, repr=False)
    AWS_SECRET_ACCESS_KEY: Optional[str] = Field(default=None, repr=False)
    S3_PRESIGNED_URL_EXPIRE_SECONDS: int = Field(default=300, ge=60, le=3600)

    # Guardias de rechazo de variables heredadas obsoletas (no consumidas por el runtime)
    SUPABASE_URL: Optional[str] = None
    SUPABASE_ANON_KEY: Optional[str] = Field(default=None, repr=False)
    SUPABASE_SERVICE_ROLE_KEY: Optional[str] = Field(default=None, repr=False)

    # 6. Machine Learning LightGBM
    ML_MODEL_PATH: str = str(Path(__file__).resolve().parent.parent / "ml" / "artifacts" / "model_latest.joblib")
    ML_METADATA_PATH: str = str(Path(__file__).resolve().parent.parent / "ml" / "artifacts" / "model_metadata.json")
    ML_LOOKBACK_DAYS: int = 90
    ML_FORECAST_HORIZON_DAYS: int = 7
    ML_MAX_PREDICTION_AGE_HOURS: int = 48
    ML_ENABLE_SYNC_TRAINING: Optional[bool] = None

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, value: Any) -> List[str]:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("ALLOWED_ORIGINS JSON debe ser una lista de orígenes.")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in raw.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("ALLOWED_ORIGINS inválido.")

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def public_register_enabled(self) -> bool:
        if self.is_production:
            return False
        if self.AUTH_ENABLE_PUBLIC_REGISTER is not None:
            return self.AUTH_ENABLE_PUBLIC_REGISTER
        return True

    @property
    def sync_ml_training_enabled(self) -> bool:
        if self.is_production:
            return False
        if self.ML_ENABLE_SYNC_TRAINING is not None:
            return self.ML_ENABLE_SYNC_TRAINING
        return True

    @model_validator(mode="after")
    def validate_runtime_security(self) -> "Settings":
        # 1. Validar CORS en cualquier entorno (prohibido wildcard con credenciales)
        if not self.ALLOWED_ORIGINS:
            raise ValueError("ALLOWED_ORIGINS debe declarar al menos un origen explícito.")
        for origin in self.ALLOWED_ORIGINS:
            if "*" in origin:
                raise ValueError("CORS wildcard (*) no está permitido con allow_credentials=True.")
            parsed_origin = urlsplit(origin)
            if parsed_origin.scheme not in {"http", "https"} or not parsed_origin.netloc:
                raise ValueError("Cada origen en ALLOWED_ORIGINS debe incluir esquema http(s) y host válido.")
            if parsed_origin.path not in {"", "/"} or parsed_origin.query or parsed_origin.fragment:
                raise ValueError("ALLOWED_ORIGINS solo admite orígenes (esquema://host[:puerto]), sin rutas.")

        # 2. En desarrollo/pruebas permitir clave efímera aleatoria si SECRET_KEY está vacía
        secret = self.SECRET_KEY.strip()
        if not self.is_production:
            if not secret:
                self.SECRET_KEY = secrets.token_urlsafe(48)
            if self.APP_DB_MODE == "postgres":
                self._validate_database_url(require_non_superuser=False)
            return self

        # 3. Controles estrictos para ENVIRONMENT=production
        if self.APP_DB_MODE != "postgres":
            raise ValueError("En producción APP_DB_MODE debe ser obligatoriamente 'postgres'.")

        if self.AUTH_ENABLE_PUBLIC_REGISTER is True:
            raise ValueError("El registro público de usuarios no puede habilitarse en producción.")

        if self.ML_ENABLE_SYNC_TRAINING is True:
            raise ValueError("El entrenamiento ML síncrono vía HTTP no puede habilitarse en producción.")

        # Validar SECRET_KEY productiva (CSPRNG, longitud >= 32 bytes, entropía suficiente, no demo)
        lowered_secret = secret.lower()
        if (
            lowered_secret in INSECURE_SECRETS
            or any(lowered_secret.startswith(prefix) for prefix in INSECURE_SECRET_PREFIXES)
            or len(secret.encode("utf-8")) < 32
            or len(set(secret)) < 16
            or _shannon_entropy(secret) < 3.5
        ):
            raise ValueError(
                "SECRET_KEY productiva inválida: requiere al menos 32 bytes aleatorios CSPRNG con entropía suficiente y sin valores demo."
            )

        # Validar DATABASE_URL productiva sin imprimir la DSN
        self._validate_database_url(require_non_superuser=True)

        # Validar orígenes CORS productivos (solo HTTPS y hosts no locales/placeholder)
        for origin in self.ALLOWED_ORIGINS:
            parsed_origin = urlsplit(origin)
            host = (parsed_origin.hostname or "").lower()
            if parsed_origin.scheme != "https":
                raise ValueError("En producción ALLOWED_ORIGINS solo admite orígenes HTTPS.")
            if host in {"localhost", "127.0.0.1", "::1", "buenvecino.duckdns.org"} or host.endswith(
                (".localhost", ".local", ".invalid", ".example")
            ):
                raise ValueError("ALLOWED_ORIGINS contiene un host local o de ejemplo no autorizado para producción.")

        # Validar almacenamiento S3 explícito y sin credenciales estáticas AWS
        if self.FILE_STORAGE_MODE != "s3":
            raise ValueError("En producción FILE_STORAGE_MODE debe ser obligatoriamente 's3' (sin fallback local).")

        if not AWS_REGION_RE.fullmatch(self.AWS_REGION.strip()):
            raise ValueError("AWS_REGION inválida para producción.")

        objects_bucket = self.AWS_S3_OBJECTS_BUCKET.strip()
        if (
            not S3_BUCKET_RE.fullmatch(objects_bucket)
            or objects_bucket in DUMMY_BUCKETS
            or any(marker in objects_bucket for marker in ("fixture", "dummy", "example"))
        ):
            raise ValueError("AWS_S3_OBJECTS_BUCKET debe ser un bucket privado real y válido en producción.")

        backup_bucket = self.AWS_S3_BACKUP_BUCKET.strip()
        if backup_bucket:
            if (
                not S3_BUCKET_RE.fullmatch(backup_bucket)
                or backup_bucket in DUMMY_BUCKETS
                or any(marker in backup_bucket for marker in ("fixture", "dummy", "example"))
            ):
                raise ValueError("AWS_S3_BACKUP_BUCKET contiene un nombre inválido o de ejemplo.")
            if backup_bucket == objects_bucket:
                raise ValueError("AWS_S3_OBJECTS_BUCKET y AWS_S3_BACKUP_BUCKET deben estar separados en producción.")

        if (self.AWS_ACCESS_KEY_ID and self.AWS_ACCESS_KEY_ID.strip()) or (
            self.AWS_SECRET_ACCESS_KEY and self.AWS_SECRET_ACCESS_KEY.strip()
        ):
            raise ValueError(
                "No se permiten credenciales AWS estáticas en producción; utilice IAM Instance Profile."
            )

        for legacy_val in (self.SUPABASE_URL, self.SUPABASE_ANON_KEY, self.SUPABASE_SERVICE_ROLE_KEY):
            if legacy_val and any(
                token in legacy_val.lower() for token in ("dummy_", "smaogsmcjylbikmcjhzl", "example")
            ):
                raise ValueError("Se detectaron valores ficticios heredados de Supabase en variables de producción.")

        return self

    def _validate_database_url(self, require_non_superuser: bool) -> None:
        dsn = self.DATABASE_URL.strip()
        if not dsn:
            raise ValueError("DATABASE_URL es obligatoria cuando APP_DB_MODE='postgres'.")
        parsed = urlsplit(dsn)
        if parsed.fragment:
            raise ValueError("DATABASE_URL contiene caracteres reservados sin codificar URL.")
        if parsed.scheme not in {"postgresql", "postgres"} or not parsed.hostname or parsed.path in {"", "/"}:
            raise ValueError("DATABASE_URL debe tener formato PostgreSQL válido (postgresql://usuario:clave@host:puerto/db).")
        host = parsed.hostname.lower()
        if host in DUMMY_DB_HOSTS or host.endswith((".invalid", ".example")):
            raise ValueError("DATABASE_URL apunta a un host ficticio o de plantilla no permitido.")
        if require_non_superuser:
            username = (parsed.username or "").strip().lower()
            base_role = username.split(".", 1)[0]
            password = parsed.password or ""
            if not base_role or base_role in {
                "postgres",
                "supabase_admin",
                "authenticator",
                "service_role",
                "anon",
                "authenticated",
            }:
                raise ValueError(
                    "En producción DATABASE_URL debe conectar mediante el rol runtime dedicado (ej. app_runtime o app_runtime.<project_ref>, nunca 'postgres')."
                )
            if password.lower() in WEAK_DB_PASSWORDS or len(password) < 12:
                raise ValueError("DATABASE_URL productiva requiere una contraseña robusta para el rol runtime.")
            query_params = parse_qs(parsed.query)
            sslmodes = [v.strip().lower() for v in query_params.get("sslmode", []) if v.strip()]
            if not sslmodes or sslmodes[-1] not in {"require", "verify-ca", "verify-full"}:
                raise ValueError(
                    "En producción DATABASE_URL exige transporte TLS explícito (sslmode=require, verify-ca o verify-full)."
                )


def load_settings() -> Settings:
    return Settings()


settings = load_settings()

"""
backend/app/modules/auth/service.py
Servicio de autenticación persistente, control proporcionado de intentos fallidos y gestión de sesiones JWT.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
import threading
import time
import uuid
from typing import Deque, Dict, Optional

from fastapi import HTTPException, status

from app.core.config import settings
from app.core.database import db_manager
from app.core.security import (
    CURRENT_HASH_VERSION,
    DUMMY_PASSWORD_HASH,
    TokenData,
    WEAK_PASSWORDS,
    create_access_token,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.modules.auth.schemas import LoginRequest, RegisterRequest, TokenResponse, UserProfileSchema

GENERIC_LOGIN_ERROR = "Correo o contraseña incorrectos."


class _LoginRateLimiter:
    """
    Limitador en ventana deslizante acotada por (IP, correo) e IP global.
    Evita fuerza bruta sin permitir bloqueo permanente malicioso de cuentas operativas.
    """

    def __init__(self, max_buckets: int = 2048) -> None:
        self._lock = threading.Lock()
        self._buckets: Dict[str, Deque[float]] = {}
        self._blocked_until: Dict[str, float] = {}
        self._max_buckets = max_buckets

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
            self._blocked_until.clear()

    def check_allowed(self, client_ip: str, email: str) -> None:
        now = time.monotonic()
        pair_key = f"pair:{client_ip}:{email}"
        ip_key = f"ip:{client_ip}"
        with self._lock:
            self._prune(now)
            for key in (pair_key, ip_key):
                until = self._blocked_until.get(key)
                if until and until > now:
                    retry_after = max(1, int(until - now))
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail="Demasiados intentos de inicio de sesión. Intente nuevamente en unos segundos.",
                        headers={"Retry-After": str(retry_after)},
                    )

    def record_failure(self, client_ip: str, email: str) -> None:
        now = time.monotonic()
        window = float(settings.AUTH_LOGIN_WINDOW_SECONDS)
        lockout = float(settings.AUTH_LOGIN_LOCKOUT_SECONDS)
        max_pair = settings.AUTH_LOGIN_MAX_ATTEMPTS
        max_ip = settings.AUTH_LOGIN_MAX_ATTEMPTS * 4

        pair_key = f"pair:{client_ip}:{email}"
        ip_key = f"ip:{client_ip}"

        with self._lock:
            self._prune(now)
            for key, threshold in ((pair_key, max_pair), (ip_key, max_ip)):
                bucket = self._buckets.setdefault(key, deque())
                while bucket and (now - bucket[0]) > window:
                    bucket.popleft()
                bucket.append(now)
                if len(bucket) >= threshold:
                    self._blocked_until[key] = now + lockout

    def record_success(self, client_ip: str, email: str) -> None:
        pair_key = f"pair:{client_ip}:{email}"
        with self._lock:
            self._buckets.pop(pair_key, None)
            self._blocked_until.pop(pair_key, None)

    def _prune(self, now: float) -> None:
        if len(self._buckets) <= self._max_buckets and len(self._blocked_until) <= self._max_buckets:
            return
        window = float(settings.AUTH_LOGIN_WINDOW_SECONDS)
        expired_blocks = [k for k, v in self._blocked_until.items() if v <= now]
        for k in expired_blocks:
            self._blocked_until.pop(k, None)
        stale_buckets = [k for k, q in self._buckets.items() if not q or (now - q[-1]) > window]
        for k in stale_buckets:
            self._buckets.pop(k, None)
        while len(self._buckets) > self._max_buckets:
            oldest_key = next(iter(self._buckets))
            self._buckets.pop(oldest_key, None)


login_rate_limiter = _LoginRateLimiter()


class AuthService:
    def login(self, credentials: LoginRequest, client_ip: str = "unknown") -> TokenResponse:
        email = credentials.email.strip().lower()
        password = credentials.password
        login_rate_limiter.check_allowed(client_ip, email)

        # Rechazar siempre contraseñas demo/genéricas conocidas en producción (con verificación dummy en tiempo constante)
        if settings.is_production and password.strip().lower() in WEAK_PASSWORDS:
            verify_password(password, DUMMY_PASSWORD_HASH)
            login_rate_limiter.record_failure(client_ip, email)
            raise self._unauthorized()

        if db_manager.is_memory_mode:
            user = self._authenticate_memory(email=email, password=password, client_ip=client_ip)
        else:
            user = self._authenticate_postgres(email=email, password=password, client_ip=client_ip)

        login_rate_limiter.record_success(client_ip, email)
        token = create_access_token(
            data={
                "sub": user["id"],
                "email": user["email"],
                "nombre": user["nombre"],
                "rol": user["rol"],
            }
        )
        return TokenResponse(
            access_token=token,
            token_type="bearer",
            user_id=user["id"],
            nombre=user["nombre"],
            rol=user["rol"],
        )

    def register(self, payload: RegisterRequest) -> TokenResponse:
        if not settings.public_register_enabled:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="El registro público está deshabilitado. El aprovisionamiento de cuentas es administrativo.",
            )

        email = payload.email.strip().lower()
        nombre = payload.nombre.strip()
        if "@" not in email or email.startswith("@") or email.endswith("@"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Correo electrónico inválido.")

        assigned_role = "cajero"
        pwd_hash = hash_password(payload.password)

        if db_manager.is_memory_mode:
            if any(u.get("email") == email for u in db_manager._in_memory_data["perfiles"]):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Ya existe una cuenta registrada con ese correo electrónico.",
                )
            user_id = str(uuid.uuid4())
            db_manager._in_memory_data["perfiles"].append(
                {
                    "id": user_id,
                    "nombre": nombre,
                    "email": email,
                    "rol": assigned_role,
                    "password_hash": pwd_hash,
                    "hash_version": CURRENT_HASH_VERSION,
                    "activo": True,
                    "failed_attempts": 0,
                    "locked_until": None,
                    "password_updated_at": datetime.now(timezone.utc),
                }
            )
        else:
            # En modo postgres con rol administrativo de desarrollo/pruebas
            with db_manager.transaction() as cur:
                cur.execute("SELECT usuario_id FROM app_auth.get_login_challenge(%s);", (email,))
                if cur.fetchone():
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Ya existe una cuenta registrada con ese correo electrónico.",
                    )
                cur.execute(
                    "SELECT app_auth.admin_provision_user(NULL::uuid, %s::text, %s::text, %s::text, %s::text, %s::smallint) AS id;",
                    (nombre, email, assigned_role, pwd_hash, CURRENT_HASH_VERSION),
                )
                row = cur.fetchone()
                user_id = str(row["id"])

        token = create_access_token(
            data={
                "sub": user_id,
                "email": email,
                "nombre": nombre,
                "rol": assigned_role,
            }
        )
        return TokenResponse(
            access_token=token,
            token_type="bearer",
            user_id=user_id,
            nombre=nombre,
            rol=assigned_role,
        )

    def get_profile(self, current_user: TokenData) -> UserProfileSchema:
        return UserProfileSchema(
            id=current_user.user_id,
            nombre=current_user.nombre,
            email=current_user.email,
            rol=current_user.rol,  # type: ignore[arg-type]
            activo=True,
        )

    def _authenticate_postgres(self, email: str, password: str, client_ip: str) -> Dict[str, str]:
        now = datetime.now(timezone.utc)
        with db_manager.transaction() as cur:
            cur.execute(
                """
                SELECT usuario_id, nombre, email, rol, activo, password_hash, hash_version, failed_attempts, locked_until
                FROM app_auth.get_login_challenge(%s);
                """,
                (email,),
            )
            row = cur.fetchone()

            if not row or not row.get("password_hash"):
                verify_password(password, DUMMY_PASSWORD_HASH)
                login_rate_limiter.record_failure(client_ip, email)
                raise self._unauthorized()

            locked_until: Optional[datetime] = row.get("locked_until")
            if locked_until is not None and locked_until > now:
                verify_password(password, DUMMY_PASSWORD_HASH)
                retry_secs = max(1, int((locked_until - now).total_seconds()))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Demasiados intentos fallidos recientes. Espere unos segundos antes de reintentar.",
                    headers={"Retry-After": str(retry_secs)},
                )

            valid = verify_password(password, row["password_hash"])
            if not valid or not row.get("activo", False):
                cur.execute(
                    "SELECT app_auth.record_login_result(%s::uuid, false, %s::int, %s::int);",
                    (
                        str(row["usuario_id"]),
                        settings.AUTH_LOGIN_MAX_ATTEMPTS,
                        settings.AUTH_LOGIN_LOCKOUT_SECONDS,
                    ),
                )
                login_rate_limiter.record_failure(client_ip, email)
                raise self._unauthorized()

            upgraded_hash: Optional[str] = None
            new_version: Optional[int] = None
            if needs_rehash(row["password_hash"]) or (row.get("hash_version") or 0) < CURRENT_HASH_VERSION:
                upgraded_hash = hash_password(password)
                new_version = CURRENT_HASH_VERSION

            cur.execute(
                "SELECT app_auth.record_login_result(%s::uuid, true, %s::int, %s::int, %s::text, %s::smallint);",
                (
                    str(row["usuario_id"]),
                    settings.AUTH_LOGIN_MAX_ATTEMPTS,
                    settings.AUTH_LOGIN_LOCKOUT_SECONDS,
                    upgraded_hash,
                    new_version,
                ),
            )

        return {
            "id": str(row["usuario_id"]),
            "nombre": str(row["nombre"]),
            "email": str(row["email"]).lower(),
            "rol": str(row["rol"]),
        }

    def _authenticate_memory(self, email: str, password: str, client_ip: str) -> Dict[str, str]:
        now = datetime.now(timezone.utc)
        mem_user = next(
            (u for u in db_manager._in_memory_data["perfiles"] if str(u.get("email", "")).lower() == email),
            None,
        )
        if not mem_user or not mem_user.get("password_hash"):
            verify_password(password, DUMMY_PASSWORD_HASH)
            login_rate_limiter.record_failure(client_ip, email)
            raise self._unauthorized()

        locked_until = mem_user.get("locked_until")
        if isinstance(locked_until, datetime) and locked_until > now:
            verify_password(password, DUMMY_PASSWORD_HASH)
            retry_secs = max(1, int((locked_until - now).total_seconds()))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Demasiados intentos fallidos recientes. Espere unos segundos antes de reintentar.",
                headers={"Retry-After": str(retry_secs)},
            )

        if not verify_password(password, mem_user["password_hash"]) or not mem_user.get("activo", True):
            attempts = int(mem_user.get("failed_attempts", 0)) + 1
            mem_user["failed_attempts"] = attempts
            if attempts >= settings.AUTH_LOGIN_MAX_ATTEMPTS:
                mem_user["locked_until"] = now + timedelta(seconds=settings.AUTH_LOGIN_LOCKOUT_SECONDS)
            login_rate_limiter.record_failure(client_ip, email)
            raise self._unauthorized()

        mem_user["failed_attempts"] = 0
        mem_user["locked_until"] = None
        if needs_rehash(mem_user["password_hash"]):
            mem_user["password_hash"] = hash_password(password)
            mem_user["hash_version"] = CURRENT_HASH_VERSION

        return {
            "id": str(mem_user["id"]),
            "nombre": str(mem_user["nombre"]),
            "email": str(mem_user["email"]).lower(),
            "rol": str(mem_user["rol"]),
        }

    @staticmethod
    def _unauthorized() -> HTTPException:
        return HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_LOGIN_ERROR,
            headers={"WWW-Authenticate": "Bearer"},
        )


auth_service = AuthService()

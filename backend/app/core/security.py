"""
backend/app/core/security.py
Autenticación y autorización basada en JWT estricto, estado activo persistente y PBKDF2-HMAC-SHA256 versionado.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional
import secrets
import uuid

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel

from app.core.config import settings
from app.core.database import db_manager
from app.core.passwords import (
    CURRENT_HASH_VERSION,
    DUMMY_PASSWORD_HASH,
    PBKDF2_ALGORITHM,
    PBKDF2_ITERATIONS,
    VALID_ROLES,
    WEAK_PASSWORDS,
    hash_password,
    needs_rehash,
    validate_password_policy,
    verify_password,
)


oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/auth/login",
    auto_error=False,
)


class TokenData(BaseModel):
    user_id: str
    email: str
    nombre: str
    rol: str
    iat_us: Optional[int] = None


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """Emite un JWT HS256 con claims obligatorios de identidad, expiración, issuer, audience y jti."""
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    user_id = str(data.get("sub", "")).strip()
    rol = str(data.get("rol", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    nombre = str(data.get("nombre", "")).strip() or "Usuario"

    if not user_id or rol not in VALID_ROLES:
        raise ValueError("No se puede emitir JWT sin identidad UUID y rol autorizado.")
    uuid.UUID(user_id)

    payload: Dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "nombre": nombre,
        "rol": rol,
        "iat": now,
        "iat_us": int(now.timestamp() * 1_000_000),
        "exp": expire,
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "jti": secrets.token_hex(16),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> TokenData:
    """Decodifica y valida criptográficamente el JWT, su vigencia, algoritmo y estructura de claims."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Sesión inválida o credenciales no autorizadas.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != settings.ALGORITHM:
            raise unauthorized

        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            issuer=settings.JWT_ISSUER,
            audience=settings.JWT_AUDIENCE,
            options={
                "require": ["sub", "exp", "iat", "iss", "aud", "rol"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_iat": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="La sesión ha expirado. Inicie sesión nuevamente.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except HTTPException:
        raise
    except jwt.PyJWTError:
        raise unauthorized from None

    user_id = payload.get("sub")
    email = payload.get("email")
    nombre = payload.get("nombre")
    rol = payload.get("rol")

    if (
        not isinstance(user_id, str)
        or not isinstance(rol, str)
        or rol not in VALID_ROLES
        or (email is not None and not isinstance(email, str))
        or (nombre is not None and not isinstance(nombre, str))
    ):
        raise unauthorized

    try:
        normalized_uuid = str(uuid.UUID(user_id))
    except (ValueError, AttributeError):
        raise unauthorized from None

    raw_iat_us = payload.get("iat_us")
    if raw_iat_us is not None:
        if isinstance(raw_iat_us, bool) or not isinstance(raw_iat_us, int):
            raise unauthorized
        iat_us = raw_iat_us
    else:
        iat_us = int(float(payload["iat"]) * 1_000_000)

    return TokenData(
        user_id=normalized_uuid,
        email=(email or "").strip().lower(),
        nombre=(nombre or "Usuario").strip() or "Usuario",
        rol=rol,
        iat_us=iat_us,
    )


def _resolve_active_user(claims: TokenData) -> TokenData:
    """
    Comprueba el estado actual, rol real y vigencia de credencial del usuario en persistencia.
    Un usuario desactivado o cuya contraseña haya sido restablecida pierde acceso de inmediato.
    """
    inactive_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Sesión inválida o cuenta desactivada.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if db_manager.is_memory_mode:
        mem_user = next(
            (u for u in db_manager._in_memory_data["perfiles"] if str(u.get("id")) == claims.user_id),
            None,
        )
        if not mem_user or not mem_user.get("activo", False) or mem_user.get("rol") not in VALID_ROLES:
            raise inactive_exc
        pwd_ts = mem_user.get("password_updated_at")
        if (
            isinstance(pwd_ts, datetime)
            and claims.iat_us is not None
            and int(pwd_ts.timestamp() * 1_000_000) > claims.iat_us
        ):
            raise inactive_exc
        return TokenData(
            user_id=str(mem_user["id"]),
            email=str(mem_user.get("email", claims.email)).lower(),
            nombre=str(mem_user.get("nombre", claims.nombre)),
            rol=str(mem_user["rol"]),
            iat_us=claims.iat_us,
        )

    with db_manager.transaction(commit=False) as cur:
        cur.execute(
            "SELECT id, nombre, email, rol, activo, password_updated_at FROM app_auth.get_active_profile(%s::uuid);",
            (claims.user_id,),
        )
        row = cur.fetchone()

    if not row or not row.get("activo") or row.get("rol") not in VALID_ROLES:
        raise inactive_exc

    pwd_updated_at = row.get("password_updated_at")
    if (
        isinstance(pwd_updated_at, datetime)
        and claims.iat_us is not None
        and int(pwd_updated_at.timestamp() * 1_000_000) > claims.iat_us
    ):
        raise inactive_exc

    return TokenData(
        user_id=str(row["id"]),
        email=str(row["email"]).lower(),
        nombre=str(row["nombre"]),
        rol=str(row["rol"]),
        iat_us=claims.iat_us,
    )


def get_current_user(token: Optional[str] = Depends(oauth2_scheme)) -> TokenData:
    """Dependencia obligatoria para rutas protegidas: exige JWT válido y perfil activo."""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticación requerida. Proporcione un token Bearer.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    claims = decode_token(token)
    return _resolve_active_user(claims)


def require_role(allowed_roles: list[str]) -> Callable[[TokenData], TokenData]:
    """Fábrica de dependencias RBAC sobre el rol vigente verificado en persistencia."""
    allowed_set = frozenset(allowed_roles)

    def role_checker(current_user: TokenData = Depends(get_current_user)) -> TokenData:
        if current_user.rol not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Permisos insuficientes para realizar esta operación.",
            )
        return current_user

    return role_checker


require_admin = require_role(["administrador"])
require_cajero = require_role(["cajero", "administrador"])

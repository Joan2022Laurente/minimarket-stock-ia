"""
backend/app/core/passwords.py
Primitivas criptográficas de contraseñas (PBKDF2-HMAC-SHA256 versionado, salt CSPRNG
de 128 bits, comparación en tiempo constante y política de contraseñas individuales).
Sin dependencia de variables de entorno de ejecución web para permitir su uso en CLI administrativos.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

PBKDF2_ALGORITHM = "pbkdf2_sha256"
PBKDF2_ITERATIONS = 310_000
CURRENT_HASH_VERSION = 1
VALID_ROLES = frozenset({"administrador", "cajero"})

WEAK_PASSWORDS = frozenset({
    "admin123",
    "cajero123",
    "password",
    "password123",
    "123456",
    "12345678",
    "123456789",
    "qwerty123",
    "elbuenvecino",
    "buenvecino123",
})


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Genera un hash PBKDF2-HMAC-SHA256 con salt CSPRNG individual de 128 bits."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"{PBKDF2_ALGORITHM}${iterations}${salt}${dk.hex()}"


DUMMY_PASSWORD_HASH = hash_password(" dummy-constant-time-mitigation-init001 ")


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verifica una contraseña contra su hash almacenado en tiempo constante."""
    try:
        algo, iter_str, salt, hash_hex = stored_hash.split("$", 3)
        if algo != PBKDF2_ALGORITHM:
            return False
        iterations = int(iter_str)
        if iterations < 50_000 or iterations > 2_000_000 or len(salt) != 32 or len(hash_hex) != 64:
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            plain_password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        )
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, TypeError, AttributeError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    """Indica si el hash válido utiliza un coste inferior a la política vigente."""
    try:
        algo, iter_str, _, _ = stored_hash.split("$", 3)
        return algo != PBKDF2_ALGORITHM or int(iter_str) < PBKDF2_ITERATIONS
    except (ValueError, TypeError, AttributeError):
        return True


def validate_password_policy(password: str, email: str = "", nombre: str = "") -> None:
    """Política de contraseñas individuales para aprovisionamiento administrativo."""
    if not password or len(password) < 12 or len(password) > 128:
        raise ValueError("La contraseña debe tener entre 12 y 128 caracteres.")
    lowered = password.strip().lower()
    if lowered in WEAK_PASSWORDS:
        raise ValueError("La contraseña elegida es genérica o comprometida; utilice una clave única.")
    if email and email.split("@", 1)[0].lower() in lowered and len(email.split("@", 1)[0]) >= 4:
        raise ValueError("La contraseña no debe contener el identificador del correo electrónico.")
    if nombre:
        for token in nombre.lower().split():
            if len(token) >= 4 and token in lowered:
                raise ValueError("La contraseña no debe contener el nombre del usuario.")
    categories = sum((
        any(ch.islower() for ch in password),
        any(ch.isupper() for ch in password),
        any(ch.isdigit() for ch in password),
        any(not ch.isalnum() for ch in password),
    ))
    if categories < 3:
        raise ValueError("La contraseña debe combinar al menos tres tipos: mayúsculas, minúsculas, dígitos o símbolos.")

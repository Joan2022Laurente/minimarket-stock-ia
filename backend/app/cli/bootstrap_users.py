"""
backend/app/cli/bootstrap_users.py
Procedimiento administrativo interno para aprovisionar, listar, restablecer contraseñas
y activar/desactivar cuentas en PostgreSQL sin exponer secretos en argumentos ni logs.

Uso interactivo (recomendado):
    ADMIN_DATABASE_URL="postgresql://..." python -m app.cli.bootstrap_users provision \
        --email admin@dominio.interno --nombre "Administrador" --rol administrador
"""
from __future__ import annotations

import argparse
import getpass
import os
import re
import sys
import uuid
from typing import Optional
from urllib.parse import parse_qs, urlsplit

import psycopg2
from psycopg2.extras import RealDictCursor

from app.core.passwords import CURRENT_HASH_VERSION, VALID_ROLES, hash_password, validate_password_policy

EMAIL_RE = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$")
_DSN_RE = re.compile(r"postgres(?:ql)?://[^\s'\"]+", re.IGNORECASE)


def sanitize_db_error(exc: Exception) -> str:
    text = _DSN_RE.sub("postgresql://[REDACTED]", str(exc))
    return text.splitlines()[0][:240] if text else exc.__class__.__name__


class _RejectPasswordArgAction(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        parser.error(
            "Por seguridad está prohibido pasar contraseñas en argumentos visibles del proceso. "
            "Ejecute el comando de forma interactiva (prompt oculto) o mediante --password-stdin desde un canal privado."
        )


def _resolve_admin_dsn() -> str:
    dsn = os.getenv("ADMIN_DATABASE_URL", "").strip()
    if not dsn:
        raise ValueError(
            "Defina ADMIN_DATABASE_URL en el entorno del proceso administrativo (separada de DATABASE_URL del runtime)."
        )
    parsed = urlsplit(dsn)
    if parsed.fragment or parsed.scheme not in {"postgresql", "postgres"} or not parsed.hostname or parsed.path in {"", "/"}:
        raise ValueError("ADMIN_DATABASE_URL inválida para aprovisionamiento administrativo.")
    base_role = (parsed.username or "").strip().lower().split(".", 1)[0]
    if base_role == "app_runtime":
        raise ValueError("ADMIN_DATABASE_URL no debe usar app_runtime; utilice el rol administrativo dedicado (app_user_admin).")
    sslmodes = [v.strip().lower() for v in parse_qs(parsed.query).get("sslmode", []) if v.strip()]
    if sslmodes and sslmodes[-1] in {"disable", "allow"} and os.getenv("ENVIRONMENT", "").strip() == "production":
        raise ValueError("ADMIN_DATABASE_URL productiva no permite deshabilitar TLS (sslmode=disable/allow).")
    return dsn


def _read_secure_password(use_stdin: bool, email: str, nombre: str = "") -> str:
    if use_stdin:
        if sys.stdin.isatty():
            raise ValueError("--password-stdin requiere entrada canalizada no interactiva; omita el flag para prompt seguro.")
        raw = sys.stdin.readline().rstrip("\r\n")
    else:
        first = getpass.getpass("Nueva contraseña (entrada oculta): ")
        second = getpass.getpass("Confirmar nueva contraseña: ")
        if first != second:
            raise ValueError("Las contraseñas ingresadas no coinciden.")
        raw = first

    validate_password_policy(raw, email=email, nombre=nombre)
    return raw


def _validate_email(email: str) -> str:
    normalized = email.strip().lower()
    if not EMAIL_RE.fullmatch(normalized) or len(normalized) > 150:
        raise ValueError("Formato de correo electrónico inválido.")
    return normalized


def _connect_admin():
    dsn = _resolve_admin_dsn()
    return psycopg2.connect(dsn, cursor_factory=RealDictCursor, connect_timeout=5)


def cmd_provision(args: argparse.Namespace) -> int:
    email = _validate_email(args.email)
    nombre = args.nombre.strip()
    if len(nombre) < 2 or len(nombre) > 120:
        raise ValueError("El nombre debe tener entre 2 y 120 caracteres.")
    if args.rol not in VALID_ROLES:
        raise ValueError(f"Rol inválido. Valores permitidos: {sorted(VALID_ROLES)}")

    explicit_id: Optional[str] = None
    if args.id:
        explicit_id = str(uuid.UUID(args.id.strip()))

    password = _read_secure_password(args.password_stdin, email=email, nombre=nombre)
    pwd_hash = hash_password(password)
    del password

    conn = _connect_admin()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT app_auth.admin_provision_user(%s::uuid, %s::text, %s::text, %s::text, %s::text, %s::smallint) AS id;",
                (explicit_id, nombre, email, args.rol, pwd_hash, CURRENT_HASH_VERSION),
            )
            row = cur.fetchone()
            conn.commit()
            print(f"OK usuario aprovisionado: id={row['id']} email={email} rol={args.rol} activo=true")
            return 0
    finally:
        conn.close()


def cmd_reset_password(args: argparse.Namespace) -> int:
    email = _validate_email(args.email)
    password = _read_secure_password(args.password_stdin, email=email)
    pwd_hash = hash_password(password)
    del password

    conn = _connect_admin()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT app_auth.admin_reset_password(%s::text, %s::text, %s::smallint) AS id;",
                (email, pwd_hash, CURRENT_HASH_VERSION),
            )
            row = cur.fetchone()
            conn.commit()
            print(f"OK credencial restablecida: id={row['id']} email={email}")
            return 0
    finally:
        conn.close()


def cmd_set_active(args: argparse.Namespace, active: bool) -> int:
    email = _validate_email(args.email)
    conn = _connect_admin()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT app_auth.admin_set_user_active(%s, %s) AS id;", (email, active))
            row = cur.fetchone()
            conn.commit()
            state = "activado" if active else "desactivado"
            print(f"OK usuario {state}: id={row['id']} email={email} activo={str(active).lower()}")
            return 0
    finally:
        conn.close()


def cmd_list(_: argparse.Namespace) -> int:
    conn = _connect_admin()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM app_auth.admin_list_users();")
            rows = cur.fetchall()
            for r in rows:
                print(
                    f"id={r['id']} email={r['email']} rol={r['rol']} "
                    f"activo={str(r['activo']).lower()} credencial={str(r['has_credential']).lower()} "
                    f"hash_v={r['hash_version'] or 0}"
                )
            return 0
    finally:
        conn.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.bootstrap_users",
        description="Aprovisionamiento seguro de usuarios de Minimarket El Buen Vecino.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_prov = sub.add_parser("provision", help="Crear perfil o asignar credencial inicial sin sobrescribir existentes.")
    p_prov.add_argument("--email", required=True)
    p_prov.add_argument("--nombre", required=True)
    p_prov.add_argument("--rol", required=True, choices=sorted(VALID_ROLES))
    p_prov.add_argument("--id", help="UUID explícito opcional para conservar un perfil histórico.")
    p_prov.add_argument("--password-stdin", action="store_true", help="Leer contraseña desde stdin no interactivo.")
    p_prov.add_argument("--password", nargs="?", action=_RejectPasswordArgAction, help=argparse.SUPPRESS)

    p_reset = sub.add_parser("reset-password", help="Restablecer contraseña mediante procedimiento administrativo.")
    p_reset.add_argument("--email", required=True)
    p_reset.add_argument("--password-stdin", action="store_true")
    p_reset.add_argument("--password", nargs="?", action=_RejectPasswordArgAction, help=argparse.SUPPRESS)

    p_deact = sub.add_parser("deactivate", help="Desactivar cuenta de usuario de forma inmediata.")
    p_deact.add_argument("--email", required=True)

    p_act = sub.add_parser("activate", help="Reactivar cuenta de usuario.")
    p_act.add_argument("--email", required=True)

    sub.add_parser("list", help="Listar estado de cuentas sin exponer hashes.")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "provision":
            return cmd_provision(args)
        if args.command == "reset-password":
            return cmd_reset_password(args)
        if args.command == "deactivate":
            return cmd_set_active(args, False)
        if args.command == "activate":
            return cmd_set_active(args, True)
        if args.command == "list":
            return cmd_list(args)
        return 2
    except ValueError as exc:
        sys.stderr.write(f"ERROR validación: {exc}\n")
        return 2
    except psycopg2.Error as exc:
        msg = sanitize_db_error(exc)
        if getattr(exc, "pgcode", None) == "23505":
            sys.stderr.write(f"ERROR duplicado/conflicto: {msg}\n")
            return 3
        sys.stderr.write(f"ERROR base de datos: {msg}\n")
        return 4


if __name__ == "__main__":
    raise SystemExit(main())

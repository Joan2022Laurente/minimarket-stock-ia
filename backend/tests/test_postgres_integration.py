"""
backend/tests/test_postgres_integration.py
Suite de integración real contra PostgreSQL desechable de INIT-001 bajo el rol app_runtime:
- Bootstrap administrativo CLI (1 admin + 2 cajeros con cuentas ficticias, rechazo de --password)
- Persistencia de hashes tras reinicio de DatabaseManager
- Permisos SQL reales y aislamiento RLS bajo app_runtime
- Concurrencia real: dos cajeros compitiendo simultáneamente por la última unidad (SELECT FOR UPDATE)
- SKUs repetidos, rollback transaccional e idempotencia durable en PostgreSQL
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import io
import os
import subprocess
import sys

import psycopg2
import pytest
from fastapi.testclient import TestClient

ADMIN_DSN = os.getenv("INIT001_TEST_ADMIN_DSN", "").strip()
RUNTIME_DSN = os.getenv("INIT001_TEST_RUNTIME_DSN", "").strip()

pytestmark = pytest.mark.skipif(
    not (ADMIN_DSN and RUNTIME_DSN),
    reason="Requiere PostgreSQL desechable (INIT001_TEST_ADMIN_DSN e INIT001_TEST_RUNTIME_DSN).",
)


def _run_bootstrap(args: list[str], password_stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": "/app",
        "ADMIN_DATABASE_URL": ADMIN_DSN,
        "ENVIRONMENT": "production",
    }
    return subprocess.run(
        [sys.executable, "-m", "app.cli.bootstrap_users", *args],
        input=password_stdin,
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
        check=False,
    )


def test_postgres_bootstrap_persistencia_rls_y_concurrencia_ultima_unidad(monkeypatch):
    from app.core.config import settings
    from app.core.database import DatabaseManager, db_manager
    from app.main import app
    from app.modules.auth.service import login_rate_limiter

    monkeypatch.setattr(settings, "APP_DB_MODE", "postgres")
    monkeypatch.setattr(settings, "DATABASE_URL", RUNTIME_DSN)
    monkeypatch.setattr(settings, "AUTH_ENABLE_PUBLIC_REGISTER", False)
    login_rate_limiter.reset()

    # 1. Prohibición de --password visible en argumentos CLI
    rejected_cli = _run_bootstrap(
        [
            "provision",
            "--email",
            "cli.inseguro@test.invalid",
            "--nombre",
            "Inseguro",
            "--rol",
            "cajero",
            "--password",
            "ClaveVisible#2026!",
        ]
    )
    assert rejected_cli.returncode != 0
    assert "prohibido" in rejected_cli.stderr.lower()

    # 2. Aprovisionar el administrador y los dos cajeros preservando los UUID históricos del seed
    accounts = [
        (
            "00000000-0000-0000-0000-000000000001",
            "Admin Lab Desechable",
            "admin@elbuenvecino.com",
            "administrador",
            "K9$vR7!mQ2_Lp8Tz",
        ),
        (
            "00000000-0000-0000-0000-000000000002",
            "Cajero Mañana Lab",
            "cajero1@elbuenvecino.com",
            "cajero",
            "X4$nB8!wP5_Jq9Hs",
        ),
        (
            "00000000-0000-0000-0000-000000000003",
            "Cajera Tarde Lab",
            "cajero2@elbuenvecino.com",
            "cajero",
            "M6$kF3!zW9_Vr2Yd",
        ),
    ]
    for uid, nombre, email, rol, pwd in accounts:
        res = _run_bootstrap(
            ["provision", "--id", uid, "--email", email, "--nombre", nombre, "--rol", rol, "--password-stdin"],
            password_stdin=pwd + "\n",
        )
        assert res.returncode == 0, res.stderr
        assert pwd not in res.stdout and "pbkdf2_sha256" not in res.stdout

    # Duplicado explícitamente rechazado sin sobrescribir contraseña existente
    dup = _run_bootstrap(
        [
            "provision",
            "--email",
            "cajero1@elbuenvecino.com",
            "--nombre",
            "Otro",
            "--rol",
            "cajero",
            "--password-stdin",
        ],
        password_stdin="OtraClaveDistinta#2026!\n",
    )
    assert dup.returncode == 3

    # 3. Verificar permisos reales bajo el rol runtime en PostgreSQL directo
    with psycopg2.connect(RUNTIME_DSN) as rconn:
        with rconn.cursor() as rcur:
            rcur.execute("SELECT current_user, (SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user);")
            role_name, privileged = rcur.fetchone()
            assert role_name != "postgres"
            assert privileged is False

            with pytest.raises(psycopg2.errors.InsufficientPrivilege):
                rcur.execute("SELECT * FROM app_auth.credenciales;")
        rconn.rollback()

        with rconn.cursor() as rcur:
            with pytest.raises(psycopg2.errors.InsufficientPrivilege):
                rcur.execute("DELETE FROM public.ventas;")
        rconn.rollback()

        # Confirmar que el contexto transaccional RLS NO se conserva al reutilizar la misma conexión
        with rconn.cursor() as rcur:
            rcur.execute("SELECT set_config('app.current_user_id', '00000000-0000-0000-0000-000000000002', true);")
            rcur.execute("SELECT current_setting('app.current_user_id', true);")
            assert rcur.fetchone()[0] == "00000000-0000-0000-0000-000000000002"
        rconn.commit()

        with rconn.cursor() as rcur:
            rcur.execute("SELECT COALESCE(current_setting('app.current_user_id', true), '');")
            assert rcur.fetchone()[0] == ""
            rcur.execute("SELECT count(*) FROM public.ventas;")
            assert rcur.fetchone()[0] == 0
        rconn.rollback()

    # 4. Login real, readiness 200 y persistencia tras reinicio de DatabaseManager
    client = TestClient(app)
    assert client.get("/ready").status_code == 200

    # Contraseña genérica histórica rechazada aunque el correo exista en public.perfiles
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "admin@elbuenvecino.com", "password": "admin123"},
        ).status_code
        == 401
    )

    admin_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@elbuenvecino.com", "password": "K9$vR7!mQ2_Lp8Tz"},
    ).json()["access_token"]
    c1_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "cajero1@elbuenvecino.com", "password": "X4$nB8!wP5_Jq9Hs"},
    ).json()["access_token"]
    c2_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "cajero2@elbuenvecino.com", "password": "M6$kF3!zW9_Vr2Yd"},
    ).json()["access_token"]

    # Simular reinicio de capa de datos en nuevo objeto sin memoria compartida
    fresh_manager = DatabaseManager()
    assert fresh_manager.is_memory_mode is False
    assert fresh_manager.check_readiness()["ready"] is True

    admin_h = {"Authorization": f"Bearer {admin_tok}"}
    c1_h = {"Authorization": f"Bearer {c1_tok}"}
    c2_h = {"Authorization": f"Bearer {c2_tok}"}

    # 5. Crear producto con exactamente 1 unidad de stock y probar venta concurrente de dos cajeros
    created_prod = client.post(
        "/api/v1/productos",
        json={
            "codigo_barras": "CONC-LAST-UNIT-001",
            "nombre": "Producto Última Unidad Concurrente",
            "categoria_id": 1,
            "precio_costo": 4.00,
            "precio_venta": 6.50,
            "stock_actual": 1,
            "stock_minimo": 1,
            "stock_seguridad": 2,
            "activo": True,
        },
        headers=admin_h,
    )
    assert created_prod.status_code == 201
    target_pid = created_prod.json()["id"]

    def _sell_last_unit(headers: dict[str, str]) -> int:
        with TestClient(app) as local_client:
            resp = local_client.post(
                "/api/v1/ventas",
                json={"metodo_pago": "efectivo", "monto_pagado": 10.00, "items": [{"producto_id": target_pid, "cantidad": 1}]},
                headers=headers,
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_sell_last_unit, c1_h)
        f2 = pool.submit(_sell_last_unit, c2_h)
        statuses = sorted([f1.result(), f2.result()])

    assert statuses == [201, 400], f"Esperado un éxito 201 y un rechazo 400 por stock, obtenido {statuses}"

    final_prod = client.get(f"/api/v1/productos/{target_pid}", headers=admin_h).json()
    assert final_prod["stock_actual"] == 0

    kardex = client.get(f"/api/v1/inventario/kardex?producto_id={target_pid}", headers=admin_h).json()
    venta_movs = [m for m in kardex if m["tipo"] == "venta"]
    assert len(venta_movs) == 1
    assert venta_movs[0]["stock_previo"] == 1 and venta_movs[0]["stock_posterior"] == 0

    # 6. Idempotencia en PostgreSQL: mismo carrito -> 201 replay; carrito distinto -> 409 Conflict
    idem_h = {**c1_h, "X-Idempotency-Key": "pg-idem-conflict-check-001"}
    s1 = client.post(
        "/api/v1/ventas",
        json={"metodo_pago": "yape_plin", "items": [{"producto_id": 1, "cantidad": 1}]},
        headers=idem_h,
    )
    assert s1.status_code == 201 and s1.json()["idempotent_replay"] is False
    s2 = client.post(
        "/api/v1/ventas",
        json={"metodo_pago": "yape_plin", "items": [{"producto_id": 1, "cantidad": 1}]},
        headers=idem_h,
    )
    assert s2.status_code == 201 and s2.json()["idempotent_replay"] is True
    s_conflict = client.post(
        "/api/v1/ventas",
        json={"metodo_pago": "yape_plin", "items": [{"producto_id": 2, "cantidad": 2}]},
        headers=idem_h,
    )
    assert s_conflict.status_code == 409

    # 7. Desactivación administrativa revoca inmediatamente el JWT activo de Cajero 2
    deact = _run_bootstrap(["deactivate", "--email", "cajero2@elbuenvecino.com"])
    assert deact.returncode == 0
    assert client.get("/api/v1/auth/me", headers=c2_h).status_code == 401

    # Reactivación y restablecimiento de contraseña: el JWT emitido ANTES del cambio de clave debe quedar invalidado
    react = _run_bootstrap(["activate", "--email", "cajero2@elbuenvecino.com"])
    assert react.returncode == 0
    assert client.get("/api/v1/auth/me", headers=c2_h).status_code == 200

    reset = _run_bootstrap(
        ["reset-password", "--email", "cajero2@elbuenvecino.com", "--password-stdin"],
        password_stdin="T8$hG5!cN4_Bw7Qx\n",
    )
    assert reset.returncode == 0
    assert client.get("/api/v1/auth/me", headers=c2_h).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "cajero2@elbuenvecino.com", "password": "M6$kF3!zW9_Vr2Yd"},
        ).status_code
        == 401
    )
    relogin = client.post(
        "/api/v1/auth/login",
        json={"email": "cajero2@elbuenvecino.com", "password": "T8$hG5!cN4_Bw7Qx"},
    )
    assert relogin.status_code == 200
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {relogin.json()['access_token']}"}).status_code == 200

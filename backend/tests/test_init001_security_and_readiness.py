"""
backend/tests/test_init001_security_and_readiness.py
Pruebas de configuración segura por entorno, rechazo de fallback silencioso,
/health vs /ready ante caída de PostgreSQL, estados inciertos de commit y aislamiento S3.
"""
from __future__ import annotations

import io
import secrets
from typing import Any, Dict

from botocore.exceptions import ClientError, NoCredentialsError
import psycopg2
import pytest

from app.core.config import Settings, settings
from app.core.database import DatabaseManager, db_manager
from app.core.metrics import BACKUP_LAST_SUCCESS_TIMESTAMP
from app.core.preflight import EX_CONFIG, validate_startup_environment
from app.core.s3 import S3Service, s3_service


def _valid_prod_kwargs() -> Dict[str, Any]:
    return {
        "ENVIRONMENT": "production",
        "APP_DB_MODE": "postgres",
        "DATABASE_URL": "postgresql://app_runtime_user:ClaveRuntime_Segura2026!@db.internal.buenvecino.pe:5432/minimarket?sslmode=require",
        "SECRET_KEY": secrets.token_urlsafe(48),
        "ALLOWED_ORIGINS": ["https://pos.elbuenvecino.pe"],
        "FILE_STORAGE_MODE": "s3",
        "AWS_REGION": "us-east-2",
        "AWS_S3_OBJECTS_BUCKET": "elbuenvecino-prod-objects-private",
        "AWS_S3_BACKUP_BUCKET": "elbuenvecino-prod-backups-private",
        "AWS_ACCESS_KEY_ID": None,
        "AWS_SECRET_ACCESS_KEY": None,
        "SUPABASE_URL": None,
        "SUPABASE_ANON_KEY": None,
        "SUPABASE_SERVICE_ROLE_KEY": None,
    }


def test_configuracion_productiva_valida_acepta_arranque_y_pooler_supabase_sin_exponer_secretos():
    kwargs = _valid_prod_kwargs()
    cfg = Settings(_env_file=None, **kwargs)
    assert cfg.is_production is True
    assert cfg.public_register_enabled is False
    assert cfg.sync_ml_training_enabled is False
    # repr() jamás debe volcar SECRET_KEY ni DATABASE_URL
    rendered = repr(cfg)
    assert kwargs["SECRET_KEY"] not in rendered
    assert "ClaveRuntime_Segura2026!" not in rendered

    # Compatibilidad con formato de usuario de Supabase Session Pooler (<rol>.<project_ref>) + TLS
    pooler_cfg = Settings(
        _env_file=None,
        **{
            **kwargs,
            "DATABASE_URL": "postgresql://app_runtime.projref99:ClaveRuntime_Segura2026!@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
        },
    )
    assert pooler_cfg.is_production is True


@pytest.mark.parametrize(
    "override",
    [
        {"APP_DB_MODE": "memory"},
        {"SECRET_KEY": ""},
        {"SECRET_KEY": "elbuenvecino_staff_engineer_production_secret_key_32chars_min"},
        {"SECRET_KEY": "fixture-aaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
        {"SECRET_KEY": "a" * 48},  # baja entropía
        {"DATABASE_URL": ""},
        {"DATABASE_URL": "postgresql://postgres:postgres@db.smaogsmcjylbikmcjhzl.supabase.co:5432/postgres?sslmode=require"},
        {"DATABASE_URL": "postgresql://postgres:ClaveSuperSegura_2026!@db.real.buenvecino.pe:5432/minimarket?sslmode=require"},
        {"DATABASE_URL": "postgresql://postgres.projref99:ClaveSuperSegura_2026!@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require"},
        {"DATABASE_URL": "postgresql://app_runtime_user:ClaveRuntime_Segura2026!@db.internal.buenvecino.pe:5432/minimarket"},
        {"DATABASE_URL": "postgresql://app_runtime_user:ClaveRuntime_Segura2026!@db.internal.buenvecino.pe:5432/minimarket?sslmode=disable"},
        {"DATABASE_URL": "postgresql://app_runtime_user:ClaveRuntime_Segura2026!@db.internal.buenvecino.pe:5432/minimarket?sslmode=prefer"},
        {"ALLOWED_ORIGINS": ["*"]},
        {"ALLOWED_ORIGINS": ["http://pos.elbuenvecino.pe"]},
        {"ALLOWED_ORIGINS": ["https://localhost:8080"]},
        {"ALLOWED_ORIGINS": ["https://buenvecino.duckdns.org"]},
        {"FILE_STORAGE_MODE": "local"},
        {"AWS_S3_OBJECTS_BUCKET": ""},
        {"AWS_S3_OBJECTS_BUCKET": "minimarket-local-fixtures"},
        {
            "AWS_S3_OBJECTS_BUCKET": "elbuenvecino-mismo-bucket",
            "AWS_S3_BACKUP_BUCKET": "elbuenvecino-mismo-bucket",
        },
        {"AWS_ACCESS_KEY_ID": "static-aws-key-prohibited", "AWS_SECRET_ACCESS_KEY": "static-aws-secret-prohibited"},
        {"SUPABASE_ANON_KEY": "dummy_anon_key"},
    ],
)
def test_configuracion_productiva_insegura_es_rechazada(override):
    kwargs = {**_valid_prod_kwargs(), **override}
    with pytest.raises(ValueError):
        Settings(_env_file=None, **kwargs)


def test_preflight_devuelve_78_ante_entorno_productivo_invalido(monkeypatch, capsys):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("APP_DB_MODE", "memory")
    monkeypatch.setenv("SECRET_KEY", "demo")
    assert validate_startup_environment() == EX_CONFIG
    err = capsys.readouterr().err
    assert "demo" not in err


def test_caida_y_recuperacion_postgresql_sin_fallback_a_memoria(client, monkeypatch):
    """
    Durante indisponibilidad de PostgreSQL en modo postgres:
    - GET /health responde 200
    - GET /ready responde 503 (sin filtrar DSN)
    - POST /api/v1/ventas y GET /api/v1/productos responden 503 (cero fallback a memoria)
    - Cuando PostgreSQL vuelve, /ready recupera 200 sin reiniciar el proceso.
    """
    secret_dsn = "postgresql://app_runtime:ClaveSecretaNoFiltrar#99@127.0.0.1:59999/unavailable_db"
    monkeypatch.setattr(settings, "APP_DB_MODE", "postgres")
    monkeypatch.setattr(settings, "DATABASE_URL", secret_dsn)

    def _fail_connect(*args, **kwargs):
        raise psycopg2.OperationalError(f"connection failed for {secret_dsn}")

    monkeypatch.setattr(psycopg2, "connect", _fail_connect)

    health = client.get("/health")
    assert health.status_code == 200

    ready_down = client.get("/ready")
    assert ready_down.status_code == 503
    assert ready_down.json()["code"] == "DATABASE_UNAVAILABLE"
    assert "ClaveSecretaNoFiltrar" not in ready_down.text
    assert "unavailable_db" not in ready_down.text

    # En modo postgres el resolver de usuario también consulta PostgreSQL -> 503 sin usar memoria
    from app.core.security import create_access_token

    token = create_access_token(
        data={
            "sub": "00000000-0000-0000-0000-000000000002",
            "email": "cajero1.fixture@test.invalid",
            "nombre": "Cajero Uno",
            "rol": "cajero",
        }
    )
    headers = {"Authorization": f"Bearer {token}"}

    sale_down = client.post(
        "/api/v1/ventas",
        json={"metodo_pago": "efectivo", "monto_pagado": 20.0, "items": [{"producto_id": 1, "cantidad": 1}]},
        headers=headers,
    )
    assert sale_down.status_code == 503
    assert sale_down.json()["code"] == "DATABASE_UNAVAILABLE"
    assert "ClaveSecretaNoFiltrar" not in sale_down.text
    assert db_manager.is_memory_mode is False

    # Simular recuperación de PostgreSQL sin reiniciar DatabaseManager
    class _FakeCursor:
        def __init__(self):
            self._last = {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params=None):
            if "SELECT 1" in sql:
                self._last = {"ok": 1}
            elif "to_regprocedure" in sql:
                self._last = {"has_fn": True}
            elif "check_schema_ready" in sql:
                self._last = {"schema_ok": True}

        def fetchone(self):
            return self._last

    class _FakeConn:
        def cursor(self):
            return _FakeCursor()

        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(psycopg2, "connect", lambda *a, **kw: _FakeConn())
    ready_up = client.get("/ready")
    assert ready_up.status_code == 200
    assert ready_up.json()["status"] == "ready"


def test_aislamiento_s3_indisponible_no_bloquea_pos_ni_altera_metrica_backup(
    client, admin_headers, cajero_headers, monkeypatch
):
    before_backup_ts = BACKUP_LAST_SUCCESS_TIMESTAMP._value.get()

    class _BrokenS3Client:
        def put_object(self, **kwargs):
            raise NoCredentialsError()

        def get_object(self, **kwargs):
            raise NoCredentialsError()

    monkeypatch.setattr(settings, "FILE_STORAGE_MODE", "s3")
    monkeypatch.setattr(settings, "AWS_S3_OBJECTS_BUCKET", "minimarket-test-objects-private")
    monkeypatch.setattr(s3_service, "_client", _BrokenS3Client())

    # 1. Subida de imagen falla cerrado (503 STORAGE_UNAVAILABLE) sin fallback local
    valid_jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
    img_res = client.post(
        "/api/v1/productos/1/imagen",
        files={"file": ("prod.jpg", valid_jpeg, "image/jpeg")},
        headers=admin_headers,
    )
    assert img_res.status_code == 503
    assert img_res.json()["code"] == "STORAGE_UNAVAILABLE"

    # 2. La venta crítica en POS sigue operativa al 100% (201) aunque S3 esté caído
    sale_res = client.post(
        "/api/v1/ventas",
        json={"metodo_pago": "efectivo", "monto_pagado": 20.0, "items": [{"producto_id": 1, "cantidad": 1}]},
        headers=cajero_headers,
    )
    assert sale_res.status_code == 201
    venta_id = sale_res.json()["venta_id"]

    # 3. El respaldo auxiliar de comprobante informa 503 sin perder la venta ya confirmada
    comp_res = client.post(f"/api/v1/ventas/{venta_id}/comprobante-s3", headers=cajero_headers)
    assert comp_res.status_code == 503
    assert comp_res.json()["code"] == "STORAGE_UNAVAILABLE"

    # 4. La métrica de respaldo de base de datos jamás fue alterada
    assert BACKUP_LAST_SUCCESS_TIMESTAMP._value.get() == before_backup_ts


def test_doble_s3_aislado_usa_bucket_objetos_y_cifrado_aes256(monkeypatch):
    stored: Dict[tuple[str, str], Dict[str, Any]] = {}

    class _FakeS3Client:
        def put_object(self, **kwargs):
            assert kwargs["ServerSideEncryption"] == "AES256"
            assert "ACL" not in kwargs
            stored[(kwargs["Bucket"], kwargs["Key"])] = kwargs

        def get_object(self, Bucket, Key):
            key = (Bucket, Key)
            if key not in stored:
                raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
            item = stored[key]
            return {"Body": io.BytesIO(item["Body"]), "ContentType": item["ContentType"]}

        def generate_presigned_url(self, ClientMethod, Params, ExpiresIn):
            return f"https://{Params['Bucket']}.s3.internal/{Params['Key']}?X-Amz-Expires={ExpiresIn}"

    svc = S3Service()
    monkeypatch.setattr(settings, "FILE_STORAGE_MODE", "s3")
    monkeypatch.setattr(settings, "AWS_S3_OBJECTS_BUCKET", "buenvecino-objects-isolated")
    monkeypatch.setattr(settings, "AWS_S3_BACKUP_BUCKET", "buenvecino-backups-isolated")
    svc._client = _FakeS3Client()

    res = svc.upload_sale_receipt(
        99,
        "B001-00000099",
        {"venta_id": 99, "numero_ticket": "B001-00000099", "total": 12.50},
    )
    assert res["storage"] == "s3"
    assert ("buenvecino-objects-isolated", res["s3_key"]) in stored
    assert not any(bucket == "buenvecino-backups-isolated" for bucket, _ in stored)

    raw, ctype = svc.get_object_bytes(res["s3_key"])
    assert ctype == "application/json"
    assert b"B001-00000099" in raw

    signed = svc.generate_presigned_url(res["s3_key"], expires_in=120)
    assert signed is not None and "X-Amz-Expires=120" in signed

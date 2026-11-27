"""
backend/tests/test_auth.py
Pruebas de autenticación persistente, JWT estricto, desactivación inmediata, bloqueo de registro público y rate limiting.
"""
from datetime import datetime, timedelta, timezone
import jwt

from app.core.config import settings
from app.core.database import db_manager
from app.core.security import create_access_token


def test_login_exitoso(client):
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "admin.fixture@test.invalid",
            "password": "FixtureAdmin#Init001!",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["rol"] == "administrador"
    assert data["token_type"] == "bearer"


def test_credenciales_demo_antiguas_rechazadas(client):
    for email, pwd in (
        ("admin@elbuenvecino.com", "admin123"),
        ("cajero1@elbuenvecino.com", "cajero123"),
        ("cajero2@elbuenvecino.com", "cajero123"),
        ("admin.fixture@test.invalid", "admin123"),
    ):
        res = client.post("/api/v1/auth/login", json={"email": email, "password": pwd})
        assert res.status_code == 401
        assert res.json()["detail"] == "Correo o contraseña incorrectos."


def test_login_credenciales_invalidas_y_usuario_inexistente_mismo_mensaje(client):
    wrong_pass = client.post(
        "/api/v1/auth/login",
        json={"email": "admin.fixture@test.invalid", "password": "ClaveIncorrecta999!"},
    )
    unknown_user = client.post(
        "/api/v1/auth/login",
        json={"email": "noexiste.jamás@test.invalid", "password": "ClaveIncorrecta999!"},
    )
    assert wrong_pass.status_code == 401
    assert unknown_user.status_code == 401
    assert wrong_pass.json()["detail"] == unknown_user.json()["detail"]


def test_acceso_sin_token_rechazado(client):
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_perfil_con_token_valido(client, admin_headers):
    response = client.get("/api/v1/auth/me", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["email"] == "admin.fixture@test.invalid"
    assert data["rol"] == "administrador"


def test_jwt_expirado_manipulado_y_claims_invalidos_rechazados(client):
    # 1. JWT expirado
    expired = create_access_token(
        data={
            "sub": "00000000-0000-0000-0000-000000000001",
            "email": "admin.fixture@test.invalid",
            "nombre": "Admin",
            "rol": "administrador",
        },
        expires_delta=timedelta(seconds=-10),
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    # 2. JWT manipulado (firma inválida)
    valid = create_access_token(
        data={
            "sub": "00000000-0000-0000-0000-000000000002",
            "email": "cajero1.fixture@test.invalid",
            "nombre": "Cajero",
            "rol": "cajero",
        }
    )
    tampered = valid[:-4] + ("AAAA" if not valid.endswith("AAAA") else "BBBB")
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401

    # 3. Claims inválidos (issuer incorrecto o UUID malformado)
    now = datetime.now(timezone.utc)
    bad_issuer = jwt.encode(
        {
            "sub": "00000000-0000-0000-0000-000000000001",
            "rol": "administrador",
            "iat": now,
            "exp": now + timedelta(minutes=10),
            "iss": "otro-emisor",
            "aud": settings.JWT_AUDIENCE,
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_issuer}"}).status_code == 401

    bad_sub = jwt.encode(
        {
            "sub": "no-es-un-uuid",
            "rol": "administrador",
            "iat": now,
            "exp": now + timedelta(minutes=10),
            "iss": settings.JWT_ISSUER,
            "aud": settings.JWT_AUDIENCE,
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_sub}"}).status_code == 401


def test_rol_en_token_no_escala_privilegios_sobre_estado_persistido(client):
    """Aunque un JWT lleve rol=administrador, el backend impone el rol vigente de persistencia (cajero)."""
    forged_role_token = create_access_token(
        data={
            "sub": "00000000-0000-0000-0000-000000000002",  # Cajero 1 en persistencia
            "email": "cajero1.fixture@test.invalid",
            "nombre": "Cajero Uno",
            "rol": "administrador",
        }
    )
    headers = {"Authorization": f"Bearer {forged_role_token}"}
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["rol"] == "cajero"

    kardex = client.get("/api/v1/inventario/kardex", headers=headers)
    assert kardex.status_code == 403


def test_usuario_desactivado_pierde_acceso_inmediato_y_no_puede_loguear(client, cajero2_headers):
    target = next(
        u for u in db_manager._in_memory_data["perfiles"] if u["id"] == "00000000-0000-0000-0000-000000000003"
    )
    target["activo"] = False
    try:
        assert client.get("/api/v1/auth/me", headers=cajero2_headers).status_code == 401
        assert client.get("/api/v1/productos", headers=cajero2_headers).status_code == 401
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": "cajero2.fixture@test.invalid", "password": "FixtureCajero2#Init001!"},
        )
        assert login_res.status_code == 401
    finally:
        target["activo"] = True
        target["failed_attempts"] = 0
        target["locked_until"] = None


def test_rotacion_contrasena_invalida_jwt_emitidos_previamente(client, cajero2_headers):
    """Un JWT emitido antes de restablecer la contraseña queda revocado de inmediato."""
    target = next(
        u for u in db_manager._in_memory_data["perfiles"] if u["id"] == "00000000-0000-0000-0000-000000000003"
    )
    original_ts = target["password_updated_at"]
    target["password_updated_at"] = datetime.now(timezone.utc) + timedelta(seconds=1)
    try:
        assert client.get("/api/v1/auth/me", headers=cajero2_headers).status_code == 401
        assert client.get("/api/v1/productos", headers=cajero2_headers).status_code == 401
    finally:
        target["password_updated_at"] = original_ts


def test_proteccion_intentos_repetidos_login(client):
    payload = {"email": "ratelimit.target@test.invalid", "password": "ClaveErronea#123"}
    for _ in range(settings.AUTH_LOGIN_MAX_ATTEMPTS):
        res = client.post("/api/v1/auth/login", json=payload)
        assert res.status_code == 401

    blocked = client.post("/api/v1/auth/login", json=payload)
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_registro_bloqueado_cuando_politica_productiva_activa(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ENABLE_PUBLIC_REGISTER", False)
    res = client.post(
        "/api/v1/auth/register",
        json={
            "nombre": "Intento Externo",
            "email": "externo@test.invalid",
            "password": "ClaveFuerte#Init001",
            "rol": "administrador",
        },
    )
    assert res.status_code == 403


def test_registro_fixture_desarrollo_fuerza_rol_cajero(client):
    reg_payload = {
        "nombre": "Ana Torres",
        "email": "ana.torres@test.invalid",
        "password": "ClaveSegura#123",
        "rol": "administrador",
    }
    res = client.post("/api/v1/auth/register", json=reg_payload)
    assert res.status_code == 201
    data = res.json()
    assert data["rol"] == "cajero"

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "ana.torres@test.invalid", "password": "ClaveSegura#123"},
    )
    assert login_res.status_code == 200
    assert login_res.json()["rol"] == "cajero"

    dup_res = client.post("/api/v1/auth/register", json=reg_payload)
    assert dup_res.status_code == 409

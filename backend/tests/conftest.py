"""
backend/tests/conftest.py
Fixtures explícitos de Pytest para pruebas aisladas sin conectar a recursos externos.
"""
import os

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("APP_DB_MODE", "memory")
os.environ.setdefault("FILE_STORAGE_MODE", "local")
os.environ.setdefault("DATABASE_URL", "")
os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")

import pytest
from fastapi.testclient import TestClient

from app.core.database import db_manager
from app.main import app
from app.modules.auth.service import login_rate_limiter
from app.core.security import create_access_token


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    login_rate_limiter.reset()
    yield
    login_rate_limiter.reset()


@pytest.fixture(scope="session")
def client() -> TestClient:
    if db_manager.is_memory_mode and not db_manager._in_memory_data["perfiles"]:
        db_manager.reset_memory_fixtures()
    return TestClient(app)


@pytest.fixture
def admin_headers() -> dict[str, str]:
    token = create_access_token(
        data={
            "sub": "00000000-0000-0000-0000-000000000001",
            "email": "admin.fixture@test.invalid",
            "nombre": "Admin Fixture Laboratorio",
            "rol": "administrador",
        }
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def cajero_headers() -> dict[str, str]:
    token = create_access_token(
        data={
            "sub": "00000000-0000-0000-0000-000000000002",
            "email": "cajero1.fixture@test.invalid",
            "nombre": "Cajero Uno Fixture",
            "rol": "cajero",
        }
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def cajero2_headers() -> dict[str, str]:
    token = create_access_token(
        data={
            "sub": "00000000-0000-0000-0000-000000000003",
            "email": "cajero2.fixture@test.invalid",
            "nombre": "Cajera Dos Fixture",
            "rol": "cajero",
        }
    )
    return {"Authorization": f"Bearer {token}"}

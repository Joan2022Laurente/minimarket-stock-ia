"""
backend/app/core/database.py
Capa de acceso a PostgreSQL con persistencia obligatoria en modo postgres,
contexto transaccional de identidad para RLS, timeouts acotados y recuperación automática.
El modo en memoria solo se habilita explícitamente en development/test con APP_DB_MODE=memory.
"""
from __future__ import annotations

import logging
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional

import psycopg2
from psycopg2.extras import RealDictCursor

from app.core.config import settings

logger = logging.getLogger(__name__)

_SECRET_REDACT_RE = re.compile(r"(postgres(?:ql)?://[^:\s]+:)([^@\s]+)(@)", re.IGNORECASE)
_SCHEMA_CACHE_TTL_SECONDS = 30.0


def sanitize_db_error(err: BaseException) -> str:
    """Elimina cualquier credencial o DSN accidental de mensajes de log internos."""
    text = _SECRET_REDACT_RE.sub(r"\1***\3", str(err))
    return text.splitlines()[0][:240] if text else err.__class__.__name__


def _is_db_outage_error(err: BaseException) -> bool:
    """Distingue caídas/timeouts reales de PostgreSQL frente a errores de dominio PL/pgSQL (ej. 55000 ERR_STOCK_INSUFICIENTE)."""
    if isinstance(err, psycopg2.InterfaceError):
        return True
    if not isinstance(err, psycopg2.OperationalError):
        return False
    msg = str(err)
    if "ERR_" in msg:
        return False
    pgcode = getattr(err, "pgcode", None)
    if pgcode is None:
        return True
    return pgcode.startswith(("08", "53", "57", "58")) or pgcode in {"55P03", "40001", "40P01"}


class DatabaseUnavailableError(Exception):
    """Indisponibilidad temporal de PostgreSQL (traducida a HTTP 503 sin fallback)."""

    status_code: int = 503
    error_code: str = "DATABASE_UNAVAILABLE"

    def __init__(
        self,
        public_message: str = "El servicio de base de datos no está disponible temporalmente. Intente nuevamente en unos segundos.",
        error_code: Optional[str] = None,
    ) -> None:
        super().__init__(public_message)
        self.public_message = public_message
        if error_code:
            self.error_code = error_code


class DatabaseCommitUncertainError(DatabaseUnavailableError):
    """Pérdida de conexión durante COMMIT; requiere reconciliación antes de repetir."""

    error_code: str = "COMMIT_UNCERTAIN"

    def __init__(self) -> None:
        super().__init__(
            public_message=(
                "La conexión con la base de datos se interrumpió al confirmar la operación. "
                "Verifique el historial de ventas antes de volver a cobrar; su carrito se ha conservado."
            ),
            error_code="COMMIT_UNCERTAIN",
        )


def _hash_fixture_password(password: str) -> str:
    import hashlib

    salt = "0123456789abcdef0123456789abcdef"
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 310_000)
    return f"pbkdf2_sha256$310000${salt}${dk.hex()}"


class DatabaseManager:
    def __init__(self) -> None:
        self._in_memory_data: Dict[str, List[Dict[str, Any]]] = {
            "productos": [],
            "categorias": [],
            "proveedores": [],
            "ventas": [],
            "detalle_ventas": [],
            "movimientos_inventario": [],
            "predicciones": [],
            "perfiles": [],
        }
        self._schema_verified_until: float = 0.0
        if self.is_memory_mode:
            self._init_in_memory_catalog()

    @property
    def db_url(self) -> str:
        return settings.DATABASE_URL

    @property
    def is_memory_mode(self) -> bool:
        """El modo memoria jamás se activa en producción ni como fallback automático."""
        if settings.is_production:
            return False
        return settings.ENVIRONMENT in {"development", "test"} and settings.APP_DB_MODE == "memory"

    def reset_memory_fixtures(self) -> None:
        if not self.is_memory_mode:
            raise RuntimeError("reset_memory_fixtures solo está permitido en APP_DB_MODE=memory.")
        for key in self._in_memory_data:
            self._in_memory_data[key] = []
        self._init_in_memory_catalog()

    def _init_in_memory_catalog(self) -> None:
        """Fixtures aislados exclusivamente para desarrollo local explícito y pruebas unitarias."""
        self._in_memory_data["categorias"] = [
            {"id": 1, "nombre": "Lácteos y Huevos", "descripcion": "Leches y derivados", "icono": "Milk", "activo": True},
            {"id": 2, "nombre": "Abarrotes y Despensa", "descripcion": "Arroz, fideos, aceites", "icono": "ShoppingBag", "activo": True},
            {"id": 3, "nombre": "Bebidas y Licores", "descripcion": "Gaseosas y aguas", "icono": "Coffee", "activo": True},
            {"id": 4, "nombre": "Snacks y Golosinas", "descripcion": "Galletas y chocolates", "icono": "Cookie", "activo": True},
            {"id": 5, "nombre": "Limpieza y Hogar", "descripcion": "Detergentes y lejías", "icono": "Sparkles", "activo": True},
            {"id": 6, "nombre": "Cuidado Personal", "descripcion": "Shampoo y dentífricos", "icono": "User", "activo": True},
        ]
        self._in_memory_data["proveedores"] = [
            {"id": 1, "ruc": "20100190797", "razon_social": "GLORIA S.A.", "lead_time_dias": 2},
            {"id": 2, "ruc": "20100055237", "razon_social": "ALICORP S.A.A.", "lead_time_dias": 3},
            {"id": 3, "ruc": "20100107059", "razon_social": "ARCA CONTINENTAL LINDLEY S.A.", "lead_time_dias": 2},
            {"id": 4, "ruc": "20100122368", "razon_social": "MONDELEZ PERU S.A.", "lead_time_dias": 4},
            {"id": 5, "ruc": "20100152941", "razon_social": "PROCTER & GAMBLE DEL PERU S.R.L.", "lead_time_dias": 5},
        ]
        self._in_memory_data["productos"] = [
            {"id": 1, "codigo_barras": "7750106001018", "nombre": "Leche Evaporada Gloria Azul 400g", "categoria_id": 1, "proveedor_id": 1, "precio_costo": 3.40, "precio_venta": 4.20, "stock_actual": 48, "stock_minimo": 12, "stock_seguridad": 24, "lead_time_dias": 2, "activo": True},
            {"id": 2, "codigo_barras": "7750106001025", "nombre": "Leche Gloria Deslactosada Roja 400g", "categoria_id": 1, "proveedor_id": 1, "precio_costo": 3.60, "precio_venta": 4.50, "stock_actual": 32, "stock_minimo": 10, "stock_seguridad": 16, "lead_time_dias": 2, "activo": True},
            {"id": 3, "codigo_barras": "7750106001032", "nombre": "Yogurt Gloria Fresa 1 Litro", "categoria_id": 1, "proveedor_id": 1, "precio_costo": 5.20, "precio_venta": 6.80, "stock_actual": 18, "stock_minimo": 6, "stock_seguridad": 12, "lead_time_dias": 2, "activo": True},
            {"id": 4, "codigo_barras": "7750106001049", "nombre": "Queso Bonlé Edam Gloria 250g", "categoria_id": 1, "proveedor_id": 1, "precio_costo": 8.50, "precio_venta": 11.50, "stock_actual": 14, "stock_minimo": 4, "stock_seguridad": 8, "lead_time_dias": 2, "activo": True},
            {"id": 5, "codigo_barras": "7750000000056", "nombre": "Huevos Pardos Caleta x 15 unidades", "categoria_id": 1, "proveedor_id": 1, "precio_costo": 7.20, "precio_venta": 9.50, "stock_actual": 20, "stock_minimo": 5, "stock_seguridad": 10, "lead_time_dias": 2, "activo": True},
            {"id": 6, "codigo_barras": "7750243000010", "nombre": "Arroz Extra Costeño Bolsa 1kg", "categoria_id": 2, "proveedor_id": 2, "precio_costo": 3.80, "precio_venta": 4.90, "stock_actual": 60, "stock_minimo": 20, "stock_seguridad": 30, "lead_time_dias": 3, "activo": True},
            {"id": 7, "codigo_barras": "7750243000027", "nombre": "Aceite Vegetal Primor Clásico 900ml", "categoria_id": 2, "proveedor_id": 2, "precio_costo": 7.50, "precio_venta": 9.80, "stock_actual": 35, "stock_minimo": 10, "stock_seguridad": 20, "lead_time_dias": 3, "activo": True},
            {"id": 8, "codigo_barras": "7750243000034", "nombre": "Fideos Spaghetti Don Vittorio 450g", "categoria_id": 2, "proveedor_id": 2, "precio_costo": 2.30, "precio_venta": 3.20, "stock_actual": 50, "stock_minimo": 15, "stock_seguridad": 25, "lead_time_dias": 3, "activo": True},
            {"id": 9, "codigo_barras": "7750243000041", "nombre": "Atún Trozos Primor en Aceite 170g", "categoria_id": 2, "proveedor_id": 2, "precio_costo": 4.60, "precio_venta": 6.20, "stock_actual": 40, "stock_minimo": 12, "stock_seguridad": 20, "lead_time_dias": 3, "activo": True},
            {"id": 10, "codigo_barras": "7750243000058", "nombre": "Azúcar Rubia Cartavio Bolsa 1kg", "categoria_id": 2, "proveedor_id": 2, "precio_costo": 3.20, "precio_venta": 4.20, "stock_actual": 45, "stock_minimo": 15, "stock_seguridad": 25, "lead_time_dias": 3, "activo": True},
            {"id": 11, "codigo_barras": "7750243000065", "nombre": "Sal de Mesa Marina Emsal 1kg", "categoria_id": 2, "proveedor_id": 2, "precio_costo": 1.20, "precio_venta": 1.80, "stock_actual": 30, "stock_minimo": 8, "stock_seguridad": 15, "lead_time_dias": 3, "activo": True},
            {"id": 12, "codigo_barras": "7750104000101", "nombre": "Inca Kola Botella 1.5 Litros PET", "categoria_id": 3, "proveedor_id": 3, "precio_costo": 5.00, "precio_venta": 6.80, "stock_actual": 42, "stock_minimo": 12, "stock_seguridad": 24, "lead_time_dias": 2, "activo": True},
            {"id": 13, "codigo_barras": "7750104000118", "nombre": "Coca Cola Botella 1.5 Litros PET", "categoria_id": 3, "proveedor_id": 3, "precio_costo": 5.00, "precio_venta": 6.80, "stock_actual": 38, "stock_minimo": 12, "stock_seguridad": 24, "lead_time_dias": 2, "activo": True},
            {"id": 14, "codigo_barras": "7750104000125", "nombre": "Inca Kola Personal 500ml", "categoria_id": 3, "proveedor_id": 3, "precio_costo": 2.20, "precio_venta": 3.00, "stock_actual": 65, "stock_minimo": 20, "stock_seguridad": 35, "lead_time_dias": 2, "activo": True},
            {"id": 15, "codigo_barras": "7750104000132", "nombre": "Agua Mineral San Mateo sin Gas 600ml", "categoria_id": 3, "proveedor_id": 3, "precio_costo": 1.40, "precio_venta": 2.20, "stock_actual": 55, "stock_minimo": 15, "stock_seguridad": 30, "lead_time_dias": 2, "activo": True},
            {"id": 16, "codigo_barras": "7750104000149", "nombre": "Cerveza Cusqueña Dorada Lata 355ml", "categoria_id": 3, "proveedor_id": 3, "precio_costo": 4.50, "precio_venta": 6.50, "stock_actual": 48, "stock_minimo": 12, "stock_seguridad": 24, "lead_time_dias": 2, "activo": True},
            {"id": 17, "codigo_barras": "7622210000102", "nombre": "Galletas Casino Chocolate Pack x 6", "categoria_id": 4, "proveedor_id": 4, "precio_costo": 3.80, "precio_venta": 5.20, "stock_actual": 30, "stock_minimo": 10, "stock_seguridad": 18, "lead_time_dias": 4, "activo": True},
            {"id": 18, "codigo_barras": "7622210000119", "nombre": "Galletas Soda Field Pack x 6", "categoria_id": 4, "proveedor_id": 4, "precio_costo": 3.20, "precio_venta": 4.50, "stock_actual": 40, "stock_minimo": 12, "stock_seguridad": 20, "lead_time_dias": 4, "activo": True},
            {"id": 19, "codigo_barras": "7622210000126", "nombre": "Galletas Oreo Clásica Tubo 118g", "categoria_id": 4, "proveedor_id": 4, "precio_costo": 2.40, "precio_venta": 3.50, "stock_actual": 35, "stock_minimo": 10, "stock_seguridad": 18, "lead_time_dias": 4, "activo": True},
            {"id": 20, "codigo_barras": "7622210000133", "nombre": "Papas Lays Clásicas Bolsa 45g", "categoria_id": 4, "proveedor_id": 4, "precio_costo": 1.80, "precio_venta": 2.80, "stock_actual": 45, "stock_minimo": 15, "stock_seguridad": 25, "lead_time_dias": 4, "activo": True},
            {"id": 21, "codigo_barras": "7622210000140", "nombre": "Chocolate Sublime Clásico Barra 30g", "categoria_id": 4, "proveedor_id": 4, "precio_costo": 1.60, "precio_venta": 2.50, "stock_actual": 60, "stock_minimo": 20, "stock_seguridad": 30, "lead_time_dias": 4, "activo": True},
            {"id": 22, "codigo_barras": "7750153000105", "nombre": "Detergente Opal Ultra Lavado 800g", "categoria_id": 5, "proveedor_id": 2, "precio_costo": 7.80, "precio_venta": 10.50, "stock_actual": 25, "stock_minimo": 8, "stock_seguridad": 15, "lead_time_dias": 3, "activo": True},
            {"id": 23, "codigo_barras": "7750153000112", "nombre": "Lejía Clorox Tradicional 1 Litro", "categoria_id": 5, "proveedor_id": 5, "precio_costo": 3.00, "precio_venta": 4.50, "stock_actual": 28, "stock_minimo": 8, "stock_seguridad": 14, "lead_time_dias": 5, "activo": True},
            {"id": 24, "codigo_barras": "7750153000129", "nombre": "Papel Higiénico Suave Rinde Más x 4", "categoria_id": 5, "proveedor_id": 5, "precio_costo": 4.50, "precio_venta": 6.50, "stock_actual": 36, "stock_minimo": 10, "stock_seguridad": 20, "lead_time_dias": 5, "activo": True},
            {"id": 25, "codigo_barras": "7750153000136", "nombre": "Lavavajillas Sapolio Pasta Limón 350g", "categoria_id": 5, "proveedor_id": 2, "precio_costo": 2.80, "precio_venta": 4.00, "stock_actual": 22, "stock_minimo": 6, "stock_seguridad": 12, "lead_time_dias": 3, "activo": True},
            {"id": 26, "codigo_barras": "7500435100012", "nombre": "Shampoo Head & Shoulders Limpieza 375ml", "categoria_id": 6, "proveedor_id": 5, "precio_costo": 14.50, "precio_venta": 19.90, "stock_actual": 15, "stock_minimo": 5, "stock_seguridad": 8, "lead_time_dias": 5, "activo": True},
            {"id": 27, "codigo_barras": "7500435100029", "nombre": "Crema Dental Colgate Total 12 75ml", "categoria_id": 6, "proveedor_id": 5, "precio_costo": 4.20, "precio_venta": 6.00, "stock_actual": 30, "stock_minimo": 10, "stock_seguridad": 15, "lead_time_dias": 5, "activo": True},
            {"id": 28, "codigo_barras": "7500435100036", "nombre": "Jabón de Tocador Camay Clásico 125g", "categoria_id": 6, "proveedor_id": 5, "precio_costo": 2.10, "precio_venta": 3.20, "stock_actual": 40, "stock_minimo": 12, "stock_seguridad": 20, "lead_time_dias": 5, "activo": True},
        ]
        # Fixtures exclusivos para APP_DB_MODE=memory (development/test); inactivos e inexistentes en postgres/producción
        self._in_memory_data["perfiles"] = [
            {
                "id": "00000000-0000-0000-0000-000000000001",
                "nombre": "Admin Fixture Laboratorio",
                "email": "admin.fixture@test.invalid",
                "rol": "administrador",
                "activo": True,
                "password_hash": _hash_fixture_password("FixtureAdmin#Init001!"),
                "hash_version": 1,
                "failed_attempts": 0,
                "locked_until": None,
                "password_updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            },
            {
                "id": "00000000-0000-0000-0000-000000000002",
                "nombre": "Cajero Uno Fixture",
                "email": "cajero1.fixture@test.invalid",
                "rol": "cajero",
                "activo": True,
                "password_hash": _hash_fixture_password("FixtureCajero1#Init001!"),
                "hash_version": 1,
                "failed_attempts": 0,
                "locked_until": None,
                "password_updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            },
            {
                "id": "00000000-0000-0000-0000-000000000003",
                "nombre": "Cajera Dos Fixture",
                "email": "cajero2.fixture@test.invalid",
                "rol": "cajero",
                "activo": True,
                "password_hash": _hash_fixture_password("FixtureCajero2#Init001!"),
                "hash_version": 1,
                "failed_attempts": 0,
                "locked_until": None,
                "password_updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            },
        ]

    def get_connection(self, connect_timeout: Optional[int] = None) -> Any:
        """
        Abre una conexión PostgreSQL activa.
        En APP_DB_MODE=postgres falla cerrado (DatabaseUnavailableError -> HTTP 503) sin activar memoria.
        """
        if self.is_memory_mode:
            return None

        dsn = self.db_url.strip()
        if not dsn:
            raise DatabaseUnavailableError()

        timeout = connect_timeout or settings.DB_CONNECT_TIMEOUT_SECONDS
        try:
            return psycopg2.connect(
                dsn,
                cursor_factory=RealDictCursor,
                connect_timeout=timeout,
            )
        except (psycopg2.OperationalError, psycopg2.InterfaceError, OSError) as exc:
            self._schema_verified_until = 0.0
            logger.error("PostgreSQL no disponible al abrir conexión: %s", sanitize_db_error(exc))
            raise DatabaseUnavailableError() from None

    @contextmanager
    def transaction(
        self,
        *,
        user_id: Optional[str] = None,
        user_role: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        batch_job: Optional[str] = None,
        statement_timeout_ms: Optional[int] = None,
        commit: bool = True,
    ) -> Iterator[Any]:
        """
        Ejecuta una transacción PostgreSQL acotada:
        - Aplica statement_timeout y lock_timeout locales a la transacción.
        - Propaga identidad validada (set_config(..., is_local=true)) para políticas RLS de app_runtime.
        - Limpia contexto automáticamente al hacer COMMIT o ROLLBACK.
        """
        conn = self.get_connection()
        if conn is None:
            raise RuntimeError("transaction() invocado en modo memory; use la rama explícita de fixtures.")

        stmt_timeout = int(statement_timeout_ms or settings.DB_STATEMENT_TIMEOUT_MS)
        commit_phase = False
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        set_config('statement_timeout', %s, true),
                        set_config('lock_timeout', '3000ms', true),
                        set_config('app.current_user_id', %s, true),
                        set_config('app.current_user_role', %s, true),
                        set_config('app.idempotency_key', %s, true),
                        set_config('app.batch_job', %s, true);
                    """,
                    (
                        f"{stmt_timeout}ms",
                        user_id or "",
                        user_role or "",
                        idempotency_key or "",
                        batch_job or "",
                    ),
                )
                yield cur

            if commit:
                commit_phase = True
                conn.commit()
            else:
                conn.rollback()
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as exc:
            try:
                conn.rollback()
            except Exception:
                pass
            if not _is_db_outage_error(exc):
                raise
            self._schema_verified_until = 0.0
            logger.error("Fallo operacional PostgreSQL en transacción: %s", sanitize_db_error(exc))
            if commit_phase:
                raise DatabaseCommitUncertainError() from None
            raise DatabaseUnavailableError() from None
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def check_readiness(self) -> Dict[str, Any]:
        """
        Sondeo real de disponibilidad para GET /ready:
        1. Ejecuta SELECT 1 con timeout estricto (2s).
        2. Verifica compatibilidad mínima del esquema y migraciones con caché acotada (30s).
        """
        if self.is_memory_mode:
            return {"ready": True, "code": "OK"}

        conn = self.get_connection(connect_timeout=2)
        try:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '2000ms';")
                cur.execute("SELECT 1 AS ok;")
                row = cur.fetchone()
                if not row or row.get("ok") != 1:
                    raise DatabaseUnavailableError()

                now = time.monotonic()
                if now >= self._schema_verified_until:
                    cur.execute("SELECT to_regprocedure('app_auth.check_schema_ready()') IS NOT NULL AS has_fn;")
                    fn_row = cur.fetchone()
                    if not fn_row or not fn_row.get("has_fn"):
                        return {"ready": False, "code": "SCHEMA_NOT_READY"}

                    cur.execute("SELECT app_auth.check_schema_ready() AS schema_ok;")
                    schema_row = cur.fetchone()
                    if not schema_row or not schema_row.get("schema_ok"):
                        return {"ready": False, "code": "SCHEMA_NOT_READY"}

                    self._schema_verified_until = now + _SCHEMA_CACHE_TTL_SECONDS
            conn.rollback()
            return {"ready": True, "code": "OK"}
        except DatabaseUnavailableError:
            self._schema_verified_until = 0.0
            raise
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as exc:
            self._schema_verified_until = 0.0
            logger.error("Error de conectividad en /ready: %s", sanitize_db_error(exc))
            raise DatabaseUnavailableError() from None
        except psycopg2.Error as exc:
            self._schema_verified_until = 0.0
            logger.error("Esquema PostgreSQL incompatible en /ready: %s", sanitize_db_error(exc))
            return {"ready": False, "code": "SCHEMA_NOT_READY"}
        finally:
            try:
                conn.close()
            except Exception:
                pass


db_manager = DatabaseManager()

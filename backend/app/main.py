"""
backend/app/main.py
Punto de entrada de la API FastAPI de Minimarket «El Buen Vecino».
Configura CORS seguro, observabilidad Prometheus, manejo de indisponibilidad 503 y endpoints /health y /ready.
"""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.database import DatabaseUnavailableError, db_manager
from app.core.metrics import PrometheusMiddleware, get_metrics_response
from app.core.s3 import StorageUnavailableError
from app.modules.auth.router import router as auth_router
from app.modules.productos.router import router as productos_router
from app.modules.ventas.router import router as ventas_router
from app.modules.inventario.router import router as inventario_router
from app.modules.predicciones.router import router as predicciones_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Sistema web con IA para gestión predictiva de inventarios y punto de venta.",
    version="1.0.0",
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan,
)

# 1. Middleware de Observabilidad Prometheus
app.add_middleware(PrometheusMiddleware)

# 2. Configuración estricta de CORS (sin comodines con credenciales)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Idempotency-Key"],
)


# 3. Manejadores globales de indisponibilidad de dependencias (fail-closed sin exponer DSN ni internos)
@app.exception_handler(DatabaseUnavailableError)
async def database_unavailable_handler(request: Request, exc: DatabaseUnavailableError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": exc.public_message,
            "code": exc.error_code,
        },
        headers={"Cache-Control": "no-store", "Retry-After": "5"},
    )


@app.exception_handler(StorageUnavailableError)
async def storage_unavailable_handler(request: Request, exc: StorageUnavailableError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": exc.public_message,
            "code": exc.error_code,
        },
        headers={"Cache-Control": "no-store"},
    )


# 4. Registro de Módulos de Negocio (Vertical Slices)
app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(productos_router, prefix=settings.API_V1_STR)
app.include_router(ventas_router, prefix=settings.API_V1_STR)
app.include_router(inventario_router, prefix=settings.API_V1_STR)
app.include_router(predicciones_router, prefix=settings.API_V1_STR)


# 5. Endpoints internos de observabilidad, liveness y readiness
@app.get("/metrics", tags=["Observabilidad"], include_in_schema=False)
def metrics_endpoint():
    """Endpoint interno raspado por Prometheus cada 15 segundos."""
    return get_metrics_response()


@app.get("/health", tags=["Salud"], include_in_schema=False)
def health_check() -> JSONResponse:
    """Liveness del proceso FastAPI; no depende de PostgreSQL ni revela versiones/DSN."""
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "healthy",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        headers={"Cache-Control": "no-store"},
    )


@app.get("/ready", tags=["Salud"], include_in_schema=False)
def readiness_check() -> JSONResponse:
    """Readiness real: valida conectividad PostgreSQL (SELECT 1) y compatibilidad de migraciones."""
    try:
        state = db_manager.check_readiness()
    except DatabaseUnavailableError as exc:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "code": exc.error_code},
            headers={"Cache-Control": "no-store"},
        )

    if not state.get("ready"):
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "code": state.get("code", "SCHEMA_NOT_READY")},
            headers={"Cache-Control": "no-store"},
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "ready",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        headers={"Cache-Control": "no-store"},
    )


@app.get("/", tags=["Root"], include_in_schema=False)
def root():
    return {
        "service": settings.PROJECT_NAME,
        "status": "online",
    }

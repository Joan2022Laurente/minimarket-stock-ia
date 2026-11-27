"""
backend/app/modules/predicciones/router.py
Endpoints REST exclusivos del administrador para consultar predicciones IA y entrenamiento de laboratorio.
"""
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Response

from app.core.security import TokenData, require_admin
from app.modules.predicciones.schemas import (
    PrediccionItem,
    PrediccionesSummary,
    TriggerPipelineResponse,
)
from app.modules.predicciones.service import prediccion_service

router = APIRouter(prefix="/predicciones", tags=["Predicciones IA"])


@router.get("", response_model=List[PrediccionItem])
def get_alertas_predictivas(
    response: Response,
    nivel_alerta: Optional[str] = Query(None, pattern="^(critico|advertencia|optimo)$"),
    current_user: TokenData = Depends(require_admin),
):
    """Lista administrativa de proyecciones de demanda y sugerencias de reposición."""
    response.headers["Cache-Control"] = "private, no-store"
    return prediccion_service.list_predicciones(
        current_user=current_user,
        nivel_alerta=nivel_alerta,
    )


@router.get("/summary", response_model=PrediccionesSummary)
def get_resumen_predictivo(
    response: Response,
    current_user: TokenData = Depends(require_admin),
):
    """Resumen administrativo del panel IA con estado de frescura y métricas reales."""
    response.headers["Cache-Control"] = "private, no-store"
    return prediccion_service.get_summary(current_user=current_user)


@router.post("/run", response_model=TriggerPipelineResponse)
def ejecutar_pipeline_predictivo(
    response: Response,
    current_user: TokenData = Depends(require_admin),
):
    """Bloqueado en producción (409); disponible en laboratorio para entrenamiento controlado."""
    response.headers["Cache-Control"] = "no-store"
    return prediccion_service.trigger_run()

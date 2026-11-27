"""
backend/app/modules/predicciones/service.py
Servicio administrativo de consulta de predicciones sin métricas ni proyecciones sintéticas silenciosas.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import os
from typing import Any, Dict, List, Optional

import psycopg2
from fastapi import HTTPException, status

from app.core.config import settings
from app.core.database import DatabaseUnavailableError, db_manager, sanitize_db_error
from app.core.security import TokenData
from app.ml.explainer import generate_executive_summary
from app.ml.inventory_rules import calculate_inventory_metrics
from app.ml.pipeline import run_ml_pipeline

logger = logging.getLogger(__name__)


class PrediccionService:
    def list_predicciones(
        self,
        current_user: TokenData,
        nivel_alerta: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        En modo postgres retorna únicamente predicciones reales persistidas en public.predicciones (sin fabricar datos).
        En modo memory (laboratorio explícito de desarrollo/pruebas) usa el estado en memoria o fixture sintético local.
        """
        if db_manager.is_memory_mode:
            mem_preds = db_manager._in_memory_data.get("predicciones", [])
            if mem_preds:
                if nivel_alerta is None:
                    return mem_preds
                return [p for p in mem_preds if p.get("nivel_alerta") == nivel_alerta]

            # Fixture explícito solo en APP_DB_MODE=memory
            demandas_fixture = {
                1: 6.5, 2: 4.2, 3: 2.8, 4: 1.5, 5: 3.0, 6: 8.5, 7: 4.8, 8: 6.0, 9: 3.5, 10: 4.0,
                11: 1.5, 12: 5.5, 13: 5.0, 14: 7.5, 15: 6.0, 16: 4.0, 17: 3.5, 18: 4.0, 19: 3.2,
                20: 5.0, 21: 6.5, 22: 2.5, 23: 3.0, 24: 4.5, 25: 2.0, 26: 1.2, 27: 2.8, 28: 3.5,
            }
            items: List[Dict[str, Any]] = []
            for p in db_manager._in_memory_data.get("productos", []):
                if not p.get("activo", True):
                    continue
                pid = p["id"]
                inv = calculate_inventory_metrics(p, demandas_fixture.get(pid, 2.5))
                inv["producto_nombre"] = p.get("nombre", f"Producto {pid}")
                inv["codigo_barras"] = p.get("codigo_barras", "")
                inv["resumen_ejecutivo"] = generate_executive_summary(inv)
                if nivel_alerta is None or inv["nivel_alerta"] == nivel_alerta:
                    items.append(inv)
            return items

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
                commit=False,
            ) as cur:
                cur.execute(
                    """
                    SELECT
                        pr.id, pr.producto_id, p.nombre AS producto_nombre,
                        p.codigo_barras, p.stock_actual,
                        pr.demanda_diaria_estimada, pr.dias_cobertura,
                        pr.punto_reorden, pr.cantidad_sugerida,
                        pr.nivel_alerta, pr.resumen_ejecutivo,
                        pr.fecha_prediccion::TEXT AS fecha_prediccion
                    FROM public.predicciones pr
                    JOIN public.productos p ON pr.producto_id = p.id
                    WHERE p.activo = true
                      AND (%s IS NULL OR pr.nivel_alerta = %s)
                    ORDER BY
                        CASE pr.nivel_alerta
                            WHEN 'critico' THEN 1
                            WHEN 'advertencia' THEN 2
                            ELSE 3
                        END,
                        pr.dias_cobertura ASC;
                    """,
                    (nivel_alerta, nivel_alerta),
                )
                return [dict(r) for r in cur.fetchall()]
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.error("Error consultando predicciones en PostgreSQL: %s", sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudieron consultar las predicciones de inventario.",
            ) from None

    def get_summary(self, current_user: TokenData) -> Dict[str, Any]:
        """Resumen administrativo identificando ausencia, antigüedad u origen sintético sin valores ficticios."""
        items = self.list_predicciones(current_user=current_user)
        criticos = len([i for i in items if i["nivel_alerta"] == "critico"])
        advertencias = len([i for i in items if i["nivel_alerta"] == "advertencia"])
        optimos = len([i for i in items if i["nivel_alerta"] == "optimo"])

        metadata: Dict[str, Any] = {}
        if os.path.isfile(settings.ML_METADATA_PATH):
            try:
                with open(settings.ML_METADATA_PATH, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    metadata = loaded
            except (OSError, ValueError):
                metadata = {}

        trained_at = metadata.get("trained_at")
        data_source = metadata.get("data_source")
        wape_score: Optional[float] = metadata.get("wape") if isinstance(metadata.get("wape"), (int, float)) else None
        mae_score: Optional[float] = metadata.get("mae") if isinstance(metadata.get("mae"), (int, float)) else None
        age_hours: Optional[float] = None
        estado_modelo = "sin_entrenar"

        if trained_at and isinstance(trained_at, str):
            try:
                dt = datetime.fromisoformat(trained_at.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                age_hours = round(max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0), 2)
            except ValueError:
                age_hours = None

        if data_source == "synthetic":
            estado_modelo = "datos_sinteticos"
            if settings.is_production:
                # Nunca presentar métricas de datos sintéticos como resultados comerciales productivos
                wape_score = None
                mae_score = None
        elif trained_at and wape_score is not None:
            if age_hours is not None and age_hours > settings.ML_MAX_PREDICTION_AGE_HOURS:
                estado_modelo = "desactualizado"
            else:
                estado_modelo = "disponible"

        return {
            "total_productos": len(items),
            "criticos": criticos,
            "advertencias": advertencias,
            "optimos": optimos,
            "wape_score": wape_score,
            "mae_score": mae_score,
            "ultimo_entrenamiento": trained_at,
            "estado_modelo": estado_modelo,
            "antiguedad_horas": age_hours,
            "origen_datos": data_source,
            "manual_training_enabled": settings.sync_ml_training_enabled,
            "alertas": items,
        }

    def trigger_run(self) -> Dict[str, Any]:
        """Dispara entrenamiento únicamente cuando el entorno autoriza ejecución síncrona de laboratorio."""
        if not settings.sync_ml_training_enabled:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "El entrenamiento síncrono vía HTTP está deshabilitado en producción para proteger la caja POS. "
                    "Ejecute el job batch aislado (python -m app.cli.train_ml) fuera de horario pico."
                ),
            )
        result = run_ml_pipeline()
        if result.get("status") == "insufficient_data":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Historial de ventas insuficiente en PostgreSQL para entrenar el modelo predictivo.",
            )
        return result


prediccion_service = PrediccionService()

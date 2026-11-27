"""
backend/app/ml/pipeline.py
Pipeline de Machine Learning LightGBM aislado de la ruta crítica del POS.
En producción y en modo postgres prohibe generar datos sintéticos silenciosos.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict, List, Optional

import psycopg2

from app.core.config import settings
from app.core.database import DatabaseUnavailableError, db_manager, sanitize_db_error
from app.core.metrics import ML_PREDICTIONS_GENERATED_TOTAL
from app.core.s3 import s3_service
from app.ml.explainer import generate_executive_summary
from app.ml.feature_engineering import prepare_training_features
from app.ml.inventory_rules import calculate_inventory_metrics
from app.ml.model import demand_predictor

logger = logging.getLogger(__name__)
MIN_REAL_SALES_ROWS = 20


def run_ml_pipeline(allow_synthetic: Optional[bool] = None) -> Dict[str, Any]:
    """
    Ejecuta el entrenamiento e inferencia de LightGBM:
    - En APP_DB_MODE=postgres (y siempre en producción), requiere historial real suficiente en PostgreSQL.
    - Los datos sintéticos solo se admiten cuando APP_DB_MODE=memory en development/test.
    """
    start_time = time.perf_counter()
    effective_allow_synthetic = (
        False
        if settings.is_production
        else (allow_synthetic if allow_synthetic is not None else db_manager.is_memory_mode)
    )

    sales_data: List[Dict[str, Any]] = []
    productos: List[Dict[str, Any]] = []
    data_source = "postgresql"

    if db_manager.is_memory_mode:
        productos = list(db_manager._in_memory_data["productos"])
        for v in db_manager._in_memory_data["ventas"]:
            if v.get("anulada"):
                continue
            for it in v.get("items", []):
                sales_data.append(
                    {
                        "producto_id": it["producto_id"],
                        "cantidad": it["cantidad"],
                        "created_at": str(v.get("created_at", "")).replace("T", " ").rstrip("Z"),
                    }
                )
    else:
        try:
            with db_manager.transaction(batch_job="ml_pipeline", commit=False, statement_timeout_ms=30000) as cur:
                cur.execute(
                    """
                    SELECT d.producto_id, d.cantidad, v.created_at
                    FROM public.detalle_ventas d
                    JOIN public.ventas v ON d.venta_id = v.id
                    WHERE v.anulada = false AND v.created_at >= NOW() - INTERVAL '90 days'
                    ORDER BY v.created_at ASC;
                    """
                )
                sales_data = [dict(r) for r in cur.fetchall()]

                cur.execute(
                    """
                    SELECT p.id, p.nombre, p.codigo_barras, p.stock_actual, p.stock_minimo, p.stock_seguridad,
                           COALESCE(pr.lead_time_dias, 2) AS lead_time_dias
                    FROM public.productos p
                    LEFT JOIN public.proveedores pr ON p.proveedor_id = pr.id
                    WHERE p.activo = true
                    ORDER BY p.id ASC;
                    """
                )
                productos = [dict(r) for r in cur.fetchall()]
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.error("Error leyendo historial para ML: %s", sanitize_db_error(exc))
            raise RuntimeError("No se pudo extraer el historial de ventas desde PostgreSQL.") from None

    if len(sales_data) < MIN_REAL_SALES_ROWS:
        if not effective_allow_synthetic:
            duration = round(time.perf_counter() - start_time, 3)
            logger.warning(
                "Entrenamiento omitido: historial insuficiente (%s filas < %s requeridas) y datos sintéticos deshabilitados.",
                len(sales_data),
                MIN_REAL_SALES_ROWS,
            )
            return {
                "status": "insufficient_data",
                "duration_seconds": duration,
                "model_metrics": {"status": "insufficient_data", "samples": len(sales_data)},
                "productos_analizados": 0,
                "alertas_resumen": {"criticos": 0, "advertencia": 0, "optimo": 0},
                "s3_backup_success": False,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "data_source": "none",
            }

        data_source = "synthetic"
        mock_data: List[Dict[str, Any]] = []
        base_time = time.time() - (90 * 86400)
        if not productos:
            productos = list(db_manager._in_memory_data["productos"])
        for i in range(90):
            t_struct = time.gmtime(base_time + (i * 86400))
            t_str = time.strftime("%Y-%m-%d %H:%M:%S", t_struct)
            mult = 1.4 if t_struct.tm_wday in (4, 5, 6) else 1.0
            for prod in productos:
                pid = prod["id"]
                qty = max(1, int(round((1.5 + (pid % 4) * 0.7) * mult + ((i + pid) % 3) * 0.4)))
                mock_data.append({"producto_id": pid, "cantidad": qty, "created_at": t_str})
        sales_data = mock_data

    X, y = prepare_training_features(sales_data)
    if X.empty:
        return {
            "status": "insufficient_data",
            "duration_seconds": round(time.perf_counter() - start_time, 3),
            "model_metrics": {"status": "insufficient_features"},
            "productos_analizados": 0,
            "alertas_resumen": {"criticos": 0, "advertencia": 0, "optimo": 0},
            "s3_backup_success": False,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "data_source": "none",
        }

    model_metrics = dict(demand_predictor.train(X, y))
    model_metrics["data_source"] = data_source
    try:
        with open(demand_predictor.metadata_path, "w", encoding="utf-8") as f:
            json.dump(model_metrics, f, indent=2)
    except OSError as exc:
        logger.error("No se pudo guardar metadata ML: %s", exc.__class__.__name__)
        raise

    preds = demand_predictor.predict(X)
    X_eval = X.copy()
    X_eval["pred"] = preds
    promedios_demanda = (
        X_eval.groupby("producto_id", observed=True)["pred"]
        .apply(lambda s: float(s.tail(14).mean()))
        .to_dict()
    )

    alertas_generadas: List[Dict[str, Any]] = []
    criticos_count = 0
    advertencia_count = 0
    optimo_count = 0

    for prod in productos:
        pid = prod["id"]
        demanda_est = promedios_demanda.get(pid, 0.0)
        inv_metrics = calculate_inventory_metrics(prod, demanda_est)
        inv_metrics["producto_nombre"] = prod.get("nombre", f"Producto {pid}")
        inv_metrics["codigo_barras"] = prod.get("codigo_barras", "")
        inv_metrics["resumen_ejecutivo"] = generate_executive_summary(inv_metrics)
        inv_metrics["fecha_prediccion"] = time.strftime("%Y-%m-%d")

        nivel = inv_metrics["nivel_alerta"]
        ML_PREDICTIONS_GENERATED_TOTAL.labels(nivel_alerta=nivel).inc()

        if nivel == "critico":
            criticos_count += 1
        elif nivel == "advertencia":
            advertencia_count += 1
        else:
            optimo_count += 1

        alertas_generadas.append(inv_metrics)

    if db_manager.is_memory_mode:
        db_manager._in_memory_data["predicciones"] = alertas_generadas
    else:
        try:
            with db_manager.transaction(batch_job="ml_pipeline", statement_timeout_ms=30000) as cur:
                cur.execute("DELETE FROM public.predicciones WHERE fecha_prediccion = CURRENT_DATE;")
                for a in alertas_generadas:
                    cur.execute(
                        """
                        INSERT INTO public.predicciones (
                            producto_id, fecha_prediccion, demanda_diaria_estimada, dias_cobertura,
                            punto_reorden, cantidad_sugerida, nivel_alerta, resumen_ejecutivo, created_at
                        ) VALUES (%s, CURRENT_DATE, %s, %s, %s, %s, %s, %s, NOW());
                        """,
                        (
                            a["producto_id"],
                            a["demanda_diaria_estimada"],
                            a["dias_cobertura"],
                            a["punto_reorden"],
                            a["cantidad_sugerida"],
                            a["nivel_alerta"],
                            a["resumen_ejecutivo"],
                        ),
                    )
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.error("Error persistiendo predicciones en PostgreSQL: %s", sanitize_db_error(exc))
            raise RuntimeError("Fallo al persistir predicciones en PostgreSQL.") from None

    s3_uploaded = s3_service.upload_model_artifact(demand_predictor.model_path)
    total_duration = round(time.perf_counter() - start_time, 3)

    return {
        "status": "success",
        "duration_seconds": total_duration,
        "model_metrics": model_metrics,
        "productos_analizados": len(productos),
        "alertas_resumen": {
            "criticos": criticos_count,
            "advertencia": advertencia_count,
            "optimo": optimo_count,
        },
        "s3_backup_success": s3_uploaded,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_source": data_source,
    }

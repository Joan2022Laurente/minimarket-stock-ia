"""
backend/tests/test_ml_pipeline.py
Pruebas del motor LightGBM, RBAC administrativo de predicciones y bloqueo síncrono productivo.
"""
from app.core.config import settings
from app.ml.explainer import generate_executive_summary
from app.ml.feature_engineering import prepare_training_features
from app.ml.inventory_rules import calculate_inventory_metrics
from app.ml.model import demand_predictor
from app.ml.pipeline import run_ml_pipeline


def test_feature_engineering_genera_lags():
    mock_sales = []
    for day in range(35):
        fecha = f"2026-09-{(day % 28) + 1:02d} 12:00:00"
        for pid in [1, 2]:
            mock_sales.append({"producto_id": pid, "cantidad": 2 + (day % 3), "created_at": fecha})

    X, y = prepare_training_features(mock_sales)
    assert not X.empty
    assert "lag_1" in X.columns
    assert "lag_7" in X.columns
    assert "rolling_mean_7" in X.columns
    assert "dia_semana" in X.columns
    assert len(X) == len(y)


def test_entrenamiento_lightgbm_y_wape():
    mock_sales = []
    for day in range(40):
        fecha = f"2026-09-{(day % 28) + 1:02d} 12:00:00"
        for pid in [1, 2, 3]:
            mock_sales.append({"producto_id": pid, "cantidad": 3 + (day % 2), "created_at": fecha})

    X, y = prepare_training_features(mock_sales)
    metrics = demand_predictor.train(X, y)

    assert metrics["status"] == "success"
    assert "wape" in metrics
    assert "mae" in metrics
    assert metrics["duration_seconds"] < 5.0


def test_reglas_de_inventario_reorden():
    prod = {
        "id": 1,
        "nombre": "Leche Gloria",
        "stock_actual": 8,
        "stock_minimo": 10,
        "stock_seguridad": 15,
        "lead_time_dias": 2,
    }
    res = calculate_inventory_metrics(prod, 4.0)
    assert res["punto_reorden"] == 23.0
    assert res["nivel_alerta"] == "critico"
    assert res["cantidad_sugerida"] > 0
    assert "URGENTE" in generate_executive_summary(res)


def test_rbac_predicciones_restringido_a_admin_y_bloqueo_sincrono_productivo(
    client, admin_headers, cajero_headers, monkeypatch
):
    # Cajero no puede consultar ni entrenar predicciones administrativas
    assert client.get("/api/v1/predicciones", headers=cajero_headers).status_code == 403
    assert client.get("/api/v1/predicciones/summary", headers=cajero_headers).status_code == 403
    assert client.post("/api/v1/predicciones/run", headers=cajero_headers).status_code == 403

    # En laboratorio el admin puede ejecutar y consultar
    pipeline_res = run_ml_pipeline(allow_synthetic=True)
    assert pipeline_res["status"] == "success"

    response = client.get("/api/v1/predicciones/summary", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["total_productos"] >= 28
    assert data["estado_modelo"] == "datos_sinteticos"

    # Cuando la política productiva deshabilita entrenamiento síncrono HTTP, /run devuelve 409
    monkeypatch.setattr(settings, "ML_ENABLE_SYNC_TRAINING", False)
    blocked = client.post("/api/v1/predicciones/run", headers=admin_headers)
    assert blocked.status_code == 409

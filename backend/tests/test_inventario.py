"""
backend/tests/test_inventario.py
Pruebas de semáforo de inventario y RBAC de ajustes y Kardex.
"""


def test_estado_inventario_semaforos(client, cajero_headers):
    response = client.get("/api/v1/inventario", headers=cajero_headers)
    assert response.status_code == 200
    items = response.json()
    assert len(items) > 0
    assert "estado_stock" in items[0]
    assert items[0]["estado_stock"] in ["critico", "bajo", "optimo"]
    assert "precio_costo" not in items[0]


def test_cajero_no_puede_hacer_ajuste_ni_consultar_kardex(client, cajero_headers):
    ajuste = client.post(
        "/api/v1/inventario/ajuste",
        json={
            "producto_id": 1,
            "cantidad": 10,
            "tipo": "ajuste_positivo",
            "motivo": "Intento no autorizado",
        },
        headers=cajero_headers,
    )
    assert ajuste.status_code == 403

    kardex = client.get("/api/v1/inventario/kardex", headers=cajero_headers)
    assert kardex.status_code == 403


def test_admin_puede_hacer_ajuste_stock_y_ver_kardex(client, admin_headers):
    prods = client.get("/api/v1/productos", headers=admin_headers).json()
    prod = prods[0]

    response = client.post(
        "/api/v1/inventario/ajuste",
        json={
            "producto_id": prod["id"],
            "cantidad": 5,
            "tipo": "ajuste_positivo",
            "motivo": "Ingreso por inventario físico mensual",
        },
        headers=admin_headers,
    )
    assert response.status_code == 200
    assert response.json()["success"] is True

    kardex = client.get(f"/api/v1/inventario/kardex?producto_id={prod['id']}", headers=admin_headers)
    assert kardex.status_code == 200
    assert len(kardex.json()) >= 1

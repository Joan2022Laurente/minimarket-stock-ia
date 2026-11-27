"""
backend/tests/test_ventas.py
Pruebas de integridad de ventas, aislamiento cruzado entre cajeros, precios autorizados,
SKUs repetidos, idempotencia y protección de comprobantes.
"""


def test_registrar_venta_caja_exitosa_ignora_precios_y_usuario_manipulados(
    client, cajero_headers, admin_headers
):
    prods = client.get("/api/v1/productos", headers=cajero_headers).json()
    prod = prods[0]
    precio_autorizado = float(prod["precio_venta"])

    venta_payload = {
        "metodo_pago": "efectivo",
        "monto_pagado": 50.00,
        "usuario_id": "00000000-0000-0000-0000-000000000001",  # Intento malicioso de suplantación
        "items": [
            {"producto_id": prod["id"], "cantidad": 1, "precio_unitario": 0.01},
        ],
    }
    response = client.post("/api/v1/ventas", json=venta_payload, headers=cajero_headers)
    assert response.status_code == 201
    data = response.json()
    assert data["success"] is True
    assert data["numero_ticket"].startswith("B001-")
    assert float(data["total"]) == round(precio_autorizado, 2)
    assert float(data["vuelto"]) == round(50.00 - precio_autorizado, 2)

    # Verificar que la propiedad quedó asignada al cajero autenticado del JWT, no al payload
    ticket = client.get(f"/api/v1/ventas/{data['venta_id']}", headers=admin_headers).json()
    assert ticket["usuario_id"] == "00000000-0000-0000-0000-000000000002"


def test_venta_consolida_skus_repetidos_e_idempotencia_evita_doble_descuento(
    client, cajero_headers, admin_headers
):
    prod = client.get("/api/v1/productos/2", headers=admin_headers).json()
    stock_inicial = prod["stock_actual"]
    idem_headers = {**cajero_headers, "X-Idempotency-Key": "idem-caja-sku-dup-001"}

    payload = {
        "metodo_pago": "yape_plin",
        "items": [
            {"producto_id": prod["id"], "cantidad": 1},
            {"producto_id": prod["id"], "cantidad": 2},
        ],
    }
    first = client.post("/api/v1/ventas", json=payload, headers=idem_headers)
    assert first.status_code == 201
    first_body = first.json()
    assert first_body["items_procesados"] == 1
    assert float(first_body["total"]) == round(float(prod["precio_venta"]) * 3, 2)
    assert first_body["idempotent_replay"] is False

    # Reintento con la misma clave devuelve el mismo ticket sin volver a descontar stock
    replay = client.post("/api/v1/ventas", json=payload, headers=idem_headers)
    assert replay.status_code == 201
    replay_body = replay.json()
    assert replay_body["venta_id"] == first_body["venta_id"]
    assert replay_body["numero_ticket"] == first_body["numero_ticket"]
    assert replay_body["idempotent_replay"] is True

    after_prod = client.get(f"/api/v1/productos/{prod['id']}", headers=admin_headers).json()
    assert after_prod["stock_actual"] == stock_inicial - 3

    # Reutilizar la misma clave con un carrito o método de pago diferente debe rechazarse con 409 Conflict
    conflict_cart = client.post(
        "/api/v1/ventas",
        json={"metodo_pago": "yape_plin", "items": [{"producto_id": prod["id"], "cantidad": 1}]},
        headers=idem_headers,
    )
    assert conflict_cart.status_code == 409

    conflict_method = client.post(
        "/api/v1/ventas",
        json={"metodo_pago": "tarjeta", "items": payload["items"]},
        headers=idem_headers,
    )
    assert conflict_method.status_code == 409

    unchanged_prod = client.get(f"/api/v1/productos/{prod['id']}", headers=admin_headers).json()
    assert unchanged_prod["stock_actual"] == stock_inicial - 3


def test_venta_falla_por_stock_insuficiente_incluso_con_sku_dividido(client, cajero_headers, admin_headers):
    prod = client.get("/api/v1/productos/3", headers=admin_headers).json()
    mitad = (prod["stock_actual"] // 2) + 1

    venta_excesiva = {
        "metodo_pago": "efectivo",
        "monto_pagado": 10000.00,
        "items": [
            {"producto_id": prod["id"], "cantidad": mitad},
            {"producto_id": prod["id"], "cantidad": mitad},
        ],
    }
    response = client.post("/api/v1/ventas", json=venta_excesiva, headers=cajero_headers)
    assert response.status_code == 400
    after_prod = client.get(f"/api/v1/productos/{prod['id']}", headers=admin_headers).json()
    assert after_prod["stock_actual"] == prod["stock_actual"]


def test_aislamiento_ventas_y_comprobantes_entre_dos_cajeros_y_admin(
    client, admin_headers, cajero_headers, cajero2_headers
):
    # Cajero 1 registra una venta
    v1 = client.post(
        "/api/v1/ventas",
        json={"metodo_pago": "tarjeta", "items": [{"producto_id": 6, "cantidad": 1}]},
        headers=cajero_headers,
    ).json()
    # Cajero 2 registra otra venta
    v2 = client.post(
        "/api/v1/ventas",
        json={"metodo_pago": "tarjeta", "items": [{"producto_id": 8, "cantidad": 1}]},
        headers=cajero2_headers,
    ).json()

    v1_id = v1["venta_id"]
    v2_id = v2["venta_id"]

    # Cajero 1 solo ve sus ventas; Cajero 2 solo ve las suyas; Admin ve ambas
    hist_c1 = {row["id"] for row in client.get("/api/v1/ventas?limit=50", headers=cajero_headers).json()}
    hist_c2 = {row["id"] for row in client.get("/api/v1/ventas?limit=50", headers=cajero2_headers).json()}
    hist_admin = {row["id"] for row in client.get("/api/v1/ventas?limit=50", headers=admin_headers).json()}

    assert v1_id in hist_c1 and v2_id not in hist_c1
    assert v2_id in hist_c2 and v1_id not in hist_c2
    assert {v1_id, v2_id} <= hist_admin

    # Acceso cruzado a detalle, respaldo S3 y descarga de comprobante bloqueado con 403
    assert client.get(f"/api/v1/ventas/{v2_id}", headers=cajero_headers).status_code == 403
    assert client.post(f"/api/v1/ventas/{v2_id}/comprobante-s3", headers=cajero_headers).status_code == 403
    assert client.get(f"/api/v1/ventas/{v2_id}/comprobante", headers=cajero_headers).status_code == 403

    # Propio comprobante permitido con Cache-Control: private, no-store
    s3_res = client.post(f"/api/v1/ventas/{v1_id}/comprobante-s3", headers=cajero_headers)
    assert s3_res.status_code == 200
    assert s3_res.json()["success"] is True

    receipt = client.get(f"/api/v1/ventas/{v1_id}/comprobante", headers=cajero_headers)
    assert receipt.status_code == 200
    assert "no-store" in receipt.headers.get("cache-control", "")
    assert receipt.json()["numero_ticket"] == v1["numero_ticket"]

    # Administrador puede auditar comprobantes de cualquier cajero
    assert client.get(f"/api/v1/ventas/{v2_id}/comprobante", headers=admin_headers).status_code == 200

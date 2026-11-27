"""
backend/tests/test_productos.py
Pruebas de catálogo, protección RBAC de precio_costo, CRUD administrativo y validación segura de imágenes.
"""


def test_listar_productos_oculta_precio_costo_a_cajero_y_muestra_a_admin(
    client, admin_headers, cajero_headers
):
    cajero_res = client.get("/api/v1/productos", headers=cajero_headers)
    assert cajero_res.status_code == 200
    cajero_items = cajero_res.json()
    assert len(cajero_items) > 0
    assert "precio_venta" in cajero_items[0]
    assert "precio_costo" not in cajero_items[0]

    admin_res = client.get("/api/v1/productos", headers=admin_headers)
    assert admin_res.status_code == 200
    admin_items = admin_res.json()
    assert "precio_costo" in admin_items[0]
    assert float(admin_items[0]["precio_costo"]) > 0


def test_buscar_por_codigo_barras_existente_sin_exponer_costo_a_cajero(client, cajero_headers):
    response = client.get("/api/v1/productos/barcode/7750106001018", headers=cajero_headers)
    assert response.status_code == 200
    prod = response.json()
    assert prod["codigo_barras"] == "7750106001018"
    assert "Leche" in prod["nombre"]
    assert "precio_costo" not in prod


def test_buscar_por_codigo_barras_inexistente(client, cajero_headers):
    response = client.get("/api/v1/productos/barcode/0000000000000", headers=cajero_headers)
    assert response.status_code == 404


def test_crud_completo_productos_y_imagen_privada_autorizada(client, admin_headers, cajero_headers):
    nuevo = {
        "codigo_barras": "7759999000001",
        "nombre": "Panetón D'Onofrio Caja 900g",
        "categoria_id": 4,
        "precio_costo": 18.00,
        "precio_venta": 24.50,
        "stock_actual": 15,
        "stock_minimo": 4,
        "stock_seguridad": 8,
        "activo": True,
    }
    # Cajero no puede crear producto
    assert client.post("/api/v1/productos", json=nuevo, headers=cajero_headers).status_code == 403

    # Admin crea producto
    created = client.post("/api/v1/productos", json=nuevo, headers=admin_headers)
    assert created.status_code == 201
    prod_id = created.json()["id"]

    # Cajero no puede subir imagen
    assert (
        client.post(
            f"/api/v1/productos/{prod_id}/imagen",
            files={"file": ("paneton.jpg", b"\xff\xd8\xff\xe0\x00\x10JFIF", "image/jpeg")},
            headers=cajero_headers,
        ).status_code
        == 403
    )

    # Archivo HTML disfrazado como image/jpeg es rechazado por firma binaria (magic bytes)
    spoofed = client.post(
        f"/api/v1/productos/{prod_id}/imagen",
        files={"file": ("evil.jpg", b"<html><script>alert(1)</script></html>", "image/jpeg")},
        headers=admin_headers,
    )
    assert spoofed.status_code == 400

    # Imagen JPEG válida se almacena y expone vía endpoint autorizado con no-store
    valid_jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
    img_res = client.post(
        f"/api/v1/productos/{prod_id}/imagen",
        files={"file": ("paneton.jpg", valid_jpeg, "image/jpeg")},
        headers=admin_headers,
    )
    assert img_res.status_code == 200
    body = img_res.json()
    assert body["success"] is True
    assert body["url"] == f"/api/v1/productos/{prod_id}/imagen"
    assert "/uploads/" not in body["url"]

    # Sin token no se puede descargar la imagen privada; tampoco existe exposición /uploads
    assert client.get(f"/api/v1/productos/{prod_id}/imagen").status_code == 401
    assert client.get(f"/uploads/{body['s3_key']}").status_code == 404

    # Cajero autenticado puede obtener la imagen de catálogo con cabeceras seguras
    fetched_img = client.get(f"/api/v1/productos/{prod_id}/imagen", headers=cajero_headers)
    assert fetched_img.status_code == 200
    assert fetched_img.content == valid_jpeg
    assert "no-store" in fetched_img.headers.get("cache-control", "")
    assert fetched_img.headers.get("x-content-type-options") == "nosniff"

    # Admin actualiza y desactiva producto
    updated = client.put(
        f"/api/v1/productos/{prod_id}",
        json={"precio_venta": 25.00},
        headers=admin_headers,
    )
    assert updated.status_code == 200
    assert float(updated.json()["precio_venta"]) == 25.00

    deleted = client.delete(f"/api/v1/productos/{prod_id}", headers=admin_headers)
    assert deleted.status_code == 200
    assert deleted.json()["success"] is True

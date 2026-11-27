"""
backend/app/modules/productos/service.py
Lógica de acceso a datos y CRUD completo para productos y categorías sin fallback silencioso.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import psycopg2
from fastapi import HTTPException, status

from app.core.config import settings
from app.core.database import DatabaseUnavailableError, db_manager, sanitize_db_error
from app.core.security import TokenData
from app.modules.productos.schemas import CategoriaCreate, ProductoCreate, ProductoUpdate

logger = logging.getLogger(__name__)


class ProductoService:
    @staticmethod
    def _apply_role_projection(prod: Dict[str, Any], current_user: TokenData) -> Dict[str, Any]:
        result = dict(prod)
        result.pop("imagen_key", None)
        result.pop("imagen_content_type", None)
        if current_user.rol != "administrador":
            result["precio_costo"] = None
        return result

    def _enrich_in_memory(self, prod: Dict[str, Any]) -> Dict[str, Any]:
        cat = next(
            (c for c in db_manager._in_memory_data["categorias"] if c["id"] == prod.get("categoria_id")),
            None,
        )
        prov = next(
            (pr for pr in db_manager._in_memory_data["proveedores"] if pr["id"] == prod.get("proveedor_id")),
            None,
        )
        return {
            **prod,
            "categoria_nombre": cat["nombre"] if cat else prod.get("categoria_nombre", "General"),
            "proveedor_nombre": prov["razon_social"] if prov else prod.get("proveedor_nombre"),
        }

    def list_productos(
        self,
        current_user: TokenData,
        categoria_id: Optional[int] = None,
        search: Optional[str] = None,
        solo_activos: bool = True,
    ) -> List[Dict[str, Any]]:
        if db_manager.is_memory_mode:
            res = [self._enrich_in_memory(p) for p in db_manager._in_memory_data["productos"]]
            if categoria_id:
                res = [p for p in res if p.get("categoria_id") == categoria_id]
            if search:
                s = search.lower()
                res = [p for p in res if s in p.get("nombre", "").lower() or s in p.get("codigo_barras", "")]
            if solo_activos:
                res = [p for p in res if p.get("activo", True)]
            return [self._apply_role_projection(p, current_user) for p in res]

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
                commit=False,
            ) as cur:
                search_term = f"%{search}%" if search else None
                cur.execute(
                    """
                    SELECT
                        p.id, p.codigo_barras, p.nombre, p.categoria_id, p.proveedor_id,
                        p.precio_costo, p.precio_venta, p.stock_actual, p.stock_minimo,
                        p.stock_seguridad, p.imagen_url, p.activo,
                        c.nombre AS categoria_nombre,
                        pr.razon_social AS proveedor_nombre
                    FROM public.productos p
                    LEFT JOIN public.categorias c ON p.categoria_id = c.id
                    LEFT JOIN public.proveedores pr ON p.proveedor_id = pr.id
                    WHERE (%s IS NULL OR p.categoria_id = %s)
                      AND (%s IS NULL OR (p.nombre ILIKE %s OR p.codigo_barras ILIKE %s))
                      AND (%s = false OR p.activo = true)
                    ORDER BY p.nombre ASC;
                    """,
                    (categoria_id, categoria_id, search_term, search_term, search_term, solo_activos),
                )
                return [self._apply_role_projection(dict(r), current_user) for r in cur.fetchall()]
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.error("Error listando productos: %s", sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo consultar el catálogo de productos.",
            ) from None

    def get_by_id(
        self,
        producto_id: int,
        current_user: TokenData,
        include_storage_meta: bool = False,
    ) -> Optional[Dict[str, Any]]:
        if db_manager.is_memory_mode:
            for p in db_manager._in_memory_data["productos"]:
                if p.get("id") == producto_id:
                    enriched = self._enrich_in_memory(p)
                    return enriched if include_storage_meta else self._apply_role_projection(enriched, current_user)
            return None

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
                commit=False,
            ) as cur:
                cur.execute(
                    """
                    SELECT p.id, p.codigo_barras, p.nombre, p.categoria_id, p.proveedor_id,
                           p.precio_costo, p.precio_venta, p.stock_actual, p.stock_minimo,
                           p.stock_seguridad, p.imagen_key, p.imagen_url, p.imagen_content_type,
                           p.activo,
                           c.nombre AS categoria_nombre,
                           pr.razon_social AS proveedor_nombre
                    FROM public.productos p
                    LEFT JOIN public.categorias c ON p.categoria_id = c.id
                    LEFT JOIN public.proveedores pr ON p.proveedor_id = pr.id
                    WHERE p.id = %s;
                    """,
                    (producto_id,),
                )
                row = cur.fetchone()
                if not row:
                    return None
                raw = dict(row)
                return raw if include_storage_meta else self._apply_role_projection(raw, current_user)
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.error("Error obteniendo producto %s: %s", producto_id, sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo consultar el producto solicitado.",
            ) from None

    def get_by_barcode(self, barcode: str, current_user: TokenData) -> Optional[Dict[str, Any]]:
        if db_manager.is_memory_mode:
            for p in db_manager._in_memory_data["productos"]:
                if p.get("codigo_barras") == barcode and p.get("activo", True):
                    return self._apply_role_projection(self._enrich_in_memory(p), current_user)
            return None

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
                commit=False,
            ) as cur:
                cur.execute(
                    """
                    SELECT p.id, p.codigo_barras, p.nombre, p.categoria_id, p.proveedor_id,
                           p.precio_costo, p.precio_venta, p.stock_actual, p.stock_minimo,
                           p.stock_seguridad, p.imagen_url, p.activo,
                           c.nombre AS categoria_nombre,
                           pr.razon_social AS proveedor_nombre
                    FROM public.productos p
                    LEFT JOIN public.categorias c ON p.categoria_id = c.id
                    LEFT JOIN public.proveedores pr ON p.proveedor_id = pr.id
                    WHERE p.codigo_barras = %s AND p.activo = true;
                    """,
                    (barcode,),
                )
                row = cur.fetchone()
                return self._apply_role_projection(dict(row), current_user) if row else None
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.error("Error consultando código de barras: %s", sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo buscar el producto por código de barras.",
            ) from None

    def create_producto(self, payload: ProductoCreate, current_user: TokenData) -> Dict[str, Any]:
        if payload.precio_venta < payload.precio_costo:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El precio de venta no puede ser menor al precio de costo.",
            )

        if db_manager.is_memory_mode:
            if any(p["codigo_barras"] == payload.codigo_barras.strip() for p in db_manager._in_memory_data["productos"]):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Ya existe un producto con el código '{payload.codigo_barras}'.",
                )
            next_id = max((p["id"] for p in db_manager._in_memory_data["productos"]), default=0) + 1
            new_prod = {
                "id": next_id,
                "codigo_barras": payload.codigo_barras.strip(),
                "nombre": payload.nombre.strip(),
                "categoria_id": payload.categoria_id,
                "proveedor_id": payload.proveedor_id or 1,
                "precio_costo": float(payload.precio_costo),
                "precio_venta": float(payload.precio_venta),
                "stock_actual": payload.stock_actual,
                "stock_minimo": payload.stock_minimo,
                "stock_seguridad": payload.stock_seguridad,
                "imagen_url": None,
                "imagen_key": None,
                "imagen_content_type": None,
                "lead_time_dias": 2,
                "activo": payload.activo,
            }
            db_manager._in_memory_data["productos"].append(new_prod)
            return self._apply_role_projection(self._enrich_in_memory(new_prod), current_user)

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
            ) as cur:
                cur.execute(
                    "SELECT id FROM public.productos WHERE codigo_barras = %s;",
                    (payload.codigo_barras.strip(),),
                )
                if cur.fetchone():
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Ya existe un producto con el código '{payload.codigo_barras}'.",
                    )
                cur.execute(
                    """
                    INSERT INTO public.productos (
                        codigo_barras, nombre, categoria_id, proveedor_id,
                        precio_costo, precio_venta, stock_actual, stock_minimo,
                        stock_seguridad, activo
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (
                        payload.codigo_barras.strip(),
                        payload.nombre.strip(),
                        payload.categoria_id,
                        payload.proveedor_id,
                        float(payload.precio_costo),
                        float(payload.precio_venta),
                        payload.stock_actual,
                        payload.stock_minimo,
                        payload.stock_seguridad,
                        payload.activo,
                    ),
                )
                new_id = int(cur.fetchone()["id"])
            created = self.get_by_id(new_id, current_user=current_user)
            if not created:
                raise HTTPException(status_code=500, detail="Error recuperando producto creado.")
            return created
        except (HTTPException, DatabaseUnavailableError):
            raise
        except psycopg2.IntegrityError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Datos de categoría, proveedor o precios inválidos para el producto.",
            ) from None
        except psycopg2.Error as exc:
            logger.error("Error creando producto: %s", sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo registrar el producto.",
            ) from None

    def update_producto(
        self,
        producto_id: int,
        payload: ProductoUpdate,
        current_user: TokenData,
    ) -> Optional[Dict[str, Any]]:
        updates = payload.model_dump(exclude_unset=True)
        # No permitir inyectar URLs arbitrarias desde payload JSON; las imágenes usan POST /{id}/imagen
        updates.pop("imagen_url", None)

        if not updates:
            return self.get_by_id(producto_id, current_user=current_user)

        existing = self.get_by_id(producto_id, current_user=current_user)
        if not existing:
            return None

        eff_costo = float(updates.get("precio_costo", existing.get("precio_costo") or 0))
        eff_venta = float(updates.get("precio_venta", existing.get("precio_venta") or 0))
        if eff_venta < eff_costo:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El precio de venta no puede ser menor al precio de costo.",
            )

        if db_manager.is_memory_mode:
            prod = next((p for p in db_manager._in_memory_data["productos"] if p["id"] == producto_id), None)
            if not prod:
                return None
            for k, v in updates.items():
                if k in ("precio_costo", "precio_venta") and v is not None:
                    prod[k] = float(v)
                else:
                    prod[k] = v
            return self._apply_role_projection(self._enrich_in_memory(prod), current_user)

        try:
            allowed = {
                "codigo_barras",
                "nombre",
                "categoria_id",
                "proveedor_id",
                "precio_costo",
                "precio_venta",
                "stock_minimo",
                "stock_seguridad",
                "activo",
            }
            fields = [
                (k, float(v) if k in ("precio_costo", "precio_venta") and v is not None else v)
                for k, v in updates.items()
                if k in allowed
            ]
            if fields:
                set_clause = ", ".join(f"{k} = %s" for k, _ in fields) + ", updated_at = now()"
                values = [v for _, v in fields] + [producto_id]
                with db_manager.transaction(
                    user_id=current_user.user_id,
                    user_role=current_user.rol,
                ) as cur:
                    cur.execute(
                        f"UPDATE public.productos SET {set_clause} WHERE id = %s RETURNING id;",
                        tuple(values),
                    )
                    if not cur.fetchone():
                        return None
            return self.get_by_id(producto_id, current_user=current_user)
        except (HTTPException, DatabaseUnavailableError):
            raise
        except psycopg2.IntegrityError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Conflicto de código de barras o restricción de precios inválida.",
            ) from None
        except psycopg2.Error as exc:
            logger.error("Error actualizando producto %s: %s", producto_id, sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo actualizar el producto.",
            ) from None

    def save_product_image_ref(
        self,
        producto_id: int,
        imagen_key: str,
        content_type: str,
        current_user: TokenData,
    ) -> str:
        """Registra la clave privada del objeto y expone únicamente la ruta controlada de la API."""
        api_image_url = f"{settings.API_V1_STR}/productos/{producto_id}/imagen"

        if db_manager.is_memory_mode:
            prod = next((p for p in db_manager._in_memory_data["productos"] if p["id"] == producto_id), None)
            if not prod:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Producto no encontrado.")
            prod["imagen_key"] = imagen_key
            prod["imagen_content_type"] = content_type
            prod["imagen_url"] = api_image_url
            return api_image_url

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
            ) as cur:
                cur.execute(
                    """
                    UPDATE public.productos
                    SET imagen_key = %s,
                        imagen_content_type = %s,
                        imagen_url = %s,
                        updated_at = now()
                    WHERE id = %s
                    RETURNING id;
                    """,
                    (imagen_key, content_type, api_image_url, producto_id),
                )
                if not cur.fetchone():
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Producto no encontrado.")
            return api_image_url
        except (HTTPException, DatabaseUnavailableError):
            raise
        except psycopg2.Error as exc:
            logger.error("Error guardando referencia de imagen %s: %s", producto_id, sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo asociar la imagen al producto.",
            ) from None

    def delete_producto(self, producto_id: int, current_user: TokenData) -> bool:
        if db_manager.is_memory_mode:
            prod = next((p for p in db_manager._in_memory_data["productos"] if p["id"] == producto_id), None)
            if not prod:
                return False
            prod["activo"] = False
            return True

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
            ) as cur:
                cur.execute(
                    "UPDATE public.productos SET activo = false, updated_at = now() WHERE id = %s RETURNING id;",
                    (producto_id,),
                )
                return cur.fetchone() is not None
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.error("Error desactivando producto %s: %s", producto_id, sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo desactivar el producto.",
            ) from None

    def list_categorias(self, current_user: TokenData) -> List[Dict[str, Any]]:
        if db_manager.is_memory_mode:
            return [c for c in db_manager._in_memory_data["categorias"] if c.get("activo", True)]

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
                commit=False,
            ) as cur:
                cur.execute(
                    "SELECT id, nombre, descripcion, icono, activo FROM public.categorias WHERE activo = true ORDER BY id ASC;"
                )
                return [dict(r) for r in cur.fetchall()]
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.error("Error listando categorías: %s", sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudieron consultar las categorías.",
            ) from None

    def create_categoria(self, payload: CategoriaCreate, current_user: TokenData) -> Dict[str, Any]:
        if db_manager.is_memory_mode:
            next_id = max((c["id"] for c in db_manager._in_memory_data["categorias"]), default=0) + 1
            cat = {
                "id": next_id,
                "nombre": payload.nombre.strip(),
                "descripcion": payload.descripcion,
                "icono": payload.icono or "Package",
                "activo": True,
            }
            db_manager._in_memory_data["categorias"].append(cat)
            return cat

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
            ) as cur:
                cur.execute(
                    """
                    INSERT INTO public.categorias (nombre, descripcion, icono, activo)
                    VALUES (%s, %s, %s, true)
                    RETURNING id, nombre, descripcion, icono, activo;
                    """,
                    (payload.nombre.strip(), payload.descripcion, payload.icono or "Package"),
                )
                return dict(cur.fetchone())
        except DatabaseUnavailableError:
            raise
        except psycopg2.IntegrityError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ya existe una categoría con ese nombre.",
            ) from None
        except psycopg2.Error as exc:
            logger.error("Error creando categoría: %s", sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo registrar la categoría.",
            ) from None


producto_service = ProductoService()

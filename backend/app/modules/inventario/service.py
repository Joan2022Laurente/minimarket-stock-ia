"""
backend/app/modules/inventario/service.py
Lógica de auditoría de inventario, semáforos de stock y ajustes de kardex sin fallback silencioso.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

import psycopg2
from fastapi import HTTPException, status

from app.core.database import DatabaseUnavailableError, db_manager, sanitize_db_error
from app.core.security import TokenData
from app.modules.inventario.schemas import AjusteStockCreate

logger = logging.getLogger(__name__)


class InventarioService:
    def list_stock_status(self, current_user: TokenData) -> List[Dict[str, Any]]:
        """Lista productos con clasificación de semáforo de inventario."""
        if db_manager.is_memory_mode:
            res: List[Dict[str, Any]] = []
            for p in db_manager._in_memory_data["productos"]:
                if not p.get("activo", True):
                    continue
                stock = p.get("stock_actual", 0)
                s_min = p.get("stock_minimo", 5)
                s_seg = p.get("stock_seguridad", 10)
                estado = "critico" if stock <= s_min else ("bajo" if stock <= s_seg else "optimo")
                cat = next(
                    (c for c in db_manager._in_memory_data["categorias"] if c["id"] == p.get("categoria_id")),
                    None,
                )
                res.append(
                    {
                        "id": p["id"],
                        "codigo_barras": p["codigo_barras"],
                        "nombre": p["nombre"],
                        "categoria_id": p["categoria_id"],
                        "categoria_nombre": cat["nombre"] if cat else "Abarrotes",
                        "stock_actual": stock,
                        "stock_minimo": s_min,
                        "stock_seguridad": s_seg,
                        "estado_stock": estado,
                    }
                )
            return res

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
                commit=False,
            ) as cur:
                cur.execute(
                    """
                    SELECT
                        p.id, p.codigo_barras, p.nombre, p.categoria_id,
                        c.nombre AS categoria_nombre,
                        p.stock_actual, p.stock_minimo, p.stock_seguridad,
                        CASE
                            WHEN p.stock_actual <= p.stock_minimo THEN 'critico'
                            WHEN p.stock_actual <= p.stock_seguridad THEN 'bajo'
                            ELSE 'optimo'
                        END AS estado_stock
                    FROM public.productos p
                    LEFT JOIN public.categorias c ON p.categoria_id = c.id
                    WHERE p.activo = true
                    ORDER BY p.stock_actual ASC;
                    """
                )
                return [dict(r) for r in cur.fetchall()]
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.error("Error consultando estado de inventario: %s", sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo consultar el estado de inventario.",
            ) from None

    def ajustar_stock(self, ajuste_in: AjusteStockCreate, current_user: TokenData) -> Dict[str, Any]:
        """Ajusta manualmente el stock y registra el movimiento en el Kardex (solo administrador)."""
        if ajuste_in.cantidad == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La cantidad de ajuste debe ser distinta de cero.",
            )

        if db_manager.is_memory_mode:
            prod = next(
                (p for p in db_manager._in_memory_data["productos"] if p["id"] == ajuste_in.producto_id),
                None,
            )
            if not prod:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Producto no encontrado")
            stock_previo = prod["stock_actual"]
            nuevo_stock = stock_previo + ajuste_in.cantidad
            if nuevo_stock < 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"El ajuste dejaría el stock en negativo ({nuevo_stock}). Operación cancelada.",
                )
            prod["stock_actual"] = nuevo_stock
            db_manager._in_memory_data["movimientos_inventario"].append(
                {
                    "id": len(db_manager._in_memory_data["movimientos_inventario"]) + 1,
                    "producto_id": ajuste_in.producto_id,
                    "producto_nombre": prod["nombre"],
                    "tipo": ajuste_in.tipo,
                    "cantidad": ajuste_in.cantidad,
                    "stock_previo": stock_previo,
                    "stock_posterior": nuevo_stock,
                    "motivo": ajuste_in.motivo,
                    "usuario_id": current_user.user_id,
                    "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
            )
            return {
                "success": True,
                "producto_id": ajuste_in.producto_id,
                "stock_previo": stock_previo,
                "nuevo_stock": nuevo_stock,
                "motivo": ajuste_in.motivo,
            }

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
            ) as cur:
                cur.execute(
                    "SELECT id, nombre, stock_actual FROM public.productos WHERE id = %s FOR UPDATE;",
                    (ajuste_in.producto_id,),
                )
                prod = cur.fetchone()
                if not prod:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Producto no encontrado")

                stock_previo = prod["stock_actual"]
                nuevo_stock = stock_previo + ajuste_in.cantidad
                if nuevo_stock < 0:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"El ajuste dejaría el stock en negativo ({nuevo_stock}). Operación cancelada.",
                    )

                cur.execute(
                    "UPDATE public.productos SET stock_actual = %s, updated_at = now() WHERE id = %s;",
                    (nuevo_stock, ajuste_in.producto_id),
                )
                cur.execute(
                    """
                    INSERT INTO public.movimientos_inventario (
                        producto_id, tipo, cantidad, stock_previo, stock_posterior, motivo, usuario_id, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, now())
                    RETURNING id;
                    """,
                    (
                        ajuste_in.producto_id,
                        ajuste_in.tipo,
                        ajuste_in.cantidad,
                        stock_previo,
                        nuevo_stock,
                        ajuste_in.motivo,
                        current_user.user_id,
                    ),
                )
            return {
                "success": True,
                "producto_id": ajuste_in.producto_id,
                "stock_previo": stock_previo,
                "nuevo_stock": nuevo_stock,
                "motivo": ajuste_in.motivo,
            }
        except (HTTPException, DatabaseUnavailableError):
            raise
        except psycopg2.Error as exc:
            logger.error("Error ajustando stock: %s", sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo completar el ajuste de stock.",
            ) from None

    def list_kardex(
        self,
        current_user: TokenData,
        producto_id: Optional[int] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Historial administrativo de movimientos de inventario."""
        if db_manager.is_memory_mode:
            movs = list(reversed(db_manager._in_memory_data["movimientos_inventario"]))
            if producto_id is not None:
                movs = [m for m in movs if m.get("producto_id") == producto_id]
            return movs[:limit]

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
                commit=False,
            ) as cur:
                cur.execute(
                    """
                    SELECT m.id, m.producto_id, p.nombre AS producto_nombre,
                           m.tipo, m.cantidad, m.stock_previo, m.stock_posterior,
                           m.motivo, m.created_at
                    FROM public.movimientos_inventario m
                    JOIN public.productos p ON m.producto_id = p.id
                    WHERE (%s IS NULL OR m.producto_id = %s)
                    ORDER BY m.created_at DESC
                    LIMIT %s;
                    """,
                    (producto_id, producto_id, limit),
                )
                return [dict(r) for r in cur.fetchall()]
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.error("Error consultando Kardex: %s", sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo consultar el historial Kardex.",
            ) from None


inventario_service = InventarioService()

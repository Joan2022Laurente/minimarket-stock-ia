"""
backend/app/modules/ventas/service.py
Servicio transaccional de ventas: invoca public.registrar_venta() con identidad autenticada,
idempotencia durable, aislamiento de tickets por cajero y métricas confirmadas post-commit.
"""
from __future__ import annotations

from collections import OrderedDict
from decimal import Decimal
import json
import logging
import threading
import time
from typing import Any, Dict, List, Optional

import psycopg2
from fastapi import HTTPException, status

from app.core.database import DatabaseUnavailableError, db_manager, sanitize_db_error
from app.core.metrics import SALES_REGISTERED_TOTAL, SALES_REVENUE_SOLES_TOTAL
from app.core.security import TokenData
from app.modules.ventas.schemas import VentaCreate

logger = logging.getLogger(__name__)
_MEMORY_SALE_LOCK = threading.Lock()


class VentaService:
    def procesar_venta(
        self,
        venta_in: VentaCreate,
        current_user: TokenData,
        header_idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Ejecuta la transacción atómica de caja extrayendo la identidad exclusivamente del JWT validado."""
        idem_key = (header_idempotency_key or venta_in.idempotency_key or "").strip() or None
        if idem_key and (len(idem_key) < 8 or len(idem_key) > 64):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La clave de idempotencia debe tener entre 8 y 64 caracteres.",
            )

        if db_manager.is_memory_mode:
            return self._procesar_venta_memory(
                venta_in=venta_in,
                current_user=current_user,
                idempotency_key=idem_key,
            )

        items_payload = json.dumps(
            [{"producto_id": item.producto_id, "cantidad": item.cantidad} for item in venta_in.items]
        )

        result: Optional[Dict[str, Any]] = None
        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
                idempotency_key=idem_key,
            ) as cur:
                cur.execute(
                    """
                    SELECT public.registrar_venta(
                        'AUTO', %s::uuid, %s, %s, %s, %s::jsonb
                    ) AS resultado;
                    """,
                    (
                        current_user.user_id,
                        current_user.nombre,
                        venta_in.metodo_pago,
                        float(venta_in.monto_pagado) if venta_in.monto_pagado is not None else None,
                        items_payload,
                    ),
                )
                row = cur.fetchone()
                result = dict(row["resultado"]) if row and row.get("resultado") else None
                if not result:
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="La transacción de venta no devolvió confirmación.",
                    )
        except (HTTPException, DatabaseUnavailableError):
            raise
        except psycopg2.Error as exc:
            err_msg = sanitize_db_error(exc)
            for domain_code in (
                "ERR_STOCK_INSUFICIENTE",
                "ERR_MONTO_INSUFICIENTE",
                "ERR_CARRITO_VACIO",
                "ERR_METODO_PAGO_INVALIDO",
                "ERR_CANTIDAD_INVALIDA",
                "ERR_PRODUCTO_INVALIDO",
                "ERR_PRODUCTO_INACTIVO",
                "ERR_IDEMPOTENCY_KEY_INVALIDA",
            ):
                if domain_code in err_msg:
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=err_msg) from None
            if "ERR_IDEMPOTENCY_CONFLICT" in err_msg:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=err_msg) from None
            if "ERR_PRODUCTO_NO_ENCONTRADO" in err_msg:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=err_msg) from None
            if "ERR_USUARIO_NO_AUTORIZADO" in err_msg or "ERR_CONTEXTO_IDENTIDAD" in err_msg:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Usuario no autorizado para registrar ventas.",
                ) from None
            logger.error("Error transaccional en registrar_venta: %s", err_msg)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo completar la transacción de venta.",
            ) from None

        # Contadores Prometheus actualizados únicamente tras confirmar COMMIT y fuera de replays idempotentes
        if not result.get("idempotent_replay", False):
            total_venta = float(result.get("total", 0))
            SALES_REGISTERED_TOTAL.labels(metodo_pago=venta_in.metodo_pago).inc()
            SALES_REVENUE_SOLES_TOTAL.inc(total_venta)

        return result

    def _procesar_venta_memory(
        self,
        venta_in: VentaCreate,
        current_user: TokenData,
        idempotency_key: Optional[str],
    ) -> Dict[str, Any]:
        with _MEMORY_SALE_LOCK:
            # Consolidar SKUs repetidos en orden determinístico por producto_id
            grouped: "OrderedDict[int, int]" = OrderedDict()
            for it in sorted(venta_in.items, key=lambda x: x.producto_id):
                grouped[it.producto_id] = grouped.get(it.producto_id, 0) + it.cantidad

            if idempotency_key:
                existing = next(
                    (
                        v
                        for v in db_manager._in_memory_data["ventas"]
                        if v.get("usuario_id") == current_user.user_id
                        and v.get("idempotency_key") == idempotency_key
                    ),
                    None,
                )
                if existing:
                    existing_items = [
                        (d["producto_id"], d["cantidad"])
                        for d in sorted(
                            existing.get("items", []),
                            key=lambda d: d["producto_id"],
                        )
                    ]
                    efectivo_mismatch = (
                        venta_in.metodo_pago == "efectivo"
                        and (
                            venta_in.monto_pagado is None
                            or round(float(venta_in.monto_pagado), 2) != round(float(existing.get("monto_pagado", 0)), 2)
                        )
                    )
                    if (
                        existing.get("metodo_pago") != venta_in.metodo_pago
                        or existing_items != list(grouped.items())
                        or efectivo_mismatch
                    ):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="ERR_IDEMPOTENCY_CONFLICT: La clave de idempotencia ya fue utilizada con un carrito o pago diferente.",
                        )
                    return {**existing, "idempotent_replay": True}

            total = Decimal("0")
            sale_items: List[Dict[str, Any]] = []
            pending_updates = []

            for pid, qty in grouped.items():
                prod = next((p for p in db_manager._in_memory_data["productos"] if p["id"] == pid), None)
                if not prod:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"ERR_PRODUCTO_NO_ENCONTRADO: Producto {pid} no encontrado.",
                    )
                if not prod.get("activo", True):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"ERR_PRODUCTO_INACTIVO: Producto {prod['nombre']} inactivo.",
                    )
                if prod["stock_actual"] < qty:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"ERR_STOCK_INSUFICIENTE: Stock insuficiente para {prod['nombre']}.",
                    )
                precio_unit = Decimal(str(prod["precio_venta"]))
                line_sub = round(precio_unit * qty, 2)
                pending_updates.append((prod, qty))
                sale_items.append(
                    {
                        "producto_id": prod["id"],
                        "producto_nombre": prod["nombre"],
                        "cantidad": qty,
                        "precio_unitario": precio_unit,
                        "subtotal": line_sub,
                    }
                )
                total += line_sub

            if venta_in.metodo_pago == "efectivo":
                if venta_in.monto_pagado is None or venta_in.monto_pagado < total:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="ERR_MONTO_INSUFICIENTE: El monto pagado es menor al total.",
                    )
                monto_pagado = round(Decimal(str(venta_in.monto_pagado)), 2)
                vuelto = round(monto_pagado - total, 2)
            else:
                monto_pagado = total
                vuelto = Decimal("0.00")

            now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ")
            venta_id = len(db_manager._in_memory_data["ventas"]) + 1
            ticket_number = f"B001-{venta_id:08d}"

            for prod, cant in pending_updates:
                prev_stock = prod["stock_actual"]
                prod["stock_actual"] -= cant
                db_manager._in_memory_data["movimientos_inventario"].append(
                    {
                        "id": len(db_manager._in_memory_data["movimientos_inventario"]) + 1,
                        "producto_id": prod["id"],
                        "producto_nombre": prod["nombre"],
                        "tipo": "venta",
                        "cantidad": -cant,
                        "stock_previo": prev_stock,
                        "stock_posterior": prod["stock_actual"],
                        "motivo": f"Venta en caja ticket {ticket_number}",
                        "referencia_id": venta_id,
                        "usuario_id": current_user.user_id,
                        "created_at": now_iso,
                    }
                )

            subtotal = round(total / Decimal("1.18"), 2)
            igv = total - subtotal

            res = {
                "success": True,
                "id": venta_id,
                "venta_id": venta_id,
                "numero_ticket": ticket_number,
                "usuario_id": current_user.user_id,
                "cajero_nombre": current_user.nombre,
                "metodo_pago": venta_in.metodo_pago,
                "subtotal": subtotal,
                "igv": igv,
                "total": total,
                "monto_pagado": monto_pagado,
                "vuelto": vuelto,
                "items_procesados": len(grouped),
                "items": sale_items,
                "anulada": False,
                "idempotency_key": idempotency_key,
                "comprobante_key": None,
                "created_at": now_iso,
                "idempotent_replay": False,
            }
            db_manager._in_memory_data["ventas"].append(res)

        SALES_REGISTERED_TOTAL.labels(metodo_pago=venta_in.metodo_pago).inc()
        SALES_REVENUE_SOLES_TOTAL.inc(float(total))
        return res

    def list_ventas(
        self,
        current_user: TokenData,
        limit: int = 50,
        offset: int = 0,
        fecha_inicio: Optional[str] = None,
        fecha_fin: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Historial de ventas: el administrador ve toda la tienda; cada cajero solo sus propias ventas."""
        is_admin = current_user.rol == "administrador"

        if db_manager.is_memory_mode:
            ventas = list(reversed(db_manager._in_memory_data["ventas"]))
            if not is_admin:
                ventas = [v for v in ventas if str(v.get("usuario_id")) == current_user.user_id]
            if fecha_inicio:
                ventas = [v for v in ventas if str(v.get("created_at", ""))[:10] >= fecha_inicio]
            if fecha_fin:
                ventas = [v for v in ventas if str(v.get("created_at", ""))[:10] <= fecha_fin]
            return ventas[offset : offset + limit]

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
                commit=False,
            ) as cur:
                owner_filter = None if is_admin else current_user.user_id
                cur.execute(
                    """
                    SELECT id, numero_ticket, cajero_nombre, total, metodo_pago, created_at, anulada
                    FROM public.ventas
                    WHERE (%s::uuid IS NULL OR usuario_id = %s::uuid)
                      AND (%s IS NULL OR DATE(created_at) >= %s::date)
                      AND (%s IS NULL OR DATE(created_at) <= %s::date)
                    ORDER BY created_at DESC
                    LIMIT %s OFFSET %s;
                    """,
                    (
                        owner_filter,
                        owner_filter,
                        fecha_inicio,
                        fecha_inicio,
                        fecha_fin,
                        fecha_fin,
                        limit,
                        offset,
                    ),
                )
                return [dict(r) for r in cur.fetchall()]
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.error("Error listando ventas: %s", sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo consultar el historial de ventas.",
            ) from None

    def get_ticket_detail(
        self,
        venta_id: int,
        current_user: TokenData,
        include_storage_meta: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Obtiene el detalle de un ticket validando propiedad estricta por cajero (403 ante acceso cruzado)."""
        is_admin = current_user.rol == "administrador"

        if db_manager.is_memory_mode:
            venta = next(
                (
                    v
                    for v in db_manager._in_memory_data["ventas"]
                    if v.get("id") == venta_id or v.get("venta_id") == venta_id
                ),
                None,
            )
            if not venta:
                return None
            if not is_admin and str(venta.get("usuario_id")) != current_user.user_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="No tiene autorización para acceder a ventas o comprobantes de otro cajero.",
                )
            result = dict(venta)
            if not include_storage_meta:
                result.pop("comprobante_key", None)
                result.pop("idempotency_key", None)
            return result

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
                commit=False,
            ) as cur:
                cur.execute("SELECT app_auth.get_venta_owner(%s) AS owner_id;", (venta_id,))
                owner_row = cur.fetchone()
                owner_id = str(owner_row["owner_id"]) if owner_row and owner_row.get("owner_id") else None

                if owner_id and not is_admin and owner_id != current_user.user_id:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="No tiene autorización para acceder a ventas o comprobantes de otro cajero.",
                    )

                cur.execute(
                    """
                    SELECT id, numero_ticket, usuario_id::text AS usuario_id, cajero_nombre,
                           subtotal, igv, total, metodo_pago, monto_pagado, vuelto,
                           anulada, comprobante_key, created_at
                    FROM public.ventas
                    WHERE id = %s;
                    """,
                    (venta_id,),
                )
                venta = cur.fetchone()
                if not venta:
                    return None

                v_dict = dict(venta)
                if not include_storage_meta:
                    v_dict.pop("comprobante_key", None)

                cur.execute(
                    """
                    SELECT d.producto_id, p.nombre AS producto_nombre, d.cantidad, d.precio_unitario, d.subtotal
                    FROM public.detalle_ventas d
                    JOIN public.productos p ON d.producto_id = p.id
                    WHERE d.venta_id = %s
                    ORDER BY d.id ASC;
                    """,
                    (venta_id,),
                )
                v_dict["items"] = [dict(r) for r in cur.fetchall()]
                return v_dict
        except (HTTPException, DatabaseUnavailableError):
            raise
        except psycopg2.Error as exc:
            logger.error("Error consultando detalle de venta %s: %s", venta_id, sanitize_db_error(exc))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No se pudo obtener el detalle del comprobante.",
            ) from None

    def save_comprobante_key(self, venta_id: int, s3_key: str, current_user: TokenData) -> None:
        if db_manager.is_memory_mode:
            for v in db_manager._in_memory_data["ventas"]:
                if v.get("id") == venta_id or v.get("venta_id") == venta_id:
                    v["comprobante_key"] = s3_key
                    return
            return

        try:
            with db_manager.transaction(
                user_id=current_user.user_id,
                user_role=current_user.rol,
            ) as cur:
                cur.execute(
                    "UPDATE public.ventas SET comprobante_key = %s WHERE id = %s;",
                    (s3_key, venta_id),
                )
        except DatabaseUnavailableError:
            raise
        except psycopg2.Error as exc:
            logger.warning("No se pudo actualizar comprobante_key en venta %s: %s", venta_id, sanitize_db_error(exc))


venta_service = VentaService()

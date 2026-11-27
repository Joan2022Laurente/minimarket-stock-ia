"""
backend/app/modules/ventas/router.py
Endpoints REST para ventas en caja (POS), historial aislado por rol y comprobantes privados autorizados.
"""
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status

from app.core.s3 import s3_service
from app.core.security import TokenData, require_cajero
from app.modules.ventas.schemas import (
    VentaCreate,
    VentaListItem,
    VentaResponse,
    VentaTicketDetail,
)
from app.modules.ventas.service import venta_service

router = APIRouter(prefix="/ventas", tags=["Ventas"])


@router.post("", response_model=VentaResponse, status_code=status.HTTP_201_CREATED)
def registrar_venta_endpoint(
    venta_in: VentaCreate,
    response: Response,
    x_idempotency_key: Optional[str] = Header(default=None, alias="X-Idempotency-Key"),
    current_user: TokenData = Depends(require_cajero),
):
    """
    Ruta crítica del punto de venta (POS).
    Depende exclusivamente de PostgreSQL; jamás invoca S3 ni LightGBM.
    """
    response.headers["Cache-Control"] = "no-store"
    return venta_service.procesar_venta(
        venta_in=venta_in,
        current_user=current_user,
        header_idempotency_key=x_idempotency_key,
    )


@router.get("", response_model=List[VentaListItem])
def get_historial_ventas(
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    fecha_inicio: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="Fecha inicial YYYY-MM-DD"),
    fecha_fin: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="Fecha final YYYY-MM-DD"),
    current_user: TokenData = Depends(require_cajero),
):
    """Historial de ventas: todas para administrador, solo propias para cada cajero."""
    response.headers["Cache-Control"] = "private, no-store"
    return venta_service.list_ventas(
        current_user=current_user,
        limit=limit,
        offset=offset,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
    )


@router.get("/{venta_id}", response_model=VentaTicketDetail)
def get_ticket_por_id(
    venta_id: int,
    response: Response,
    current_user: TokenData = Depends(require_cajero),
):
    """Detalle completo del ticket validando propiedad del cajero."""
    response.headers["Cache-Control"] = "private, no-store"
    ticket = venta_service.get_ticket_detail(venta_id, current_user=current_user)
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ticket de venta ID {venta_id} no encontrado.",
        )
    return ticket


@router.post("/{venta_id}/comprobante-s3")
def respaldar_comprobante_s3(
    venta_id: int,
    response: Response,
    current_user: TokenData = Depends(require_cajero),
):
    """Genera y almacena el comprobante electrónico privado verificando propiedad del ticket."""
    response.headers["Cache-Control"] = "private, no-store"
    ticket = venta_service.get_ticket_detail(venta_id, current_user=current_user)
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ticket de venta ID {venta_id} no encontrado.",
        )
    res = s3_service.upload_sale_receipt(
        venta_id=venta_id,
        numero_ticket=str(ticket["numero_ticket"]),
        ticket_payload=ticket,
    )
    venta_service.save_comprobante_key(venta_id=venta_id, s3_key=res["s3_key"], current_user=current_user)
    return {
        "success": True,
        "storage": res["storage"],
        "s3_key": res["s3_key"],
        "venta_id": venta_id,
        "numero_ticket": ticket["numero_ticket"],
    }


@router.get("/{venta_id}/comprobante")
def obtener_comprobante_autorizado(
    venta_id: int,
    current_user: TokenData = Depends(require_cajero),
) -> Response:
    """Descarga autorizada de comprobante privado con Cache-Control: private, no-store."""
    ticket = venta_service.get_ticket_detail(
        venta_id,
        current_user=current_user,
        include_storage_meta=True,
    )
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ticket de venta ID {venta_id} no encontrado.",
        )

    s3_key = ticket.get("comprobante_key")
    payload_bytes: Optional[bytes] = None
    if s3_key:
        try:
            payload_bytes, _ = s3_service.get_object_bytes(str(s3_key))
        except FileNotFoundError:
            payload_bytes = None

    if payload_bytes is None:
        sanitized_ticket = {k: v for k, v in ticket.items() if k not in {"comprobante_key", "idempotency_key"}}
        payload_bytes = json.dumps(sanitized_ticket, default=str, ensure_ascii=False, indent=2).encode("utf-8")

    safe_name = str(ticket.get("numero_ticket", f"venta-{venta_id}")).replace("/", "-")
    return Response(
        content=payload_bytes,
        media_type="application/json",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'inline; filename="comprobante-{safe_name}.json"',
        },
    )

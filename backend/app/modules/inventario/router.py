"""
backend/app/modules/inventario/router.py
Endpoints REST para monitoreo de stock en tiempo real y kardex con RBAC efectivo.
"""
from typing import List, Optional
from fastapi import APIRouter, Depends, Query

from app.core.security import TokenData, require_admin, require_cajero
from app.modules.inventario.schemas import (
    AjusteStockCreate,
    InventarioItem,
    MovimientoKardexItem,
)
from app.modules.inventario.service import inventario_service

router = APIRouter(prefix="/inventario", tags=["Inventario"])


@router.get("", response_model=List[InventarioItem])
def get_estado_inventario(current_user: TokenData = Depends(require_cajero)):
    """Retorna el estado de stock clasificado por semáforo (sin exponer precios de costo)."""
    return inventario_service.list_stock_status(current_user=current_user)


@router.post("/ajuste")
def realizar_ajuste_stock(
    ajuste_in: AjusteStockCreate,
    current_user: TokenData = Depends(require_admin),
):
    """Permite exclusivamente al administrador realizar ajustes de inventario."""
    return inventario_service.ajustar_stock(ajuste_in, current_user=current_user)


@router.get("/kardex", response_model=List[MovimientoKardexItem])
def get_historial_kardex(
    producto_id: Optional[int] = Query(None, description="Filtrar por ID de producto"),
    limit: int = Query(100, ge=1, le=500),
    current_user: TokenData = Depends(require_admin),
):
    """Auditoría administrativa de todos los movimientos de stock del minimarket."""
    return inventario_service.list_kardex(
        current_user=current_user,
        producto_id=producto_id,
        limit=limit,
    )

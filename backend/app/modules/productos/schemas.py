"""
backend/app/modules/productos/schemas.py
Esquemas Pydantic para catálogo de productos y categorías con protección de precio_costo por rol.
"""
from decimal import Decimal
from typing import Any, Dict, Optional
from pydantic import BaseModel, ConfigDict, Field, model_serializer


class CategoriaCreate(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=80)
    descripcion: Optional[str] = None
    icono: Optional[str] = "Package"


class CategoriaResponse(BaseModel):
    id: int
    nombre: str
    descripcion: Optional[str] = None
    icono: Optional[str] = None
    activo: bool = True


class ProductoBase(BaseModel):
    codigo_barras: str = Field(..., min_length=1, max_length=50)
    nombre: str = Field(..., min_length=2, max_length=150)
    categoria_id: int
    proveedor_id: Optional[int] = None
    precio_costo: Decimal = Field(..., ge=0)
    precio_venta: Decimal = Field(..., ge=0)
    stock_actual: int = Field(default=0, ge=0)
    stock_minimo: int = Field(default=5, ge=0)
    stock_seguridad: int = Field(default=10, ge=0)
    imagen_url: Optional[str] = None
    activo: bool = True


class ProductoCreate(ProductoBase):
    pass


class ProductoUpdate(BaseModel):
    codigo_barras: Optional[str] = None
    nombre: Optional[str] = None
    categoria_id: Optional[int] = None
    proveedor_id: Optional[int] = None
    precio_costo: Optional[Decimal] = Field(default=None, ge=0)
    precio_venta: Optional[Decimal] = Field(default=None, ge=0)
    stock_minimo: Optional[int] = Field(default=None, ge=0)
    stock_seguridad: Optional[int] = Field(default=None, ge=0)
    imagen_url: Optional[str] = None
    activo: Optional[bool] = None


class ProductoResponse(BaseModel):
    id: int
    codigo_barras: str
    nombre: str
    categoria_id: int
    proveedor_id: Optional[int] = None
    precio_costo: Optional[Decimal] = None
    precio_venta: Decimal
    stock_actual: int
    stock_minimo: int
    stock_seguridad: int
    imagen_url: Optional[str] = None
    activo: bool = True
    categoria_nombre: Optional[str] = None
    proveedor_nombre: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

    @model_serializer(mode="wrap")
    def _serialize(self, handler) -> Dict[str, Any]:
        data: Dict[str, Any] = handler(self)
        if self.precio_costo is None:
            data.pop("precio_costo", None)
        return data

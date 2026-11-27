"""
backend/app/modules/productos/router.py
Endpoints REST para CRUD de catálogo, protección RBAC de precios de costo e imágenes privadas.
"""
from typing import List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status

from app.core.s3 import MAX_IMAGE_BYTES, s3_service
from app.core.security import TokenData, require_admin, require_cajero
from app.modules.productos.schemas import (
    CategoriaCreate,
    CategoriaResponse,
    ProductoCreate,
    ProductoResponse,
    ProductoUpdate,
)
from app.modules.productos.service import producto_service

router = APIRouter(prefix="/productos", tags=["Productos"])
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


@router.get("", response_model=List[ProductoResponse])
def get_productos(
    response: Response,
    categoria_id: Optional[int] = Query(None, description="Filtrar por ID de categoría"),
    search: Optional[str] = Query(None, description="Buscar por nombre o código de barras"),
    current_user: TokenData = Depends(require_cajero),
):
    """Listado de catálogo; oculta precio_costo para rol cajero."""
    response.headers["Cache-Control"] = "private, no-store"
    return producto_service.list_productos(
        current_user=current_user,
        categoria_id=categoria_id,
        search=search,
    )


@router.post("", response_model=ProductoResponse, status_code=status.HTTP_201_CREATED)
def create_producto(
    producto_in: ProductoCreate,
    current_user: TokenData = Depends(require_admin),
):
    """Crea un nuevo producto en el catálogo (solo administrador)."""
    return producto_service.create_producto(producto_in, current_user=current_user)


@router.get("/categorias", response_model=List[CategoriaResponse])
def get_categorias(current_user: TokenData = Depends(require_cajero)):
    """Lista las categorías activas del catálogo."""
    return producto_service.list_categorias(current_user=current_user)


@router.post("/categorias", response_model=CategoriaResponse, status_code=status.HTTP_201_CREATED)
def create_categoria(
    categoria_in: CategoriaCreate,
    current_user: TokenData = Depends(require_admin),
):
    """Crea una nueva categoría en el catálogo (solo administrador)."""
    return producto_service.create_categoria(categoria_in, current_user=current_user)


@router.get("/barcode/{code}", response_model=ProductoResponse)
def get_producto_by_barcode(
    code: str,
    response: Response,
    current_user: TokenData = Depends(require_cajero),
):
    """Búsqueda rápida por código de barras para caja POS."""
    response.headers["Cache-Control"] = "private, no-store"
    producto = producto_service.get_by_barcode(code.strip(), current_user=current_user)
    if not producto:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Producto con código de barras '{code}' no encontrado.",
        )
    return producto


@router.get("/{producto_id}", response_model=ProductoResponse)
def get_producto_by_id(
    producto_id: int,
    response: Response,
    current_user: TokenData = Depends(require_cajero),
):
    """Obtiene el detalle de un producto por ID respetando visibilidad de costos por rol."""
    response.headers["Cache-Control"] = "private, no-store"
    producto = producto_service.get_by_id(producto_id, current_user=current_user)
    if not producto:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Producto ID {producto_id} no encontrado.",
        )
    return producto


@router.put("/{producto_id}", response_model=ProductoResponse)
def update_producto(
    producto_id: int,
    producto_in: ProductoUpdate,
    current_user: TokenData = Depends(require_admin),
):
    """Actualiza datos de un producto existente (solo administrador)."""
    updated = producto_service.update_producto(producto_id, producto_in, current_user=current_user)
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Producto ID {producto_id} no encontrado.",
        )
    return updated


@router.delete("/{producto_id}", status_code=status.HTTP_200_OK)
def delete_producto(
    producto_id: int,
    current_user: TokenData = Depends(require_admin),
):
    """Desactiva un producto del catálogo activo (soft delete, solo administrador)."""
    deleted = producto_service.delete_producto(producto_id, current_user=current_user)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Producto ID {producto_id} no encontrado.",
        )
    return {"success": True, "producto_id": producto_id, "message": "Producto desactivado correctamente."}


@router.post("/{producto_id}/imagen")
async def upload_producto_imagen(
    producto_id: int,
    response: Response,
    file: UploadFile = File(...),
    current_user: TokenData = Depends(require_admin),
):
    """Valida firma binaria y almacena imagen privada del producto en el bucket de objetos."""
    response.headers["Cache-Control"] = "no-store"
    producto = producto_service.get_by_id(producto_id, current_user=current_user)
    if not producto:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Producto ID {producto_id} no encontrado.",
        )

    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Formato de imagen no válido. Use JPG, PNG o WEBP.",
        )

    content = await file.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La imagen excede el tamaño máximo permitido de 5 MB.",
        )

    try:
        upload_res = s3_service.upload_product_image(
            producto_id=producto_id,
            filename=file.filename or "producto.jpg",
            content=content,
            content_type=file.content_type,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None

    api_image_url = producto_service.save_product_image_ref(
        producto_id=producto_id,
        imagen_key=upload_res["s3_key"],
        content_type=upload_res["content_type"],
        current_user=current_user,
    )
    return {
        "success": True,
        "storage": upload_res["storage"],
        "s3_key": upload_res["s3_key"],
        "url": api_image_url,
        "producto_id": producto_id,
    }


@router.get("/{producto_id}/imagen")
def get_producto_imagen(
    producto_id: int,
    current_user: TokenData = Depends(require_cajero),
) -> Response:
    """Entrega autorizada de la imagen privada de un producto sin exponer /uploads ni URLs públicas."""
    producto = producto_service.get_by_id(
        producto_id,
        current_user=current_user,
        include_storage_meta=True,
    )
    if not producto or not producto.get("imagen_key"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El producto no tiene una imagen registrada.",
        )

    try:
        data, detected_type = s3_service.get_object_bytes(str(producto["imagen_key"]))
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El objeto de imagen no se encontró en el almacenamiento.",
        ) from None

    media_type = producto.get("imagen_content_type") or detected_type
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )

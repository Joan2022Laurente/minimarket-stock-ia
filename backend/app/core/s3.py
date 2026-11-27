"""
backend/app/core/s3.py
Cliente de almacenamiento de objetos privados (imágenes de catálogo, comprobantes y artefactos ML).
Separa el bucket de objetos (AWS_S3_OBJECTS_BUCKET) del bucket de respaldos (AWS_S3_BACKUP_BUCKET),
elimina el fallback local silencioso en producción y no altera métricas de respaldo de BD.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from app.core.config import settings

logger = logging.getLogger(__name__)
LOCAL_UPLOADS_DIR = Path(__file__).resolve().parent.parent.parent / "uploads"
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_RECEIPT_BYTES = 512 * 1024
SAFE_KEY_RE = re.compile(r"^(productos|comprobantes|ml-models)/[A-Za-z0-9_./-]+$")


class StorageUnavailableError(Exception):
    """Indisponibilidad del almacenamiento auxiliar de objetos (HTTP 503 sin fallback productivo)."""

    status_code: int = 503
    error_code: str = "STORAGE_UNAVAILABLE"

    def __init__(
        self,
        public_message: str = "El servicio de almacenamiento de objetos no está disponible temporalmente.",
    ) -> None:
        super().__init__(public_message)
        self.public_message = public_message


def validate_image_content(content: bytes, declared_content_type: Optional[str]) -> Tuple[str, str]:
    """Valida tamaño, tipo MIME declarado y firma binaria real (magic bytes) de imágenes permitidas."""
    if not content:
        raise ValueError("El archivo de imagen está vacío.")
    if len(content) > MAX_IMAGE_BYTES:
        raise ValueError("La imagen excede el tamaño máximo permitido de 5 MB.")

    detected: Optional[Tuple[str, str]] = None
    if content.startswith(b"\xff\xd8\xff"):
        detected = ("image/jpeg", ".jpg")
    elif content.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = ("image/png", ".png")
    elif len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        detected = ("image/webp", ".webp")

    if detected is None:
        raise ValueError("Contenido binario inválido. Solo se aceptan imágenes reales JPG, PNG o WEBP.")

    detected_mime, ext = detected
    normalized_declared = (declared_content_type or "").split(";", 1)[0].strip().lower()
    if normalized_declared and normalized_declared != detected_mime:
        raise ValueError("El Content-Type declarado no coincide con el formato real de la imagen.")

    return detected_mime, ext


def _validate_s3_key(s3_key: str) -> str:
    clean = s3_key.strip().lstrip("/")
    if not SAFE_KEY_RE.fullmatch(clean) or ".." in clean.split("/"):
        raise ValueError("Clave de objeto inválida o fuera de los prefijos autorizados.")
    return clean


class S3Service:
    def __init__(self) -> None:
        self._client: Any = None

    @property
    def objects_bucket(self) -> str:
        return settings.AWS_S3_OBJECTS_BUCKET.strip()

    @property
    def region(self) -> str:
        return settings.AWS_REGION.strip()

    @property
    def storage_mode(self) -> str:
        if settings.is_production:
            return "s3"
        return settings.FILE_STORAGE_MODE

    @property
    def client(self) -> Any:
        """Inicializa el cliente S3 (IAM Instance Profile en EC2; sin credenciales estáticas en producción)."""
        if self._client is None:
            if not settings.is_production and settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
                self._client = boto3.client(
                    "s3",
                    region_name=self.region,
                    aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
                    aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
                )
            else:
                self._client = boto3.client("s3", region_name=self.region)
        return self._client

    def _local_path_for(self, s3_key: str) -> Path:
        safe_key = _validate_s3_key(s3_key)
        base = LOCAL_UPLOADS_DIR.resolve()
        target = (base / safe_key).resolve()
        if not target.is_relative_to(base):
            raise ValueError("Ruta local fuera del directorio aislado.")
        return target

    def upload_bytes(
        self,
        data: bytes,
        s3_key: str,
        content_type: str = "application/octet-stream",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Almacena objetos privados según FILE_STORAGE_MODE:
        - s3: obligatorio en producción, cifrado AES256, sin ACL públicas ni fallback local.
        - local: permitido únicamente de forma explícita en development/test.
        """
        safe_key = _validate_s3_key(s3_key)
        mode = self.storage_mode

        if mode == "disabled":
            raise StorageUnavailableError("El almacenamiento de objetos está deshabilitado en este entorno.")

        if mode == "local":
            target_path = self._local_path_for(safe_key)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(data)
            return {
                "success": True,
                "storage": "local_dev",
                "s3_key": safe_key,
            }

        bucket = self.objects_bucket
        if not bucket:
            raise StorageUnavailableError()

        extra_args: Dict[str, Any] = {
            "ContentType": content_type,
            "ServerSideEncryption": "AES256",
        }
        if metadata:
            extra_args["Metadata"] = {str(k): str(v) for k, v in metadata.items()}

        try:
            self.client.put_object(
                Bucket=bucket,
                Key=safe_key,
                Body=data,
                **extra_args,
            )
            return {
                "success": True,
                "storage": "s3",
                "s3_key": safe_key,
            }
        except (ClientError, NoCredentialsError, BotoCoreError, OSError) as exc:
            logger.error("Fallo almacenando objeto privado %s en S3: %s", safe_key, exc.__class__.__name__)
            raise StorageUnavailableError() from None

    def get_object_bytes(self, s3_key: str) -> Tuple[bytes, str]:
        """Recupera un objeto privado autorizado desde S3 o el fixture local explícito."""
        safe_key = _validate_s3_key(s3_key)
        mode = self.storage_mode

        if mode == "disabled":
            raise StorageUnavailableError("El almacenamiento de objetos está deshabilitado en este entorno.")

        if mode == "local":
            target_path = self._local_path_for(safe_key)
            if not target_path.is_file():
                raise FileNotFoundError(safe_key)
            ext = target_path.suffix.lower()
            content_type = {
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".png": "image/png",
                ".webp": "image/webp",
                ".json": "application/json",
            }.get(ext, "application/octet-stream")
            return target_path.read_bytes(), content_type

        bucket = self.objects_bucket
        if not bucket:
            raise StorageUnavailableError()

        try:
            response = self.client.get_object(Bucket=bucket, Key=safe_key)
            body = response["Body"].read()
            content_type = response.get("ContentType") or "application/octet-stream"
            return body, content_type
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in {"NoSuchKey", "404", "NotFound"}:
                raise FileNotFoundError(safe_key) from None
            logger.error("Fallo leyendo objeto privado %s en S3 (%s)", safe_key, code or exc.__class__.__name__)
            raise StorageUnavailableError() from None
        except (NoCredentialsError, BotoCoreError, OSError) as exc:
            logger.error("S3 no disponible al leer %s: %s", safe_key, exc.__class__.__name__)
            raise StorageUnavailableError() from None

    def generate_presigned_url(self, s3_key: str, expires_in: Optional[int] = None) -> Optional[str]:
        """Genera una URL firmada temporal bajo demanda en modo S3 (jamás para persistir en BD)."""
        safe_key = _validate_s3_key(s3_key)
        if self.storage_mode != "s3":
            return None
        bucket = self.objects_bucket
        if not bucket:
            raise StorageUnavailableError()
        ttl = expires_in or settings.S3_PRESIGNED_URL_EXPIRE_SECONDS
        try:
            return str(
                self.client.generate_presigned_url(
                    "get_object",
                    Params={"Bucket": bucket, "Key": safe_key},
                    ExpiresIn=ttl,
                )
            )
        except (ClientError, NoCredentialsError, BotoCoreError) as exc:
            logger.error("No se pudo firmar URL temporal para %s: %s", safe_key, exc.__class__.__name__)
            raise StorageUnavailableError() from None

    def upload_product_image(
        self,
        producto_id: int,
        filename: str,
        content: bytes,
        content_type: Optional[str],
    ) -> Dict[str, Any]:
        """Valida contenido real y almacena imagen privada en productos/<id>/."""
        validated_mime, ext = validate_image_content(content, content_type)
        ts = int(time.time())
        rand = secrets.token_hex(6)
        s3_key = f"productos/{int(producto_id)}/img_{ts}_{rand}{ext}"
        res = self.upload_bytes(
            data=content,
            s3_key=s3_key,
            content_type=validated_mime,
            metadata={"producto_id": int(producto_id), "tipo": "imagen_producto"},
        )
        return {**res, "content_type": validated_mime}

    def upload_sale_receipt(
        self,
        venta_id: int,
        numero_ticket: str,
        ticket_payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Almacena el comprobante electrónico privado en comprobantes/ sin URL pública."""
        safe_ticket = re.sub(r"[^A-Za-z0-9_-]", "-", numero_ticket)[:40] or "ticket"
        s3_key = f"comprobantes/venta_{int(venta_id)}_{safe_ticket}.json"
        body = json.dumps(ticket_payload, default=str, ensure_ascii=False, indent=2).encode("utf-8")
        if len(body) > MAX_RECEIPT_BYTES:
            raise ValueError("El comprobante excede el tamaño máximo permitido.")
        return self.upload_bytes(
            data=body,
            s3_key=s3_key,
            content_type="application/json",
            metadata={"venta_id": int(venta_id), "numero_ticket": safe_ticket, "tipo": "comprobante"},
        )

    def upload_model_artifact(self, model_path: str) -> bool:
        """Respalda de forma auxiliar el artefacto .joblib en el bucket de objetos sin afectar métricas de BD."""
        if not os.path.isfile(model_path):
            logger.warning("Artefacto ML no encontrado en %s", model_path)
            return False
        if self.storage_mode == "disabled":
            return False
        try:
            data = Path(model_path).read_bytes()
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            self.upload_bytes(data=data, s3_key=f"ml-models/model_{timestamp}.joblib")
            self.upload_bytes(data=data, s3_key="ml-models/model_latest.joblib")
            return True
        except (StorageUnavailableError, OSError, ValueError) as exc:
            logger.warning("Respaldo auxiliar de artefacto ML omitido: %s", exc.__class__.__name__)
            return False


s3_service = S3Service()

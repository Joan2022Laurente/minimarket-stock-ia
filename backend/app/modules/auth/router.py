"""
backend/app/modules/auth/router.py
Endpoints HTTP de autenticación, emisión de JWT y consulta de perfil propio.
"""
from fastapi import APIRouter, Depends, Request, Response, status

from app.core.security import TokenData, get_current_user
from app.modules.auth.schemas import LoginRequest, RegisterRequest, TokenResponse, UserProfileSchema
from app.modules.auth.service import auth_service

router = APIRouter(prefix="/auth", tags=["Autenticación"])


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


@router.post("/login", response_model=TokenResponse)
def login(credentials: LoginRequest, request: Request, response: Response) -> TokenResponse:
    """Autentica usuarios persistentes sin revelar existencia de cuentas ni exponer secretos."""
    response.headers["Cache-Control"] = "no-store"
    return auth_service.login(credentials=credentials, client_ip=_client_ip(request))


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register_user(payload: RegisterRequest, response: Response) -> TokenResponse:
    """Bloqueado en producción (403); disponible únicamente para fixtures explícitos de desarrollo/pruebas."""
    response.headers["Cache-Control"] = "no-store"
    return auth_service.register(payload=payload)


@router.get("/me", response_model=UserProfileSchema)
def get_current_user_profile(
    response: Response,
    current_user: TokenData = Depends(get_current_user),
) -> UserProfileSchema:
    """Retorna el perfil activo y rol vigente del usuario autenticado."""
    response.headers["Cache-Control"] = "no-store"
    return auth_service.get_profile(current_user)

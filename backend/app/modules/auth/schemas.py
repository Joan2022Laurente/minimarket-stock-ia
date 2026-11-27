"""
backend/app/modules/auth/schemas.py
Esquemas Pydantic estrictos para autenticación, registro de desarrollo y perfil.
"""
from typing import Literal
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=150)
    password: str = Field(..., min_length=1, max_length=128)


class RegisterRequest(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=150)
    password: str = Field(..., min_length=8, max_length=128)
    rol: Literal["cajero", "administrador"] = "cajero"


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    nombre: str
    rol: Literal["administrador", "cajero"]


class UserProfileSchema(BaseModel):
    id: str
    nombre: str
    email: str
    rol: Literal["administrador", "cajero"]
    activo: bool

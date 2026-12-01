"""Configuración de parqueadero_service (PostgreSQL + RS256 solo clave pública)."""
from typing import Optional
from pydantic import Field, SecretStr
from nucleo.config import BaseConfig


class ParqueaderoConfig(BaseConfig):
    database_url: SecretStr  # Obligatoria, sin default (ZC_DATABASE_URL)
    jwt_public_key: Optional[str] = None  # ZC_JWT_PUBLIC_KEY
    jwks_url: Optional[str] = None        # ZC_JWKS_URL
    jwt_issuer: str
    jwt_audience: str
    otlp_endpoint: str = ""
    capacidad_parqueadero: int = Field(...)  # Obligatorio, sin default
    tarifa_hora_parqueadero: int = Field(...)  # Obligatorio, sin default

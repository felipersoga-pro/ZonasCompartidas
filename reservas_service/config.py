"""Configuración de reservas_service (PostgreSQL + RS256 solo clave pública)."""
from typing import Optional
from pydantic import Field, SecretStr
from nucleo.config import BaseConfig


class ReservasConfig(BaseConfig):
    database_url: SecretStr  # Obligatoria, sin default (ZC_DATABASE_URL)
    jwt_public_key: Optional[str] = None  # ZC_JWT_PUBLIC_KEY (PEM en una línea con \n)
    jwks_url: Optional[str] = None        # ZC_JWKS_URL (alternativa JWKS)
    jwt_issuer: str
    jwt_audience: str
    otlp_endpoint: str = ""
    hold_minutes: int = Field(...)  # Obligatorio, sin default

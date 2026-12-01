"""Configuración de bff_porteria (RS256, timeouts y circuit breaker por variables ZC_)."""
from typing import Optional
from pydantic import Field
from nucleo.config import BaseConfig


class BFFConfig(BaseConfig):
    jwt_public_key: Optional[str] = None  # ZC_JWT_PUBLIC_KEY
    jwks_url: Optional[str] = None        # ZC_JWKS_URL
    jwt_issuer: str
    jwt_audience: str
    otlp_endpoint: str = ""
    reservas_url: str
    parqueadero_url: str

    # Timeouts y reintentos por entorno (sin defaults en código)
    timeout_conexion_ms: int = Field(..., ge=1)     # ZC_TIMEOUT_CONEXION_MS (ej. 15000)
    timeout_lectura_ms: int = Field(..., ge=1)      # ZC_TIMEOUT_LECTURA_MS (ej. 60000)
    reintentos_max: int = Field(..., ge=1)          # ZC_REINTENTOS_MAX (ej. 2)
    backoff_techo: float = Field(..., ge=0.0)       # ZC_BACKOFF_TECHO (ej. 0.1 s)
    gather_timeout: float = Field(..., gt=0.0)      # ZC_GATHER_TIMEOUT (ej. 155.0 s >= peor caso)

    # Parámetros de Circuit Breaker por entorno (sin defaults en código)
    breaker_umbral: float = Field(..., gt=0.0, le=1.0)  # ZC_BREAKER_UMBRAL (ej. 0.5)
    breaker_ventana: int = Field(..., ge=1)             # ZC_BREAKER_VENTANA (ej. 10)
    breaker_muestra_minima: int = Field(..., ge=1)      # ZC_BREAKER_MUESTRA_MINIMA (ej. 4)
    breaker_reposo: float = Field(..., gt=0.0)          # ZC_BREAKER_REPOSO (ej. 30.0)

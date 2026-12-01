"""Esquemas Pydantic para reservas_service."""
from typing import List, Optional
from pydantic import BaseModel, Field


class ZonaIn(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=120)
    franjas: List[str] = Field(..., min_length=1)
    aforo: int = Field(..., ge=1)
    tarifa: int = Field(0, ge=0)
    deposito: int = Field(0, ge=0)
    max_reservas_mes: int = Field(4, ge=1)
    cancelacion_horas: int = Field(48, ge=0)
    activa: bool = True


class ZonaPatch(BaseModel):
    nombre: Optional[str] = Field(None, min_length=2, max_length=120)
    franjas: Optional[List[str]] = Field(None, min_length=1)
    aforo: Optional[int] = Field(None, ge=1)
    tarifa: Optional[int] = Field(None, ge=0)
    deposito: Optional[int] = Field(None, ge=0)
    max_reservas_mes: Optional[int] = Field(None, ge=1)
    cancelacion_horas: Optional[int] = Field(None, ge=0)
    activa: Optional[bool] = None


class ReservaIn(BaseModel):
    """F3: El apartamento proviene del claim 'apto' del token, nunca del cuerpo."""
    zona_id: int = Field(..., ge=1)
    fecha: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    franja: str = Field(..., min_length=5, max_length=40)
    invitados: int = Field(..., ge=1)


class PagoIn(BaseModel):
    metodo: str = "tarjeta_simulada"

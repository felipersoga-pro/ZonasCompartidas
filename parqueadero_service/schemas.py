"""Esquemas Pydantic para parqueadero_service."""
import re
from typing import Optional
from pydantic import BaseModel, field_validator


class PlacaIn(BaseModel):
    """5: Consulta con placa en el cuerpo para no exponer PII en la URL/spans."""
    placa: str

    @field_validator("placa")
    @classmethod
    def normalizar_placa(cls, v: str) -> str:
        p = re.sub(r"[\s-]", "", v).upper()
        if not re.fullmatch(r"[A-Z0-9]{5,7}", p):
            raise ValueError("Placa inválida. Ejemplo: ABC123")
        return p


class EntradaIn(BaseModel):
    placa: str
    nombre: Optional[str] = None
    telefono: Optional[str] = None
    torre: Optional[str] = None
    apto: Optional[str] = None

    @field_validator("placa")
    @classmethod
    def normalizar_placa(cls, v: str) -> str:
        p = re.sub(r"[\s-]", "", v).upper()
        if not re.fullmatch(r"[A-Z0-9]{5,7}", p):
            raise ValueError("Placa inválida. Ejemplo: ABC123")
        return p


class SalidaIn(BaseModel):
    placa: str
    cobrado: bool = True

    @field_validator("placa")
    @classmethod
    def normalizar_placa(cls, v: str) -> str:
        p = re.sub(r"[\s-]", "", v).upper()
        if not re.fullmatch(r"[A-Z0-9]{5,7}", p):
            raise ValueError("Placa inválida. Ejemplo: ABC123")
        return p

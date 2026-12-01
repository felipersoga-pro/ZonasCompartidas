"""Creación idempotente de tablas y siembra inicial para reservas_service."""
from datetime import datetime
import json
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from nucleo.db import GestorDB
from .modelos import Zona

TZ_BOGOTA = ZoneInfo("America/Bogota")

ZONAS_INICIALES = [
    {
        "nombre": "Salón Comunal",
        "franjas": ["08:00 - 12:00", "14:00 - 18:00", "19:00 - 23:00"],
        "aforo": 50,
        "tarifa": 80000,
        "deposito": 50000,
        "max_reservas_mes": 2,
        "cancelacion_horas": 48,
        "activa": True,
    },
    {
        "nombre": "Zona BBQ",
        "franjas": ["10:00 - 14:00", "15:00 - 19:00"],
        "aforo": 20,
        "tarifa": 30000,
        "deposito": 20000,
        "max_reservas_mes": 4,
        "cancelacion_horas": 24,
        "activa": True,
    },
]


async def inicializar_y_sembrar_reservas(gestor: GestorDB) -> None:
    """Crea tablas de forma idempotente y siembra zonas solo si la tabla está vacía."""
    await gestor.crear_tablas()

    async with gestor.sesion() as session:
        total = await session.scalar(select(func.count(Zona.id)))
        if total and total > 0:
            return

        ahora = datetime.now(TZ_BOGOTA)
        for z in ZONAS_INICIALES:
            session.add(
                Zona(
                    nombre=z["nombre"],
                    franjas=json.dumps(z["franjas"]),
                    aforo=z["aforo"],
                    tarifa=z["tarifa"],
                    deposito=z["deposito"],
                    max_reservas_mes=z["max_reservas_mes"],
                    cancelacion_horas=z["cancelacion_horas"],
                    activa=z["activa"],
                    creada_en=ahora,
                )
            )
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()

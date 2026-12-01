"""Creación idempotente de tablas y siembra inicial de config para parqueadero_service."""
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from nucleo.db import GestorDB
from .modelos import ConfigParqueadero

TZ_BOGOTA = ZoneInfo("America/Bogota")


async def inicializar_y_sembrar_parqueadero(
    gestor: GestorDB,
    capacidad: int,
    tarifa_hora: int,
) -> None:
    """Crea tablas de forma idempotente y siembra config solo si la tabla está vacía."""
    await gestor.crear_tablas()

    async with gestor.sesion() as session:
        total = await session.scalar(select(func.count(ConfigParqueadero.clave)))
        if total and total > 0:
            return

        ahora = datetime.now(TZ_BOGOTA)
        session.add_all(
            [
                ConfigParqueadero(clave="capacidad_parqueadero", valor=str(capacidad), actualizado_en=ahora),
                ConfigParqueadero(clave="tarifa_hora_parqueadero", valor=str(tarifa_hora), actualizado_en=ahora),
            ]
        )
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()

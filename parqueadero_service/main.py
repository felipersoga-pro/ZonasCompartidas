"""Servicio Core de Parqueadero de Visitantes (:8002) con SQLAlchemy 2 async."""
from contextlib import asynccontextmanager
from datetime import datetime
import math
import socket
import time
from typing import AsyncIterator, Optional
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from nucleo.db import GestorDB
from nucleo.logging_conf import configurar_logger
from nucleo.salud import router as salud_router, set_ready_checker
from nucleo.seguridad import (
    TokenConfig,
    UsuarioAutenticado,
    configurar_seguridad,
    requerir_scopes,
)
from nucleo.telemetria import inicializar_telemetria, instrumentar_fastapi, span_activo_peticion
from .config import ParqueaderoConfig
from .db_setup import inicializar_y_sembrar_parqueadero
from .modelos import BaseParqueadero, IngresoParqueadero, PagoParqueadero, Visitante
from .schemas import EntradaIn, PlacaIn, SalidaIn

logger = configurar_logger("parqueadero_service")
HOSTNAME = socket.gethostname()
TZ_BOGOTA = ZoneInfo("America/Bogota")

db_manager: Optional[GestorDB] = None
cfg: Optional[ParqueaderoConfig] = None


def get_cfg() -> ParqueaderoConfig:
    global cfg
    if cfg is None:
        cfg = ParqueaderoConfig()
    return cfg


def get_db() -> GestorDB:
    global db_manager
    if db_manager is None:
        c = get_cfg()
        db_manager = GestorDB(c.database_url.get_secret_value(), BaseParqueadero.metadata)
    return db_manager


async def obtener_sesion_db() -> AsyncIterator[AsyncSession]:
    gestor = get_db()
    async with gestor.sesion() as session:
        yield session


def now_bogota() -> datetime:
    """Fechas y horas en America/Bogota."""
    return datetime.now(TZ_BOGOTA)


def _asegurar_bogota(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=TZ_BOGOTA)
    return dt.astimezone(TZ_BOGOTA)


def _serializar_visitante(v: Visitante) -> dict:
    return {
        "id": v.id,
        "placa": v.placa,
        "nombre": v.nombre,
        "telefono": v.telefono,
        "torre": v.torre,
        "apto": v.apto,
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    global db_manager, cfg
    try:
        cfg = ParqueaderoConfig()
    except Exception as e:
        logger.error(f"Error cargando configuración parqueadero_service: {e}")
        raise

    configurar_seguridad(
        TokenConfig(
            issuer=cfg.jwt_issuer,
            audience=cfg.jwt_audience,
            public_key=cfg.jwt_public_key,
            jwks_url=cfg.jwks_url,
            leeway=30,
        )
    )

    inicializar_telemetria("parqueadero_service", otlp_endpoint=cfg.otlp_endpoint)

    db_manager = GestorDB(cfg.database_url.get_secret_value(), BaseParqueadero.metadata)
    set_ready_checker(db_manager.sonda)

    try:
        await inicializar_y_sembrar_parqueadero(
            db_manager,
            capacidad=cfg.capacidad_parqueadero,
            tarifa_hora=cfg.tarifa_hora_parqueadero,
        )
    except Exception as e:
        logger.error(f"No se pudo inicializar la base de parqueadero en startup: {e}")

    try:
        yield
    finally:
        if db_manager is not None:
            await db_manager.cerrar()
            db_manager = None


app = FastAPI(title="Parqueadero Service", version="1.0.0", lifespan=lifespan)
instrumentar_fastapi(app)
app.include_router(salud_router)


@app.exception_handler(SQLAlchemyError)
@app.exception_handler(OSError)
@app.exception_handler(TimeoutError)
async def manejar_error_db(request: Request, exc: Exception):
    logger.error(f"Error de base de datos en parqueadero_service: {exc}")
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Base de datos de parqueadero no disponible"},
    )


@app.middleware("http")
async def agregar_cabecera_instancia(request: Request, call_next):
    with span_activo_peticion(request, "parqueadero_service"):
        t0 = time.perf_counter()
        response: Response = await call_next(request)
        dur_ms = (time.perf_counter() - t0) * 1000.0
        response.headers["X-Instancia"] = HOSTNAME
        logger.info(f"{request.method} {request.url.path} -> {response.status_code} ({dur_ms:.1f} ms)")
        return response


# ==================== ENDPOINTS (/v1/parqueadero) ====================
@app.post("/v1/parqueadero/consulta", tags=["Parqueadero"])
async def consultar_placa_post(
    data: PlacaIn,
    user: UsuarioAutenticado = Depends(requerir_scopes("parqueadero:operar")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    p = data.placa
    v = (await session.execute(select(Visitante).where(Visitante.placa == p))).scalar_one_or_none()
    dentro = (
        await session.execute(
            select(IngresoParqueadero.id).where(
                IngresoParqueadero.placa == p,
                IngresoParqueadero.salida.is_(None),
            )
        )
    ).scalar_one_or_none()
    return {
        "placa": p,
        "existe": bool(v),
        "visitante": _serializar_visitante(v) if v else None,
        "dentro": bool(dentro),
    }


@app.post("/v1/parqueadero/entrada", status_code=status.HTTP_201_CREATED, tags=["Parqueadero"])
async def registrar_entrada(
    data: EntradaIn,
    user: UsuarioAutenticado = Depends(requerir_scopes("parqueadero:operar")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    c = get_cfg()
    p = data.placa
    ahora_dt = now_bogota()

    v = (await session.execute(select(Visitante).where(Visitante.placa == p))).scalar_one_or_none()
    if not v:
        if not all([data.nombre, data.torre, data.apto]):
            raise HTTPException(
                status_code=404,
                detail="La placa no existe. Registra nombre, torre y apartamento",
            )
        v = Visitante(
            placa=p,
            nombre=data.nombre.strip(),
            telefono=data.telefono,
            torre=data.torre,
            apto=data.apto,
            creado_en=ahora_dt,
        )
        session.add(v)
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()
            v = (await session.execute(select(Visitante).where(Visitante.placa == p))).scalar_one()

    dentro = (
        await session.execute(
            select(IngresoParqueadero.id).where(
                IngresoParqueadero.placa == p,
                IngresoParqueadero.salida.is_(None),
            )
        )
    ).scalar_one_or_none()
    if dentro:
        raise HTTPException(status_code=409, detail="Ese vehículo ya está dentro del conjunto")

    ocupados = await session.scalar(
        select(func.count(IngresoParqueadero.id)).where(IngresoParqueadero.salida.is_(None))
    )
    if (ocupados or 0) >= c.capacidad_parqueadero:
        raise HTTPException(
            status_code=409,
            detail=f"Parqueadero lleno ({c.capacidad_parqueadero} cupos)",
        )

    ingreso = IngresoParqueadero(
        placa=p,
        visitante_id=v.id,
        nombre=v.nombre,
        torre=v.torre,
        apto=v.apto,
        portero_id=user.sub,
        entrada=ahora_dt,
        salida=None,
        valor=None,
        cobrado=False,
    )
    session.add(ingreso)
    try:
        await session.commit()
        await session.refresh(ingreso)
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Ese vehículo ya está dentro del conjunto")

    logger.info(f"Entrada registrada para placa {p} por portero {user.sub}")
    return {
        "id": ingreso.id,
        "placa": ingreso.placa,
        "visitante_id": ingreso.visitante_id,
        "nombre": ingreso.nombre,
        "torre": ingreso.torre,
        "apto": ingreso.apto,
        "entrada": _asegurar_bogota(ingreso.entrada).isoformat(),
    }


@app.post("/v1/parqueadero/salida", tags=["Parqueadero"])
async def registrar_salida(
    data: SalidaIn,
    user: UsuarioAutenticado = Depends(requerir_scopes("parqueadero:operar")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    c = get_cfg()
    p = data.placa

    ing = (
        await session.execute(
            select(IngresoParqueadero).where(
                IngresoParqueadero.placa == p,
                IngresoParqueadero.salida.is_(None),
            )
        )
    ).scalar_one_or_none()

    if not ing:
        ing_cerrado = (
            await session.execute(
                select(IngresoParqueadero.id)
                .where(IngresoParqueadero.placa == p)
                .order_by(IngresoParqueadero.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if ing_cerrado:
            raise HTTPException(
                status_code=409,
                detail="Ese vehículo no tiene un ingreso abierto o ya registró su salida",
            )
        raise HTTPException(status_code=404, detail="Ese vehículo no tiene un ingreso abierto")

    ahora_dt = now_bogota()
    entrada_dt = _asegurar_bogota(ing.entrada)
    segundos = (ahora_dt - entrada_dt).total_seconds()
    minutos = max(0, math.ceil(segundos / 60.0))
    horas = max(1, math.ceil(minutos / 60.0))
    valor = horas * c.tarifa_hora_parqueadero

    res_upd = await session.execute(
        update(IngresoParqueadero)
        .where(IngresoParqueadero.id == ing.id, IngresoParqueadero.salida.is_(None))
        .values(salida=ahora_dt, valor=valor, cobrado=bool(data.cobrado), horas_cobradas=horas)
    )
    if res_upd.rowcount == 0:
        await session.rollback()
        raise HTTPException(status_code=409, detail="La salida de este vehículo ya fue registrada")

    if data.cobrado and valor > 0:
        session.add(
            PagoParqueadero(
                ingreso_id=ing.id,
                placa=p,
                portero_id=user.sub,
                monto=valor,
                estado="aprobado",
                referencia="EFECTIVO",
                fecha=ahora_dt,
            )
        )

    await session.commit()
    logger.info(f"Salida de placa {p}, cobrado {valor} COP por {horas} hora(s)")
    return {
        "placa": p,
        "minutos": minutos,
        "horas_cobradas": horas,
        "valor": valor,
        "cobrado": data.cobrado,
    }


@app.get("/v1/parqueadero/activos", tags=["Parqueadero"])
async def parqueadero_activos(
    user: UsuarioAutenticado = Depends(requerir_scopes("parqueadero:operar")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    c = get_cfg()
    rows = (
        await session.execute(
            select(IngresoParqueadero)
            .where(IngresoParqueadero.salida.is_(None))
            .order_by(IngresoParqueadero.entrada.asc())
        )
    ).scalars().all()

    vehiculos = [
        {
            "id": r.id,
            "placa": r.placa,
            "nombre": r.nombre,
            "torre": r.torre,
            "apto": r.apto,
            "entrada": _asegurar_bogota(r.entrada).isoformat(),
        }
        for r in rows
    ]
    return {
        "capacidad": c.capacidad_parqueadero,
        "tarifa_hora": c.tarifa_hora_parqueadero,
        "ocupados": len(vehiculos),
        "disponibles": max(0, c.capacidad_parqueadero - len(vehiculos)),
        "vehiculos": vehiculos,
    }

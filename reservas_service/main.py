"""Servicio Core de Zonas, Reservas y Pagos Simulados (:8001) con SQLAlchemy 2 async."""
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
import json
import socket
import time
from typing import AsyncIterator, Optional
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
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
from .config import ReservasConfig
from .db_setup import inicializar_y_sembrar_reservas
from .modelos import BaseReservas, Pago, Reserva, Zona
from .schemas import PagoIn, ReservaIn, ZonaIn, ZonaPatch

logger = configurar_logger("reservas_service")
HOSTNAME = socket.gethostname()
TZ_BOGOTA = ZoneInfo("America/Bogota")

db_manager: Optional[GestorDB] = None
cfg: Optional[ReservasConfig] = None


def get_cfg() -> ReservasConfig:
    global cfg
    if cfg is None:
        cfg = ReservasConfig()
    return cfg


def get_db() -> GestorDB:
    global db_manager
    if db_manager is None:
        c = get_cfg()
        db_manager = GestorDB(c.database_url.get_secret_value(), BaseReservas.metadata)
    return db_manager


async def obtener_sesion_db() -> AsyncIterator[AsyncSession]:
    gestor = get_db()
    async with gestor.sesion() as session:
        yield session


def now_bogota() -> datetime:
    """Fechas y horas en America/Bogota."""
    return datetime.now(TZ_BOGOTA)


def _asegurar_bogota(dt: datetime) -> datetime:
    """Garantiza datetime aware en America/Bogota (compatibilidad SQLite/PostgreSQL)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=TZ_BOGOTA)
    return dt.astimezone(TZ_BOGOTA)


def slot_start_dt(fecha_str: str, franja: str) -> datetime:
    """Inicio de franja en America/Bogota."""
    hora_ini = franja.split("-")[0].strip()
    return datetime.fromisoformat(f"{fecha_str}T{hora_ini}:00").replace(tzinfo=TZ_BOGOTA)


def _serializar_zona(z: Zona) -> dict:
    return {
        "id": z.id,
        "nombre": z.nombre,
        "franjas": json.loads(z.franjas),
        "aforo": z.aforo,
        "tarifa": z.tarifa,
        "deposito": z.deposito,
        "max_reservas_mes": z.max_reservas_mes,
        "cancelacion_horas": z.cancelacion_horas,
        "activa": bool(z.activa),
    }


def _serializar_reserva(r: Reserva) -> dict:
    return {
        "id": r.id,
        "zona_id": r.zona_id,
        "zona_nombre": r.zona_nombre,
        "residente_id": r.residente_id,
        "residente_nombre": r.residente_nombre,
        "apartamento_id": r.apartamento_id,
        "apartamento": r.apartamento,
        "fecha": r.fecha,
        "franja": r.franja,
        "invitados": r.invitados,
        "monto_alquiler": r.monto_alquiler,
        "monto_deposito": r.monto_deposito,
        "total": r.total,
        "estado": r.estado,
        "activa": bool(r.activa),
        "creada": _asegurar_bogota(r.creada).isoformat(),
        "expira_en": _asegurar_bogota(r.expira_en).isoformat() if r.expira_en else None,
        "cancelada_en": _asegurar_bogota(r.cancelada_en).isoformat() if r.cancelada_en else None,
    }


async def expirar_vencidas(session: AsyncSession, zona_id: int, fecha: str) -> None:
    ahora = now_bogota()
    res = await session.execute(
        select(Reserva).where(
            Reserva.zona_id == zona_id,
            Reserva.fecha == fecha,
            Reserva.estado == "pendiente_pago",
            Reserva.expira_en.is_not(None),
        )
    )
    vencidas = [r for r in res.scalars().all() if r.expira_en and _asegurar_bogota(r.expira_en) < ahora]
    if not vencidas:
        return
    for r in vencidas:
        r.estado = "expirada"
        r.activa = False
        r.slot_key = f"{r.slot_key}#expirada#{r.id}"
    await session.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global db_manager, cfg
    try:
        cfg = ReservasConfig()
    except Exception as e:
        logger.error(f"Error cargando configuración reservas_service: {e}")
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

    inicializar_telemetria("reservas_service", otlp_endpoint=cfg.otlp_endpoint)

    db_manager = GestorDB(cfg.database_url.get_secret_value(), BaseReservas.metadata)
    set_ready_checker(db_manager.sonda)

    try:
        await inicializar_y_sembrar_reservas(db_manager)
    except Exception as e:
        logger.error(f"No se pudo inicializar la base de reservas en startup: {e}")

    try:
        yield
    finally:
        if db_manager is not None:
            await db_manager.cerrar()
            db_manager = None


app = FastAPI(title="Reservas Service", version="1.0.0", lifespan=lifespan)
instrumentar_fastapi(app)
app.include_router(salud_router)


@app.exception_handler(SQLAlchemyError)
@app.exception_handler(OSError)
@app.exception_handler(TimeoutError)
async def manejar_error_db(request: Request, exc: Exception):
    logger.error(f"Error de base de datos en reservas_service: {exc}")
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Base de datos de reservas no disponible"},
    )


@app.middleware("http")
async def agregar_cabecera_instancia(request: Request, call_next):
    with span_activo_peticion(request, "reservas_service"):
        t0 = time.perf_counter()
        response: Response = await call_next(request)
        dur_ms = (time.perf_counter() - t0) * 1000.0
        response.headers["X-Instancia"] = HOSTNAME
        logger.info(f"{request.method} {request.url.path} -> {response.status_code} ({dur_ms:.1f} ms)")
        return response


# ==================== RUTAS DE ZONAS (/v1/zonas) ====================
@app.get("/v1/zonas", tags=["Zonas"])
async def listar_zonas(
    todas: bool = False,
    user: UsuarioAutenticado = Depends(requerir_scopes("reservas:leer")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    stmt = select(Zona).order_by(Zona.nombre.asc())
    if not (todas and "zonas:admin" in user.scopes):
        stmt = stmt.where(Zona.activa.is_(True))
    rows = (await session.execute(stmt)).scalars().all()
    return [_serializar_zona(z) for z in rows]


@app.post("/v1/zonas", status_code=status.HTTP_201_CREATED, tags=["Zonas"])
async def crear_zona(
    data: ZonaIn,
    admin: UsuarioAutenticado = Depends(requerir_scopes("zonas:admin")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    zona = Zona(
        nombre=data.nombre.strip(),
        franjas=json.dumps(data.franjas),
        aforo=data.aforo,
        tarifa=data.tarifa,
        deposito=data.deposito,
        max_reservas_mes=data.max_reservas_mes,
        cancelacion_horas=data.cancelacion_horas,
        activa=data.activa,
        creada_en=now_bogota(),
    )
    session.add(zona)
    try:
        await session.commit()
        await session.refresh(zona)
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Ya existe una zona con ese nombre")
    return _serializar_zona(zona)


@app.patch("/v1/zonas/{zid}", tags=["Zonas"])
async def actualizar_zona(
    zid: int,
    data: ZonaPatch,
    admin: UsuarioAutenticado = Depends(requerir_scopes("zonas:admin")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    zona = await session.get(Zona, zid)
    if not zona:
        raise HTTPException(status_code=404, detail="Zona no encontrada")

    cambios = data.model_dump(exclude_unset=True)
    if "nombre" in cambios and cambios["nombre"] is not None:
        zona.nombre = cambios["nombre"].strip()
    if "franjas" in cambios and cambios["franjas"] is not None:
        zona.franjas = json.dumps(cambios["franjas"])
    for campo in ("aforo", "tarifa", "deposito", "max_reservas_mes", "cancelacion_horas", "activa"):
        if campo in cambios and cambios[campo] is not None:
            setattr(zona, campo, cambios[campo])

    try:
        await session.commit()
        await session.refresh(zona)
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Ya existe una zona con ese nombre")

    return _serializar_zona(zona)


@app.delete("/v1/zonas/{zid}", status_code=status.HTTP_204_NO_CONTENT, tags=["Zonas"])
async def eliminar_zona(
    zid: int,
    admin: UsuarioAutenticado = Depends(requerir_scopes("zonas:admin")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    zona = await session.get(Zona, zid)
    if not zona:
        raise HTTPException(status_code=404, detail="Zona no encontrada")

    reservas_asociadas = await session.scalar(
        select(func.count(Reserva.id)).where(Reserva.zona_id == zid)
    )
    if reservas_asociadas and reservas_asociadas > 0:
        raise HTTPException(
            status_code=409,
            detail="No se puede eliminar una zona con reservas asociadas; desactívala con PATCH",
        )

    await session.delete(zona)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="No se puede eliminar la zona por restricciones de integridad")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/v1/zonas/{zid}/disponibilidad", tags=["Zonas"])
async def disponibilidad_zona(
    zid: int,
    fecha: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
    user: UsuarioAutenticado = Depends(requerir_scopes("reservas:leer")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    zona = (
        await session.execute(select(Zona).where(Zona.id == zid, Zona.activa.is_(True)))
    ).scalar_one_or_none()
    if not zona:
        raise HTTPException(status_code=404, detail="Zona no encontrada")

    await expirar_vencidas(session, zid, fecha)

    ocupadas_rows = (
        await session.execute(
            select(Reserva.franja).where(
                Reserva.zona_id == zid,
                Reserva.fecha == fecha,
                Reserva.activa.is_(True),
            )
        )
    ).scalars().all()
    ocupadas = set(ocupadas_rows)

    franjas_lista = json.loads(zona.franjas)
    ahora = now_bogota()
    franjas_resp = []
    for f in franjas_lista:
        if f in ocupadas:
            st = "ocupada"
        else:
            try:
                st = "pasada" if slot_start_dt(fecha, f) <= ahora else "libre"
            except Exception:
                st = "libre"
        franjas_resp.append({"franja": f, "estado": st})

    return {"zona": _serializar_zona(zona), "fecha": fecha, "franjas": franjas_resp}


# ==================== RUTAS DE RESERVAS (/v1/reservas) ====================
@app.post("/v1/reservas", status_code=status.HTTP_201_CREATED, tags=["Reservas"])
async def crear_reserva(
    data: ReservaIn,
    user: UsuarioAutenticado = Depends(requerir_scopes("reservas:escribir")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    c = get_cfg()
    residente_id = user.sub
    residente_nombre = user.claims.get("nombre", f"Usuario {residente_id}")

    apto_claim = user.claims.get("apto")
    if not apto_claim:
        raise HTTPException(status_code=422, detail="Token no contiene claim 'apto'")
    apartamento = str(apto_claim)
    apto_id = apartamento

    zona = (
        await session.execute(select(Zona).where(Zona.id == data.zona_id, Zona.activa.is_(True)))
    ).scalar_one_or_none()
    if not zona:
        raise HTTPException(status_code=404, detail="La zona no existe o está desactivada")

    franjas_zona = json.loads(zona.franjas)
    if data.franja not in franjas_zona:
        raise HTTPException(status_code=422, detail="Esa franja no existe en la zona")

    ahora_dt = now_bogota()
    try:
        if slot_start_dt(data.fecha, data.franja) <= ahora_dt:
            raise HTTPException(status_code=422, detail="No puedes reservar una franja que ya pasó")
    except ValueError:
        raise HTTPException(status_code=422, detail="Formato de franja o fecha inválido")

    if data.invitados > zona.aforo:
        raise HTTPException(status_code=422, detail=f"El aforo máximo de la zona es {zona.aforo} personas")

    ym = data.fecha[:7]
    conteo = await session.scalar(
        select(func.count(Reserva.id)).where(
            Reserva.apartamento_id == apto_id,
            Reserva.zona_id == zona.id,
            Reserva.activa.is_(True),
            Reserva.fecha.like(f"{ym}%"),
        )
    )
    if conteo and conteo >= zona.max_reservas_mes:
        raise HTTPException(
            status_code=409,
            detail=f"Tu apartamento ya usó las {zona.max_reservas_mes} reservas del mes en esta zona",
        )

    await expirar_vencidas(session, zona.id, data.fecha)

    total = zona.tarifa + zona.deposito
    estado = "pendiente_pago" if total > 0 else "confirmada"
    slot_key = f"{zona.id}|{data.fecha}|{data.franja}"
    expira_en = (ahora_dt + timedelta(minutes=c.hold_minutes)) if total > 0 else None

    reserva = Reserva(
        zona_id=zona.id,
        zona_nombre=zona.nombre,
        residente_id=residente_id,
        residente_nombre=residente_nombre,
        apartamento_id=apto_id,
        apartamento=apartamento,
        fecha=data.fecha,
        franja=data.franja,
        invitados=data.invitados,
        monto_alquiler=zona.tarifa,
        monto_deposito=zona.deposito,
        total=total,
        estado=estado,
        activa=True,
        slot_key=slot_key,
        creada=ahora_dt,
        expira_en=expira_en,
    )
    session.add(reserva)
    try:
        await session.commit()
        await session.refresh(reserva)
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Ese horario ya no está disponible")

    return _serializar_reserva(reserva)


@app.get("/v1/reservas/mias", tags=["Reservas"])
async def reservas_mias(
    user: UsuarioAutenticado = Depends(requerir_scopes("reservas:leer")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    rows = (
        await session.execute(
            select(Reserva).where(Reserva.residente_id == user.sub).order_by(Reserva.fecha.desc())
        )
    ).scalars().all()
    return [_serializar_reserva(r) for r in rows]


@app.get("/v1/reservas/hoy", tags=["Reservas"])
async def reservas_hoy(
    user: UsuarioAutenticado = Depends(requerir_scopes("reservas:leer")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    """Reservas confirmadas de hoy en America/Bogota."""
    hoy_str = now_bogota().strftime("%Y-%m-%d")
    rows = (
        await session.execute(
            select(Reserva)
            .where(Reserva.fecha == hoy_str, Reserva.estado == "confirmada")
            .order_by(Reserva.franja.asc())
        )
    ).scalars().all()
    return [_serializar_reserva(r) for r in rows]


@app.post("/v1/reservas/{rid}/pagar", tags=["Reservas"])
async def pagar_reserva(
    rid: int,
    data: PagoIn,
    user: UsuarioAutenticado = Depends(requerir_scopes("reservas:escribir")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    r = await session.get(Reserva, rid)
    if not r or r.residente_id != user.sub:
        raise HTTPException(status_code=404, detail="Reserva no encontrada")

    ahora_dt = now_bogota()
    if r.estado == "pendiente_pago" and r.expira_en and _asegurar_bogota(r.expira_en) < ahora_dt:
        await expirar_vencidas(session, r.zona_id, r.fecha)
        raise HTTPException(status_code=410, detail="El tiempo para pagar venció y la franja fue liberada")

    if r.estado != "pendiente_pago":
        raise HTTPException(status_code=409, detail=f"La reserva está {r.estado}")

    res_upd = await session.execute(
        update(Reserva)
        .where(Reserva.id == r.id, Reserva.estado == "pendiente_pago")
        .values(estado="confirmada", expira_en=None)
    )
    if res_upd.rowcount == 0:
        await session.rollback()
        raise HTTPException(status_code=409, detail="La reserva ya fue pagada o cambió de estado")

    ref = f"PAGO-{int(ahora_dt.timestamp())}"
    session.add(
        Pago(
            reserva_id=r.id,
            zona_nombre=r.zona_nombre,
            user_id=user.sub,
            monto=r.total,
            estado="aprobado",
            referencia=ref,
            fecha=ahora_dt,
        )
    )
    await session.commit()
    return {"estado": "confirmada", "referencia": ref}


@app.post("/v1/reservas/{rid}/cancelar", tags=["Reservas"])
async def cancelar_reserva(
    rid: int,
    user: UsuarioAutenticado = Depends(requerir_scopes("reservas:escribir")),
    session: AsyncSession = Depends(obtener_sesion_db),
):
    r = await session.get(Reserva, rid)
    if not r or r.residente_id != user.sub:
        raise HTTPException(status_code=404, detail="Reserva no encontrada")

    if r.estado not in ("pendiente_pago", "confirmada"):
        raise HTTPException(status_code=409, detail=f"La reserva ya está {r.estado}")

    ahora_dt = now_bogota()
    inicio = slot_start_dt(r.fecha, r.franja)
    if inicio <= ahora_dt:
        raise HTTPException(status_code=409, detail="La reserva ya inició y no se puede cancelar")
    horas_anticipacion = (inicio - ahora_dt).total_seconds() / 3600.0

    zona = await session.get(Zona, r.zona_id)
    min_horas = zona.cancelacion_horas if zona else 48

    reembolso = r.estado == "confirmada" and r.total > 0 and horas_anticipacion >= min_horas
    nuevo_slot = f"{r.slot_key}#cancelada#{r.id}"

    res_upd = await session.execute(
        update(Reserva)
        .where(Reserva.id == r.id, Reserva.activa.is_(True))
        .values(estado="cancelada", activa=False, cancelada_en=ahora_dt, slot_key=nuevo_slot)
    )
    if res_upd.rowcount == 0:
        await session.rollback()
        raise HTTPException(status_code=409, detail="La reserva ya no se encuentra activa")

    if reembolso:
        await session.execute(
            update(Pago)
            .where(Pago.reserva_id == r.id, Pago.estado == "aprobado")
            .values(estado="reembolsado")
        )

    await session.commit()
    return {"estado": "cancelada", "reembolso": reembolso}

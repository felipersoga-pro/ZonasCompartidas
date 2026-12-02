"""BFF Portería: Servicio compuesto (:8003) con agregación paralela, resiliencia y observabilidad."""
import asyncio
from contextlib import asynccontextmanager
import time
from typing import Any, Dict, Optional

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
import httpx
from opentelemetry import propagate

from nucleo.logging_conf import configurar_logger
from nucleo.resiliencia import (
    CircuitBreaker,
    con_fallback,
    con_resiliencia,
    crear_cliente_http,
)
from nucleo.salud import router as salud_router, set_ready_checker
from nucleo.seguridad import (
    TokenConfig,
    UsuarioAutenticado,
    configurar_seguridad,
    requerir_scopes,
)
from nucleo.telemetria import (
    inicializar_telemetria,
    instrumentar_fastapi,
    instrumentar_httpx,
    span_activo_peticion,
)
from .config import BFFConfig

logger = configurar_logger("bff_porteria")

cfg: Optional[BFFConfig] = None
reservas_client: Optional[httpx.AsyncClient] = None
parqueadero_client: Optional[httpx.AsyncClient] = None
breaker_reservas: Optional[CircuitBreaker] = None
breaker_parqueadero: Optional[CircuitBreaker] = None


def get_cfg() -> BFFConfig:
    global cfg
    if cfg is None:
        cfg = BFFConfig()
    return cfg


def _crear_breaker(nombre: str, c: BFFConfig) -> CircuitBreaker:
    return CircuitBreaker(
        nombre=nombre,
        tasa_fallo_umbral=c.breaker_umbral,
        tiempo_reposo=c.breaker_reposo,
        tamano_ventana=c.breaker_ventana,
        muestra_minima=c.breaker_muestra_minima,
    )


def get_breaker_reservas() -> CircuitBreaker:
    global breaker_reservas
    if breaker_reservas is None:
        breaker_reservas = _crear_breaker("reservas_service", get_cfg())
    return breaker_reservas


def get_breaker_parqueadero() -> CircuitBreaker:
    global breaker_parqueadero
    if breaker_parqueadero is None:
        breaker_parqueadero = _crear_breaker("parqueadero_service", get_cfg())
    return breaker_parqueadero


def get_reservas_client() -> httpx.AsyncClient:
    global reservas_client
    if reservas_client is None:
        c = get_cfg()
        reservas_client = crear_cliente_http(
            timeout_conexion_s=c.timeout_conexion_ms / 1000.0,
            timeout_lectura_s=c.timeout_lectura_ms / 1000.0,
        )
    return reservas_client


def get_parqueadero_client() -> httpx.AsyncClient:
    global parqueadero_client
    if parqueadero_client is None:
        c = get_cfg()
        parqueadero_client = crear_cliente_http(
            timeout_conexion_s=c.timeout_conexion_ms / 1000.0,
            timeout_lectura_s=c.timeout_lectura_ms / 1000.0,
        )
    return parqueadero_client


def _cabeceras_downstream(auth_header: str) -> Dict[str, str]:
    """Construye cabeceras downstream con Authorization y traceparent W3C."""
    headers: Dict[str, str] = {}
    if auth_header:
        headers["Authorization"] = auth_header
    propagate.inject(headers)
    return headers


@asynccontextmanager
async def lifespan(app: FastAPI):
    global cfg, reservas_client, parqueadero_client, breaker_reservas, breaker_parqueadero
    try:
        cfg = BFFConfig()
    except Exception as e:
        logger.error(f"Error cargando configuración BFF: {e}")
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

    inicializar_telemetria("bff_porteria", otlp_endpoint=cfg.otlp_endpoint)
    instrumentar_httpx()

    breaker_reservas = _crear_breaker("reservas_service", cfg)
    breaker_parqueadero = _crear_breaker("parqueadero_service", cfg)

    reservas_client = crear_cliente_http(
        timeout_conexion_s=cfg.timeout_conexion_ms / 1000.0,
        timeout_lectura_s=cfg.timeout_lectura_ms / 1000.0,
    )
    parqueadero_client = crear_cliente_http(
        timeout_conexion_s=cfg.timeout_conexion_ms / 1000.0,
        timeout_lectura_s=cfg.timeout_lectura_ms / 1000.0,
    )

    async def bff_ready() -> bool:
        return True

    set_ready_checker(bff_ready)
    try:
        yield
    finally:
        if reservas_client:
            await reservas_client.aclose()
            reservas_client = None
        if parqueadero_client:
            await parqueadero_client.aclose()
            parqueadero_client = None


app = FastAPI(title="BFF Portería", version="1.0.0", lifespan=lifespan)
instrumentar_fastapi(app)
app.include_router(salud_router)


@app.middleware("http")
async def registrar_peticion_json(request: Request, call_next):
    with span_activo_peticion(request, "bff_porteria"):
        t0 = time.perf_counter()
        response: Response = await call_next(request)
        dur_ms = (time.perf_counter() - t0) * 1000.0
        logger.info(f"{request.method} {request.url.path} -> {response.status_code} ({dur_ms:.1f} ms)")
        return response


async def consultar_reservas_hoy(auth_header: str) -> Any:
    c = get_cfg()
    client = get_reservas_client()
    base_url = c.reservas_url.rstrip("/")

    async def _call():
        resp = await client.get(
            f"{base_url}/v1/reservas/hoy",
            headers=_cabeceras_downstream(auth_header),
        )
        resp.raise_for_status()
        return resp.json()

    return await con_resiliencia(
        get_breaker_reservas(),
        _call,
        max_intentos=c.reintentos_max,
        base_delay=min(0.05, c.backoff_techo),
        max_delay=c.backoff_techo,
    )


async def consultar_parqueadero_activos(auth_header: str) -> Optional[Dict[str, Any]]:
    c = get_cfg()
    client = get_parqueadero_client()
    base_url = c.parqueadero_url.rstrip("/")

    async def _call():
        resp = await client.get(
            f"{base_url}/v1/parqueadero/activos",
            headers=_cabeceras_downstream(auth_header),
        )
        resp.raise_for_status()
        return resp.json()

    async def _resiliente():
        return await con_resiliencia(
            get_breaker_parqueadero(),
            _call,
            max_intentos=c.reintentos_max,
            base_delay=min(0.05, c.backoff_techo),
            max_delay=c.backoff_techo,
        )

    # con_fallback NO silencia 4xx; propaga 401/403/4xx
    return await con_fallback(_resiliente, fallback_value=None)


@app.get("/v1/panel", tags=["Panel"])
async def panel_porteria_v1(
    request: Request,
    response: Response,
    user: UsuarioAutenticado = Depends(requerir_scopes("panel:leer")),
):
    c = get_cfg()
    auth_header = request.headers.get("Authorization", "")

    try:
        async with asyncio.timeout(c.gather_timeout):
            resultados = await asyncio.gather(
                consultar_reservas_hoy(auth_header),
                consultar_parqueadero_activos(auth_header),
                return_exceptions=True,
            )
    except TimeoutError:
        logger.error(f"Timeout global en gather del panel superó {c.gather_timeout}s")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Tiempo de espera agotado al consultar servicios upstream",
        )
    except Exception as exc:
        logger.error(f"Error inesperado en gather del panel: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Error en servicios upstream",
        )

    reservas_res, parqueadero_res = resultados

    # Un 4xx del core de reservas se propaga tal cual, nunca 503
    if isinstance(reservas_res, httpx.HTTPStatusError):
        st = reservas_res.response.status_code
        if 400 <= st < 500:
            raise HTTPException(status_code=st, detail=f"Error en servicio de reservas: {st}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Servicio crítico de reservas no disponible",
        )

    if isinstance(reservas_res, Exception):
        logger.error(f"Falla crítica en reservas_service: {reservas_res}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Servicio crítico de reservas no disponible",
        )

    # Un 4xx del core de parqueadero se propaga y NO se oculta como degradación
    if isinstance(parqueadero_res, httpx.HTTPStatusError):
        st = parqueadero_res.response.status_code
        if 400 <= st < 500:
            raise HTTPException(status_code=st, detail=f"Error en servicio de parqueadero: {st}")

    degradado = False
    parqueadero_data = None

    if isinstance(parqueadero_res, Exception) or parqueadero_res is None:
        degradado = True
        response.headers["X-Degradado"] = "parqueadero"
        logger.warning("Respuesta degradada: parqueadero_service no disponible")
    else:
        parqueadero_data = parqueadero_res

    return {
        "degradado": degradado,
        "reservas_hoy": reservas_res,
        "parqueadero": parqueadero_data,
    }


@app.get("/v0/panel", tags=["Panel"])
async def panel_porteria_v0(
    request: Request,
    response: Response,
    user: UsuarioAutenticado = Depends(requerir_scopes("panel:leer")),
):
    response.headers["Deprecation"] = "true"
    response.headers["Sunset"] = "Wed, 31 Dec 2026 23:59:59 GMT"
    response.headers["Link"] = '</v1/panel>; rel="successor-version"'
    return await panel_porteria_v1(request, response, user)

"""Cliente HTTP con pool, timeouts, reintentos con backoff/jitter y Circuit Breaker (D1, D2, D3, D4, D3/E1)."""
import asyncio
import enum
import random
import time
from typing import Any, Callable, Coroutine, Dict, List, Optional, TypeVar
import httpx

from nucleo.logging_conf import configurar_logger

logger = configurar_logger("nucleo.resiliencia")

T = TypeVar("T")


def crear_cliente_http(
    timeout_conexion_s: float = 15.0,
    timeout_lectura_s: float = 60.0,
    max_conexiones: int = 50,
    max_keepalive: int = 20,
) -> httpx.AsyncClient:
    """Crea un httpx.AsyncClient con pool propio y timeouts estrictos (nunca None)."""
    limits = httpx.Limits(
        max_connections=max_conexiones,
        max_keepalive_connections=max_keepalive,
        keepalive_expiry=30.0,
    )
    timeout = httpx.Timeout(
        timeout=timeout_lectura_s,
        connect=timeout_conexion_s,
        read=timeout_lectura_s,
        write=timeout_lectura_s,
    )
    return httpx.AsyncClient(limits=limits, timeout=timeout)


def es_error_transitorio(exc: Exception) -> bool:
    """Solo errores de conexión, timeout o HTTP 502/503/504 son transitorios. 4xx nunca lo es."""
    if isinstance(
        exc,
        (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.ReadTimeout,
            httpx.WriteTimeout,
            httpx.PoolTimeout,
            httpx.RemoteProtocolError,
        ),
    ):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in (502, 503, 504)
    return False


async def con_reintento(
    coro_func: Callable[[], Coroutine[Any, Any, T]],
    max_intentos: int = 2,
    base_delay: float = 0.05,
    max_delay: float = 0.1,
    sleep_func: Callable[[float], Coroutine[Any, Any, None]] = asyncio.sleep,
) -> T:
    """Ejecuta una corrutina con backoff exponencial y full jitter ante fallos transitorios (D2)."""
    intento = 0
    while True:
        intento += 1
        try:
            return await coro_func()
        except Exception as exc:
            if intento >= max_intentos or not es_error_transitorio(exc):
                raise exc

            # Full jitter: random entre 0 y min(max_delay, base_delay * 2^(intento - 1))
            techo = min(max_delay, base_delay * (2 ** (intento - 1)))
            espera = random.uniform(0, techo)
            logger.warning(f"Reintento {intento}/{max_intentos} tras {espera:.3f}s por error: {exc}")
            await sleep_func(espera)


class EstadoBreaker(enum.Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitoAbiertoError(Exception):
    """Lanzada cuando el breaker está OPEN y no permite llamadas."""
    pass


# Registro global de breakers para endpoint de salud /health/breakers (11)
_registro_breakers: Dict[str, "CircuitBreaker"] = {}


def registrar_breaker(breaker: "CircuitBreaker") -> None:
    _registro_breakers[breaker.nombre] = breaker


def obtener_estado_breakers() -> Dict[str, str]:
    """Devuelve diccionario {nombre: estado} sin datos sensibles."""
    return {nombre: b.estado.value for nombre, b in _registro_breakers.items()}


class CircuitBreaker:
    """Circuit Breaker de 3 estados (D3) con reloj inyectable y logs JSON (11).
    4xx no cuenta como fallo.
    """

    def __init__(
        self,
        nombre: str,
        tasa_fallo_umbral: float = 0.5,
        tiempo_reposo: float = 5.0,
        tamano_ventana: int = 10,
        muestra_minima: int = 4,
        reloj: Callable[[], float] = time.time,
    ):
        self.nombre = nombre
        self.tasa_fallo_umbral = tasa_fallo_umbral
        self.tiempo_reposo = tiempo_reposo
        self.tamano_ventana = tamano_ventana
        self.muestra_minima = muestra_minima
        self.reloj = reloj

        self.estado = EstadoBreaker.CLOSED
        self.historial: List[bool] = []  # True = éxito, False = fallo
        self.tiempo_apertura: float = 0.0
        registrar_breaker(self)

    def _cambiar_estado(self, nuevo_estado: EstadoBreaker, razon: str = ""):
        if self.estado != nuevo_estado:
            antiguo = self.estado.value
            self.estado = nuevo_estado
            logger.info(f"CircuitBreaker {self.nombre} transicionó de {antiguo} a {nuevo_estado.value}. {razon}".strip())

    def registrar_exito(self):
        if self.estado == EstadoBreaker.HALF_OPEN:
            # En HALF_OPEN, un éxito lo pasa a CLOSED
            self._cambiar_estado(EstadoBreaker.CLOSED, razon="Prueba en HALF_OPEN exitosa")
            self.historial.clear()
        self._agregar_resultado(True)

    def registrar_fallo(self, exc: Exception):
        # Un 4xx NO cuenta como fallo (D3)
        if isinstance(exc, httpx.HTTPStatusError) and 400 <= exc.response.status_code < 500:
            return

        if self.estado == EstadoBreaker.HALF_OPEN:
            # En HALF_OPEN, cualquier fallo real lo regresa inmediatamente a OPEN
            self.tiempo_apertura = self.reloj()
            self._cambiar_estado(EstadoBreaker.OPEN, razon=f"Fallo en prueba HALF_OPEN: {exc}")
            return

        self._agregar_resultado(False)
        self._evaluar_apertura()

    def _agregar_resultado(self, exito: bool):
        self.historial.append(exito)
        if len(self.historial) > self.tamano_ventana:
            self.historial.pop(0)

    def _evaluar_apertura(self):
        if len(self.historial) >= self.muestra_minima:
            fallos = self.historial.count(False)
            tasa = fallos / len(self.historial)
            if tasa >= self.tasa_fallo_umbral:
                self.tiempo_apertura = self.reloj()
                self._cambiar_estado(EstadoBreaker.OPEN, razon=f"Tasa de fallos {tasa:.2f} excedió umbral {self.tasa_fallo_umbral}")

    def verificar_acceso(self):
        ahora = self.reloj()
        if self.estado == EstadoBreaker.OPEN:
            if ahora - self.tiempo_apertura >= self.tiempo_reposo:
                self._cambiar_estado(EstadoBreaker.HALF_OPEN, razon="Tiempo de reposo superado, probando disponibilidad")
            else:
                raise CircuitoAbiertoError(f"Circuito {self.nombre} abierto")

    async def ejecutar(self, coro_func: Callable[[], Coroutine[Any, Any, T]]) -> T:
        self.verificar_acceso()
        try:
            res = await coro_func()
            self.registrar_exito()
            return res
        except Exception as exc:
            self.registrar_fallo(exc)
            raise exc


async def con_resiliencia(
    breaker: CircuitBreaker,
    llamada: Callable[[], Coroutine[Any, Any, T]],
    max_intentos: int = 3,
    base_delay: float = 0.05,
    max_delay: float = 0.2,
    sleep_func: Callable[[float], Coroutine[Any, Any, None]] = asyncio.sleep,
) -> T:
    """Composición: breaker(retry(llamada)) (D3)."""
    async def _invocacion():
        return await con_reintento(
            llamada,
            max_intentos=max_intentos,
            base_delay=base_delay,
            max_delay=max_delay,
            sleep_func=sleep_func,
        )

    return await breaker.ejecutar(_invocacion)


async def con_fallback(
    coro_func: Callable[[], Coroutine[Any, Any, T]],
    fallback_value: T,
    on_error: Optional[Callable[[Exception], None]] = None,
) -> T:
    """Ejecuta una corrutina y si falla devuelve fallback.
    Item 10: NO aplica fallback a 4xx; propaga 401/403/4xx.
    """
    try:
        return await coro_func()
    except httpx.HTTPStatusError as exc:
        if 400 <= exc.response.status_code < 500:
            raise exc
        if on_error:
            on_error(exc)
        return fallback_value
    except Exception as exc:
        if on_error:
            on_error(exc)
        return fallback_value

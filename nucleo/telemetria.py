"""Instrumentación y configuración OpenTelemetry idempotente con propagación W3C y sanitización PII."""
from contextlib import contextmanager
import logging
from typing import Iterator, Optional

from fastapi import FastAPI, Request
from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource, SERVICE_NAME
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)

from nucleo.logging_conf import enmascarar_pii

_URL_ATTRS = {"http.target", "http.url", "url.path", "url.full"}


class PiiSanitizerSpanProcessor(SpanProcessor):
    """Elimina atributos de URL sensibles y enmascara PII (placas y teléfonos) antes de exportar."""

    def on_start(self, span, parent_context=None):
        pass

    def on_end(self, span: ReadableSpan):
        if not span.attributes:
            return
        attrs_modificados = {}
        for k, v in span.attributes.items():
            if k in _URL_ATTRS:
                continue
            if isinstance(v, str):
                attrs_modificados[k] = enmascarar_pii(v)
            else:
                attrs_modificados[k] = v
        span._attributes = attrs_modificados


def silenciar_access_logs_uvicorn() -> None:
    """Silencia el access log por defecto de uvicorn para no filtrar placas en consola."""
    uv_access = logging.getLogger("uvicorn.access")
    uv_access.setLevel(logging.WARNING)
    uv_access.disabled = True


def inicializar_telemetria(
    nombre_servicio: str,
    otlp_endpoint: Optional[str] = None,
    usar_consola: bool = False,
    extra_exporter: Optional[SpanExporter] = None,
) -> TracerProvider:
    """Configura OpenTelemetry de forma idempotente.

    - Si ya existe un TracerProvider SDK global, lo reutiliza sin volver a fijarlo ni emitir avisos.
    - Con ZC_OTLP_ENDPOINT vacío NO añade ConsoleSpanExporter ni exportador OTLP.
    - Garantiza PiiSanitizerSpanProcessor registrado una sola vez.
    """
    silenciar_access_logs_uvicorn()

    actual = trace.get_tracer_provider()
    if isinstance(actual, TracerProvider):
        provider = actual
    else:
        recurso = Resource.create({SERVICE_NAME: nombre_servicio})
        provider = TracerProvider(resource=recurso)
        trace.set_tracer_provider(provider)

    if not getattr(provider, "_zc_pii_registrado", False):
        provider.add_span_processor(PiiSanitizerSpanProcessor())
        setattr(provider, "_zc_pii_registrado", True)

    endpoint_limpio = (otlp_endpoint or "").strip()
    if endpoint_limpio:
        endpoints_reg = getattr(provider, "_zc_otlp_endpoints", set())
        if endpoint_limpio not in endpoints_reg:
            try:
                otlp_exporter = OTLPSpanExporter(endpoint=endpoint_limpio, insecure=True)
                provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
                endpoints_reg.add(endpoint_limpio)
                setattr(provider, "_zc_otlp_endpoints", endpoints_reg)
            except Exception:
                pass

    if extra_exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(extra_exporter))
    elif usar_consola and not getattr(provider, "_zc_consola_registrada", False):
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        setattr(provider, "_zc_consola_registrada", True)

    return provider


@contextmanager
def span_activo_peticion(request: Request, nombre_servicio: str) -> Iterator[None]:
    """Garantiza un span SDK válido durante toda la petición (incluyendo el log de acceso).

    Si ya existe un span válido (de FastAPIInstrumentor o de un contexto padre), lo reutiliza.
    Si no existe, inicializa telemetría idempotente, extrae traceparent W3C de las cabeceras
    entrantes y abre un span de servidor.
    """
    span_actual = trace.get_current_span()
    ctx_actual = span_actual.get_span_context() if span_actual else None
    if ctx_actual and ctx_actual.is_valid:
        yield
        return

    inicializar_telemetria(nombre_servicio, otlp_endpoint="")
    ctx_entrante = propagate.extract(dict(request.headers))
    ruta_segura = enmascarar_pii(request.url.path)
    tracer = trace.get_tracer(nombre_servicio)
    with tracer.start_as_current_span(f"{request.method} {ruta_segura}", context=ctx_entrante):
        yield


def resetear_telemetria_para_pruebas() -> None:
    """Restablece el TracerProvider global de OpenTelemetry entre pruebas para aislamiento hermético."""
    actual = trace.get_tracer_provider()
    if isinstance(actual, TracerProvider):
        try:
            actual.shutdown()
        except Exception:
            pass
    trace._TRACER_PROVIDER = None
    trace._TRACER_PROVIDER_SET_ONCE._done = False


def instrumentar_fastapi(app: FastAPI) -> None:
    """Instrumenta FastAPI con OpenTelemetry."""
    FastAPIInstrumentor.instrument_app(app)


def instrumentar_httpx() -> None:
    """Instrumenta clientes httpx para propagar traceparent W3C automáticamente."""
    HTTPXClientInstrumentor().instrument()

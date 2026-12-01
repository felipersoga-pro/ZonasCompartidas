"""Instrumentación y configuración OpenTelemetry (E2, E3, 5)."""
import re
import logging
from typing import Optional
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider, SpanProcessor, ReadableSpan
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    ConsoleSpanExporter,
    SpanExporter,
)
from opentelemetry.sdk.resources import Resource, SERVICE_NAME
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from nucleo.logging_conf import enmascarar_pii

_URL_ATTRS = {"http.target", "http.url", "url.path", "url.full"}


# 5: SpanProcessor que elimina http.target/http.url y enmascara PII (placas y teléfonos)
class PiiSanitizerSpanProcessor(SpanProcessor):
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
        # Actualizar atributos internos antes de la exportación
        span._attributes = attrs_modificados


def silenciar_access_logs_uvicorn():
    """5: Silencia el access log de uvicorn para no filtrar placas en consola."""
    uv_access = logging.getLogger("uvicorn.access")
    uv_access.setLevel(logging.WARNING)
    uv_access.disabled = True


def inicializar_telemetria(
    nombre_servicio: str,
    otlp_endpoint: Optional[str] = None,
    usar_consola: bool = False,
    extra_exporter: Optional[SpanExporter] = None,
) -> TracerProvider:
    """Configura OpenTelemetry con propagación W3C traceparent y OTLP opcional.

    - Con ZC_OTLP_ENDPOINT vacío NO se exporta nada (sin ConsoleSpanExporter por defecto).
    - Sin etiquetas de alta cardinalidad y con sanitización de PII en spans.
    """
    silenciar_access_logs_uvicorn()
    recurso = Resource.create({SERVICE_NAME: nombre_servicio})
    provider = TracerProvider(resource=recurso)

    # Añadir sanitizador de PII primero para limpiar atributos antes de cualquier exportación
    provider.add_span_processor(PiiSanitizerSpanProcessor())

    endpoint_limpio = (otlp_endpoint or "").strip()
    if endpoint_limpio:
        try:
            otlp_exporter = OTLPSpanExporter(endpoint=endpoint_limpio, insecure=True)
            provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
        except Exception:
            pass

    if extra_exporter:
        provider.add_span_processor(SimpleSpanProcessor(extra_exporter))
    elif usar_consola:
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))

    trace.set_tracer_provider(provider)
    return provider


def instrumentar_fastapi(app: FastAPI):
    """Instrumenta FastAPI con OpenTelemetry."""
    FastAPIInstrumentor.instrument_app(app)


def instrumentar_httpx():
    """Instrumenta clientes httpx para propagar traceparent W3C automáticamente."""
    HTTPXClientInstrumentor().instrument()

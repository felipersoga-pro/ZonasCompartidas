"""Logging estructurado en JSON con trace_id, span_id y enmascaramiento de PII (E1)."""
import json
import logging
import re
import sys
from typing import Any, Dict
from opentelemetry import trace


# Expresiones regulares para enmascaramiento
# Placas colombianas habituales: 3 letras y 3 dígitos o 3 letras, 2 dígitos y 1 letra (ej: ABC123, ABC-123, ABC12D)
PLACA_REGEX = re.compile(r"\b([A-Z]{3})[-\s]?([0-9]{2,3}[A-Z]?)\b", re.IGNORECASE)
# Teléfonos: 7 a 10 dígitos (ej: 3001234567)
TEL_REGEX = re.compile(r"\b(\+?57)?([0-9]{2,3})([0-9]{4,6})([0-9]{2})\b")


def enmascarar_pii(texto: str) -> str:
    """Enmascara placas (ej: ABC***) y teléfonos (ej: 300****56)."""
    if not isinstance(texto, str):
        return texto
    # Enmascarar placas: deja primeras 3 letras, oculta resto
    res = PLACA_REGEX.sub(r"\1***", texto)
    # Enmascarar teléfonos: oculta dígitos medios
    res = TEL_REGEX.sub(r"***-***-\4", res)
    return res


def enmascarar_dict(d: Any) -> Any:
    if isinstance(d, dict):
        return {k: enmascarar_dict(v) for k, v in d.items()}
    elif isinstance(d, list):
        return [enmascarar_dict(v) for v in d]
    elif isinstance(d, str):
        return enmascarar_pii(d)
    return d


class JsonLogFormatter(logging.Formatter):
    """Formateador que emite logs JSON con contexto de OpenTelemetry y PII enmascarada."""

    def format(self, record: logging.LogRecord) -> str:
        span = trace.get_current_span()
        ctx = span.get_span_context() if span else None

        trace_id = format(ctx.trace_id, "032x") if ctx and ctx.is_valid else None
        span_id = format(ctx.span_id, "016x") if ctx and ctx.is_valid else None

        msg = record.getMessage()
        msg_limpio = enmascarar_pii(msg)

        log_record: Dict[str, Any] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": msg_limpio,
            "trace_id": trace_id,
            "span_id": span_id,
        }

        if record.exc_info:
            log_record["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_record, ensure_ascii=False)


def configurar_logger(nombre: str = "app", nivel: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(nombre)
    logger.setLevel(nivel)
    logger.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())
    logger.addHandler(handler)
    logger.propagate = False
    return logger

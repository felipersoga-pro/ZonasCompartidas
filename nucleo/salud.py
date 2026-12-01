"""Endpoints de salud para Kubernetes / Docker (B2, D3/E1)."""
from typing import Awaitable, Callable, Optional
from fastapi import APIRouter, Response, status
from nucleo.resiliencia import obtener_estado_breakers

router = APIRouter(prefix="/health", tags=["Salud"])

# Checker de readiness inyectable por cada servicio (ej. probar conexión a SQLite local)
_ready_checker: Optional[Callable[[], Awaitable[bool]]] = None


def set_ready_checker(checker: Callable[[], Awaitable[bool]]) -> None:
    global _ready_checker
    _ready_checker = checker


@router.get("/live", status_code=status.HTTP_200_OK)
async def liveness():
    """Liveness probe: el proceso está vivo. Siempre devuelve 200."""
    return {"status": "live"}


@router.get("/startup", status_code=status.HTTP_200_OK)
async def startup():
    """Startup probe: indica que el servicio arrancó."""
    return {"status": "started"}


@router.get("/ready")
async def readiness(response: Response):
    """Readiness probe: solo verifica recursos propios (ej. SQLite local).
    Nunca consulta servicios externos. Si falla el recurso propio responde 503.
    """
    if _ready_checker is not None:
        try:
            ok = await _ready_checker()
            if not ok:
                response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
                return {"status": "unready", "error": "db_check_failed"}
        except Exception as e:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return {"status": "unready", "error": str(e)}

    return {"status": "ready"}


@router.get("/breakers", status_code=status.HTTP_200_OK)
async def health_breakers():
    """D3/E1: Estado de cada circuit breaker sin datos sensibles."""
    return {"breakers": obtener_estado_breakers()}

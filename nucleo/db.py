"""Capa de persistencia asíncrona con SQLAlchemy 2 + asyncpg (y aiosqlite solo para pruebas)."""
import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import MetaData, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def normalizar_url(url: str) -> Tuple[str, Dict[str, Any]]:
    """Normaliza una URL de base de datos para SQLAlchemy async.

    - Convierte postgresql:// (o postgres://) en postgresql+asyncpg://.
    - Traduce sslmode=require (y variantes SSL) a connect_args['ssl'] = True.
    - Descarta channel_binding y sslmode de la query string (incompatibles con asyncpg).
    - Configura connect timeout de 30 s en PostgreSQL.
    - En SQLite convierte sqlite:// en sqlite+aiosqlite://.
    """
    limpia = url.strip()
    if limpia.startswith("postgres://"):
        limpia = "postgresql+asyncpg://" + limpia[len("postgres://"):]
    elif limpia.startswith("postgresql://"):
        limpia = "postgresql+asyncpg://" + limpia[len("postgresql://"):]
    elif limpia.startswith("postgresql+psycopg2://"):
        limpia = "postgresql+asyncpg://" + limpia[len("postgresql+psycopg2://"):]
    elif limpia.startswith("postgresql+psycopg://"):
        limpia = "postgresql+asyncpg://" + limpia[len("postgresql+psycopg://"):]
    elif limpia.startswith("sqlite://") and not limpia.startswith("sqlite+aiosqlite://"):
        limpia = "sqlite+aiosqlite://" + limpia[len("sqlite://"):]

    connect_args: Dict[str, Any] = {}

    if limpia.startswith("postgresql+asyncpg://"):
        partes = urlsplit(limpia)
        params_filtrados = []
        for clave, valor in parse_qsl(partes.query, keep_blank_values=True):
            c_low = clave.lower()
            if c_low == "sslmode":
                v_low = valor.lower()
                if v_low in ("require", "verify-ca", "verify-full", "prefer"):
                    connect_args["ssl"] = True
                elif v_low == "disable":
                    connect_args["ssl"] = False
                continue
            if c_low == "channel_binding":
                continue
            params_filtrados.append((clave, valor))

        nueva_query = urlencode(params_filtrados)
        limpia = urlunsplit((partes.scheme, partes.netloc, partes.path, nueva_query, partes.fragment))
        connect_args["timeout"] = 30

    return limpia, connect_args


def _ruta_archivo_sqlite(url_normalizada: str) -> str | None:
    """Devuelve la ruta en disco si la URL es SQLite basada en archivo, o None si es memoria/PG."""
    prefijo = "sqlite+aiosqlite:///"
    if not url_normalizada.startswith(prefijo):
        return None
    ruta = url_normalizada[len(prefijo):].split("?", 1)[0]
    if not ruta or ruta == ":memory:" or ruta.startswith("file::memory:"):
        return None
    return ruta


class GestorDB:
    """Administra el engine async, el pool de conexiones y sesiones por petición de un servicio."""

    def __init__(self, database_url: str, metadata: MetaData):
        self.url_original = database_url
        self.url_normalizada, self.connect_args = normalizar_url(database_url)
        self.metadata = metadata
        self.es_postgres = self.url_normalizada.startswith("postgresql+asyncpg://")

        kwargs: Dict[str, Any] = {"connect_args": self.connect_args}
        if self.es_postgres:
            kwargs.update(
                pool_pre_ping=True,
                pool_recycle=240,
                pool_size=3,
                max_overflow=2,
            )

        self.engine: AsyncEngine = create_async_engine(self.url_normalizada, **kwargs)
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine,
            expire_on_commit=False,
            class_=AsyncSession,
        )

    async def crear_tablas(self) -> None:
        """Crea las tablas del servicio de forma idempotente."""
        ruta_sqlite = _ruta_archivo_sqlite(self.url_normalizada)
        if ruta_sqlite:
            parent = os.path.dirname(ruta_sqlite)
            if parent and not os.path.exists(parent):
                os.makedirs(parent, exist_ok=True)
        async with self.engine.begin() as conn:
            await conn.run_sync(self.metadata.create_all)

    @asynccontextmanager
    async def sesion(self) -> AsyncIterator[AsyncSession]:
        """Provee una sesión asíncrona por petición y garantiza su cierre."""
        async with self.session_factory() as session:
            yield session

    async def obtener_sesion(self) -> AsyncIterator[AsyncSession]:
        """Dependencia FastAPI que entrega una sesión por petición."""
        async with self.session_factory() as session:
            yield session

    async def sonda(self, timeout_segundos: float = 5.0) -> bool:
        """Ejecuta SELECT 1 sobre la base PROPIA. Nunca consulta otros servicios ni crea archivos SQLite."""
        ruta_sqlite = _ruta_archivo_sqlite(self.url_normalizada)
        if ruta_sqlite and not os.path.isfile(ruta_sqlite):
            return False

        async def _ping() -> bool:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True

        try:
            return await asyncio.wait_for(_ping(), timeout=timeout_segundos)
        except Exception:
            return False

    async def cerrar(self) -> None:
        """Libera el pool de conexiones al apagar el servicio."""
        await self.engine.dispose()

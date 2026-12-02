"""Pruebas unitarias para el módulo nucleo (B1, B2, D2, D3, D4, E1, F1, F2 y correcciones 2, 5, 6, 7, 10, 11)."""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time
from pathlib import Path
import pytest
from pydantic import ValidationError, SecretStr
from fastapi import FastAPI, Depends, HTTPException, status
from httpx import AsyncClient, ASGITransport, HTTPStatusError, Request, Response
import jwt

from nucleo.config import BaseConfig
from nucleo.salud import router as salud_router, set_ready_checker
from nucleo.logging_conf import configurar_logger, enmascarar_pii
from nucleo.db import GestorDB, normalizar_url
from sqlalchemy import MetaData, Table, Column, Integer
from nucleo.seguridad import (
    TokenConfig,
    configurar_seguridad,
    decodificar_token,
    obtener_usuario_actual,
    requerir_scopes,
)
from nucleo.resiliencia import (
    CircuitBreaker,
    EstadoBreaker,
    CircuitoAbiertoError,
    con_reintento,
    con_fallback,
    con_resiliencia,
)
from nucleo.telemetria import inicializar_telemetria
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry import trace
from tools.emitir_token import emitir_token, guardar_claves, publica_en_una_linea, _parsear_hasta
from tests.conftest import RSA_PRIVADA_TEST, RSA_PUBLICA_TEST, RSA_PUBLICA_UNA_LINEA


# ==================== B1: BaseConfig estricta ====================
class ServicioConfigTest(BaseConfig):
    database_url: SecretStr
    jwt_issuer: str


def test_b1_config_falla_si_falta_variable(monkeypatch):
    """B1: BaseSettings falla al arrancar si falta una variable obligatoria."""
    monkeypatch.delenv("ZC_DATABASE_URL", raising=False)
    monkeypatch.delenv("ZC_JWT_ISSUER", raising=False)
    with pytest.raises(ValidationError):
        ServicioConfigTest()


def test_b1_config_ok_con_variables(monkeypatch):
    """B1: Carga variables con prefijo ZC_ y SecretStr."""
    monkeypatch.setenv("ZC_DATABASE_URL", "postgresql://USUARIO:CLAVE@HOST/db")
    monkeypatch.setenv("ZC_JWT_ISSUER", "zonas.local")
    cfg = ServicioConfigTest()
    assert cfg.database_url.get_secret_value() == "postgresql://USUARIO:CLAVE@HOST/db"
    assert cfg.jwt_issuer == "zonas.local"


def test_b1_config_umbrales_obligatorios_por_servicio(monkeypatch):
    """1 & 6: Umbrales (hold_minutes, capacidad, tarifa, timeouts) sin defaults en código."""
    from reservas_service.config import ReservasConfig
    from parqueadero_service.config import ParqueaderoConfig
    from bff_porteria.config import BFFConfig

    monkeypatch.delenv("ZC_HOLD_MINUTES", raising=False)
    with pytest.raises(ValidationError):
        ReservasConfig()

    monkeypatch.setenv("ZC_HOLD_MINUTES", "15")
    monkeypatch.delenv("ZC_DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        ReservasConfig()
    with pytest.raises(ValidationError):
        ParqueaderoConfig()

    monkeypatch.setenv("ZC_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    monkeypatch.delenv("ZC_CAPACIDAD_PARQUEADERO", raising=False)
    with pytest.raises(ValidationError):
        ParqueaderoConfig()

    monkeypatch.delenv("ZC_TIMEOUT_CONEXION_MS", raising=False)
    with pytest.raises(ValidationError):
        BFFConfig()

    monkeypatch.setenv("ZC_TIMEOUT_CONEXION_MS", "15000")
    monkeypatch.delenv("ZC_BREAKER_UMBRAL", raising=False)
    with pytest.raises(ValidationError):
        BFFConfig()


# ==================== B2 / Fase 1: normalizar_url y GestorDB.sonda ====================
def test_fase1_normalizar_url_postgres_neon():
    """normalizar_url convierte postgresql:// a asyncpg, sslmode=require a ssl=True y descarta channel_binding."""
    url_raw = "postgresql://USUARIO:CLAVE@ep-demo.us-east-1.aws.neon.tech/zonas_reservas?sslmode=require&channel_binding=require"
    url_norm, connect_args = normalizar_url(url_raw)
    assert url_norm.startswith("postgresql+asyncpg://")
    assert "sslmode" not in url_norm
    assert "channel_binding" not in url_norm
    assert connect_args["ssl"] is True
    assert connect_args["timeout"] == 30


@pytest.mark.asyncio
async def test_b2_check_health_db_sonda_falla_si_no_existe_archivo_o_url_mala(tmp_path):
    """B2/Fase 1: sonda() falla si archivo SQLite no existe (sin crearlo), pasa tras crear_tablas y falla con PG erróneo."""
    md = MetaData()
    Table("demo", md, Column("id", Integer, primary_key=True))

    ruta_inexistente = tmp_path / "inexistente.db"
    gestor = GestorDB(f"sqlite+aiosqlite:///{ruta_inexistente.as_posix()}", md)
    try:
        assert await gestor.sonda() is False
        assert not ruta_inexistente.exists()

        await gestor.crear_tablas()
        assert await gestor.sonda() is True
    finally:
        await gestor.cerrar()

    # Cadena PostgreSQL errónea -> sonda() devuelve False rápido (503 en /health/ready)
    gestor_malo = GestorDB("postgresql://mal:mal@127.0.0.1:1/inexistente", md)
    try:
        assert await gestor_malo.sonda(timeout_segundos=1.5) is False
    finally:
        await gestor_malo.cerrar()


@pytest.mark.asyncio
async def test_b2_salud_live_siempre_200_y_ready_503_si_falla_db():
    """B2: /health/live siempre 200; /health/ready devuelve 503 si falla recurso propio."""
    app = FastAPI()
    app.include_router(salud_router)

    async def db_saludable():
        return True

    set_ready_checker(db_saludable)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp_live = await client.get("/health/live")
        assert resp_live.status_code == 200
        assert resp_live.json() == {"status": "live"}

        resp_ready = await client.get("/health/ready")
        assert resp_ready.status_code == 200
        assert resp_ready.json() == {"status": "ready"}

    async def db_caida():
        return False

    set_ready_checker(db_caida)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp_live2 = await client.get("/health/live")
        assert resp_live2.status_code == 200

        resp_ready2 = await client.get("/health/ready")
        assert resp_ready2.status_code == 503
        assert resp_ready2.json()["status"] == "unready"


# ==================== D2: Reintentos ====================
@pytest.mark.asyncio
async def test_d2_4xx_no_se_reintenta_y_tope_espera():
    """D2: Un 4xx no se reintenta; esperas respetan el tope."""
    intentos = 0
    tiempos_dormidos = []

    async def dormir_simulado(s: float):
        tiempos_dormidos.append(s)

    req = Request("GET", "http://test")
    resp_404 = Response(status_code=404, request=req)
    err_404 = HTTPStatusError("Not found", request=req, response=resp_404)

    async def operacion_404():
        nonlocal intentos
        intentos += 1
        raise err_404

    with pytest.raises(HTTPStatusError):
        await con_reintento(operacion_404, max_intentos=3, sleep_func=dormir_simulado)

    assert intentos == 1
    assert len(tiempos_dormidos) == 0

    intentos_503 = 0
    resp_503 = Response(status_code=503, request=req)
    err_503 = HTTPStatusError("Unavailable", request=req, response=resp_503)

    async def operacion_503():
        nonlocal intentos_503
        intentos_503 += 1
        raise err_503

    max_delay = 0.1
    with pytest.raises(HTTPStatusError):
        await con_reintento(
            operacion_503,
            max_intentos=2,
            base_delay=0.05,
            max_delay=max_delay,
            sleep_func=dormir_simulado,
        )

    assert intentos_503 == 2
    assert len(tiempos_dormidos) == 1
    for t in tiempos_dormidos:
        assert t <= max_delay

    # HTTP 500 NO es transitorio (solo conexión, timeout y 502/503/504)
    intentos_500 = 0
    err_500 = HTTPStatusError("Internal", request=req, response=Response(status_code=500, request=req))

    async def operacion_500():
        nonlocal intentos_500
        intentos_500 += 1
        raise err_500

    with pytest.raises(HTTPStatusError):
        await con_reintento(operacion_500, max_intentos=2, sleep_func=dormir_simulado)
    assert intentos_500 == 1


# ==================== D3 / 11: Circuit Breaker, Logs JSON y /health/breakers ====================
@pytest.mark.asyncio
async def test_d3_circuit_breaker_transiciones_y_endpoint_breakers():
    """D3/11: Transiciones CLOSED -> OPEN -> HALF_OPEN -> CLOSED, logs JSON y GET /health/breakers."""
    import io
    from nucleo.logging_conf import JsonLogFormatter
    from nucleo.resiliencia import logger as res_logger

    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(JsonLogFormatter())
    res_logger.addHandler(handler)
    try:
        tiempo_actual = 1000.0

        def reloj_mock():
            return tiempo_actual

        breaker = CircuitBreaker(
            nombre="test_service_cb",
            tasa_fallo_umbral=0.5,
            tiempo_reposo=10.0,
            tamano_ventana=4,
            muestra_minima=4,
            reloj=reloj_mock,
        )

        req = Request("GET", "http://test")
        resp_500 = Response(status_code=500, request=req)
        err_500 = HTTPStatusError("Internal Error", request=req, response=resp_500)

        async def llamada_fallida():
            raise err_500

        async def llamada_exitosa():
            return "ok"

        assert breaker.estado == EstadoBreaker.CLOSED

        for _ in range(4):
            with pytest.raises(HTTPStatusError):
                await breaker.ejecutar(llamada_fallida)

        assert breaker.estado == EstadoBreaker.OPEN

        with pytest.raises(CircuitoAbiertoError):
            await breaker.ejecutar(llamada_exitosa)

        tiempo_actual += 11.0
        res = await breaker.ejecutar(llamada_exitosa)
        assert res == "ok"
        assert breaker.estado == EstadoBreaker.CLOSED

        # 11: Verificar que nucleo.resiliencia usa JsonLogFormatter y emitió logs JSON con las transiciones
        assert any(isinstance(h.formatter, JsonLogFormatter) for h in res_logger.handlers)
        salida = buf.getvalue().strip().splitlines()
        logs_json = [json.loads(linea) for linea in salida if linea.startswith("{")]
        mensajes = " ".join(l["message"] for l in logs_json)
        assert "CLOSED a OPEN" in mensajes
        assert "OPEN a HALF_OPEN" in mensajes
        assert "HALF_OPEN a CLOSED" in mensajes
    finally:
        res_logger.removeHandler(handler)

    # Verificar endpoint /health/breakers
    app = FastAPI()
    app.include_router(salud_router)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/health/breakers")
        assert r.status_code == 200
        data = r.json()
        assert "breakers" in data
        assert data["breakers"]["test_service_cb"] == "CLOSED"


# ==================== D4 / 10: con_fallback NO silencia 4xx ====================
@pytest.mark.asyncio
async def test_d4_fallback_no_aplica_a_4xx():
    """10: con_fallback no se aplica a 4xx; propaga la excepción HTTPStatusError."""
    req = Request("GET", "http://test")
    resp_403 = Response(status_code=403, request=req)
    err_403 = HTTPStatusError("Forbidden", request=req, response=resp_403)

    async def llamada_403():
        raise err_403

    with pytest.raises(HTTPStatusError) as exc_info:
        await con_fallback(llamada_403, fallback_value=None)
    assert exc_info.value.response.status_code == 403

    # Ante 500 sí devuelve fallback seguro
    resp_500 = Response(status_code=500, request=req)
    err_500 = HTTPStatusError("Error", request=req, response=resp_500)

    async def llamada_500():
        raise err_500

    res = await con_fallback(llamada_500, fallback_value="fallback_ok")
    assert res == "fallback_ok"


# ==================== E1 / 5: Logs JSON con trace_id y Exclusión de PII en Spans ====================
def test_e1_log_json_con_trace_id_y_enmascaramiento_pii(capsys):
    """E1: Logs estructurados JSON incluyen trace_id/span_id y enmascaran placas y teléfonos."""
    exporter = InMemorySpanExporter()
    provider = inicializar_telemetria("test_log_service", extra_exporter=exporter)
    tracer = provider.get_tracer("test_log_tracer")
    log = configurar_logger("test_e1_logger")

    with tracer.start_as_current_span("operacion_log"):
        log.info("Ingreso vehículo placa ABC123 y XYZ-987 tel 3001234567")

    salida = capsys.readouterr().out.strip().splitlines()
    registro = json.loads(salida[-1])
    assert registro["trace_id"] is not None and len(registro["trace_id"]) == 32
    assert registro["span_id"] is not None and len(registro["span_id"]) == 16
    assert "ABC123" not in registro["message"]
    assert "XYZ-987" not in registro["message"]
    assert "3001234567" not in registro["message"]
    assert "ABC***" in registro["message"]


def test_5_spans_no_contienen_placa():
    """5: InMemorySpanExporter verifica que ningún atributo de span contiene la placa y uvicorn.access está silenciado."""
    exporter = InMemorySpanExporter()
    provider = inicializar_telemetria("test_pii_service", extra_exporter=exporter)
    tracer = provider.get_tracer("test_tracer")

    with tracer.start_as_current_span("consulta_parqueadero") as span:
        span.set_attribute("http.url", "http://localhost/api/parqueadero/placa/ABC123")
        span.set_attribute("http.target", "/api/parqueadero/placa/ABC123")
        span.set_attribute("vehiculo.placa", "ABC123")

    provider.force_flush()
    spans = exporter.get_finished_spans()
    assert len(spans) > 0
    span_final = spans[0]

    assert "http.url" not in span_final.attributes
    assert "http.target" not in span_final.attributes
    for k, v in span_final.attributes.items():
        if isinstance(v, str):
            assert "ABC123" not in v, f"Atributo {k} contiene la placa en claro: {v}"

    assert logging.getLogger("uvicorn.access").disabled is True

    # Fase 3/7: con OTLP vacío no se agrega ConsoleSpanExporter y la inicialización es idempotente
    from nucleo.telemetria import resetear_telemetria_para_pruebas

    resetear_telemetria_para_pruebas()
    provider_vacio = inicializar_telemetria("test_otlp_vacio", otlp_endpoint="")
    provider_reutilizado = inicializar_telemetria("test_otlp_vacio", otlp_endpoint="")
    assert provider_reutilizado is provider_vacio
    procesadores = provider_vacio._active_span_processor._span_processors
    assert len(procesadores) == 1  # únicamente PiiSanitizerSpanProcessor


# ==================== C3 / F1: Seguridad JWT RS256 y Pruebas de Ataque ====================
def _forjar_hs256_con_clave_publica(pub_pem: str, payload: dict) -> str:
    """Construye un JWT HS256 firmado con la clave pública PEM (ataque de confusión de algoritmo)."""
    def _b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    h = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    p = _b64(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h}.{p}".encode("ascii")
    sig = hmac.new(pub_pem.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h}.{p}.{_b64(sig)}"


def test_f1_jwt_rs256_y_ataques_completos(tmp_path):
    """Fase 2: RS256 rechaza alg none, HS256 con pública, aud/iss ajenos, vencido, nbf futuro y falta de clave."""
    cfg = TokenConfig(
        issuer="zonas.local",
        audience="zonas-api",
        public_key=RSA_PUBLICA_UNA_LINEA,  # PEM en una sola línea con \n literal
        leeway=30,
    )

    # 1. Token válido RS256
    tok_ok = emitir_token(
        sub="user1",
        rol="residente",
        scopes="reservas:leer",
        privada_pem=RSA_PRIVADA_TEST,
        apto="101",
        iss="zonas.local",
        aud="zonas-api",
        exp_segundos=300,
    )
    payload = decodificar_token(tok_ok, cfg)
    assert payload["sub"] == "user1"
    assert payload["apto"] == "101"

    # 2. Ataque alg: none -> 401
    ahora = int(time.time())
    tok_none = jwt.encode(
        {"sub": "user1", "iss": "zonas.local", "aud": "zonas-api", "exp": ahora + 60, "iat": ahora, "nbf": ahora},
        key="",
        algorithm="none",
        headers={"alg": "none"},
    )
    with pytest.raises(HTTPException) as e_none:
        decodificar_token(tok_none, cfg)
    assert e_none.value.status_code == 401

    # 3. Ataque confusión de algoritmo: HS256 firmado con la clave pública -> 401
    tok_hs256_pub = _forjar_hs256_con_clave_publica(
        RSA_PUBLICA_TEST,
        {"sub": "atacante", "iss": "zonas.local", "aud": "zonas-api", "exp": ahora + 300, "iat": ahora, "nbf": ahora},
    )
    with pytest.raises(HTTPException) as e_hs:
        decodificar_token(tok_hs256_pub, cfg)
    assert e_hs.value.status_code == 401

    # 4. Audiencia ajena -> 401
    tok_otra_aud = emitir_token(sub="u", scopes="", privada_pem=RSA_PRIVADA_TEST, aud="otra-api")
    with pytest.raises(HTTPException) as e_aud:
        decodificar_token(tok_otra_aud, cfg)
    assert e_aud.value.status_code == 401

    # 5. Emisor ajeno -> 401
    tok_otro_iss = emitir_token(sub="u", scopes="", privada_pem=RSA_PRIVADA_TEST, iss="otro.local")
    with pytest.raises(HTTPException) as e_iss:
        decodificar_token(tok_otro_iss, cfg)
    assert e_iss.value.status_code == 401

    # 6. Token vencido (superando leeway de 30s) -> 401
    tok_vencido = emitir_token(sub="u", scopes="", privada_pem=RSA_PRIVADA_TEST, exp_segundos=-120)
    with pytest.raises(HTTPException) as e_exp:
        decodificar_token(tok_vencido, cfg)
    assert e_exp.value.status_code == 401

    # 7. nbf futuro (superando leeway de 30s) -> 401
    tok_nbf_futuro = emitir_token(sub="u", scopes="", privada_pem=RSA_PRIVADA_TEST, nbf_offset=120)
    with pytest.raises(HTTPException) as e_nbf:
        decodificar_token(tok_nbf_futuro, cfg)
    assert e_nbf.value.status_code == 401

    # 8. Sin clave pública ni JWKS URL -> rechaza todo (401)
    cfg_vacia = TokenConfig(issuer="zonas.local", audience="zonas-api", public_key=None, jwks_url=None)
    with pytest.raises(HTTPException) as e_sin_clave:
        decodificar_token(tok_ok, cfg_vacia)
    assert e_sin_clave.value.status_code == 401

    # 9. Verificar utilidad tools/emitir_token.py (guardar_claves y --hasta)
    r_priv, r_pub, una_linea = guardar_claves(tmp_path / ".claves_test")
    assert r_priv.exists() and r_pub.exists()
    assert "\\n" in una_linea
    assert _parsear_hasta("2026-12-31") > 1790000000


# ==================== F2 / 7: 401 vs 403 y Sin Bypass por Administrador ====================
@pytest.mark.asyncio
async def test_f2_scopes_admin_sin_scope_recibe_403():
    """F2/7: Sin token/inválido recibe 401; admin sin scope obligatorio recibe 403 (sin bypass)."""
    cfg = TokenConfig(
        issuer="zonas.local",
        audience="zonas-api",
        public_key=RSA_PUBLICA_UNA_LINEA,
        leeway=30,
    )
    configurar_seguridad(cfg)

    app = FastAPI()

    @app.get("/protegido")
    async def ruta_protegida(user=Depends(requerir_scopes("reservas:leer"))):
        return {"sub": user.sub}

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Sin token -> 401
        r_sin_tok = await client.get("/protegido")
        assert r_sin_tok.status_code == 401

        # Token inválido -> 401
        r_invalido = await client.get("/protegido", headers={"Authorization": "Bearer invalido.token.jwt"})
        assert r_invalido.status_code == 401

        # Administrador SIN el scope reservas:leer -> DEBE dar 403
        tok_admin_sin_scope = emitir_token(
            sub="admin1",
            rol="administrador",
            scopes="zonas:admin",
            privada_pem=RSA_PRIVADA_TEST,
        )
        r = await client.get("/protegido", headers={"Authorization": f"Bearer {tok_admin_sin_scope}"})
        assert r.status_code == 403

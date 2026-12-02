"""Fixtures compartidas de pytest con par RSA efímero (RS256) y tmp_path."""
import pytest
from nucleo.seguridad import TokenConfig, configurar_seguridad
from nucleo.telemetria import resetear_telemetria_para_pruebas
from tools.emitir_token import generar_par_rsa, publica_en_una_linea

# Par RSA efímero generado en memoria únicamente para la corrida de pruebas (sin archivos ni secretos fijos)
RSA_PRIVADA_TEST, RSA_PUBLICA_TEST = generar_par_rsa()
RSA_PUBLICA_UNA_LINEA = publica_en_una_linea(RSA_PUBLICA_TEST)


@pytest.fixture(autouse=True)
def reset_otel_global():
    """Restablece el estado global de OpenTelemetry entre pruebas para ejecución hermética."""
    resetear_telemetria_para_pruebas()
    yield
    resetear_telemetria_para_pruebas()


@pytest.fixture(autouse=True)
def setup_env_global(monkeypatch, tmp_path):
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'test_global.db').as_posix()}"
    monkeypatch.setenv("ZC_JWT_PUBLIC_KEY", RSA_PUBLICA_UNA_LINEA)
    monkeypatch.delenv("ZC_JWKS_URL", raising=False)
    monkeypatch.setenv("ZC_JWT_ISSUER", "zonas.local")
    monkeypatch.setenv("ZC_JWT_AUDIENCE", "zonas-api")
    monkeypatch.setenv("ZC_OTLP_ENDPOINT", "")
    monkeypatch.setenv("ZC_RESERVAS_URL", "http://reservas-service")
    monkeypatch.setenv("ZC_PARQUEADERO_URL", "http://parqueadero-service")
    monkeypatch.setenv("ZC_CAPACIDAD_PARQUEADERO", "2")
    monkeypatch.setenv("ZC_TARIFA_HORA_PARQUEADERO", "5000")
    monkeypatch.setenv("ZC_HOLD_MINUTES", "15")
    monkeypatch.setenv("ZC_TIMEOUT_CONEXION_MS", "15000")
    monkeypatch.setenv("ZC_TIMEOUT_LECTURA_MS", "60000")
    monkeypatch.setenv("ZC_REINTENTOS_MAX", "2")
    monkeypatch.setenv("ZC_BACKOFF_TECHO", "0.1")
    monkeypatch.setenv("ZC_GATHER_TIMEOUT", "155.0")
    monkeypatch.setenv("ZC_BREAKER_UMBRAL", "0.5")
    monkeypatch.setenv("ZC_BREAKER_VENTANA", "10")
    monkeypatch.setenv("ZC_BREAKER_MUESTRA_MINIMA", "4")
    monkeypatch.setenv("ZC_BREAKER_REPOSO", "30.0")
    monkeypatch.setenv("ZC_DATABASE_URL", db_url)

    configurar_seguridad(
        TokenConfig(
            issuer="zonas.local",
            audience="zonas-api",
            public_key=RSA_PUBLICA_UNA_LINEA,
            leeway=30,
        )
    )

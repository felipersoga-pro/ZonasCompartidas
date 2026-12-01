"""Configuración base inmutable usando Pydantic v2 BaseSettings."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class BaseConfig(BaseSettings):
    """Configuración base estricta con prefijo ZC_ y sin valores por defecto en secretos/URLs."""
    model_config = SettingsConfigDict(
        env_prefix="ZC_",
        case_sensitive=False,
        frozen=True,
        extra="ignore",
    )

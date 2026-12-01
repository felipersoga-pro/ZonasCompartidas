"""Seguridad JWT estricta con RS256 (clave pública PEM o JWKS) y autorización por scopes (C3, F1-F3)."""
import os
from typing import Any, Dict, List, Optional

import jwt
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

security_scheme = HTTPBearer(auto_error=False)
ALGORITMO_FIJO = "RS256"
MSG_401 = "Credenciales inválidas"


def normalizar_clave_publica(pem: Optional[str]) -> Optional[str]:
    """Convierte PEM en una línea con '\\n' literales a formato PEM multilínea válido."""
    if not pem:
        return None
    limpia = pem.strip().replace("\\n", "\n")
    return limpia if limpia else None


class TokenConfig(BaseModel):
    algorithm: str = ALGORITMO_FIJO
    issuer: str
    audience: str
    public_key: Optional[str] = None
    jwks_url: Optional[str] = None
    leeway: int = 30  # segundos de tolerancia exigidos


_token_config: Optional[TokenConfig] = None
_jwks_clients: Dict[str, jwt.PyJWKClient] = {}


def configurar_seguridad(config: Optional[TokenConfig]) -> None:
    """Configura la verificación JWT global del servicio (solo clave pública o JWKS)."""
    global _token_config
    _token_config = config


def _obtener_jwks_client(url: str) -> jwt.PyJWKClient:
    if url not in _jwks_clients:
        _jwks_clients[url] = jwt.PyJWKClient(url)
    return _jwks_clients[url]


class UsuarioAutenticado(BaseModel):
    sub: str
    rol: str
    scopes: List[str] = []
    claims: Dict[str, Any] = {}


def _cargar_config_activa(config: Optional[TokenConfig]) -> Optional[TokenConfig]:
    if config is not None:
        return config
    if _token_config is not None:
        return _token_config

    pub = normalizar_clave_publica(os.getenv("ZC_JWT_PUBLIC_KEY"))
    jwks = (os.getenv("ZC_JWKS_URL") or "").strip() or None
    iss = os.getenv("ZC_JWT_ISSUER")
    aud = os.getenv("ZC_JWT_AUDIENCE")
    if (pub or jwks) and iss and aud:
        return TokenConfig(
            algorithm=ALGORITMO_FIJO,
            issuer=iss,
            audience=aud,
            public_key=pub,
            jwks_url=jwks,
            leeway=30,
        )
    return None


def decodificar_token(token: str, config: Optional[TokenConfig] = None) -> Dict[str, Any]:
    cfg = _cargar_config_activa(config)
    if cfg is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_401)

    pub_pem = normalizar_clave_publica(cfg.public_key)
    jwks_url = (cfg.jwks_url or "").strip() or None

    # Sin clave pública ni JWKS URL configurada, rechaza todo
    if not pub_pem and not jwks_url:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_401)

    # Algoritmo fijado por configuración: siempre RS256, nunca HS256 ni none
    if cfg.algorithm != ALGORITMO_FIJO:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_401)

    try:
        headers = jwt.get_unverified_header(token)
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_401)

    alg_token = headers.get("alg")
    if not isinstance(alg_token, str) or alg_token != ALGORITMO_FIJO:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_401)

    try:
        if jwks_url:
            signing_key = _obtener_jwks_client(jwks_url).get_signing_key_from_jwt(token)
            verif_key: Any = signing_key.key
        else:
            verif_key = pub_pem

        payload = jwt.decode(
            token,
            key=verif_key,
            algorithms=[ALGORITMO_FIJO],
            issuer=cfg.issuer,
            audience=cfg.audience,
            leeway=cfg.leeway,
            options={
                "require": ["exp", "iat", "nbf", "iss", "aud", "sub"],
                "verify_exp": True,
                "verify_iat": True,
                "verify_nbf": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_401)

    return payload


async def obtener_usuario_actual(
    cred: Optional[HTTPAuthorizationCredentials] = Security(security_scheme),
) -> UsuarioAutenticado:
    if not cred or not cred.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_401)

    payload = decodificar_token(cred.credentials)
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_401)

    scopes_raw = payload.get("scope", "")
    if isinstance(scopes_raw, str):
        scopes = scopes_raw.split() if scopes_raw else []
    elif isinstance(scopes_raw, list):
        scopes = [str(s) for s in scopes_raw]
    else:
        scopes = []

    rol = str(payload.get("rol", "residente"))
    return UsuarioAutenticado(sub=str(sub), rol=rol, scopes=scopes, claims=payload)


def requerir_scopes(*scopes_requeridos: str):
    """Dependencia FastAPI que valida scopes obligatorios sin bypass por rol (403 si faltan)."""
    async def validador(user: UsuarioAutenticado = Depends(obtener_usuario_actual)) -> UsuarioAutenticado:
        for s in scopes_requeridos:
            if s not in user.scopes:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Permisos insuficientes",
                )
        return user

    return validador

"""Herramienta CLI RS256: generación de par RSA y emisión de tokens JWT (C3, A3)."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Optional, Tuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt


def generar_par_rsa(bits: int = 2048) -> Tuple[str, str]:
    """Genera un par de claves RSA en formato PEM (privada, pública)."""
    clave_privada = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    priv_pem = clave_privada.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = clave_privada.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return priv_pem, pub_pem


def publica_en_una_linea(pub_pem: str) -> str:
    """Formatea una clave pública PEM en una sola línea con '\\n' literales para Render/.env."""
    return pub_pem.strip().replace("\r\n", "\n").replace("\n", "\\n")


def guardar_claves(directorio: Path = Path(".claves")) -> Tuple[Path, Path, str]:
    """Genera y guarda .claves/privada.pem y .claves/publica.pem; retorna rutas y pública en 1 línea."""
    directorio.mkdir(parents=True, exist_ok=True)
    priv_pem, pub_pem = generar_par_rsa()
    ruta_priv = directorio / "privada.pem"
    ruta_pub = directorio / "publica.pem"
    ruta_priv.write_text(priv_pem, encoding="utf-8")
    ruta_pub.write_text(pub_pem, encoding="utf-8")
    try:
        ruta_priv.chmod(0o600)
    except OSError:
        pass
    return ruta_priv, ruta_pub, publica_en_una_linea(pub_pem)


def emitir_token(
    sub: str,
    scopes: str,
    privada_pem: str,
    apto: str = "101",
    rol: str = "residente",
    iss: str = "zonas.local",
    aud: str = "zonas-api",
    exp_segundos: int = 3600,
    exp_ts: Optional[int] = None,
    nbf_offset: int = 0,
    alg: str = "RS256",
    kid: str = "rsa-1",
) -> str:
    """Emite un JWT firmado (RS256 por defecto) con claims obligatorios."""
    ahora = int(time.time())
    exp = exp_ts if exp_ts is not None else ahora + exp_segundos
    payload = {
        "iss": iss,
        "aud": aud,
        "sub": sub,
        "rol": rol,
        "scope": scopes,
        "apto": apto,
        "iat": ahora,
        "nbf": ahora + nbf_offset,
        "exp": exp,
    }
    headers = {"kid": kid, "alg": alg}
    return jwt.encode(payload, privada_pem, algorithm=alg, headers=headers)


def _parsear_hasta(fecha_str: str) -> int:
    """Convierte YYYY-MM-DD (fin del día UTC) en timestamp Unix."""
    dt = datetime.fromisoformat(fecha_str)
    if dt.tzinfo is None:
        dt = dt.replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
    return int(dt.timestamp())


def main() -> None:
    parser = argparse.ArgumentParser(description="Gestión de claves RSA y emisión de JWT RS256")
    subparsers = parser.add_subparsers(dest="comando", required=True)

    p_claves = subparsers.add_parser("claves", help="Genera par RSA en .claves/ e imprime la pública en una línea")
    p_claves.add_argument("--dir", default=".claves", help="Directorio destino (por defecto .claves)")

    p_token = subparsers.add_parser("token", help="Emite un token JWT RS256 firmado con la clave privada")
    p_token.add_argument("--sub", required=True, help="Identificador del sujeto (sub)")
    p_token.add_argument("--scope", "--scopes", dest="scope", required=True, help="Scopes separados por espacio")
    p_token.add_argument("--apto", default="101", help="Apartamento del residente (claim apto)")
    p_token.add_argument("--rol", default="residente", help="Rol informativo (residente, portero, administrador)")
    p_token.add_argument("--iss", default="zonas.local", help="Emisor (iss)")
    p_token.add_argument("--aud", default="zonas-api", help="Audiencia (aud)")
    p_token.add_argument("--privada", default=".claves/privada.pem", help="Ruta a la clave privada PEM")
    grupo_exp = p_token.add_mutually_exclusive_group()
    grupo_exp.add_argument("--minutos", type=int, default=60, help="Duración del token en minutos")
    grupo_exp.add_argument("--hasta", help="Fecha límite YYYY-MM-DD (ej. 2026-12-31)")

    args = parser.parse_args()

    if args.comando == "claves":
        ruta_priv, ruta_pub, una_linea = guardar_claves(Path(args.dir))
        print(f"# Claves generadas en {ruta_priv} y {ruta_pub}")
        print(f"ZC_JWT_PUBLIC_KEY={una_linea}")
        return

    ruta_priv = Path(args.privada)
    if not ruta_priv.exists():
        raise SystemExit(f"No existe la clave privada en {ruta_priv}. Ejecuta primero: python tools/emitir_token.py claves")
    priv_pem = ruta_priv.read_text(encoding="utf-8")

    exp_ts = _parsear_hasta(args.hasta) if args.hasta else None
    exp_seg = args.minutos * 60
    token = emitir_token(
        sub=args.sub,
        scopes=args.scope,
        privada_pem=priv_pem,
        apto=args.apto,
        rol=args.rol,
        iss=args.iss,
        aud=args.aud,
        exp_segundos=exp_seg,
        exp_ts=exp_ts,
    )
    print(token)


if __name__ == "__main__":
    main()

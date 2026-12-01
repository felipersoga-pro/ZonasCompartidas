"""Calentador de servicios en la nube: consulta /health/ready hasta 12 veces cada 5 s."""
import argparse
import sys
import time
from typing import List

import httpx

MAX_INTENTOS = 12
INTERVALO_SEGUNDOS = 5.0


def _normalizar_objetivo(url: str) -> str:
    limpia = url.rstrip("/")
    if "/health/" in limpia:
        return limpia
    return f"{limpia}/health/ready"


def calentar_url(url: str, max_intentos: int = MAX_INTENTOS, intervalo: float = INTERVALO_SEGUNDOS) -> bool:
    objetivo = _normalizar_objetivo(url)
    inicio = time.monotonic()
    for intento in range(1, max_intentos + 1):
        try:
            resp = httpx.get(objetivo, timeout=15.0)
            transcurrido = time.monotonic() - inicio
            if resp.status_code == 200:
                print(f"[OK] {objetivo} -> 200 en {transcurrido:.2f} s (intento {intento}/{max_intentos})")
                return True
            print(f"[ESPERA] {objetivo} -> HTTP {resp.status_code} ({transcurrido:.2f} s, intento {intento}/{max_intentos})")
        except Exception as exc:
            transcurrido = time.monotonic() - inicio
            print(f"[ESPERA] {objetivo} -> {type(exc).__name__} ({transcurrido:.2f} s, intento {intento}/{max_intentos})")

        if intento < max_intentos:
            time.sleep(intervalo)

    transcurrido = time.monotonic() - inicio
    print(f"[FALLO] {objetivo} no respondió 200 tras {max_intentos} intentos ({transcurrido:.2f} s)")
    return False


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Consulta /health/ready de las URL dadas hasta 12 veces cada 5 s."
    )
    parser.add_argument("urls", nargs="+", help="URLs base de los servicios a calentar")
    parser.add_argument("--intentos", type=int, default=MAX_INTENTOS, help="Máximo de intentos (defecto: 12)")
    parser.add_argument("--intervalo", type=float, default=INTERVALO_SEGUNDOS, help="Segundos entre intentos (defecto: 5)")
    args = parser.parse_args(argv)

    todos_ok = True
    for url in args.urls:
        if not calentar_url(url, max_intentos=args.intentos, intervalo=args.intervalo):
            todos_ok = False
    return 0 if todos_ok else 1


if __name__ == "__main__":
    sys.exit(main())

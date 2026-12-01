"""Medición SLI/SLO sobre /v1/panel: 50 llamadas en caliente y opcionalmente 1 en frío."""
import argparse
from datetime import datetime
import math
from pathlib import Path
import sys
import time
from typing import List, Optional
from zoneinfo import ZoneInfo

import httpx

TZ_BOGOTA = ZoneInfo("America/Bogota")


def _percentil(valores_ordenados: List[float], p: float) -> float:
    if not valores_ordenados:
        return 0.0
    idx = max(0, min(len(valores_ordenados) - 1, math.ceil((p / 100.0) * len(valores_ordenados)) - 1))
    return valores_ordenados[idx]


def medir(bff_url: str, token: str, llamadas: int = 50, incluir_frio: bool = False) -> dict:
    objetivo = f"{bff_url.rstrip('/')}/v1/panel"
    headers = {"Authorization": f"Bearer {token}"}

    latencia_frio_ms: Optional[float] = None
    codigo_frio: Optional[int] = None

    with httpx.Client(timeout=90.0) as client:
        if incluir_frio:
            t0 = time.perf_counter()
            try:
                r_frio = client.get(objetivo, headers=headers)
                codigo_frio = r_frio.status_code
            except Exception:
                codigo_frio = 599
            latencia_frio_ms = (time.perf_counter() - t0) * 1000.0
            print(f"[FRÍO] HTTP {codigo_frio} en {latencia_frio_ms:.1f} ms")

        latencias_ms: List[float] = []
        sin_5xx = 0
        errores_5xx = 0
        otros_codigos: dict[int, int] = {}

        for i in range(1, llamadas + 1):
            t0 = time.perf_counter()
            try:
                resp = client.get(objetivo, headers=headers)
                code = resp.status_code
            except Exception:
                code = 599
            ms = (time.perf_counter() - t0) * 1000.0
            latencias_ms.append(ms)
            otros_codigos[code] = otros_codigos.get(code, 0) + 1
            if code < 500:
                sin_5xx += 1
            else:
                errores_5xx += 1
            if i % 10 == 0 or i == llamadas:
                print(f"[{i}/{llamadas}] último HTTP {code} ({ms:.1f} ms)")

    ordenadas = sorted(latencias_ms)
    porcentaje_ok = (sin_5xx / llamadas) * 100.0 if llamadas else 0.0
    p50 = _percentil(ordenadas, 50)
    p95 = _percentil(ordenadas, 95)
    p99 = _percentil(ordenadas, 99)

    return {
        "objetivo": objetivo,
        "llamadas": llamadas,
        "sin_5xx": sin_5xx,
        "errores_5xx": errores_5xx,
        "porcentaje_sin_5xx": porcentaje_ok,
        "p50_ms": p50,
        "p95_ms": p95,
        "p99_ms": p99,
        "codigos": otros_codigos,
        "frio_ms": latencia_frio_ms,
        "frio_codigo": codigo_frio,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Mide SLI (disponibilidad sin 5xx y latencia p95) sobre /v1/panel")
    parser.add_argument("--bff", required=True, help="URL pública del BFF")
    parser.add_argument("--token", required=True, help="JWT válido con scope panel:leer")
    parser.add_argument("--llamadas", type=int, default=50, help="Número de llamadas en caliente (defecto: 50)")
    parser.add_argument("--frio", action="store_true", help="Registrar una llamada inicial en frío aparte")
    args = parser.parse_args()

    ahora = datetime.now(TZ_BOGOTA)
    res = medir(args.bff, args.token, llamadas=args.llamadas, incluir_frio=args.frio)

    evidencias_dir = Path("evidencias")
    evidencias_dir.mkdir(parents=True, exist_ok=True)
    salida = evidencias_dir / f"sli_{ahora.strftime('%Y%m%d')}.txt"

    lineas = [
        f"Medición SLI/SLO ZonasCompartidas - {ahora.isoformat()}",
        f"Endpoint: {res['objetivo']}",
        f"Llamadas en caliente: {res['llamadas']}",
        f"Sin 5xx: {res['sin_5xx']}/{res['llamadas']} ({res['porcentaje_sin_5xx']:.2f}%)",
        f"Errores 5xx/red: {res['errores_5xx']}",
        f"Distribución HTTP: {res['codigos']}",
        f"Latencia p50: {res['p50_ms']:.2f} ms",
        f"Latencia p95: {res['p95_ms']:.2f} ms",
        f"Latencia p99: {res['p99_ms']:.2f} ms",
    ]
    if res["frio_ms"] is not None:
        lineas.append(f"Llamada en frío: HTTP {res['frio_codigo']} en {res['frio_ms']:.2f} ms")

    salida.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lineas))
    print(f"\nEvidencia escrita en: {salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

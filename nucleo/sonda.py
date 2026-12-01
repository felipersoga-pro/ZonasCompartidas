"""Sonda CLI para healthcheck: python -m nucleo.sonda <puerto> [ruta]"""
import sys
import urllib.request


def main() -> None:
    if len(sys.argv) < 2:
        print("Uso: python -m nucleo.sonda <puerto> [/health/ready]", file=sys.stderr)
        sys.exit(1)

    port = sys.argv[1]
    ruta = sys.argv[2] if len(sys.argv) >= 3 else "/health/ready"
    if not ruta.startswith("/"):
        ruta = "/" + ruta
    url = f"http://127.0.0.1:{port}{ruta}"

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "HealthProbe/1.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            sys.exit(0 if resp.status == 200 else 1)
    except Exception:
        sys.exit(1)


if __name__ == "__main__":
    main()

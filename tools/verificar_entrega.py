"""Verificador automático previo al empaquetado y entrega final (Fase 6)."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
from typing import List, Optional

ZIP_REGEX = re.compile(r"^PF_G\d{2}_[A-Za-zÁÉÍÓÚÑáéíóúñ]+_[A-Za-zÁÉÍÓÚÑáéíóúñ]+\.zip$")

ARCHIVOS_OBLIGATORIOS = [
    "README.md",
    ".env.example",
    ".gitignore",
    "render.yaml",
    ".github/workflows/ci.yml",
    "docker-compose.yml",
    "docs/documento_tecnico.pdf",
    "docs/ficha_entrega.md",
    "docs/declaracion_herramientas.md",
]

# Patrones de clave privada construidos por partes para evitar falsos positivos en git log -p
_MARCADORES_PRIVADA = (
    "-----BEGIN " + "PRIVATE KEY-----",
    "-----BEGIN RSA " + "PRIVATE KEY-----",
    "-----BEGIN EC " + "PRIVATE KEY-----",
    "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
)

# Cadenas de conexión PostgreSQL con usuario:clave@host
_PG_CRED_REGEX = re.compile(r"postgres(?:ql)?(?:\+\w+)?://([^:\s'\"`]+):([^@\s'\"`]+)@([^\s'\"`/]+)", re.IGNORECASE)

# Placeholders o valores efímeros de pruebas/CI permitidos
_PLACEHOLDERS_EXPLICITOS = (
    "usuario:clave@",
    "ci_user:ci_password_ephemeral@localhost",
    "mal:mal@127.0.0.1",
    "usuario_malo:clave_mala@127.0.0.1",
    "cambieme",
    "${",
)


def _es_placeholder_credencial(match_texto: str) -> bool:
    low = match_texto.lower()
    return any(p in low for p in _PLACEHOLDERS_EXPLICITOS)


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def verificar_entrega(
    repo_dir: Path = Path("."),
    nombre_zip: Optional[str] = None,
    etiqueta: str = "entrega-final",
) -> List[str]:
    """Ejecuta todas las validaciones de entrega y retorna la lista de errores (vacía si todo está OK)."""
    repo = repo_dir.resolve()
    errores: List[str] = []

    # 1. Nombre de archivo ZIP (si se proporciona)
    if nombre_zip is not None:
        base_zip = Path(nombre_zip).name
        if not ZIP_REGEX.fullmatch(base_zip):
            errores.append(
                f"Nombre de ZIP inválido: '{base_zip}'. Debe cumplir {ZIP_REGEX.pattern} (ej. PF_G01_Rivera_Sogamoso.zip)."
            )

    # 2. Archivos obligatorios presentes
    for rel in ARCHIVOS_OBLIGATORIOS:
        if not (repo / rel).is_file():
            errores.append(f"Falta archivo obligatorio: {rel}")

    # 3. Cero 'PENDIENTE' en docs/ o evidencias/
    for carpeta in ("docs", "evidencias"):
        ruta_dir = repo / carpeta
        if not ruta_dir.is_dir():
            errores.append(f"Falta carpeta obligatoria: {carpeta}/")
            continue
        for archivo in sorted(ruta_dir.rglob("*")):
            if not archivo.is_file():
                continue
            if archivo.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".pdf", ".webp", ".zip"):
                continue
            try:
                contenido = archivo.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if "PENDIENTE" in contenido:
                rel_path = archivo.relative_to(repo).as_posix()
                errores.append(f"Queda texto 'PENDIENTE' en {rel_path}")

    # 4. Verificaciones sobre repositorio Git
    r_git = _git(repo, "rev-parse", "--is-inside-work-tree")
    if r_git.returncode != 0:
        errores.append("El directorio no es un repositorio Git válido.")
        return errores

    # 4a. Archivos prohibidos versionados (.env, .claves/, *.db, .venv)
    r_files = _git(repo, "ls-files")
    if r_files.returncode == 0:
        for f in r_files.stdout.splitlines():
            f_norm = f.strip().replace("\\", "/")
            if not f_norm:
                continue
            partes = f_norm.split("/")
            nombre = partes[-1]
            if nombre == ".env" or nombre.startswith(".env.") and nombre != ".env.example":
                errores.append(f"Archivo de entorno versionado en Git: {f_norm}")
            if ".claves" in partes:
                errores.append(f"Directorio de claves versionado en Git: {f_norm}")
            if ".venv" in partes:
                errores.append(f"Entorno virtual .venv versionado en Git: {f_norm}")
            if nombre.endswith(".db") or nombre.endswith(".sqlite") or nombre.endswith(".sqlite3"):
                errores.append(f"Base de datos local versionada en Git: {f_norm}")

    # 4b. Escaneo de git log -p en busca de credenciales reales o claves privadas
    r_log = _git(repo, "log", "-p")
    if r_log.returncode == 0:
        archivo_actual = ""
        for linea in r_log.stdout.splitlines():
            if linea.startswith("+++ b/"):
                archivo_actual = linea[6:].strip()
                continue
            if not linea.startswith("+") or linea.startswith("+++"):
                continue
            texto = linea[1:]
            # Claves privadas en historial
            for marcador in _MARCADORES_PRIVADA:
                if marcador in texto:
                    errores.append(f"Clave privada detectada en historial git ({archivo_actual})")
                    break
            # Cadenas de conexión PostgreSQL con credenciales reales (ignora .env.example y placeholders)
            if archivo_actual == ".env.example":
                continue
            for m in _PG_CRED_REGEX.finditer(texto):
                if not _es_placeholder_credencial(m.group(0)):
                    errores.append(
                        f"Posible cadena de conexión con credenciales reales en historial git ({archivo_actual})"
                    )
                    break

    # 4c. Etiqueta entrega-final presente
    r_tag = _git(repo, "tag", "-l", etiqueta)
    etiquetas = [t.strip() for t in r_tag.stdout.splitlines() if t.strip()]
    if etiqueta not in etiquetas:
        errores.append(f"Falta la etiqueta Git '{etiqueta}' (crea con: git tag -a {etiqueta} -m \"Entrega final\")")

    # Eliminar duplicados preservando orden
    return list(dict.fromkeys(errores))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Verifica todos los requisitos de entrega antes de empaquetar")
    parser.add_argument("--repo", default=".", help="Ruta del repositorio (defecto: .)")
    parser.add_argument("--zip", dest="nombre_zip", default=None, help="Nombre del archivo ZIP a validar")
    parser.add_argument("--tag", default="entrega-final", help="Nombre de la etiqueta Git (defecto: entrega-final)")
    args = parser.parse_args(argv)

    errores = verificar_entrega(Path(args.repo), nombre_zip=args.nombre_zip, etiqueta=args.tag)
    if errores:
        print(f"[FALLO] Se encontraron {len(errores)} problema(s) de entrega:")
        for e in errores:
            print(f"  - {e}")
        return 1

    print("[OK] Todas las verificaciones de entrega pasaron correctamente.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

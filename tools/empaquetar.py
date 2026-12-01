"""Empaquetador de entrega final: valida con verificar_entrega.py y arma PF_GNN_Apellido1_Apellido2.zip."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import List, Optional
import zipfile

_RAIZ = str(Path(__file__).resolve().parent.parent)
if _RAIZ not in sys.path:
    sys.path.insert(0, _RAIZ)

from tools.verificar_entrega import ZIP_REGEX, verificar_entrega


def empaquetar(
    grupo: str,
    apellidos: str,
    repo_dir: Path = Path("."),
    salida_dir: Optional[Path] = None,
    etiqueta: str = "entrega-final",
) -> Path:
    repo = repo_dir.resolve()
    dest_dir = (salida_dir or repo).resolve()
    grupo_fmt = grupo.strip().zfill(2) if grupo.strip().isdigit() else grupo.strip()
    nombre_zip = f"PF_G{grupo_fmt}_{apellidos.strip()}.zip"

    if not ZIP_REGEX.fullmatch(nombre_zip):
        raise ValueError(
            f"El nombre generado '{nombre_zip}' no cumple {ZIP_REGEX.pattern}. "
            "Usa --grupo NN (dos dígitos) y --apellidos Apellido1_Apellido2."
        )

    errores = verificar_entrega(repo_dir=repo, nombre_zip=nombre_zip, etiqueta=etiqueta)
    if errores:
        detalle = "\n".join(f"  - {e}" for e in errores)
        raise RuntimeError(f"Verificación de entrega fallida ({len(errores)} error(es)):\n{detalle}")

    ruta_zip = dest_dir / nombre_zip
    dest_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        archive_tmp = Path(tmp) / "repo_archive.zip"
        r_arch = subprocess.run(
            ["git", "archive", "--format=zip", f"--output={archive_tmp}", etiqueta],
            cwd=str(repo),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if r_arch.returncode != 0:
            raise RuntimeError(f"Error al ejecutar git archive {etiqueta}: {r_arch.stderr}")

        with zipfile.ZipFile(ruta_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            # 1. Ficha de entrega, PDF técnico y declaración firmada en la raíz del paquete
            zf.write(repo / "docs" / "ficha_entrega.md", arcname="ficha_entrega.md")
            zf.write(repo / "docs" / "documento_tecnico.pdf", arcname="documento_tecnico.pdf")
            zf.write(repo / "docs" / "declaracion_herramientas.md", arcname="declaracion_herramientas.md")

            # 2. Carpeta evidencias/
            evid_dir = repo / "evidencias"
            for archivo in sorted(evid_dir.rglob("*")):
                if archivo.is_file():
                    arc = Path("evidencias") / archivo.relative_to(evid_dir)
                    zf.write(archivo, arcname=arc.as_posix())

            # 3. Copia exacta del repositorio desde git archive entrega-final
            with zipfile.ZipFile(archive_tmp, "r") as repo_zf:
                for info in repo_zf.infolist():
                    if info.is_dir():
                        continue
                    data = repo_zf.read(info.filename)
                    zf.writestr(f"repositorio/{info.filename}", data)

    return ruta_zip


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Valida y arma el ZIP oficial PF_GNN_Apellido1_Apellido2.zip")
    parser.add_argument("--grupo", required=True, help="Número de grupo a dos dígitos (ej. 01)")
    parser.add_argument("--apellidos", required=True, help="Apellidos separados por guion bajo (ej. Rivera_Sogamoso)")
    parser.add_argument("--repo", default=".", help="Ruta del repositorio (defecto: .)")
    parser.add_argument("--salida", default=None, help="Directorio de salida para el ZIP (defecto: raíz del repo)")
    parser.add_argument("--tag", default="entrega-final", help="Etiqueta Git para git archive (defecto: entrega-final)")
    args = parser.parse_args(argv)

    try:
        ruta = empaquetar(
            grupo=args.grupo,
            apellidos=args.apellidos,
            repo_dir=Path(args.repo),
            salida_dir=Path(args.salida) if args.salida else None,
            etiqueta=args.tag,
        )
    except (ValueError, RuntimeError) as exc:
        print(f"[FALLO] {exc}", file=sys.stderr)
        return 1

    print(f"[OK] Paquete de entrega generado en: {ruta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

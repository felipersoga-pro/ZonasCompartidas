"""Pruebas unitarias para tools/verificar_entrega.py y tools/empaquetar.py (Fase 6)."""
from pathlib import Path
import subprocess
import zipfile

import pytest

from tools.empaquetar import empaquetar
from tools.verificar_entrega import verificar_entrega


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(repo),
        check=True,
        capture_output=True,
        text=True,
    )


def _crear_repo_valido(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.com")

    (repo / "README.md").write_text("# Proyecto\n", encoding="utf-8")
    (repo / ".env.example").write_text(
        "ZC_DATABASE_URL=postgresql://USUARIO:CLAVE@HOST/db?sslmode=require\n",
        encoding="utf-8",
    )
    (repo / ".gitignore").write_text(".env\n.claves/\n*.db\n.venv/\n*.zip\n", encoding="utf-8")
    (repo / "render.yaml").write_text("services: []\n", encoding="utf-8")
    (repo / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    (repo / ".github" / "workflows" / "ci.yml").write_text("name: CI\n", encoding="utf-8")
    (repo / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")

    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "documento_tecnico.md").write_text("# Documento completo\n", encoding="utf-8")
    (repo / "docs" / "documento_tecnico.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    (repo / "docs" / "ficha_entrega.md").write_text("# Ficha completa\n", encoding="utf-8")
    (repo / "docs" / "declaracion_herramientas.md").write_text("# Declaracion firmada\n", encoding="utf-8")

    (repo / "evidencias").mkdir(exist_ok=True)
    (repo / "evidencias" / "README.md").write_text("# Evidencias completas\n", encoding="utf-8")
    (repo / "evidencias" / "aceptacion_20261205.txt").write_text("EXITOSO\n", encoding="utf-8")

    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "chore: entrega completa de prueba")
    _git(repo, "tag", "-a", "entrega-final", "-m", "Entrega final")


def test_verificar_entrega_y_empaquetar_exitoso(tmp_path):
    """Un repositorio completo con etiqueta entrega-final pasa verificación y arma el ZIP oficial."""
    repo = tmp_path / "repo_ok"
    _crear_repo_valido(repo)

    errores = verificar_entrega(repo, nombre_zip="PF_G01_Rivera_Sogamoso.zip")
    assert errores == []

    ruta_zip = empaquetar(grupo="01", apellidos="Rivera_Sogamoso", repo_dir=repo, salida_dir=tmp_path)
    assert ruta_zip.name == "PF_G01_Rivera_Sogamoso.zip"
    assert ruta_zip.exists()

    with zipfile.ZipFile(ruta_zip, "r") as zf:
        nombres = set(zf.namelist())
        assert "ficha_entrega.md" in nombres
        assert "documento_tecnico.pdf" in nombres
        assert "declaracion_herramientas.md" in nombres
        assert "evidencias/aceptacion_20261205.txt" in nombres
        assert "repositorio/README.md" in nombres
        assert "repositorio/render.yaml" in nombres


def test_verificar_entrega_detecta_pendiente_nombre_zip_archivos_y_secretos(tmp_path):
    """Detecta PENDIENTE, nombre de ZIP inválido, .env versionado, credenciales en git log y falta de tag."""
    repo = tmp_path / "repo_fallos"
    _crear_repo_valido(repo)

    # Eliminar tag, dejar PENDIENTE, versionar .env y meter cadena real en historial
    _git(repo, "tag", "-d", "entrega-final")
    (repo / "docs" / "documento_tecnico.md").write_text("# Falta URL: PENDIENTE\n", encoding="utf-8")
    cred_falsa_1 = "postgresql://" + "admin:" + "SuperSecreto99@db.neon.tech/prod"
    cred_falsa_2 = "postgresql://" + "prod_user:" + "ClaveReal123@ep-1.neon.tech/prod"
    (repo / ".env").write_text(f"ZC_DATABASE_URL={cred_falsa_1}\n", encoding="utf-8")
    (repo / "fuga.py").write_text(f"URL = '{cred_falsa_2}'\n", encoding="utf-8")
    _git(repo, "add", "-f", ".env", "fuga.py", "docs/documento_tecnico.md")
    _git(repo, "commit", "-m", "test: inyecta fallos esperados")

    errores = verificar_entrega(repo, nombre_zip="nombre_malo.zip")
    texto_errores = "\n".join(errores)
    assert "Nombre de ZIP inválido" in texto_errores
    assert "PENDIENTE" in texto_errores
    assert "Archivo de entorno versionado" in texto_errores
    assert "credenciales reales" in texto_errores
    assert "entrega-final" in texto_errores

    with pytest.raises(RuntimeError):
        empaquetar(grupo="01", apellidos="Rivera_Sogamoso", repo_dir=repo, salida_dir=tmp_path)

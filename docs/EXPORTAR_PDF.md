# Guía para Exportar Diagramas PNG y `docs/documento_tecnico.pdf`

> **IMPORTANTE:** Exporta el PDF **final** únicamente cuando ya hayas completado todos los campos por diligenciar en `docs/documento_tecnico.md`, `docs/declaracion_herramientas.md`, `docs/ficha_entrega.md` y `evidencias/README.md`.

## 1. Exportar diagramas Mermaid (`.mmd`) a PNG en `docs/img/`

Si dispones de Node.js, ejecuta desde la raíz del repositorio:

```bash
mkdir -p docs/img
npx -y @mermaid-js/mermaid-cli -i docs/c4-nivel2.mmd -o docs/img/c4-nivel2.png
npx -y @mermaid-js/mermaid-cli -i docs/despliegue.mmd -o docs/img/despliegue.png
npx -y @mermaid-js/mermaid-cli -i docs/er-reservas.mmd -o docs/img/er-reservas.png
npx -y @mermaid-js/mermaid-cli -i docs/er-parqueadero.mmd -o docs/img/er-parqueadero.png
npx -y @mermaid-js/mermaid-cli -i docs/secuencia-falla.mmd -o docs/img/secuencia-falla.png
```

## 2. Regenerar `docs/documento_tecnico.pdf`

### Opción A — Chrome / Edge Headless en Windows (PowerShell)
1. Convierte `docs/documento_tecnico.md` a HTML temporal (por ejemplo con Python `markdown` o abriéndolo en VS Code con vista previa Markdown) y ejecuta:
   ```powershell
   & "C:\Program Files\Google\Chrome\Application\chrome.exe" `
     --headless=new --disable-gpu --no-pdf-header-footer `
     --print-to-pdf="$PWD\docs\documento_tecnico.pdf" `
     "file:///$($PWD.Path.Replace('\','/'))/docs/documento_tecnico.html"
   ```

### Opción B — Pandoc (si está instalado)
```bash
pandoc docs/documento_tecnico.md -o docs/documento_tecnico.pdf --pdf-engine=xelatex -V geometry:margin=2cm
```

### Opción C — VS Code (extensión *Markdown PDF*)
1. Abre `docs/documento_tecnico.md` en VS Code.
2. Presiona `Ctrl+Shift+P` -> `Markdown PDF: Export (pdf)`.
3. Verifica que el archivo resultante quede guardado en `docs/documento_tecnico.pdf` y tenga máximo 15 páginas.

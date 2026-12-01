FROM python:3.13-slim

WORKDIR /app

# Instalar dependencias con versiones fijadas
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copiar paquetes de código (sin claves ni archivos de entorno)
COPY nucleo/ /app/nucleo/
COPY reservas_service/ /app/reservas_service/
COPY parqueadero_service/ /app/parqueadero_service/
COPY bff_porteria/ /app/bff_porteria/
COPY tools/ /app/tools/

# Crear usuario no root (uid 10001) y asignar permisos
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin appuser \
    && chown -R 10001:10001 /app

ENV PYTHONPATH=/app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

USER 10001

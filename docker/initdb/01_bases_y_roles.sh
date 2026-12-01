#!/usr/bin/env sh
# Crea dos bases y dos roles aislados en PostgreSQL 17 (Plan B local).
# Las contraseñas provienen exclusivamente de variables de entorno.
set -eu

: "${RESERVAS_DB_PASSWORD:?Falta la variable RESERVAS_DB_PASSWORD}"
: "${PARQUEADERO_DB_PASSWORD:?Falta la variable PARQUEADERO_DB_PASSWORD}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v res_pass="$RESERVAS_DB_PASSWORD" \
  -v par_pass="$PARQUEADERO_DB_PASSWORD" <<'EOSQL'
CREATE ROLE reservas_user LOGIN PASSWORD :'res_pass';
CREATE ROLE parqueadero_user LOGIN PASSWORD :'par_pass';

CREATE DATABASE zonas_reservas OWNER reservas_user;
CREATE DATABASE zonas_parqueadero OWNER parqueadero_user;

REVOKE ALL ON DATABASE zonas_reservas FROM PUBLIC;
REVOKE ALL ON DATABASE zonas_parqueadero FROM PUBLIC;

GRANT ALL PRIVILEGES ON DATABASE zonas_reservas TO reservas_user;
GRANT ALL PRIVILEGES ON DATABASE zonas_parqueadero TO parqueadero_user;
EOSQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "zonas_reservas" <<'EOSQL'
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO reservas_user;
EOSQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "zonas_parqueadero" <<'EOSQL'
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO parqueadero_user;
EOSQL

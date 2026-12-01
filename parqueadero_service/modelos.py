"""Modelos ORM SQLAlchemy 2 para parqueadero_service (sin FKs hacia otros servicios)."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class BaseParqueadero(DeclarativeBase):
    pass


class Visitante(BaseParqueadero):
    __tablename__ = "visitantes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    placa: Mapped[str] = mapped_column(String(12), unique=True, nullable=False)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    telefono: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    torre: Mapped[str] = mapped_column(String(20), nullable=False)
    apto: Mapped[str] = mapped_column(String(20), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class IngresoParqueadero(BaseParqueadero):
    __tablename__ = "ingresos_parqueadero"
    __table_args__ = (
        # Índice único parcial: solo puede haber un ingreso abierto (salida IS NULL) por placa
        Index(
            "uq_ingresos_placa_abierto",
            "placa",
            unique=True,
            postgresql_where=text("salida IS NULL"),
            sqlite_where=text("salida IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    placa: Mapped[str] = mapped_column(String(12), nullable=False)
    visitante_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("visitantes.id", ondelete="RESTRICT"), nullable=False
    )
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    torre: Mapped[str] = mapped_column(String(20), nullable=False)
    apto: Mapped[str] = mapped_column(String(20), nullable=False)
    portero_id: Mapped[str] = mapped_column(String(120), nullable=False)
    entrada: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    salida: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    valor: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cobrado: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    horas_cobradas: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class ConfigParqueadero(BaseParqueadero):
    __tablename__ = "config"

    clave: Mapped[str] = mapped_column(String(64), primary_key=True)
    valor: Mapped[str] = mapped_column(String(120), nullable=False)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PagoParqueadero(BaseParqueadero):
    __tablename__ = "pagos_parqueadero"
    __table_args__ = (
        Index("ix_pagos_parqueadero_ingreso_id", "ingreso_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ingreso_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ingresos_parqueadero.id", ondelete="CASCADE"), nullable=False
    )
    placa: Mapped[str] = mapped_column(String(12), nullable=False)
    portero_id: Mapped[str] = mapped_column(String(120), nullable=False)
    monto: Mapped[int] = mapped_column(Integer, nullable=False)
    estado: Mapped[str] = mapped_column(String(30), nullable=False)
    referencia: Mapped[str] = mapped_column(String(80), nullable=False)
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

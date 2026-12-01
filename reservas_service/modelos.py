"""Modelos ORM SQLAlchemy 2 para reservas_service (sin FKs hacia otros servicios)."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class BaseReservas(DeclarativeBase):
    pass


class Zona(BaseReservas):
    __tablename__ = "zonas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    franjas: Mapped[str] = mapped_column(Text, nullable=False)  # JSON de franjas horarias
    aforo: Mapped[int] = mapped_column(Integer, nullable=False)
    tarifa: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deposito: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_reservas_mes: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    cancelacion_horas: Mapped[int] = mapped_column(Integer, nullable=False, default=48)
    activa: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creada_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Reserva(BaseReservas):
    __tablename__ = "reservas"
    __table_args__ = (
        Index("ix_reservas_residente_fecha", "residente_id", "fecha"),
        Index("ix_reservas_zona_fecha", "zona_id", "fecha"),
        CheckConstraint(
            "estado IN ('pendiente_pago', 'confirmada', 'cancelada', 'expirada')",
            name="ck_reservas_estado",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zona_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("zonas.id", ondelete="RESTRICT"), nullable=False
    )
    zona_nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(120), nullable=False)
    residente_nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    apartamento_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    apartamento: Mapped[str] = mapped_column(String(50), nullable=False)
    fecha: Mapped[str] = mapped_column(String(10), nullable=False)  # YYYY-MM-DD (America/Bogota)
    franja: Mapped[str] = mapped_column(String(40), nullable=False)
    invitados: Mapped[int] = mapped_column(Integer, nullable=False)
    monto_alquiler: Mapped[int] = mapped_column(Integer, nullable=False)
    monto_deposito: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    estado: Mapped[str] = mapped_column(String(30), nullable=False)
    activa: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    slot_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    creada: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expira_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelada_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Pago(BaseReservas):
    __tablename__ = "pagos"
    __table_args__ = (
        Index("ix_pagos_reserva_id", "reserva_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    reserva_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("reservas.id", ondelete="CASCADE"), nullable=False
    )
    zona_nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    user_id: Mapped[str] = mapped_column(String(120), nullable=False)
    monto: Mapped[int] = mapped_column(Integer, nullable=False)
    estado: Mapped[str] = mapped_column(String(30), nullable=False)
    referencia: Mapped[str] = mapped_column(String(80), nullable=False)
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

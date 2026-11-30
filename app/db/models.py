import uuid
from datetime import datetime
from enum import Enum as PyEnum
from typing import Any, Dict, List
from sqlalchemy import ForeignKey, Integer, Numeric, String, Enum as SqlEnum, DateTime, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base

class RolUsuario(str, PyEnum):
    ADMIN = "admin"
    VENDEDOR = "vendedor"
    CLIENTE = "cliente"

class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), 
        primary_key=True, 
        default=uuid.uuid4
    )
    nombre: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    rol: Mapped[RolUsuario] = mapped_column(
        SqlEnum(RolUsuario, name="rol_usuario"),
        nullable=False,
        default=RolUsuario.CLIENTE
    )

    def __repr__(self) -> str:
        return f"<Usuario(id={self.id}, email={self.email}, rol={self.rol})>"

class Producto(Base):
    __tablename__ = "productos"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), 
        primary_key=True, 
        default=uuid.uuid4
    )
    nombre: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    descripcion: Mapped[str | None] = mapped_column(String(500), nullable=True)
    imagen_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Relación uno-a-muchos con VarianteProducto
    variantes: Mapped[List["VarianteProducto"]] = relationship(
        "VarianteProducto",
        back_populates="producto",
        cascade="all, delete-orphan"
    )

    # Relación uno-a-muchos con Resena
    resenas: Mapped[List["Resena"]] = relationship(
        "Resena",
        back_populates="producto",
        cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Producto(id={self.id}, nombre={self.nombre})>"

class VarianteProducto(Base):
    __tablename__ = "variantes_producto"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), 
        primary_key=True, 
        default=uuid.uuid4
    )
    producto_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("productos.id", ondelete="CASCADE"),
        nullable=False
    )
    sku: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    precio: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)  # Numeric para evitar errores de redondeo en precios
    stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    atributos: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)  # JSONB para PostgreSQL

    # Relación inversa a Producto
    producto: Mapped["Producto"] = relationship("Producto", back_populates="variantes")

    def __repr__(self) -> str:
        return f"<VarianteProducto(id={self.id}, sku={self.sku}, precio={self.precio}, stock={self.stock})>"

class RegistroAuditoria(Base):
    __tablename__ = "registros_auditoria"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), 
        primary_key=True, 
        default=uuid.uuid4
    )
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True
    )
    accion: Mapped[str] = mapped_column(String(100), nullable=False)
    tabla_afectada: Mapped[str] = mapped_column(String(100), nullable=False)
    registro_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    detalles: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # Relación con el usuario que ejecutó la acción
    usuario: Mapped[Usuario | None] = relationship("Usuario")

    def __repr__(self) -> str:
        return f"<RegistroAuditoria(id={self.id}, accion={self.accion}, tabla={self.tabla_afectada})>"

class Resena(Base):
    __tablename__ = "resenas"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), 
        primary_key=True, 
        default=uuid.uuid4
    )
    producto_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("productos.id", ondelete="CASCADE"),
        nullable=False
    )
    usuario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("usuarios.id", ondelete="CASCADE"),
        nullable=False
    )
    calificacion: Mapped[int] = mapped_column(Integer, nullable=False)
    comentario: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    fecha_creacion: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


    producto: Mapped["Producto"] = relationship("Producto", back_populates="resenas")
    usuario: Mapped[Usuario] = relationship("Usuario")

    @property
    def usuario_nombre(self) -> str:
        return self.usuario.nombre if self.usuario else "Usuario"

    def __repr__(self) -> str:
        return f"<Resena(id={self.id}, producto_id={self.producto_id}, calificacion={self.calificacion})>"

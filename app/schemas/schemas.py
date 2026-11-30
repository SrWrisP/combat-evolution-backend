import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.db.models import RolUsuario

class VarianteCreate(BaseModel):
    sku: str = Field(..., min_length=1, max_length=50, description="SKU único de la variante")
    precio: Decimal = Field(..., gt=0, description="Precio unitario, debe ser mayor que 0")
    stock: int = Field(..., ge=0, description="Stock disponible, debe ser mayor o igual que 0")
    atributos: Dict[str, Any] = Field(default_factory=dict, description="Atributos dinámicos en formato JSON (ej. talla, peso)")

class VarianteOut(BaseModel):
    id: uuid.UUID
    producto_id: uuid.UUID
    sku: str
    precio: Decimal
    stock: int
    atributos: Dict[str, Any]

    model_config = ConfigDict(from_attributes=True)

class ProductoCreate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=150, description="Nombre del producto, máximo 150 caracteres")
    descripcion: Optional[str] = Field(None, max_length=500, description="Descripción del producto, máximo 500 caracteres")
    variantes: List[VarianteCreate] = Field(default_factory=list, description="Lista de variantes a crear junto con el producto")

class ProductoOut(BaseModel):
    id: uuid.UUID
    nombre: str
    descripcion: Optional[str]
    imagen_url: Optional[str] = None
    variantes: List[VarianteOut] = []

    model_config = ConfigDict(from_attributes=True)

# Esquemas de seguridad y autenticación de usuarios
class UsuarioCreate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=100, description="Nombre completo del usuario")
    # Validación simple y segura del email
    email: str = Field(
        ..., 
        min_length=3, 
        max_length=255, 
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        description="Dirección de correo electrónico del usuario"
    )
    # Contraseña limitada a 72 para mitigar el descarte silencioso de bytes adicionales en bcrypt
    password: str = Field(
        ..., 
        min_length=8, 
        max_length=72, 
        description="Contraseña del usuario (mínimo 8, máximo 72 caracteres)"
    )
    rol: Optional[RolUsuario] = Field(default=RolUsuario.CLIENTE, description="Rol del usuario en el sistema")

class UsuarioOut(BaseModel):
    id: uuid.UUID
    nombre: str
    email: str
    rol: RolUsuario

    model_config = ConfigDict(from_attributes=True)

class Token(BaseModel):
    access_token: str
    token_type: str
    rol: str

# Esquemas de actualización con todos los campos opcionales
class VarianteUpdate(BaseModel):
    sku: Optional[str] = Field(None, min_length=1, max_length=50, description="SKU de la variante")
    precio: Optional[Decimal] = Field(None, gt=0, description="Precio unitario de la variante (mayor que 0)")
    stock: Optional[int] = Field(None, ge=0, description="Stock de la variante (mayor o igual que 0)")
    atributos: Optional[Dict[str, Any]] = Field(None, description="Atributos dinámicos en formato JSON")

class ProductoUpdate(BaseModel):
    nombre: Optional[str] = Field(None, min_length=1, max_length=150, description="Nombre del producto")
    descripcion: Optional[str] = Field(None, max_length=500, description="Descripción del producto")
    variantes: Optional[List[VarianteUpdate]] = Field(None, description="Variantes del producto")

# Esquemas para calificaciones y reseñas de productos
class ResenaCreate(BaseModel):
    calificacion: int = Field(..., ge=1, le=5, description="Calificación del producto del 1 al 5")
    comentario: Optional[str] = Field(None, max_length=1000, description="Comentario o reseña escrita del producto")

class ResenaOut(BaseModel):
    id: uuid.UUID
    usuario_id: uuid.UUID
    usuario_nombre: str
    calificacion: int
    comentario: Optional[str]
    fecha_creacion: datetime

    model_config = ConfigDict(from_attributes=True)

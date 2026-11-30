import uuid
from decimal import Decimal
from typing import Dict, List
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core import auth
from app.core.audit import registrar_accion
from app.core.email import (
    notificar_cambio_estado,
    notificar_nuevo_pedido,
    serializar_pedido_para_correo,
)
from app.db import models
from app.db.database import get_db
from app.schemas import schemas

router = APIRouter(
    prefix="/pedidos",
    tags=["Pedidos"]
)


def _cargar_pedido_con_detalles(db: Session, pedido_id: uuid.UUID) -> models.Pedido | None:
    return (
        db.query(models.Pedido)
        .options(selectinload(models.Pedido.detalles), joinedload(models.Pedido.usuario))
        .filter(models.Pedido.id == pedido_id)
        .first()
    )


@router.post(
    "",
    response_model=schemas.PedidoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crea un nuevo pedido descontando stock de forma transaccional"
)
def create_pedido(
    pedido_in: schemas.PedidoCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    # Agrupar posibles variante_id repetidos sumando cantidades
    cantidades_por_variante: Dict[uuid.UUID, int] = {}
    for item in pedido_in.items:
        cantidades_por_variante[item.variante_id] = (
            cantidades_por_variante.get(item.variante_id, 0) + item.cantidad
        )

    # Ordenar variante_id antes de consultar y bloquear para evitar deadlocks
    variante_ids_ordenados = sorted(cantidades_por_variante.keys())

    try:
        variantes = (
            db.query(models.VarianteProducto)
            .options(joinedload(models.VarianteProducto.producto))
            .filter(models.VarianteProducto.id.in_(variante_ids_ordenados))
            .order_by(models.VarianteProducto.id)
            .with_for_update(of=models.VarianteProducto)
            .all()
        )
        variantes_map = {v.id: v for v in variantes}

        for var_id in variante_ids_ordenados:
            if var_id not in variantes_map:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Variante de producto no encontrada: {var_id}"
                )

        total_pedido = Decimal("0.00")
        detalles_a_crear: List[models.DetallePedido] = []

        for var_id in variante_ids_ordenados:
            variante = variantes_map[var_id]
            cantidad = cantidades_por_variante[var_id]
            producto_nombre = variante.producto.nombre if variante.producto else "Producto"

            if variante.stock < cantidad:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Stock insuficiente para '{producto_nombre}' (SKU: {variante.sku}). "
                        f"Disponible: {variante.stock}, solicitado: {cantidad}."
                    )
                )

            precio_unitario = Decimal(str(variante.precio)).quantize(Decimal("0.01"))
            subtotal = (precio_unitario * cantidad).quantize(Decimal("0.01"))
            total_pedido += subtotal

            variante.stock -= cantidad

            detalles_a_crear.append(
                models.DetallePedido(
                    producto_id=variante.producto_id,
                    variante_id=variante.id,
                    producto_nombre=producto_nombre,
                    sku=variante.sku,
                    atributos_variante=dict(variante.atributos or {}),
                    cantidad=cantidad,
                    precio_unitario=precio_unitario,
                    subtotal=subtotal,
                )
            )

        db_pedido = models.Pedido(
            usuario_id=current_user.id,
            estado=models.EstadoPedido.PENDIENTE,
            total=total_pedido,
            direccion_envio=pedido_in.direccion_envio,
            ciudad=pedido_in.ciudad,
            telefono=pedido_in.telefono,
            notas=pedido_in.notas,
            detalles=detalles_a_crear,
        )
        db.add(db_pedido)
        db.commit()
        pedido_id = db_pedido.id

        registrar_accion(
            db=db,
            usuario_id=current_user.id,
            accion="CREAR_PEDIDO",
            tabla="pedidos",
            registro_id=pedido_id,
            detalles={
                "total": float(total_pedido),
                "items_count": len(detalles_a_crear),
                "estado": models.EstadoPedido.PENDIENTE.value,
            }
        )

        pedido_cargado = _cargar_pedido_con_detalles(db, pedido_id)
        pedido_data = serializar_pedido_para_correo(
            pedido=pedido_cargado or db_pedido,
            usuario_email=current_user.email,
            usuario_nombre=current_user.nombre,
        )
        background_tasks.add_task(notificar_nuevo_pedido, pedido_data)

        return pedido_cargado

    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error inesperado al procesar el pedido."
        )


@router.get(
    "/mios",
    response_model=List[schemas.PedidoOut],
    summary="Lista los pedidos del usuario autenticado"
)
def get_mis_pedidos(
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    return (
        db.query(models.Pedido)
        .options(selectinload(models.Pedido.detalles))
        .filter(models.Pedido.usuario_id == current_user.id)
        .order_by(models.Pedido.fecha_creacion.desc())
        .all()
    )


@router.get(
    "/{pedido_id}",
    response_model=schemas.PedidoOut,
    summary="Obtiene el detalle de un pedido por su ID"
)
def get_pedido(
    pedido_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    db_pedido = _cargar_pedido_con_detalles(db, pedido_id)
    if not db_pedido:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido no encontrado."
        )

    es_staff = current_user.rol in (models.RolUsuario.ADMIN, models.RolUsuario.VENDEDOR)
    if db_pedido.usuario_id != current_user.id and not es_staff:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tiene permisos para ver este pedido."
        )

    return db_pedido


@router.get(
    "",
    response_model=List[schemas.PedidoOut],
    summary="Lista paginada de todos los pedidos (admin/vendedor)"
)
def get_all_pedidos(
    skip: int = Query(default=0, ge=0, description="Registros a omitir"),
    limit: int = Query(default=20, ge=1, le=100, description="Límite de registros a retornar, máximo 100"),
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.require_role(["admin", "vendedor"]))
):
    return (
        db.query(models.Pedido)
        .options(selectinload(models.Pedido.detalles))
        .order_by(models.Pedido.fecha_creacion.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


@router.patch(
    "/{pedido_id}/estado",
    response_model=schemas.PedidoOut,
    summary="Actualiza el estado de un pedido (admin/vendedor)"
)
def update_pedido_estado(
    pedido_id: uuid.UUID,
    estado_in: schemas.PedidoEstadoUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.require_role(["admin", "vendedor"]))
):
    db_pedido = _cargar_pedido_con_detalles(db, pedido_id)
    if not db_pedido:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido no encontrado."
        )

    try:
        estado_anterior = db_pedido.estado.value
        estado_nuevo = estado_in.estado.value
        db_pedido.estado = estado_in.estado
        db.commit()

        registrar_accion(
            db=db,
            usuario_id=current_user.id,
            accion="ACTUALIZAR_ESTADO_PEDIDO",
            tabla="pedidos",
            registro_id=pedido_id,
            detalles={
                "estado_anterior": estado_anterior,
                "estado_nuevo": estado_nuevo,
            }
        )

        if estado_nuevo != estado_anterior:
            usuario_email = ""
            usuario_nombre = None
            if db_pedido.usuario:
                usuario_email = db_pedido.usuario.email
                usuario_nombre = db_pedido.usuario.nombre
            else:
                usuario_propietario = (
                    db.query(models.Usuario)
                    .filter(models.Usuario.id == db_pedido.usuario_id)
                    .first()
                )
                if usuario_propietario:
                    usuario_email = usuario_propietario.email
                    usuario_nombre = usuario_propietario.nombre

            if usuario_email:
                pedido_data = serializar_pedido_para_correo(
                    pedido=db_pedido,
                    usuario_email=usuario_email,
                    usuario_nombre=usuario_nombre,
                )
                background_tasks.add_task(
                    notificar_cambio_estado,
                    pedido_data,
                    estado_anterior,
                    estado_nuevo,
                )

        return _cargar_pedido_con_detalles(db, pedido_id)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error al actualizar el estado del pedido."
        )

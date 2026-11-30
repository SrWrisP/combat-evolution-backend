import uuid
from decimal import Decimal
from typing import Dict, Optional, Tuple

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core import auth, wompi
from app.core.audit import registrar_accion
from app.core.email import notificar_pago_confirmado, serializar_pedido_para_correo
from app.db import models
from app.db.database import get_db
from app.schemas import schemas

router = APIRouter(
    prefix="/pagos",
    tags=["Pagos"],
)

WOMPI_CHECKOUT_URL = "https://checkout.wompi.co/p/"
ESTADOS_RECHAZO_WOMPI = {"DECLINED", "VOIDED", "ERROR"}


def _es_staff(usuario: models.Usuario) -> bool:
    return usuario.rol in (models.RolUsuario.ADMIN, models.RolUsuario.VENDEDOR)


def reconciliar_transaccion_wompi(
    db: Session,
    tx_data: dict,
    background_tasks: Optional[BackgroundTasks] = None,
) -> Tuple[models.Pago, models.Pedido]:
    """
    Reconcilia idempotentemente una transacción de Wompi contra el Pago y Pedido locales.
    Si el pedido pasa de PENDIENTE a CANCELADO, devuelve el stock a las variantes asociadas.
    Dispara notificar_pago_confirmado únicamente si la transacción pasó efectivamente de PENDIENTE a CONFIRMADO.
    """
    wompi_tx_id = tx_data.get("id")
    referencia = tx_data.get("reference")
    status_wompi = tx_data.get("status")
    amount_in_cents = tx_data.get("amount_in_cents")
    metodo_pago = tx_data.get("payment_method_type")

    if not referencia or not status_wompi or amount_in_cents is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Datos de transacción Wompi incompletos.",
        )

    pago = (
        db.query(models.Pago)
        .filter(models.Pago.referencia == str(referencia))
        .with_for_update()
        .first()
    )
    if not pago:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pago no encontrado para la referencia {referencia}.",
        )

    pedido = (
        db.query(models.Pedido)
        .options(selectinload(models.Pedido.detalles), joinedload(models.Pedido.usuario))
        .filter(models.Pedido.id == pago.pedido_id)
        .with_for_update()
        .first()
    )
    if not pedido:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido asociado al pago no encontrado.",
        )

    try:
        monto_recibido = int(amount_in_cents)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Monto de transacción inválido.",
        )

    if monto_recibido != int(pago.monto_centavos):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El monto de la transacción no coincide con el registrado en el pago.",
        )

    if wompi_tx_id is not None:
        pago.wompi_transaccion_id = str(wompi_tx_id)
    pago.estado = str(status_wompi)
    if metodo_pago is not None:
        pago.metodo_pago = str(metodo_pago)

    audit_accion: Optional[str] = None
    audit_detalles: Optional[dict] = None
    transicion_confirmada = False

    if status_wompi == "APPROVED" and pedido.estado == models.EstadoPedido.PENDIENTE:
        pedido.estado = models.EstadoPedido.CONFIRMADO
        transicion_confirmada = True
        audit_accion = "PAGO_APROBADO_WOMPI"
        audit_detalles = {
            "referencia": pago.referencia,
            "wompi_transaccion_id": pago.wompi_transaccion_id,
            "monto_centavos": int(pago.monto_centavos),
            "metodo_pago": pago.metodo_pago,
        }
    elif status_wompi in ESTADOS_RECHAZO_WOMPI and pedido.estado == models.EstadoPedido.PENDIENTE:
        pedido.estado = models.EstadoPedido.CANCELADO

        cantidades_a_devolver: Dict[uuid.UUID, int] = {}
        for detalle in pedido.detalles:
            if detalle.variante_id is not None:
                cantidades_a_devolver[detalle.variante_id] = (
                    cantidades_a_devolver.get(detalle.variante_id, 0) + detalle.cantidad
                )

        if cantidades_a_devolver:
            variante_ids_ordenados = sorted(cantidades_a_devolver.keys())
            variantes = (
                db.query(models.VarianteProducto)
                .filter(models.VarianteProducto.id.in_(variante_ids_ordenados))
                .order_by(models.VarianteProducto.id)
                .with_for_update()
                .all()
            )
            for variante in variantes:
                variante.stock += cantidades_a_devolver.get(variante.id, 0)

        audit_accion = "PAGO_RECHAZADO_WOMPI"
        audit_detalles = {
            "referencia": pago.referencia,
            "wompi_transaccion_id": pago.wompi_transaccion_id,
            "estado_wompi": str(status_wompi),
            "metodo_pago": pago.metodo_pago,
        }

    db.commit()

    if audit_accion and audit_detalles is not None:
        registrar_accion(
            db=db,
            usuario_id=pedido.usuario_id,
            accion=audit_accion,
            tabla="pedidos",
            registro_id=pedido.id,
            detalles=audit_detalles,
        )

    # Disparar notificación solo si hubo transición de PENDIENTE -> CONFIRMADO en esta ejecución
    if transicion_confirmada and background_tasks is not None:
        usuario_email = ""
        usuario_nombre = None
        if pedido.usuario:
            usuario_email = pedido.usuario.email
            usuario_nombre = pedido.usuario.nombre
        else:
            usuario_propietario = (
                db.query(models.Usuario)
                .filter(models.Usuario.id == pedido.usuario_id)
                .first()
            )
            if usuario_propietario:
                usuario_email = usuario_propietario.email
                usuario_nombre = usuario_propietario.nombre

        if usuario_email:
            pedido_data = serializar_pedido_para_correo(
                pedido=pedido,
                usuario_email=usuario_email,
                usuario_nombre=usuario_nombre,
                referencia_pago=pago.referencia,
            )
            background_tasks.add_task(notificar_pago_confirmado, pedido_data)

    db.refresh(pago)
    db.refresh(pedido)
    return pago, pedido


@router.post(
    "/wompi/iniciar",
    response_model=schemas.WompiCheckoutInitOut,
    summary="Inicializa un pago con Wompi para un pedido pendiente",
)
def iniciar_pago_wompi(
    req: schemas.WompiIniciarRequest,
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.get_current_user),
):
    if not wompi.WOMPI_PUBLIC_KEY or not wompi.WOMPI_INTEGRITY_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Wompi no está configurado en .env.",
        )

    pedido = (
        db.query(models.Pedido)
        .options(joinedload(models.Pedido.usuario))
        .filter(models.Pedido.id == req.pedido_id)
        .first()
    )
    if not pedido:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pedido no encontrado o inválido para iniciar pago.",
        )

    if pedido.usuario_id != current_user.id and not _es_staff(current_user):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No tiene permisos para iniciar el pago de este pedido.",
        )

    if pedido.estado != models.EstadoPedido.PENDIENTE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"El pedido no está en estado pendiente (actual: {pedido.estado.value}).",
        )

    monto_centavos = int((pedido.total * Decimal("100")).quantize(Decimal("1")))
    referencia = f"CE-{str(pedido.id)[:8].upper()}-{uuid.uuid4().hex[:6].upper()}"

    pago = models.Pago(
        pedido_id=pedido.id,
        referencia=referencia,
        monto_centavos=monto_centavos,
        moneda="COP",
        estado="PENDING",
    )
    db.add(pago)
    db.commit()
    db.refresh(pago)

    firma_integridad = wompi.generar_firma_integridad(referencia, monto_centavos, "COP")
    redirect_url = f"{wompi.FRONTEND_URL.rstrip('/')}/checkout/resultado"
    cliente = pedido.usuario if pedido.usuario else current_user

    return schemas.WompiCheckoutInitOut(
        public_key=wompi.WOMPI_PUBLIC_KEY,
        referencia=referencia,
        monto_centavos=monto_centavos,
        moneda="COP",
        firma_integridad=firma_integridad,
        redirect_url=redirect_url,
        customer_email=cliente.email,
        customer_full_name=cliente.nombre,
        checkout_url=WOMPI_CHECKOUT_URL,
    )


@router.post(
    "/wompi/webhook",
    summary="Webhook público para notificaciones de eventos de Wompi",
)
async def webhook_wompi(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    x_event_checksum: Optional[str] = Header(default=None, alias="X-Event-Checksum"),
):
    if not wompi.WOMPI_EVENTS_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="WOMPI_EVENTS_SECRET no está configurado en .env.",
        )

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payload JSON inválido.",
        )

    if not wompi.verificar_firma_evento(payload, header_checksum=x_event_checksum):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firma de evento Wompi inválida.",
        )

    if payload.get("event") == "transaction.updated":
        data = payload.get("data")
        tx_data = data.get("transaction") if isinstance(data, dict) else None
        if isinstance(tx_data, dict):
            try:
                reconciliar_transaccion_wompi(db, tx_data, background_tasks=background_tasks)
            except HTTPException as exc:
                if exc.status_code == status.HTTP_404_NOT_FOUND:
                    return {"status": "ok"}
                raise

    return {"status": "ok"}


@router.get(
    "/wompi/verificar/{transaccion_id}",
    response_model=schemas.PagoVerificacionOut,
    summary="Consulta y reconcilia una transacción de Wompi",
)
def verificar_pago_wompi(
    transaccion_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.get_current_user),
):
    try:
        tx_data = wompi.consultar_transaccion_wompi(transaccion_id)
    except wompi.WompiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    referencia = tx_data.get("reference")
    if not referencia:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La transacción de Wompi no contiene una referencia válida.",
        )

    pago_local = (
        db.query(models.Pago)
        .options(joinedload(models.Pago.pedido))
        .filter(models.Pago.referencia == str(referencia))
        .first()
    )
    if not pago_local or not pago_local.pedido:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pago no encontrado para la referencia {referencia}.",
        )

    if pago_local.pedido.usuario_id != current_user.id and not _es_staff(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tiene permisos para verificar este pago.",
        )

    pago, pedido = reconciliar_transaccion_wompi(db, tx_data, background_tasks=background_tasks)

    return schemas.PagoVerificacionOut(
        pedido_id=pedido.id,
        estado_pedido=pedido.estado,
        estado_pago=pago.estado,
        referencia=pago.referencia,
        wompi_transaccion_id=pago.wompi_transaccion_id,
        metodo_pago=pago.metodo_pago,
        total=pedido.total,
    )

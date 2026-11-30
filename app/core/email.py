import logging
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, List, Optional

from app.core import config

logger = logging.getLogger(__name__)


def formatear_cop(valor: Any) -> str:
    """Formatea un número o Decimal a formato de moneda colombiana: $ 150.000 COP."""
    try:
        num = int(round(float(valor)))
        formato_miles = f"{num:,}".replace(",", ".")
        return f"$ {formato_miles} COP"
    except Exception:
        return f"$ {valor} COP"


def _enviar_correo(destinatarios: List[str], asunto: str, html_body: str, text_body: str) -> None:
    """
    Envía un correo electrónico multipart (HTML + Texto plano) utilizando SMTP estándar.
    Si faltan variables de configuración o destinatarios, opera en modo simulación (logging informativo)
    y nunca interrumpe el flujo principal en caso de error.
    """
    destinatarios_limpios = [d.strip() for d in destinatarios if d and d.strip()]

    if not destinatarios_limpios:
        logger.info(
            "Modo simulación de correo: lista de destinatarios vacía. Asunto: '%s'",
            asunto
        )
        return

    if not config.SMTP_HOST or not config.SMTP_USER or not config.SMTP_PASSWORD:
        logger.info(
            "Modo simulación de correo activo (SMTP no configurado). Asunto: '%s', Destinatarios: %s",
            asunto,
            destinatarios_limpios
        )
        return

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = asunto
        from_address = (
            f"{config.SMTP_FROM_NAME} <{config.SMTP_FROM_EMAIL}>"
            if config.SMTP_FROM_NAME
            else config.SMTP_FROM_EMAIL
        )
        msg["From"] = from_address
        msg["To"] = ", ".join(destinatarios_limpios)

        part_text = MIMEText(text_body, "plain", "utf-8")
        part_html = MIMEText(html_body, "html", "utf-8")
        msg.attach(part_text)
        msg.attach(part_html)

        if config.SMTP_PORT == 465:
            with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as server:
                server.login(config.SMTP_USER, config.SMTP_PASSWORD)
                server.send_message(msg, from_addr=config.SMTP_FROM_EMAIL, to_addrs=destinatarios_limpios)
        else:
            with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as server:
                context = ssl.create_default_context()
                server.starttls(context=context)
                server.login(config.SMTP_USER, config.SMTP_PASSWORD)
                server.send_message(msg, from_addr=config.SMTP_FROM_EMAIL, to_addrs=destinatarios_limpios)

        logger.info("Correo enviado exitosamente: '%s' a %s", asunto, destinatarios_limpios)
    except Exception as exc:
        logger.error(
            "Error al enviar correo '%s' a %s: %s",
            asunto,
            destinatarios_limpios,
            exc,
            exc_info=True
        )


def _render_plantilla_base(
    titulo: str,
    contenido_html: str,
    boton_texto: Optional[str] = None,
    boton_url: Optional[str] = None,
) -> str:
    """Genera la estructura HTML base compatible con clientes de correo y estética CombatEvolution."""
    boton_html = ""
    if boton_texto and boton_url:
        boton_html = f"""
        <table border="0" cellpadding="0" cellspacing="0" style="margin-top: 25px; margin-bottom: 10px;">
          <tr>
            <td align="center" style="border-radius: 6px; background-color: #f59e0b;">
              <a href="{boton_url}" target="_blank" style="font-size: 15px; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #000000; font-weight: bold; text-decoration: none; border-radius: 6px; padding: 12px 26px; border: 1px solid #f59e0b; display: inline-block;">
                {boton_texto}
              </a>
            </td>
          </tr>
        </table>
        """

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{titulo}</title>
</head>
<body style="margin: 0; padding: 0; background-color: #0a0a0a; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #e5e5e5; -webkit-font-smoothing: antialiased;">
  <table width="100%" border="0" cellpadding="0" cellspacing="0" style="background-color: #0a0a0a; padding: 30px 10px;">
    <tr>
      <td align="center">
        <!-- Tarjeta Principal -->
        <table width="100%" border="0" cellpadding="0" cellspacing="0" style="max-width: 600px; background-color: #171717; border: 1px solid #262626; border-radius: 8px; overflow: hidden; box-shadow: 0 4px 12px rgba(0,0,0,0.5);">
          <!-- Encabezado / Branding -->
          <tr>
            <td style="padding: 24px 30px; border-bottom: 1px solid #262626; background-color: #121212;">
              <table width="100%" border="0" cellpadding="0" cellspacing="0">
                <tr>
                  <td>
                    <span style="font-size: 20px; font-weight: 800; letter-spacing: 1.5px; color: #ffffff; text-transform: uppercase;">
                      COMBAT<span style="color: #f59e0b;">EVOLUTION</span>
                    </span>
                  </td>
                  <td align="right">
                    <span style="font-size: 12px; color: #a3a3a3; letter-spacing: 0.5px; text-transform: uppercase;">
                      Tienda Oficial
                    </span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <!-- Cuerpo de la Notificación -->
          <tr>
            <td style="padding: 30px;">
              <h2 style="margin: 0 0 16px 0; font-size: 20px; font-weight: 700; color: #ffffff; letter-spacing: -0.3px;">
                {titulo}
              </h2>
              {contenido_html}
              {boton_html}
            </td>
          </tr>
          <!-- Pie de Página -->
          <tr>
            <td style="padding: 20px 30px; border-top: 1px solid #262626; background-color: #121212; text-align: center;">
              <p style="margin: 0 0 6px 0; font-size: 12px; color: #737373;">
                © CombatEvolution. Equipamiento y protección de alto rendimiento.
              </p>
              <p style="margin: 0; font-size: 11px; color: #525252;">
                Este es un mensaje automático generado por nuestro sistema, por favor no respondas a este correo.
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def _construir_tabla_items_html(items: list[dict], total_formateado: str) -> str:
    """Construye una tabla HTML estilizada para los ítems del pedido."""
    filas = []
    for item in items:
        detalles_attr = ""
        atributos = item.get("atributos") or {}
        if atributos:
            attr_strs = [f"{k}: {v}" for k, v in atributos.items()]
            detalles_attr = f'<br/><span style="color: #737373; font-size: 12px;">{", ".join(attr_strs)}</span>'

        filas.append(f"""
        <tr style="border-bottom: 1px solid #262626;">
          <td style="padding: 12px 8px; color: #ffffff; font-size: 14px;">
            <strong>{item.get('producto_nombre', 'Producto')}</strong>
            <br/><span style="color: #a3a3a3; font-size: 12px;">SKU: {item.get('sku', '')}</span>
            {detalles_attr}
          </td>
          <td align="center" style="padding: 12px 8px; color: #d4d4d4; font-size: 14px;">
            {item.get('cantidad', 1)}
          </td>
          <td align="right" style="padding: 12px 8px; color: #ffffff; font-weight: 600; font-size: 14px;">
            {item.get('subtotal_formateado', '$ 0 COP')}
          </td>
        </tr>
        """)

    filas_html = "".join(filas)
    return f"""
    <table width="100%" border="0" cellpadding="0" cellspacing="0" style="border-collapse: collapse; margin-top: 16px; margin-bottom: 20px;">
      <thead>
        <tr style="border-bottom: 1px solid #333333; color: #a3a3a3; font-size: 12px; text-transform: uppercase;">
          <th align="left" style="padding: 8px 8px;">Producto</th>
          <th align="center" style="padding: 8px 8px;">Cant.</th>
          <th align="right" style="padding: 8px 8px;">Subtotal</th>
        </tr>
      </thead>
      <tbody>
        {filas_html}
      </tbody>
      <tfoot>
        <tr style="border-top: 2px solid #333333;">
          <td colspan="2" style="padding: 14px 8px; color: #ffffff; font-size: 15px; font-weight: bold;">
            Total del Pedido:
          </td>
          <td align="right" style="padding: 14px 8px; color: #f59e0b; font-size: 17px; font-weight: bold;">
            {total_formateado}
          </td>
        </tr>
      </tfoot>
    </table>
    """


def _construir_items_texto(items: list[dict], total_formateado: str) -> str:
    """Construye un resumen en texto plano de los ítems del pedido."""
    lineas = []
    for item in items:
        lineas.append(
            f"- {item.get('producto_nombre', 'Producto')} (x{item.get('cantidad', 1)}) "
            f"[SKU: {item.get('sku', '')}] -> {item.get('subtotal_formateado', '$ 0 COP')}"
        )
    lineas.append(f"TOTAL: {total_formateado}")
    return "\n".join(lineas)


def serializar_pedido_para_correo(
    pedido: Any,
    usuario_email: str,
    usuario_nombre: Optional[str] = None,
    referencia_pago: Optional[str] = None,
) -> dict:
    """
    Extrae todos los atributos necesarios del pedido en un diccionario plano con tipos primitivos.
    Debe invocarse mientras la sesión SQLAlchemy está abierta para evitar DetachedInstanceError en BackgroundTasks.
    """
    id_str = str(pedido.id)
    id_corto = id_str[:8].upper()

    # Resolver nombre del usuario
    nombre = usuario_nombre
    if not nombre and hasattr(pedido, "usuario") and pedido.usuario:
        nombre = getattr(pedido.usuario, "nombre", None)
    if not nombre:
        nombre = "Cliente"

    # Resolver estado del pedido
    estado_val = pedido.estado.value if hasattr(pedido.estado, "value") else str(pedido.estado)

    # Serializar ítems
    items_serializados: List[dict] = []
    detalles = getattr(pedido, "detalles", []) or []
    for det in detalles:
        precio_unit = float(det.precio_unitario) if det.precio_unitario is not None else 0.0
        subtot = float(det.subtotal) if det.subtotal is not None else 0.0
        items_serializados.append({
            "producto_nombre": det.producto_nombre,
            "sku": det.sku,
            "cantidad": det.cantidad,
            "precio_unitario": precio_unit,
            "subtotal": subtot,
            "precio_unitario_formateado": formatear_cop(precio_unit),
            "subtotal_formateado": formatear_cop(subtot),
            "atributos": dict(det.atributos_variante or {}),
        })

    total_float = float(pedido.total) if pedido.total is not None else 0.0

    return {
        "id": id_str,
        "id_corto": id_corto,
        "usuario_id": str(pedido.usuario_id),
        "usuario_email": str(usuario_email).strip() if usuario_email else "",
        "usuario_nombre": str(nombre).strip(),
        "estado": estado_val,
        "total": total_float,
        "total_formateado": formatear_cop(total_float),
        "direccion_envio": str(pedido.direccion_envio or ""),
        "ciudad": str(pedido.ciudad or ""),
        "telefono": str(pedido.telefono or ""),
        "notas": str(pedido.notas or "") if pedido.notas else "",
        "referencia_pago": str(referencia_pago or "") if referencia_pago else "",
        "items": items_serializados,
    }


def notificar_nuevo_pedido(pedido_data: dict) -> None:
    """
    Notifica la creación de un nuevo pedido:
    - Al cliente: confirmación de recepción, resumen y aviso de pendiente de pago.
    - A los administradores: alerta de nuevo pedido recibido.
    """
    id_corto = pedido_data.get("id_corto", "")
    cliente_email = pedido_data.get("usuario_email", "")
    cliente_nombre = pedido_data.get("usuario_nombre", "Cliente")
    total_formateado = pedido_data.get("total_formateado", "$ 0 COP")
    items = pedido_data.get("items", [])
    frontend_pedidos_url = f"{config.FRONTEND_URL.rstrip('/')}/mi-cuenta/pedidos"

    tabla_items_html = _construir_tabla_items_html(items, total_formateado)
    resumen_items_texto = _construir_items_texto(items, total_formateado)

    # 1. Correo al Cliente
    if cliente_email:
        asunto_cliente = f"Hemos recibido tu pedido #{id_corto} - CombatEvolution"
        html_cliente = _render_plantilla_base(
            titulo=f"¡Gracias por tu compra, {cliente_nombre}!",
            contenido_html=f"""
            <p style="font-size: 15px; line-height: 1.6; color: #d4d4d4; margin-top: 0;">
              Tu pedido <strong>#{id_corto}</strong> ha sido registrado con éxito en nuestro sistema y se encuentra 
              <span style="color: #f59e0b; font-weight: bold;">pendiente de confirmación de pago</span>.
            </p>
            <div style="background-color: #212121; border-left: 4px solid #f59e0b; padding: 12px 16px; border-radius: 4px; margin: 18px 0;">
              <p style="margin: 0; font-size: 13px; color: #a3a3a3;">
                Una vez confirmado tu pago a través de nuestra pasarela de pagos Wompi, comenzaremos de inmediato con la preparación y despacho de tu equipo.
              </p>
            </div>
            <h3 style="font-size: 16px; color: #ffffff; margin: 24px 0 8px 0; border-bottom: 1px solid #262626; padding-bottom: 6px;">
              Resumen del Pedido
            </h3>
            {tabla_items_html}
            <h3 style="font-size: 15px; color: #ffffff; margin: 20px 0 8px 0; border-bottom: 1px solid #262626; padding-bottom: 6px;">
              Datos de Entrega
            </h3>
            <p style="font-size: 13px; line-height: 1.6; color: #a3a3a3; margin: 0;">
              <strong>Dirección:</strong> {pedido_data.get('direccion_envio', '')}<br/>
              <strong>Ciudad:</strong> {pedido_data.get('ciudad', '')}<br/>
              <strong>Teléfono de contacto:</strong> {pedido_data.get('telefono', '')}
            </p>
            """,
            boton_texto="Ver Estado de mi Pedido",
            boton_url=frontend_pedidos_url,
        )

        texto_cliente = f"""¡Hola {cliente_nombre}!

Tu pedido #{id_corto} ha sido registrado exitosamente y se encuentra PENDIENTE DE PAGO.

{resumen_items_texto}

Datos de Envío:
- Dirección: {pedido_data.get('direccion_envio', '')}
- Ciudad: {pedido_data.get('ciudad', '')}
- Teléfono: {pedido_data.get('telefono', '')}

Puedes consultar el estado de tu pedido en: {frontend_pedidos_url}

CombatEvolution
"""
        _enviar_correo([cliente_email], asunto_cliente, html_cliente, texto_cliente)

    # 2. Correo a Administradores
    if config.ADMIN_NOTIFICATION_EMAILS:
        asunto_admin = f"📦 [Nuevo Pedido] #{id_corto} - {cliente_nombre} ({total_formateado})"
        notas = pedido_data.get("notas") or "Sin notas adicionales"
        html_admin = _render_plantilla_base(
            titulo=f"Nuevo Pedido Creado #{id_corto}",
            contenido_html=f"""
            <div style="background-color: #212121; border-left: 4px solid #f59e0b; padding: 12px 16px; border-radius: 4px; margin-bottom: 20px;">
              <span style="font-size: 13px; color: #f59e0b; font-weight: bold; text-transform: uppercase;">Estado: Pendiente de Pago</span>
            </div>
            <table width="100%" border="0" cellpadding="4" cellspacing="0" style="font-size: 14px; color: #d4d4d4; margin-bottom: 20px;">
              <tr><td width="30%" style="color: #737373;"><strong>ID Completo:</strong></td><td>{pedido_data.get('id', '')}</td></tr>
              <tr><td style="color: #737373;"><strong>Cliente:</strong></td><td>{cliente_nombre}</td></tr>
              <tr><td style="color: #737373;"><strong>Correo:</strong></td><td>{cliente_email}</td></tr>
              <tr><td style="color: #737373;"><strong>Teléfono:</strong></td><td>{pedido_data.get('telefono', '')}</td></tr>
              <tr><td style="color: #737373;"><strong>Ciudad:</strong></td><td>{pedido_data.get('ciudad', '')}</td></tr>
              <tr><td style="color: #737373;"><strong>Dirección:</strong></td><td>{pedido_data.get('direccion_envio', '')}</td></tr>
              <tr><td style="color: #737373;"><strong>Notas:</strong></td><td>{notas}</td></tr>
            </table>
            <h3 style="font-size: 16px; color: #ffffff; margin: 20px 0 8px 0; border-bottom: 1px solid #262626; padding-bottom: 6px;">
              Ítems del Pedido
            </h3>
            {tabla_items_html}
            """,
            boton_texto="Ir al Panel de Administración",
            boton_url=f"{config.FRONTEND_URL.rstrip('/')}/admin/pedidos",
        )

        texto_admin = f"""NUEVO PEDIDO CREADO: #{id_corto}
Estado: PENDIENTE

Cliente: {cliente_nombre}
Correo: {cliente_email}
Teléfono: {pedido_data.get('telefono', '')}
Ciudad: {pedido_data.get('ciudad', '')}
Dirección: {pedido_data.get('direccion_envio', '')}
Notas: {notas}

{resumen_items_texto}
"""
        _enviar_correo(config.ADMIN_NOTIFICATION_EMAILS, asunto_admin, html_admin, texto_admin)


def notificar_pago_confirmado(pedido_data: dict) -> None:
    """
    Notifica que el pago de un pedido ha sido confirmado por Wompi:
    - Al cliente: confirmación de pago aprobado, referencia de Wompi y aviso de inicio de preparación.
    - A los administradores: alerta prioritaria "PAGO CONFIRMADO — Listo para despachar" con dirección completa y notas.
    """
    id_corto = pedido_data.get("id_corto", "")
    cliente_email = pedido_data.get("usuario_email", "")
    cliente_nombre = pedido_data.get("usuario_nombre", "Cliente")
    total_formateado = pedido_data.get("total_formateado", "$ 0 COP")
    referencia_pago = pedido_data.get("referencia_pago", "Wompi")
    items = pedido_data.get("items", [])
    frontend_pedidos_url = f"{config.FRONTEND_URL.rstrip('/')}/mi-cuenta/pedidos"

    tabla_items_html = _construir_tabla_items_html(items, total_formateado)
    resumen_items_texto = _construir_items_texto(items, total_formateado)

    # 1. Correo al Cliente
    if cliente_email:
        asunto_cliente = f"¡Pago confirmado! Pedido #{id_corto} en preparación - CombatEvolution"
        html_cliente = _render_plantilla_base(
            titulo=f"¡Pago aprobado con éxito, {cliente_nombre}!",
            contenido_html=f"""
            <div style="background-color: #142e1b; border-left: 4px solid #22c55e; padding: 14px 18px; border-radius: 4px; margin-bottom: 22px;">
              <p style="margin: 0; font-size: 14px; color: #86efac; font-weight: bold;">
                ✓ Tu pago ha sido aprobado por Wompi.
              </p>
              <p style="margin: 4px 0 0 0; font-size: 12px; color: #4ade80;">
                Referencia de transacción: <strong>{referencia_pago}</strong>
              </p>
            </div>
            <p style="font-size: 15px; line-height: 1.6; color: #d4d4d4;">
              ¡Tu equipo entra en fase de preparación en nuestro taller! Te notificaremos con el número de guía en cuanto sea despachado a tu dirección.
            </p>
            <h3 style="font-size: 16px; color: #ffffff; margin: 24px 0 8px 0; border-bottom: 1px solid #262626; padding-bottom: 6px;">
              Resumen de tu Compra
            </h3>
            {tabla_items_html}
            <h3 style="font-size: 15px; color: #ffffff; margin: 20px 0 8px 0; border-bottom: 1px solid #262626; padding-bottom: 6px;">
              Destino de Entrega
            </h3>
            <p style="font-size: 13px; line-height: 1.6; color: #a3a3a3; margin: 0;">
              <strong>Dirección:</strong> {pedido_data.get('direccion_envio', '')}<br/>
              <strong>Ciudad:</strong> {pedido_data.get('ciudad', '')}<br/>
              <strong>Teléfono:</strong> {pedido_data.get('telefono', '')}
            </p>
            """,
            boton_texto="Consultar Estado en Mi Cuenta",
            boton_url=frontend_pedidos_url,
        )

        texto_cliente = f"""¡Hola {cliente_nombre}!

¡Tu pago para el pedido #{id_corto} ha sido aprobado exitosamente!
Referencia Wompi: {referencia_pago}

Tu equipo entra de inmediato en preparación en nuestro taller.

{resumen_items_texto}

Dirección de Envío: {pedido_data.get('direccion_envio', '')}, {pedido_data.get('ciudad', '')}

Puedes revisar los detalles de tu compra en: {frontend_pedidos_url}

CombatEvolution
"""
        _enviar_correo([cliente_email], asunto_cliente, html_cliente, texto_cliente)

    # 2. Correo Prioritario a Administradores
    if config.ADMIN_NOTIFICATION_EMAILS:
        asunto_admin = f"🚨 PAGO CONFIRMADO — Listo para despachar #{id_corto} ({total_formateado})"
        notas = pedido_data.get("notas") or "Sin notas adicionales"
        html_admin = _render_plantilla_base(
            titulo=f"PAGO CONFIRMADO — Listo para despachar #{id_corto}",
            contenido_html=f"""
            <div style="background-color: #142e1b; border: 1px solid #22c55e; padding: 14px 18px; border-radius: 6px; margin-bottom: 22px;">
              <span style="font-size: 14px; color: #86efac; font-weight: bold; text-transform: uppercase;">
                ✓ Pago Aprobado por Wompi — Preparar despacho
              </span>
              <br/>
              <span style="font-size: 13px; color: #4ade80;">
                Referencia: <strong>{referencia_pago}</strong>
              </span>
            </div>
            <h3 style="font-size: 15px; color: #ffffff; margin: 16px 0 10px 0; border-bottom: 1px solid #262626; padding-bottom: 6px;">
              Datos de Despacho del Cliente
            </h3>
            <table width="100%" border="0" cellpadding="4" cellspacing="0" style="font-size: 14px; color: #d4d4d4; margin-bottom: 20px;">
              <tr><td width="35%" style="color: #737373;"><strong>Nombre Cliente:</strong></td><td>{cliente_nombre}</td></tr>
              <tr><td style="color: #737373;"><strong>Teléfono:</strong></td><td><strong>{pedido_data.get('telefono', '')}</strong></td></tr>
              <tr><td style="color: #737373;"><strong>Dirección Completa:</strong></td><td><strong>{pedido_data.get('direccion_envio', '')}</strong></td></tr>
              <tr><td style="color: #737373;"><strong>Ciudad / Depto:</strong></td><td><strong>{pedido_data.get('ciudad', '')}</strong></td></tr>
              <tr><td style="color: #737373;"><strong>Notas de Envío:</strong></td><td style="color: #f59e0b;">{notas}</td></tr>
              <tr><td style="color: #737373;"><strong>Correo:</strong></td><td>{cliente_email}</td></tr>
            </table>
            <h3 style="font-size: 16px; color: #ffffff; margin: 20px 0 8px 0; border-bottom: 1px solid #262626; padding-bottom: 6px;">
              Ítems a Despachar
            </h3>
            {tabla_items_html}
            """,
            boton_texto="Gestionar Pedido en Panel Admin",
            boton_url=f"{config.FRONTEND_URL.rstrip('/')}/admin/pedidos",
        )

        texto_admin = f"""🚨 ALERTA: PAGO CONFIRMADO — Listo para despachar #{id_corto}
Referencia Wompi: {referencia_pago}
Total Pagado: {total_formateado}

DATOS PARA DESPACHO:
- Nombre: {cliente_nombre}
- Teléfono: {pedido_data.get('telefono', '')}
- Dirección: {pedido_data.get('direccion_envio', '')}
- Ciudad: {pedido_data.get('ciudad', '')}
- Notas: {notas}
- Correo: {cliente_email}

{resumen_items_texto}
"""
        _enviar_correo(config.ADMIN_NOTIFICATION_EMAILS, asunto_admin, html_admin, texto_admin)


def notificar_cambio_estado(pedido_data: dict, estado_anterior: str, estado_nuevo: str) -> None:
    """
    Notifica al cliente cuando el estado de su pedido ha sido actualizado por un administrador o vendedor.
    Incluye mensaje contextual según el nuevo estado y enlace directo a su cuenta.
    """
    id_corto = pedido_data.get("id_corto", "")
    cliente_email = pedido_data.get("usuario_email", "")
    cliente_nombre = pedido_data.get("usuario_nombre", "Cliente")
    total_formateado = pedido_data.get("total_formateado", "$ 0 COP")
    frontend_pedidos_url = f"{config.FRONTEND_URL.rstrip('/')}/mi-cuenta/pedidos"

    # Mensajes contextuales según estado
    mensajes_por_estado = {
        "confirmado": "Tu pedido ha sido confirmado exitosamente y pasará a fase de preparación en nuestro taller.",
        "enviado": "¡Tu pedido está en camino! Hemos despachado tu equipo a la dirección indicada.",
        "entregado": "Tu pedido ha sido entregado exitosamente. ¡Esperamos que disfrutes al máximo tu equipo de entrenamiento!",
        "cancelado": "Tu pedido ha sido cancelado. Si tienes alguna duda sobre esta cancelación o sobre tu reembolso, contáctanos a soporte.",
    }

    mensaje_contextual = mensajes_por_estado.get(
        estado_nuevo.lower(),
        f"El estado de tu pedido ha sido actualizado a: {estado_nuevo.upper()}."
    )

    asunto = f"Actualización de tu pedido #{id_corto}: {estado_nuevo.capitalize()} - CombatEvolution"

    items = pedido_data.get("items", [])
    tabla_items_html = _construir_tabla_items_html(items, total_formateado)
    resumen_items_texto = _construir_items_texto(items, total_formateado)

    color_estado = "#f59e0b"
    if estado_nuevo.lower() in ("confirmado", "enviado", "entregado"):
        color_estado = "#22c55e"
    elif estado_nuevo.lower() == "cancelado":
        color_estado = "#ef4444"

    html_cliente = _render_plantilla_base(
        titulo=f"Actualización de tu Pedido #{id_corto}",
        contenido_html=f"""
        <p style="font-size: 15px; line-height: 1.6; color: #d4d4d4; margin-top: 0;">
          Hola <strong>{cliente_nombre}</strong>,
        </p>
        <div style="background-color: #212121; border-left: 4px solid {color_estado}; padding: 14px 18px; border-radius: 4px; margin: 18px 0;">
          <p style="margin: 0; font-size: 15px; color: #ffffff; font-weight: bold;">
            Nuevo estado: <span style="color: {color_estado}; text-transform: uppercase;">{estado_nuevo}</span>
          </p>
          <p style="margin: 6px 0 0 0; font-size: 13px; color: #d4d4d4; line-height: 1.5;">
            {mensaje_contextual}
          </p>
        </div>
        <p style="font-size: 13px; color: #737373;">
          Estado anterior: <em>{estado_anterior.upper()}</em> → Estado actual: <em>{estado_nuevo.upper()}</em>
        </p>
        <h3 style="font-size: 16px; color: #ffffff; margin: 24px 0 8px 0; border-bottom: 1px solid #262626; padding-bottom: 6px;">
          Resumen del Pedido
        </h3>
        {tabla_items_html}
        """,
        boton_texto="Ver Detalles en Mi Cuenta",
        boton_url=frontend_pedidos_url,
    )

    texto_cliente = f"""¡Hola {cliente_nombre}!

El estado de tu pedido #{id_corto} ha cambiado de {estado_anterior.upper()} a {estado_nuevo.upper()}.

{mensaje_contextual}

{resumen_items_texto}

Revisa el estado de tu pedido en cualquier momento en: {frontend_pedidos_url}

CombatEvolution
"""
    _enviar_correo([cliente_email], asunto, html_cliente, texto_cliente)

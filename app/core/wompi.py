import hashlib
import hmac
import os
from typing import Any, Optional

import httpx

import app.core.config  # noqa: F401 - Asegura la carga de variables desde .env

WOMPI_PUBLIC_KEY: str = os.getenv("WOMPI_PUBLIC_KEY") or ""
WOMPI_INTEGRITY_SECRET: str = os.getenv("WOMPI_INTEGRITY_SECRET") or ""
WOMPI_EVENTS_SECRET: str = os.getenv("WOMPI_EVENTS_SECRET") or ""
WOMPI_ENV: str = os.getenv("WOMPI_ENV") or "sandbox"
FRONTEND_URL: str = os.getenv("FRONTEND_URL") or "http://localhost:3001"


class WompiError(Exception):
    """Error controlado al comunicarse con la API de Wompi."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def get_wompi_base_url() -> str:
    """Retorna la URL base de Wompi según el entorno configurado."""
    if WOMPI_ENV.lower() == "production":
        return "https://production.wompi.co/v1"
    return "https://sandbox.wompi.co/v1"


def generar_firma_integridad(referencia: str, monto_centavos: int, moneda: str = "COP") -> str:
    """Calcula la firma SHA-256 de integridad requerida por el checkout de Wompi."""
    cadena = f"{referencia}{monto_centavos}{moneda}{WOMPI_INTEGRITY_SECRET}"
    return hashlib.sha256(cadena.encode("utf-8")).hexdigest()


def _obtener_valor_anidado(data: dict[str, Any], ruta: str) -> Any:
    """Resuelve una propiedad en notación con puntos sobre un diccionario."""
    actual: Any = data
    for parte in ruta.split("."):
        if not isinstance(actual, dict) or parte not in actual:
            return None
        actual = actual[parte]
    return actual


def verificar_firma_evento(payload: dict, header_checksum: Optional[str] = None) -> bool:
    """
    Valida la autenticidad de un evento webhook de Wompi mediante SHA-256 y comparación
    en tiempo constante contra signature.checksum y opcionalmente X-Event-Checksum.
    """
    if not WOMPI_EVENTS_SECRET or not isinstance(payload, dict):
        return False

    signature = payload.get("signature")
    data = payload.get("data")
    timestamp = payload.get("timestamp")

    if not isinstance(signature, dict) or not isinstance(data, dict) or timestamp is None:
        return False

    properties = signature.get("properties")
    checksum = signature.get("checksum")

    if not isinstance(properties, list) or not properties or not isinstance(checksum, str) or not checksum:
        return False

    valores: list[str] = []
    for prop in properties:
        if not isinstance(prop, str) or not prop:
            return False
        valor = _obtener_valor_anidado(data, prop)
        if valor is None:
            return False
        valores.append(str(valor))

    cadena = "".join(valores) + str(timestamp) + WOMPI_EVENTS_SECRET
    calculado = hashlib.sha256(cadena.encode("utf-8")).hexdigest().lower()

    if not hmac.compare_digest(calculado, checksum.strip().lower()):
        return False

    if header_checksum is not None:
        if not isinstance(header_checksum, str) or not hmac.compare_digest(
            calculado, header_checksum.strip().lower()
        ):
            return False

    return True


def consultar_transaccion_wompi(transaccion_id: str) -> dict:
    """Consulta el estado actual de una transacción en la API REST de Wompi."""
    url = f"{get_wompi_base_url()}/transactions/{transaccion_id}"
    try:
        resp = httpx.get(url, timeout=10.0)
        resp.raise_for_status()
    except httpx.TimeoutException as exc:
        raise WompiError(
            "Tiempo de espera agotado al consultar la transacción en Wompi.",
            status_code=504,
        ) from exc
    except httpx.HTTPStatusError as exc:
        status_code = 404 if exc.response.status_code == 404 else 502
        raise WompiError(
            f"Error HTTP {exc.response.status_code} al consultar la transacción {transaccion_id} en Wompi.",
            status_code=status_code,
        ) from exc
    except httpx.RequestError as exc:
        raise WompiError(
            f"Error de red al consultar la transacción en Wompi: {exc}",
            status_code=502,
        ) from exc

    try:
        body = resp.json()
        data = body["data"]
    except (ValueError, KeyError, TypeError) as exc:
        raise WompiError(
            "La respuesta de Wompi no contiene un bloque 'data' válido.",
            status_code=502,
        ) from exc

    if not isinstance(data, dict):
        raise WompiError(
            "Formato inesperado de datos al consultar la transacción en Wompi.",
            status_code=502,
        )

    return data

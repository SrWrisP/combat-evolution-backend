import os
from typing import Optional
from fastapi import Request, Header, HTTPException, status
import httpx
from app.core import config  # Carga de variables de entorno desde .env

# Llave oficial de pruebas de Cloudflare como fallback para desarrollo local
DEFAULT_TEST_SECRET_KEY = "1x0000000000000000000000000000000AA"
TURNSTILE_SECRET_KEY = os.getenv("TURNSTILE_SECRET_KEY", DEFAULT_TEST_SECRET_KEY)
TURNSTILE_ENABLED = os.getenv("TURNSTILE_ENABLED", "true")


def verify_turnstile(
    request: Request,
    x_turnstile_token: Optional[str] = Header(default=None, alias="X-Turnstile-Token")
) -> None:
    """
    Dependencia de FastAPI para validar tokens de Cloudflare Turnstile.
    """
    # Si TURNSTILE_ENABLED está en "false", permitir continuar sin validar
    enabled = os.getenv("TURNSTILE_ENABLED", TURNSTILE_ENABLED).strip().lower()
    if enabled == "false":
        return

    # Si x_turnstile_token falta o viene vacío, lanzar error 400
    if not x_turnstile_token or not x_turnstile_token.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verificación de seguridad (captcha) requerida."
        )

    secret_key = os.getenv("TURNSTILE_SECRET_KEY", TURNSTILE_SECRET_KEY)

    client_ip = None
    if "x-forwarded-for" in request.headers:
        client_ip = request.headers["x-forwarded-for"].split(",")[0].strip()
    elif request.client:
        client_ip = request.client.host

    try:
        response = httpx.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data={
                "secret": secret_key,
                "response": x_turnstile_token,
                "remoteip": client_ip,
            },
            timeout=5.0
        )
        data = response.json()
    except (httpx.RequestError, Exception):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudo validar el captcha en este momento. Intenta nuevamente."
        )

    if not data.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verificación de seguridad inválida o expirada. Intenta nuevamente."
        )

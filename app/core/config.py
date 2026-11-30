import os
from dotenv import load_dotenv
import cloudinary

# Cargar las variables de entorno desde el archivo .env en la raíz del proyecto
load_dotenv()

# Configuración global de Cloudinary usando HTTPS seguro por defecto
cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
    secure=True
)

# Configuración de Servidor de Correo SMTP
SMTP_HOST: str = os.getenv("SMTP_HOST", "")
try:
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
except (TypeError, ValueError):
    SMTP_PORT = 587
SMTP_USER: str = os.getenv("SMTP_USER", "")
SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM_NAME: str = os.getenv("SMTP_FROM_NAME", "CombatEvolution")
SMTP_FROM_EMAIL: str = os.getenv("SMTP_FROM_EMAIL") or SMTP_USER

# Lista de correos de administradores para notificaciones
_admin_emails_raw = os.getenv("ADMIN_NOTIFICATION_EMAILS", "")
ADMIN_NOTIFICATION_EMAILS: list[str] = [
    email.strip() for email in _admin_emails_raw.split(",") if email.strip()
]

# URL del Frontend para enlaces en correos
FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:3001")


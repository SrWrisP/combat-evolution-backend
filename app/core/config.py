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

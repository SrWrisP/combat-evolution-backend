from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routers import pagos, pedidos, productos, usuarios

app = FastAPI(
    title="CombatEvolution API",
    description="Backend de CombatEvolution diseñado con validaciones estrictas y arquitectura modular limpia.",
    version="1.0.0"
)

# Configuración defensiva de CORS
origins = [
    "http://localhost:3000",  # Frontend de desarrollo local
    # TODO: Añadir aquí el dominio de producción antes del despliegue (ej. "https://combatevolution.com")
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3001", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "Accept", "X-Turnstile-Token"],
)

# Incluir los routers de las diferentes capas modulares
app.include_router(usuarios.router)
app.include_router(productos.router)
app.include_router(pedidos.router)
app.include_router(pagos.router)

# 🥊 CombatEvolution — Backend API

Plataforma de e-commerce de alto rendimiento para equipamiento de deportes de contacto (MMA, Boxeo, BJJ, Muay Thai). Construida bajo una arquitectura **Headless / API-First** robusta, diseñada para integrarse con interfaces frontend modernas (Next.js).

---

## 🛠️ Stack Tecnológico

La arquitectura de CombatEvolution se sustenta en componentes estables y de alto rendimiento de la industria:

*   **Core API:** Python 3.13 + [FastAPI](https://fastapi.tiangolo.com/) (diseño asíncrono y auto-documentado con OpenAPI).
*   **Base de Datos:** [PostgreSQL 17](https://www.postgresql.org/) (motor relacional escalable de alta concurrencia).
*   **ORM:** [SQLAlchemy 2.x](https://www.sqlalchemy.org/) (utilizando el paradigma moderno de tipado con `Mapped` y `mapped_column`).
*   **Migraciones:** [Alembic](https://alembic.sqlalchemy.org/) (control de versiones del esquema relacional).
*   **Almacenamiento en la Nube:** [Cloudinary SDK](https://cloudinary.com/) (CDN para optimización y distribución global de imágenes).
*   **Validación & Tipado:** [Pydantic v2](https://docs.pydantic.dev/) (esquemas estrictos de entrada/salida y serialización segura).
*   **Seguridad:** Encriptación robusta con `bcrypt` y Tokens de acceso firmados con `PyJWT`.

---

## 🚀 Logros y Optimizaciones (Fase 1)

Durante esta fase, nos enfocamos en el rendimiento, la robustez relacional y la seguridad del catálogo de productos y usuarios:

### 1. Optimización del Rendimiento en Consultas
*   Implementamos la carga de relaciones mediante **`selectinload`** de SQLAlchemy (`selectinload(models.Producto.variantes)`).
*   Esto soluciona de raíz el problema del *Query N+1* al listar productos, cargando todas las variantes asociadas en una única y optimizada consulta secundaria mediante SELECT IN.

### 2. Carga Directa de Archivos e Integración con Cloudinary
*   Migramos el endpoint `POST /productos` y `PUT /productos/{producto_id}` de cuerpos JSON planos a **`FormData` (multipart/form-data)**.
*   El backend recibe la imagen del producto como un flujo de bytes (`UploadFile`), lo sube directamente a Cloudinary mediante su SDK nativo, recupera la `secure_url` y la asocia al registro en PostgreSQL, manteniendo el almacenamiento desacoplado.

### 3. Resolución de Integridad y Colisiones Relacionales
*   **Prevención de SKU Duplicados (Error 409 en Ediciones):** Para evitar fallos al actualizar variantes, implementamos una secuencia transaccional estricta en el `PUT`:
    1. Eliminación explícita de variantes existentes de la base de datos.
    2. Ejecución inmediata de **`db.flush()`** para sincronizar la transacción con la base de datos y liberar los SKU únicos bloqueados.
    3. Inserción de las nuevas variantes y ejecución final de **`db.commit()`**.
*   **Borrado Seguro en DELETE:** La eliminación física del producto limpia de manera explícita sus variantes vinculadas en cascada para evitar registros huérfanos y ejecuta una limpieza automatizada de la imagen en Cloudinary en un bloque independiente (de esta forma, si Cloudinary llegara a fallar, el producto se elimina correctamente de la DB de todos modos).

### 4. Seguridad, RBAC y Defensa de la API
*   **Encriptación de contraseñas:** Implementación de `bcrypt` con factores de coste estándar para almacenar credenciales hash unidireccionales imposibles de descifrar en texto plano.
*   **Mitigación de Escalada de Privilegios:** El endpoint público `POST /registro` fuerza internamente el valor de `rol = RolUsuario.CLIENTE` antes de insertar el registro, previniendo que un atacante inyecte roles administrativos (`admin`, `vendedor`) desde payloads modificados en el cliente.
*   **Flujo de Autenticación Completo:** El inicio de sesión (`POST /login`) valida credenciales (con defensas de hashing dummy contra ataques de canal lateral/timing) y retorna el JWT junto con el rol del usuario (`rol: user.rol`), permitiendo al frontend aplicar restricciones de navegación basadas en el rol de forma inmediata.

---

## 📁 Estructura del Proyecto

```
CombatEvolution/
├── app/
│   ├── main.py                  # Entrada FastAPI: CORS, Middleware, inclusión de routers
│   ├── api/
│   │   └── routers/
│   │       ├── productos.py     # Endpoints CRUD de productos, filtrados, imágenes y reseñas
│   │       └── usuarios.py      # Flujo de registro forzado y Login con JWT
│   ├── core/
│   │   ├── auth.py              # Firma de JWT, hashing bcrypt y dependencias de roles
│   │   ├── audit.py             # Helper registrar_accion() para log de auditoría interna
│   │   └── config.py            # Carga de variables de entorno y config de Cloudinary
│   ├── db/
│   │   ├── database.py          # Conexión local al motor de PostgreSQL y inyección de Session
│   │   └── models.py            # Modelos ORM relacionales
│   └── schemas/
│       └── schemas.py           # Modelos Pydantic de validación estricta
├── alembic/                     # Migraciones del esquema relacional
├── alembic.ini
└── README.md
```

---

## 🌐 Resumen de Endpoints Disponibles

### Autenticación y Usuarios
| Método | Ruta | Descripción | Acceso |
|---|---|---|---|
| `POST` | `/registro` | Crear una cuenta de cliente (rol `cliente` forzado) | Público |
| `POST` | `/login` | Iniciar sesión y obtener token JWT + rol del usuario | Público |

### Catálogo de Productos
| Método | Ruta | Descripción | Permisos requeridos |
|---|---|---|---|
| `GET` | `/productos` | Obtiene lista de productos paginada (filtrable por `disciplina` y `categoria`) | Público |
| `GET` | `/productos/{id}` | Obtiene un producto individual con sus variantes | Público |
| `POST` | `/productos` | Crea un producto nuevo con imagen vía FormData y variantes JSON | `admin`, `vendedor` |
| `PUT` | `/productos/{id}` | Actualiza datos base, variantes (liberando SKU) e imagen del producto | `admin`, `vendedor` |
| `DELETE` | `/productos/{id}` | Elimina producto de DB, variantes en cascada e imagen en Cloudinary | `admin`, `vendedor` |

### Calificaciones e Imágenes Ad-Hoc
| Método | Ruta | Descripción | Permisos requeridos |
|---|---|---|---|
| `POST` | `/productos/{id}/imagen` | Sube o reemplaza únicamente la imagen de un producto | `admin`, `vendedor` |
| `DELETE` | `/productos/{id}/imagen` | Remueve únicamente la imagen del producto | `admin`, `vendedor` |
| `POST` | `/productos/{id}/resenas` | Crea una reseña calificada del 1 al 5 para un producto | JWT Requerido |
| `GET` | `/productos/{id}/resenas` | Lista reseñas e históricos de un producto | Público |

---

## 🗺️ Backlog / Próximos Pasos (Fase 2)

A continuación se detallan las tareas priorizadas para la siguiente fase del desarrollo:

*   [ ] **Migración de la Tabla de Reseñas:** Crear la migración física mediante Alembic para la tabla `resenas` en la base de datos PostgreSQL y restaurar su mapeo relacional bidireccional en el modelo `Producto`.
*   [ ] **Middlewares de Protección de Rutas Admin:** Diseñar y registrar middlewares específicos para blindar las rutas del subdirectorio `/admin` a nivel de red y tokens, complementando la protección de roles.
*   [ ] **CRUD de Categorías:** Diseñar el flujo de endpoints para que el administrador pueda crear, editar y eliminar categorías del catálogo de forma independiente.
*   [ ] **Mapeo de Carrito & Pedidos:** Crear el modelo de base de datos para registrar órdenes de compras y pasarela del carrito persistente por usuario.

import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status, UploadFile, File, Form
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.exc import IntegrityError
from typing import List, Optional
import cloudinary.uploader

# Asegurar la carga de variables de entorno y configuración de Cloudinary
import app.core.config
from app.db import models
from app.schemas import schemas
from app.core import auth
from app.core.audit import registrar_accion
from app.db.database import get_db

router = APIRouter(
    prefix="/productos",
    tags=["Productos"]
)

def extract_public_id(image_url: str) -> str | None:
    """
    Parsea una URL de Cloudinary para extraer el public_id del archivo.
    Ejemplo: https://res.cloudinary.com/cloud_name/image/upload/v1612345/folder/image.png -> folder/image
    """
    if not image_url or "cloudinary.com" not in image_url:
        return None
    try:
        # Dividir la URL a partir del segmento 'upload/'
        parts = image_url.split("upload/")
        if len(parts) < 2:
            return None
        
        path_part = parts[1]
        subparts = path_part.split("/")
        
        # Omitir el número de versión (empieza por 'v' y son sólo dígitos) si está presente
        if len(subparts) > 1 and subparts[0].startswith("v") and subparts[0][1:].isdigit():
            public_id_with_ext = "/".join(subparts[1:])
        else:
            public_id_with_ext = path_part
        
        # Quitar la extensión del archivo (ej. .jpg, .png)
        public_id = public_id_with_ext.rsplit(".", 1)[0]
        return public_id
    except Exception:
        return None

@router.post(
    "/",
    response_model=schemas.ProductoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crea un producto nuevo junto con sus variantes"
)
def create_producto(
    nombre: str = Form(...),
    descripcion: Optional[str] = Form(None),
    variantes: str = Form(..., description="JSON string con la lista de variantes"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.require_role(["admin", "vendedor"]))
):
    # 1. Subir archivo a Cloudinary
    try:
        upload_result = cloudinary.uploader.upload(file.file)
        secure_url = upload_result.get("secure_url")
        if not secure_url:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Respuesta incorrecta de Cloudinary: Falta secure_url."
            )
    except Exception as e:
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al subir la imagen a Cloudinary: {str(e)}"
        )

    # 2. Parsear y validar variantes JSON
    import json
    try:
        variantes_data = json.loads(variantes)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El campo 'variantes' debe ser un JSON válido."
        )

    # Validar con Pydantic para mantener la integridad de los datos
    try:
        producto_valido = schemas.ProductoCreate(
            nombre=nombre,
            descripcion=descripcion,
            variantes=variantes_data
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Error de validación del producto: {str(e)}"
        )

    # Validar nombre único para productos
    existing_product = db.query(models.Producto).filter(models.Producto.nombre == nombre).first()
    if existing_product:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un producto registrado con ese nombre."
        )

    # 3. Registrar el producto y sus variantes
    try:
        db_producto = models.Producto(
            nombre=producto_valido.nombre,
            descripcion=producto_valido.descripcion,
            imagen_url=secure_url
        )
        db.add(db_producto)
        db.flush()

        for var in producto_valido.variantes:
            db_variante = models.VarianteProducto(
                producto_id=db_producto.id,
                sku=var.sku,
                precio=var.precio,
                stock=var.stock,
                atributos=var.atributos
            )
            db.add(db_variante)

        db.commit()
        db.refresh(db_producto)

        # Registrar la acción en el sistema de auditoría interno
        registrar_accion(
            db=db,
            usuario_id=current_user.id,
            accion="CREAR_PRODUCTO",
            tabla="productos",
            registro_id=db_producto.id,
            detalles={
                "nombre": db_producto.nombre,
                "descripcion": db_producto.descripcion,
                "imagen_url": secure_url,
                "variantes_count": len(db_producto.variantes)
            }
        )

        return db_producto

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Error de integridad de datos: El SKU ya está en uso o los datos violan restricciones."
        )
    except Exception as e:
        db.rollback()
        print(f"Error al registrar producto: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error inesperado al registrar el producto."
        )

@router.get(
    "/",
    response_model=List[schemas.ProductoOut],
    status_code=status.HTTP_200_OK,
    summary="Obtiene la lista paginada de productos"
)
def get_productos(
    skip: int = Query(default=0, ge=0, description="Registros a omitir"),
    limit: int = Query(default=10, ge=1, le=100, description="Límite de registros a retornar, máximo 100"),
    disciplina: Optional[str] = None,
    categoria: Optional[str] = None,
    db: Session = Depends(get_db)
):
    try:
        query = db.query(models.Producto)
        if disciplina or categoria:
            query = query.join(models.VarianteProducto)
            if disciplina:
                query = query.filter(models.VarianteProducto.atributos['disciplina'].astext == disciplina)
            if categoria:
                query = query.filter(models.VarianteProducto.atributos['categoria'].astext == categoria)
            query = query.distinct()

        productos = (
            query.options(selectinload(models.Producto.variantes))
            .offset(skip)
            .limit(limit)
            .all()
        )
        return productos
    except Exception as e:
        print(f"Error en get_productos: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error al obtener la lista de productos."
        )

@router.get(
    "/{producto_id}",
    response_model=schemas.ProductoOut,
    summary="Obtiene un producto específico por su ID"
)
def get_producto(
    producto_id: uuid.UUID,
    db: Session = Depends(get_db)
):
    try:
        db_producto = (
            db.query(models.Producto)
            .options(selectinload(models.Producto.variantes))
            .filter(models.Producto.id == producto_id)
            .first()
        )
        if not db_producto:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Producto no encontrado."
            )
        return db_producto
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error al obtener el producto: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error inesperado al obtener los detalles del producto."
        )

@router.put(
    "/{producto_id}",
    response_model=schemas.ProductoOut,
    summary="Actualiza un producto existente en el sistema"
)
def update_producto(
    producto_id: uuid.UUID,
    nombre: str = Form(...),
    descripcion: Optional[str] = Form(None),
    variantes: str = Form(..., description="JSON string con la lista de nuevas variantes"),
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.require_role(["admin", "vendedor"]))
):
    db_producto = (
        db.query(models.Producto)
        .options(selectinload(models.Producto.variantes))
        .filter(models.Producto.id == producto_id)
        .first()
    )
    if not db_producto:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Producto no encontrado."
        )

    # Validar nombre único para productos excluyendo el ID actual
    existing_product = db.query(models.Producto).filter(
        models.Producto.nombre == nombre,
        models.Producto.id != producto_id
    ).first()
    if existing_product:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe otro producto registrado con ese nombre."
        )

    # Estado previo para registro de auditoría
    estado_previo = {
        "nombre": db_producto.nombre,
        "descripcion": db_producto.descripcion,
        "imagen_url": db_producto.imagen_url,
        "variantes": [
            {"sku": v.sku, "precio": float(v.precio), "stock": v.stock, "atributos": v.atributos}
            for v in db_producto.variantes
        ]
    }

    # 1. Procesar archivo si se envió uno nuevo
    secure_url = db_producto.imagen_url
    if file is not None:
        try:
            # Eliminar la imagen vieja de Cloudinary para evitar almacenamiento basura
            if db_producto.imagen_url:
                old_public_id = extract_public_id(db_producto.imagen_url)
                if old_public_id:
                    try:
                        cloudinary.uploader.destroy(old_public_id)
                    except Exception:
                        pass  # Ignorar fallas al limpiar la imagen vieja para no bloquear el flujo

            # Subir la nueva imagen
            upload_result = cloudinary.uploader.upload(file.file)
            secure_url = upload_result.get("secure_url")
            if not secure_url:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Respuesta incorrecta de Cloudinary: Falta secure_url."
                )
        except Exception as e:
            if isinstance(e, HTTPException):
                raise
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Error al subir la nueva imagen a Cloudinary: {str(e)}"
            )

    # 2. Parsear y validar variantes JSON
    import json
    try:
        variantes_data = json.loads(variantes)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El campo 'variantes' debe ser un JSON válido."
        )

    # Validar con Pydantic para mantener la integridad de los datos
    try:
        producto_valido = schemas.ProductoCreate(
            nombre=nombre,
            descripcion=descripcion,
            variantes=variantes_data
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Error de validación de los datos del producto: {str(e)}"
        )

    # 3. Aplicar las actualizaciones en base de datos
    try:
        db_producto.nombre = producto_valido.nombre
        db_producto.descripcion = producto_valido.descripcion
        db_producto.imagen_url = secure_url

        # Primero, elimina las variantes actuales explícitamente
        db.query(models.VarianteProducto).filter(models.VarianteProducto.producto_id == producto_id).delete()
        
        # Segundo, ejecuta db.flush() inmediatamente después del delete
        db.flush()

        # Tercero, recorre el JSON de las nuevas variantes y añádelas
        for var in producto_valido.variantes:
            db_variante = models.VarianteProducto(
                producto_id=db_producto.id,
                sku=var.sku,
                precio=var.precio,
                stock=var.stock,
                atributos=var.atributos
            )
            db.add(db_variante)

        # Finalmente, ejecuta db.commit()
        db.commit()
        db.refresh(db_producto)

        # Registrar la acción en el sistema de auditoría interno
        registrar_accion(
            db=db,
            usuario_id=current_user.id,
            accion="ACTUALIZAR_PRODUCTO",
            tabla="productos",
            registro_id=db_producto.id,
            detalles={
                "previo": estado_previo,
                "nuevo": {
                    "nombre": db_producto.nombre,
                    "descripcion": db_producto.descripcion,
                    "imagen_url": db_producto.imagen_url,
                    "variantes_count": len(db_producto.variantes)
                }
            }
        )

        return db_producto

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Error de integridad de datos: Uno de los SKU ya está en uso."
        )
    except Exception as e:
        db.rollback()
        print(f"Error al actualizar producto: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error inesperado al actualizar el producto."
        )

@router.delete(
    "/{producto_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Elimina un producto y sus variantes asociadas"
)
def delete_producto(
    producto_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.require_role(["admin", "vendedor"]))
):
    try:
        db_producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
        if not db_producto:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Producto no encontrado."
            )

        # Capturamos metadatos relevantes del producto a eliminar
        detalles_auditoria = {
            "nombre": db_producto.nombre,
            "descripcion": db_producto.descripcion,
            "imagen_url": db_producto.imagen_url,
            "imagen_eliminada_cloud": False
        }

        # Si el producto tiene una imagen_url configurada, se elimina de Cloudinary primero (bloque independiente)
        if db_producto.imagen_url and db_producto.imagen_url.strip():
            try:
                public_id = extract_public_id(db_producto.imagen_url)
                if public_id:
                    cloudinary.uploader.destroy(public_id)
                    detalles_auditoria["imagen_eliminada_cloud"] = True
                    detalles_auditoria["public_id_eliminado"] = public_id
            except Exception as e:
                # Registramos el fallo en los detalles de la auditoría pero permitimos el delete
                detalles_auditoria["imagen_eliminada_cloud_error"] = str(e)

        # Registrar en la tabla de auditoría antes de borrar efectivamente el recurso
        registrar_accion(
            db=db,
            usuario_id=current_user.id,
            accion="ELIMINAR_PRODUCTO",
            tabla="productos",
            registro_id=producto_id,
            detalles=detalles_auditoria
        )

        # Eliminar explícitamente las variantes primero
        db.query(models.VarianteProducto).filter(models.VarianteProducto.producto_id == producto_id).delete()

        db.delete(db_producto)
        db.commit()

        return Response(status_code=status.HTTP_204_NO_CONTENT)

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        print(f"Error al eliminar producto: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error inesperado al eliminar el producto."
        )

@router.post(
    "/{producto_id}/imagen",
    response_model=schemas.ProductoOut,
    summary="Sube una imagen para el producto a Cloudinary"
)
def upload_producto_imagen(
    producto_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.require_role(["admin", "vendedor"]))
):
    db_producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not db_producto:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Producto no encontrado."
        )

    try:
        # Enviar archivo a Cloudinary
        upload_result = cloudinary.uploader.upload(file.file)
        secure_url = upload_result.get("secure_url")
        if not secure_url:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Respuesta incorrecta de Cloudinary: Falta secure_url."
            )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al subir el archivo a Cloudinary: {str(e)}"
        )

    try:
        # Actualizar la base de datos
        db_producto.imagen_url = secure_url
        db.commit()
        db.refresh(db_producto)

        # Registrar la acción de auditoría
        registrar_accion(
            db=db,
            usuario_id=current_user.id,
            accion="SUBIR_IMAGEN_PRODUCTO",
            tabla="productos",
            registro_id=producto_id,
            detalles={"imagen_url": secure_url, "file_name": file.filename}
        )

        return db_producto

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al actualizar la base de datos con la URL de la imagen."
        )

@router.put(
    "/{producto_id}/imagen",
    response_model=schemas.ProductoOut,
    summary="Reemplaza la imagen existente de un producto en Cloudinary y DB"
)
def replace_producto_imagen(
    producto_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.require_role(["admin", "vendedor"]))
):
    db_producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not db_producto:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Producto no encontrado."
        )

    old_imagen_url = db_producto.imagen_url
    old_public_id = extract_public_id(old_imagen_url) if old_imagen_url else None

    # Subir la nueva imagen a Cloudinary
    try:
        upload_result = cloudinary.uploader.upload(file.file)
        new_secure_url = upload_result.get("secure_url")
        if not new_secure_url:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Respuesta incorrecta de Cloudinary: Falta secure_url."
            )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al subir la nueva imagen a Cloudinary: {str(e)}"
        )

    # Eliminar la imagen anterior de Cloudinary si existía
    old_image_deleted = False
    if old_public_id:
        try:
            cloudinary.uploader.destroy(old_public_id)
            old_image_deleted = True
        except Exception:
            # Tolerancia: No bloqueamos el flujo si el borrado de la imagen huérfana falla
            pass

    # Actualizar base de datos
    try:
        db_producto.imagen_url = new_secure_url
        db.commit()
        db.refresh(db_producto)

        # Registrar la acción en el sistema de auditoría interno
        registrar_accion(
            db=db,
            usuario_id=current_user.id,
            accion="REEMPLAZAR_IMAGEN_PRODUCTO",
            tabla="productos",
            registro_id=producto_id,
            detalles={
                "imagen_url_anterior": old_imagen_url,
                "imagen_url_nueva": new_secure_url,
                "imagen_anterior_eliminada_cloud": old_image_deleted,
                "file_name": file.filename
            }
        )

        return db_producto

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al actualizar la base de datos con la nueva URL de la imagen."
        )

@router.delete(
    "/{producto_id}/imagen",
    response_model=schemas.ProductoOut,
    summary="Elimina únicamente la imagen de un producto de Cloudinary y DB"
)
def delete_producto_imagen(
    producto_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.require_role(["admin", "vendedor"]))
):
    db_producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not db_producto:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Producto no encontrado."
        )

    # Validar si el producto posee una imagen a borrar
    if not db_producto.imagen_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El producto no cuenta con ninguna imagen registrada para eliminar."
        )

    old_imagen_url = db_producto.imagen_url
    public_id = extract_public_id(old_imagen_url)

    # Borrar la imagen de Cloudinary
    cloud_deleted = False
    if public_id:
        try:
            cloudinary.uploader.destroy(public_id)
            cloud_deleted = True
        except Exception:
            # Continuar con el proceso local si falla Cloudinary
            pass

    try:
        # Actualizar base de datos estableciendo la imagen en None
        db_producto.imagen_url = None
        db.commit()
        db.refresh(db_producto)

        # Registrar acción de auditoría
        registrar_accion(
            db=db,
            usuario_id=current_user.id,
            accion="ELIMINAR_SOLO_IMAGEN",
            tabla="productos",
            registro_id=producto_id,
            detalles={
                "imagen_url_eliminada": old_imagen_url,
                "public_id_eliminado": public_id,
                "imagen_eliminada_cloud": cloud_deleted
            }
        )

        return db_producto

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al actualizar el producto en la base de datos."
        )

@router.post(
    "/{producto_id}/resenas",
    response_model=schemas.ResenaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra una nueva calificación y comentario para un producto"
)
def create_producto_resena(
    producto_id: uuid.UUID,
    resena: schemas.ResenaCreate,
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    db_producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not db_producto:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Producto no encontrado."
        )

    try:
        db_resena = models.Resena(
            producto_id=producto_id,
            usuario_id=current_user.id,
            calificacion=resena.calificacion,
            comentario=resena.comentario
        )
        db.add(db_resena)
        db.commit()
        db.refresh(db_resena)
        resena_id = db_resena.id

        # Registro de auditoría interna de ciberseguridad
        registrar_accion(
            db=db,
            usuario_id=current_user.id,
            accion="CREAR_RESENA",
            tabla="resenas",
            registro_id=resena_id,
            detalles={
                "producto_id": str(producto_id),
                "calificacion": resena.calificacion,
                "comentario_len": len(resena.comentario) if resena.comentario else 0
            }
        )

        db_resena = (
            db.query(models.Resena)
            .options(selectinload(models.Resena.usuario))
            .filter(models.Resena.id == resena_id)
            .first()
        )

        return db_resena

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al registrar la reseña en la base de datos."
        )

@router.get(
    "/{producto_id}/resenas",
    response_model=List[schemas.ResenaOut],
    summary="Obtiene la lista de reseñas asociadas a un producto"
)
def get_producto_resenas(
    producto_id: uuid.UUID,
    skip: int = Query(default=0, ge=0, description="Registros a omitir"),
    limit: int = Query(default=20, ge=1, le=100, description="Límite de registros a retornar, máximo 100"),
    db: Session = Depends(get_db)
):
    db_producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not db_producto:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Producto no encontrado."
        )

    try:
        resenas = (
            db.query(models.Resena)
            .options(selectinload(models.Resena.usuario))
            .filter(models.Resena.producto_id == producto_id)
            .order_by(models.Resena.fecha_creacion.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        return resenas
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error al obtener las reseñas del producto."
        )

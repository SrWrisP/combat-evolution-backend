import uuid
from sqlalchemy.orm import Session
from app.db import models

def registrar_accion(
    db: Session,
    usuario_id: uuid.UUID | None,
    accion: str,
    tabla: str,
    registro_id: uuid.UUID,
    detalles: dict
) -> models.RegistroAuditoria:
    """
    Crea un registro de auditoría en la base de datos, lo añade a la sesión actual y realiza el commit.
    """
    db_log = models.RegistroAuditoria(
        usuario_id=usuario_id,
        accion=accion,
        tabla_afectada=tabla,
        registro_id=registro_id,
        detalles=detalles
    )
    db.add(db_log)
    db.commit()
    db.refresh(db_log)
    return db_log

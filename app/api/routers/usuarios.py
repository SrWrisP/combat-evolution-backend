from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.db import models
from app.schemas import schemas
from app.core import auth
from app.core.turnstile import verify_turnstile
from app.db.database import get_db

router = APIRouter(
    tags=["Autenticación"]
)

@router.post(
    "/registro",
    response_model=schemas.UsuarioOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra un nuevo usuario en el sistema",
    dependencies=[Depends(verify_turnstile)]
)
def register_user(usuario: schemas.UsuarioCreate, db: Session = Depends(get_db)):
    # Comprobación preventiva de duplicidad de correo
    user_exists = db.query(models.Usuario).filter(models.Usuario.email == usuario.email).first()
    if user_exists:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El correo electrónico ya está registrado."
        )
    
    # Hasheo de contraseña seguro usando bcrypt
    hashed_pwd = auth.hash_password(usuario.password)
    
    try:
        db_usuario = models.Usuario(
            nombre=usuario.nombre,
            email=usuario.email,
            hashed_password=hashed_pwd,
            rol=models.RolUsuario.CLIENTE
        )
        db.add(db_usuario)
        db.commit()
        db.refresh(db_usuario)
        return db_usuario
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error al registrar el usuario en la base de datos."
        )

@router.post(
    "/login",
    response_model=schemas.Token,
    summary="Inicia sesión para obtener un token de acceso JWT",
    dependencies=[Depends(verify_turnstile)]
)
def login_for_access_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    # Buscar el usuario
    user = db.query(models.Usuario).filter(models.Usuario.email == form_data.username).first()
    
    # Defensa contra timing attacks e Information Disclosure
    if not user or not auth.verify_password(form_data.password, user.hashed_password):
        if not user:
            auth.verify_password(form_data.password, "$2b$12$X75bfZOZGxX1uBL4erZT8uYw1k1x.DkdN7w7WhVBbK5tNADY3lt7y")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales incorrectas. Verifique su correo y contraseña.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Generamos el token JWT
    access_token = auth.create_access_token(data={"sub": user.email})
    return {"access_token": access_token, "token_type": "bearer", "rol": user.rol}

@router.get(
    "/me",
    response_model=schemas.UsuarioOut,
    summary="Obtiene el perfil del usuario autenticado"
)
def get_my_profile(
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    return current_user

@router.put(
    "/me",
    response_model=schemas.UsuarioOut,
    summary="Actualiza el nombre del usuario autenticado"
)
def update_my_profile(
    perfil: schemas.UsuarioPerfilUpdate,
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    try:
        current_user.nombre = perfil.nombre
        db.commit()
        db.refresh(current_user)
        return current_user
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error al actualizar el perfil del usuario."
        )

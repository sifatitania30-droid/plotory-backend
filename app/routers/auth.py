
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.database import get_db
from app.deps import current_user
from app.schemas import (
    AUTH_ERROR_RESPONSES,
    DeletedOut,
    ErrorOut,
    PhotoOut,
    RegisterIn,
    RegisterOut,
    TokenOut,
    UserProfileOut,
)
from app.security import (
    hash_password,
    verify_password,
    create_token
)
from app.uploads import asset_url, delete_image, get_asset, save_image


router = APIRouter(
    prefix="/auth",
    tags=["auth"]
)


# REGISTER
@router.post(
    "/register",
    status_code=201,
    response_model=RegisterOut,
    responses={
        409: {
            "model": ErrorOut,
            "description": "Email sudah terdaftar.",
        }
    },
)
def register(
    body: RegisterIn,
    db: Session = Depends(get_db)
):
    # Periksa apakah email sudah digunakan
    existing_user = db.scalar(
        select(m.User).where(m.User.email == body.email)
    )

    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="Email sudah terdaftar"
        )

    # Buat akun baru
    user = m.User(
        email=body.email,
        name=body.name,
        password_hash=hash_password(body.password)
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return {
        "id": user.id,
        "email": user.email,
        "name": user.name
    }


# LOGIN
@router.post(
    "/login",
    response_model=TokenOut,
    responses=AUTH_ERROR_RESPONSES,
)
def login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    user = db.scalar(
        select(m.User).where(m.User.email == form.username)
    )

    if not user or not verify_password(
        form.password,
        user.password_hash
    ):
        raise HTTPException(
            status_code=401,
            detail="Email atau password salah"
        )

    return {
        "access_token": create_token(user.id),
        "token_type": "bearer"
    }


# PROFIL PENGGUNA YANG SEDANG LOGIN
@router.get(
    "/me",
    response_model=UserProfileOut,
    responses=AUTH_ERROR_RESPONSES,
)
def me(
    db: Session = Depends(get_db),
    user: m.User = Depends(current_user)
):
    photo = get_asset(db, "user", user.id)
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "photo_url": asset_url(photo),
    }


@router.post(
    "/me/photo",
    response_model=PhotoOut,
    responses=AUTH_ERROR_RESPONSES,
)
async def upload_photo(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: m.User = Depends(current_user),
):
    return await save_image(db, "user", user.id, file)


@router.delete(
    "/me/photo",
    response_model=DeletedOut,
    responses=AUTH_ERROR_RESPONSES,
)
def remove_photo(
    db: Session = Depends(get_db),
    user: m.User = Depends(current_user),
):
    return delete_image(db, "user", user.id)

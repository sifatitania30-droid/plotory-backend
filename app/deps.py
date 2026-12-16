
import jwt

from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.security import decode_token


# Mengambil token dari header Authorization
oauth2 = OAuth2PasswordBearer(
    tokenUrl="/auth/login"
)


# Memeriksa token dan mengambil data pengguna
def current_user(
    token: str = Depends(oauth2),
    db: Session = Depends(get_db)
) -> User:

    try:
        user_id = decode_token(token)["sub"]

    except jwt.PyJWTError:
        raise HTTPException(
            status_code=401,
            detail="Token tidak valid atau kedaluwarsa"
        )

    user = db.get(User, user_id)

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Pengguna tidak ditemukan"
        )

    return user

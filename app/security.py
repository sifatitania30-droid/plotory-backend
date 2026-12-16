
import bcrypt
import jwt

from datetime import datetime, timedelta, timezone
from app.config import settings


# Mengubah password menjadi hash sebelum disimpan ke database
def hash_password(password: str) -> str:
    password_bytes = password.encode("utf-8")
    hashed = bcrypt.hashpw(password_bytes, bcrypt.gensalt())
    return hashed.decode("utf-8")


# Memeriksa apakah password cocok dengan hash
def verify_password(password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(
        password.encode("utf-8"),
        hashed_password.encode("utf-8")
    )


# Membuat JWT setelah pengguna berhasil login
def create_token(user_id: str) -> str:
    expiration = datetime.now(timezone.utc) + timedelta(
        minutes=settings.jwt_expire_minutes
    )

    payload = {
        "sub": user_id,
        "exp": expiration
    }

    token = jwt.encode(
        payload,
        settings.jwt_secret,
        algorithm="HS256"
    )

    return token


# Memeriksa dan membaca JWT
def decode_token(token: str) -> dict:
    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=["HS256"]
    )

import uuid

from pathlib import Path
from fastapi import HTTPException, UploadFile
from sqlalchemy import select

from app import models as m
from app.config import settings


ALLOWED_IMAGES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


def asset_url(asset):
    return (
        f"/media/{asset.file_name}"
        if asset else None
    )


def get_asset(db, entity_type, entity_id):
    return db.scalar(
        select(m.ImageAsset).where(
            m.ImageAsset.entity_type == entity_type,
            m.ImageAsset.entity_id == entity_id,
        )
    )


def validate_image(file: UploadFile):
    if file.content_type not in ALLOWED_IMAGES:
        raise HTTPException(
            400,
            "Format foto harus JPG, PNG, atau WEBP",
        )


async def save_image(db, entity_type, entity_id, file: UploadFile):
    validate_image(file)

    head = await file.read(12)
    await file.seek(0)

    is_jpeg = head.startswith(b"\xff\xd8\xff")
    is_png = head.startswith(b"\x89PNG\r\n\x1a\n")
    is_webp = head.startswith(b"RIFF") and head[8:12] == b"WEBP"

    if not (
        (file.content_type == "image/jpeg" and is_jpeg)
        or (file.content_type == "image/png" and is_png)
        or (file.content_type == "image/webp" and is_webp)
    ):
        raise HTTPException(400, "File bukan gambar yang valid")

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            413,
            f"Ukuran foto maksimal {settings.max_upload_bytes // 1024 // 1024} MB",
        )

    old = get_asset(db, entity_type, entity_id)
    if old:
        old_path = upload_dir / old.file_name
        if old_path.is_file():
            old_path.unlink()
        db.delete(old)
        db.flush()

    file_name = f"{uuid.uuid4().hex}{ALLOWED_IMAGES[file.content_type]}"
    path = upload_dir / file_name
    path.write_bytes(data)

    asset = m.ImageAsset(
        entity_type=entity_type,
        entity_id=entity_id,
        file_name=file_name,
        original_name=file.filename or "",
        content_type=file.content_type,
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)

    return {
        "photo_url": asset_url(asset),
        "file_name": asset.file_name,
        "content_type": asset.content_type,
    }


def delete_image(db, entity_type, entity_id):
    asset = get_asset(db, entity_type, entity_id)
    if not asset:
        raise HTTPException(404, "Foto tidak ditemukan")

    path = Path(settings.upload_dir) / asset.file_name
    if path.is_file():
        path.unlink()

    db.delete(asset)
    db.commit()

    return {"deleted": True}

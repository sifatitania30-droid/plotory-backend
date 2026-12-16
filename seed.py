
from sqlalchemy import select

from app import models as m
from app.database import SessionLocal, Base, engine
from app.security import hash_password
from app.services import story as s


# Akun demo
EMAIL = "demo@plotory.app"
PASSWORD = "Demo12345!"


# Data bab cerita
CHAPTERS = [
    (
        1,
        "Surat Tanpa Nama",
        (
            "Senin sore, Raka menemukan surat tanpa nama "
            "di rak sastra perpustakaan kampus. Ia ingin "
            "melihat pemandangan dari balkon lantai tiga, "
            "tetapi urung karena sejak kecil ia takut "
            "ketinggian."
        )
    ),
    (
        2,
        "Ruang Arsip",
        (
            "Hari Senin malam, Raka dan Naya menemukan "
            "ruang arsip lama di belakang perpustakaan. "
            "Petunjuk di surat membawa mereka ke sebuah "
            "kotak bertanda huruf R."
        )
    ),
    (
        3,
        "Kesaksian",
        (
            "Saat menceritakan kejadian di ruang arsip "
            "pada hari Selasa malam itu, Naya terdengar "
            "gugup. Raka mulai curiga bahwa Naya "
            "menyembunyikan sesuatu."
        )
    ),
    (
        4,
        "Bayangan di Atap",
        (
            "Tanpa ragu sedikit pun, Raka berdiri di tepi "
            "atap gedung rektorat untuk mengejar bayangan "
            "pengirim surat. Angin kencang tidak membuat "
            "Raka gentar."
        )
    )
]


def main():
    # Membuat tabel jika belum tersedia
    Base.metadata.create_all(engine)

    db = SessionLocal()

    try:
        # Cek apakah akun demo sudah tersedia
        existing_user = db.scalar(
            select(m.User).where(
                m.User.email == EMAIL
            )
        )

        if existing_user:
            print("Seed sudah ada.")
            print("Email:", EMAIL)
            print("Project demo tidak dibuat ulang.")
            return

        # Membuat akun demo
        user = m.User(
            email=EMAIL,
            name="Demo Penulis",
            password_hash=hash_password(PASSWORD)
        )

        db.add(user)
        db.commit()
        db.refresh(user)

        # Membuat project cerita
        project = s.create_project(
            db,
            user.id,
            "Surat di Perpustakaan",
            "Misteri kampus",
            "Rahasia dan keberanian",
            "Remaja dan dewasa muda",
            "berseri"
        )

        project_id = project["id"]

        # Menyimpan Story Bible
        s.save_story_bible(
            db,
            user.id,
            project_id,
            world="Kampus fiktif Universitas Arunika.",
            rules=(
                "Cerita realis tanpa unsur "
                "supranatural."
            )
        )

        # Membuat karakter Raka
        s.create_character(
            db,
            user.id,
            project_id,
            {
                "name": "Raka",
                "age": 20,
                "personality": "Pendiam dan hati-hati",
                "goal": "Mengungkap pengirim surat",
                "weaknesses": "Takut ketinggian",
                "secret": "Pernah gagal menolong temannya"
            }
        )

        # Membuat karakter Naya
        s.create_character(
            db,
            user.id,
            project_id,
            {
                "name": "Naya",
                "age": 21,
                "personality": "Cerdas dan tertutup",
                "goal": "Melindungi rahasia keluarganya"
            }
        )

        # Membuat lokasi cerita
        s.create_location(
            db,
            user.id,
            project_id,
            "Perpustakaan Kampus",
            "Gedung tiga lantai dengan balkon"
        )

        # Menyimpan empat bab cerita
        for number, title, content in CHAPTERS:
            s.save_chapter(
                db,
                user.id,
                project_id,
                number,
                title,
                content
            )

        print("\nSeed berhasil dibuat!")
        print("Email:", EMAIL)
        print("Password:", PASSWORD)
        print("Project ID:", project_id)

    finally:
        db.close()


if __name__ == "__main__":
    main()

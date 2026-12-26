
import uuid

from sqlalchemy import Boolean, DateTime, create_engine, inspect, select

from sqlalchemy.orm import (
    sessionmaker,
    DeclarativeBase
)

from app.config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(
    settings.database_url,
    pool_pre_ping=True
)


def ensure_project_lifecycle_columns(db_engine):
    inspector = inspect(db_engine)

    if not inspector.has_table("story_projects"):
        return

    existing = {
        column["name"]
        for column in inspector.get_columns("story_projects")
    }

    preparer = db_engine.dialect.identifier_preparer
    table_name = preparer.quote("story_projects")
    additions = {
        "is_completed": (
            f"{Boolean().compile(dialect=db_engine.dialect)} "
            "NOT NULL DEFAULT FALSE"
        ),
        "deleted_at": (
            f"{DateTime(timezone=True).compile(dialect=db_engine.dialect)}"
        )
    }

    with db_engine.begin() as connection:
        for name, definition in additions.items():
            if name in existing:
                continue

            column_name = preparer.quote(name)
            connection.exec_driver_sql(
                f"ALTER TABLE {table_name} "
                f"ADD COLUMN {column_name} {definition}"
            )


def verify_database_encoding(db_engine):
    with db_engine.connect() as connection:
        if db_engine.dialect.name == "postgresql":
            server_encoding = connection.exec_driver_sql(
                "SHOW server_encoding"
            ).scalar_one()
            client_encoding = connection.exec_driver_sql(
                "SHOW client_encoding"
            ).scalar_one()

            if server_encoding.upper().replace("-", "") != "UTF8":
                raise RuntimeError(
                    "Database PostgreSQL harus menggunakan encoding UTF8; "
                    f"server saat ini: {server_encoding}"
                )
            if client_encoding.upper().replace("-", "") != "UTF8":
                raise RuntimeError(
                    "Koneksi PostgreSQL harus menggunakan client encoding "
                    f"UTF8; client saat ini: {client_encoding}"
                )

        elif db_engine.dialect.name == "sqlite":
            encoding = connection.exec_driver_sql(
                "PRAGMA encoding"
            ).scalar_one()
            if encoding.upper().replace("-", "") != "UTF8":
                raise RuntimeError(
                    "Database SQLite harus menggunakan encoding UTF8; "
                    f"encoding saat ini: {encoding}"
                )


def migrate_legacy_continuity_findings(db_engine):
    from sqlalchemy.orm import Session

    from app import models as m

    if not inspect(db_engine).has_table("continuity_findings"):
        return

    with Session(db_engine, expire_on_commit=False) as db:
        reports = db.scalars(
            select(m.ContinuityReport)
        ).all()

        for report in reports:
            has_normalized_findings = db.scalar(
                select(m.ContinuityFinding.id)
                .where(m.ContinuityFinding.report_id == report.id)
                .limit(1)
            )
            if has_normalized_findings:
                continue

            for item in report.findings or []:
                if not isinstance(item, dict):
                    continue

                chapters = item.get("chapters")
                chapters = (
                    [
                        number
                        for number in chapters
                        if isinstance(number, int)
                        and not isinstance(number, bool)
                    ]
                    if isinstance(chapters, list)
                    else []
                )
                chapter_no = item.get("chapter")
                if (
                    not isinstance(chapter_no, int)
                    or isinstance(chapter_no, bool)
                ):
                    chapter_no = chapters[0] if chapters else None

                status = item.get("status")
                if status not in ("open", "resolved", "dismissed"):
                    status = "open"

                verified = bool(item.get("verified", False))
                verification_error = item.get("verification_error")
                if not isinstance(verification_error, str):
                    verification_error = (
                        ""
                        if verified
                        else "Finding lama belum diverifikasi ulang"
                    )

                db.add(m.ContinuityFinding(
                    id=(
                        item["id"]
                        if isinstance(item.get("id"), str) and item["id"]
                        else str(uuid.uuid4())
                    ),
                    report_id=report.id,
                    type=str(item.get("type") or ""),
                    severity=str(item.get("severity") or ""),
                    chapter_no=chapter_no,
                    quote=(
                        item.get("quote")
                        if isinstance(item.get("quote"), str)
                        else ""
                    ),
                    chapters=chapters,
                    evidence=str(item.get("evidence") or ""),
                    suggestion=str(item.get("suggestion") or ""),
                    verified=verified,
                    verification_error=verification_error,
                    actual_source_chapters=(
                        item.get("actual_source_chapters")
                        if isinstance(item.get("actual_source_chapters"), list)
                        else []
                    ),
                    status=status
                ))

        db.commit()


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False
)


def get_db():

    db = SessionLocal()

    try:
        yield db

    finally:
        db.close()

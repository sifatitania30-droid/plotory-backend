
import os

from difflib import unified_diff
from pathlib import Path

from sqlalchemy import select, delete

from app import models as m
from app.config import settings
from app.uploads import asset_url, get_asset


# Error khusus untuk proses Service Layer
class ServiceError(Exception):
    pass


# Field yang boleh diubah pada data karakter
CHARACTER_FIELDS = [
    "name",
    "age",
    "background",
    "personality",
    "goal",
    "strengths",
    "weaknesses",
    "secret",
    "arc"
]


# Mengambil field tertentu dari objek database
def _d(obj, fields):
    return {
        field: getattr(obj, field)
        for field in fields
    }


# Mencatat aktivitas pengguna atau AI Agent
def audit(
    db,
    user_id,
    project_id,
    actor,
    action,
    detail=None
):
    db.add(
        m.AuditLog(
            user_id=user_id,
            project_id=project_id,
            actor=actor,
            action=action,
            detail=detail or {}
        )
    )

    db.commit()


# Memastikan proyek benar-benar dimiliki pengguna
def own_project(db, user_id, project_id):

    project = (
        db.get(m.StoryProject, project_id)
        if project_id
        else None
    )

    if not project or project.user_id != user_id:
        raise ServiceError("Proyek tidak ditemukan")

    return project

# ==========================================
# PROYEK, STORY CONCEPT, DAN STORY BIBLE
# ==========================================

# Membuat proyek cerita baru
def create_project(
    db,
    user_id,
    title,
    genre="",
    theme="",
    target_reader="",
    format="cerpen"
):

    if format not in ("cerpen", "novel", "berseri"):
        raise ServiceError(
            "Format harus cerpen, novel, atau berseri"
        )

    project = m.StoryProject(
        user_id=user_id,
        title=title,
        genre=genre,
        theme=theme,
        target_reader=target_reader,
        format=format
    )

    db.add(project)
    db.commit()
    db.refresh(project)

    return {
        "id": project.id,
        "title": project.title
    }


# Menampilkan semua proyek milik pengguna
def list_projects(db, user_id):

    rows = db.scalars(
        select(m.StoryProject).where(
            m.StoryProject.user_id == user_id
        )
    ).all()

    return [
        {
            **_d(project, ["id", "title", "genre", "format"]),
            "cover_url": asset_url(
                get_asset(db, "project", project.id)
            ),
        }
        for project in rows
    ]


# Menyimpan konsep cerita
def save_story_concept(
    db,
    user_id,
    project_id,
    concept
):

    project = own_project(
        db,
        user_id,
        project_id
    )

    project.concept = concept

    db.commit()

    return {
        "project_id": project.id,
        "concept_saved": True
    }


# Menyimpan Story Bible
def save_story_bible(
    db,
    user_id,
    project_id,
    world="",
    rules="",
    notes=""
):

    own_project(db, user_id, project_id)

    bible = db.scalar(
        select(m.StoryBible).where(
            m.StoryBible.project_id == project_id
        )
    )

    # Jika belum ada Story Bible, buat baru
    if not bible:
        bible = m.StoryBible(
            project_id=project_id
        )

        db.add(bible)

    bible.world = world
    bible.rules = rules
    bible.notes = notes

    db.commit()

    return {
        "saved": True
    }

# ==========================================
# KARAKTER, RELASI, DAN LOKASI
# ==========================================

# Membuat karakter baru
def create_character(
    db,
    user_id,
    project_id,
    data
):

    own_project(db, user_id, project_id)

    if not data.get("name"):
        raise ServiceError("Nama karakter wajib diisi")

    character = m.Character(
        project_id=project_id,
        **{
            key: value
            for key, value in data.items()
            if key in CHARACTER_FIELDS
        }
    )

    db.add(character)
    db.commit()
    db.refresh(character)

    return {
        "id": character.id,
        "name": character.name
    }


# Mengubah data karakter
def update_character(
    db,
    user_id,
    project_id,
    character_id,
    changes
):

    own_project(db, user_id, project_id)

    character = db.get(
        m.Character,
        character_id
    )

    if not character or character.project_id != project_id:
        raise ServiceError("Karakter tidak ditemukan")

    allowed = {
        key: value
        for key, value in changes.items()
        if key in CHARACTER_FIELDS
    }

    if not allowed:
        raise ServiceError(
            "Tidak ada field karakter yang valid"
        )

    before = {
        key: getattr(character, key)
        for key in allowed
    }

    for key, value in allowed.items():
        setattr(character, key, value)

    db.commit()

    return {
        "id": character.id,
        "before": before,
        "after": allowed
    }


# Membuat hubungan antar karakter
def create_relationship(
    db,
    user_id,
    project_id,
    data
):

    own_project(db, user_id, project_id)

    for character_id in (
        data["char_a_id"],
        data["char_b_id"]
    ):

        character = db.get(
            m.Character,
            character_id
        )

        if (
            not character
            or character.project_id != project_id
        ):
            raise ServiceError(
                "Karakter relasi tidak ditemukan"
            )

    relationship = m.CharacterRelationship(
        project_id=project_id,
        **data
    )

    db.add(relationship)
    db.commit()
    db.refresh(relationship)

    return {
        "id": relationship.id
    }


# Menambahkan lokasi cerita
def create_location(
    db,
    user_id,
    project_id,
    name,
    description=""
):

    own_project(db, user_id, project_id)

    location = m.Location(
        project_id=project_id,
        name=name,
        description=description
    )

    db.add(location)
    db.commit()
    db.refresh(location)

    return {
        "id": location.id
    }

# ==========================================
# MENGAMBIL KONTEKS CERITA
# ==========================================

def get_story_context(
    db,
    user_id,
    project_id
):

    project = own_project(
        db,
        user_id,
        project_id
    )

    # Fungsi untuk mengambil data berdasarkan project_id
    def rows(model, order=None):

        query = select(model).where(
            model.project_id == project_id
        )

        if order is not None:
            query = query.order_by(order)

        return db.scalars(query).all()

    # Mengambil Story Bible
    bible = db.scalar(
        select(m.StoryBible).where(
            m.StoryBible.project_id == project_id
        )
    )

    # Mengambil struktur plot
    plot = db.scalar(
        select(m.PlotOutline).where(
            m.PlotOutline.project_id == project_id
        )
    )

    return {

        "project": _d(
            project,
            [
                "id",
                "title",
                "genre",
                "theme",
                "target_reader",
                "format",
                "concept"
            ]
        ) | {
            "cover_url": asset_url(
                get_asset(db, "project", project.id)
            )
        },

        "bible": (
            _d(bible, ["world", "rules", "notes"])
            if bible else None
        ),

        "characters": [
            {
                "id": character.id,
                **_d(character, CHARACTER_FIELDS),
                "photo_url": asset_url(
                    get_asset(db, "character", character.id)
                ),
            }
            for character in rows(m.Character)
        ],

        "relationships": [
            _d(
                relationship,
                [
                    "char_a_id",
                    "char_b_id",
                    "relation_type",
                    "description"
                ]
            )
            for relationship in rows(
                m.CharacterRelationship
            )
        ],

        "locations": [
            {
                "id": location.id,
                **_d(location, ["name", "description"]),
                "photo_url": asset_url(
                    get_asset(db, "location", location.id)
                ),
            }
            for location in rows(m.Location)
        ],

        "plot": (
            plot.structure
            if plot else None
        ),

        "events": [
            _d(
                event,
                [
                    "order_index",
                    "title",
                    "description",
                    "chapter_no",
                    "story_time"
                ]
            )
            for event in rows(
                m.StoryEvent,
                m.StoryEvent.order_index
            )
        ],

        "chapters": [
            {
                "number": chapter.number,
                "title": chapter.title,
                "version_no": chapter.version_no,
                "words": len(chapter.content.split())
            }
            for chapter in rows(
                m.Chapter,
                m.Chapter.number
            )
        ]
    }

# ==========================================
# MENYIMPAN PLOT DAN EVENT CERITA
# ==========================================

def save_plot_outline(
    db,
    user_id,
    project_id,
    structure,
    events
):

    own_project(db, user_id, project_id)

    plot = db.scalar(
        select(m.PlotOutline).where(
            m.PlotOutline.project_id == project_id
        )
    )

    # Buat plot jika belum ada
    if not plot:
        plot = m.PlotOutline(
            project_id=project_id
        )

        db.add(plot)

    plot.structure = structure

    # Hapus event lama sebelum memasukkan event terbaru
    db.execute(
        delete(m.StoryEvent).where(
            m.StoryEvent.project_id == project_id
        )
    )

    # Masukkan event baru
    for index, event in enumerate(events):

        db.add(
            m.StoryEvent(
                project_id=project_id,
                order_index=index,
                title=event.get("title", ""),
                description=event.get("description", ""),
                chapter_no=event.get("chapter_no"),
                story_time=event.get("story_time", "")
            )
        )

    db.commit()

    return {
        "stages": len(
            structure.get("stages", [])
        ),
        "events": len(events)
    }

# ==========================================
# MENGELOLA BAB CERITA
# ==========================================

# Mengambil daftar bab
def get_chapters(
    db,
    user_id,
    project_id,
    numbers=None
):

    own_project(db, user_id, project_id)

    query = (
        select(m.Chapter)
        .where(m.Chapter.project_id == project_id)
        .order_by(m.Chapter.number)
    )

    if numbers:
        query = query.where(
            m.Chapter.number.in_(numbers)
        )

    chapters = db.scalars(query).all()

    return [
        _d(
            chapter,
            [
                "number",
                "title",
                "content",
                "version_no"
            ]
        )
        for chapter in chapters
    ]


# Mengambil satu bab berdasarkan nomor
def _chapter(
    db,
    project_id,
    number
):

    chapter = db.scalar(
        select(m.Chapter).where(
            m.Chapter.project_id == project_id,
            m.Chapter.number == number
        )
    )

    if not chapter:
        raise ServiceError(
            f"Bab {number} tidak ditemukan"
        )

    return chapter


# Mengambil versi tertentu
def _version(
    db,
    chapter,
    version_no
):

    version = db.scalar(
        select(m.ChapterVersion).where(
            m.ChapterVersion.chapter_id == chapter.id,
            m.ChapterVersion.version_no == version_no
        )
    )

    if not version:
        raise ServiceError(
            f"Versi {version_no} tidak ditemukan"
        )

    return version


# Menyimpan bab baru atau revisi bab
def save_chapter(
    db,
    user_id,
    project_id,
    number,
    title,
    content,
    source="user",
    note=""
):

    own_project(db, user_id, project_id)

    if number < 1:
        raise ServiceError(
            "Nomor bab minimal 1"
        )

    chapter = db.scalar(
        select(m.Chapter).where(
            m.Chapter.project_id == project_id,
            m.Chapter.number == number
        )
    )

    # Jika bab belum ada, buat bab baru
    if chapter is None:

        chapter = m.Chapter(
            project_id=project_id,
            number=number,
            title=title or f"Bab {number}",
            content=content,
            version_no=1
        )

        db.add(chapter)
        db.flush()

    # Jika sudah ada, buat versi baru
    else:

        chapter.title = title or chapter.title
        chapter.content = content
        chapter.version_no += 1

    # Simpan riwayat versi
    db.add(
        m.ChapterVersion(
            chapter_id=chapter.id,
            version_no=chapter.version_no,
            title=chapter.title,
            content=content,
            source=source,
            note=note
        )
    )

    db.commit()

    return {
        "number": chapter.number,
        "version_no": chapter.version_no
    }

# ==========================================
# RIWAYAT DAN PERBANDINGAN VERSI
# ==========================================

# Menampilkan semua versi sebuah bab
def list_versions(
    db,
    user_id,
    project_id,
    number
):

    own_project(db, user_id, project_id)

    chapter = _chapter(
        db,
        project_id,
        number
    )

    versions = db.scalars(
        select(m.ChapterVersion)
        .where(
            m.ChapterVersion.chapter_id == chapter.id
        )
        .order_by(m.ChapterVersion.version_no)
    ).all()

    return [
        {
            "version_no": version.version_no,
            "source": version.source,
            "note": version.note
        }
        for version in versions
    ]


# Membandingkan dua versi bab
def compare_chapter_versions(
    db,
    user_id,
    project_id,
    number,
    version_a,
    version_b
):

    own_project(db, user_id, project_id)

    chapter = _chapter(
        db,
        project_id,
        number
    )

    version1 = _version(
        db,
        chapter,
        version_a
    )

    version2 = _version(
        db,
        chapter,
        version_b
    )

    difference = unified_diff(
        version1.content.splitlines(),
        version2.content.splitlines(),
        f"v{version_a}",
        f"v{version_b}",
        lineterm=""
    )

    return {
        "number": number,
        "from": version_a,
        "to": version_b,
        "diff": "\n".join(difference)
    }


# Mengembalikan isi bab ke versi sebelumnya
def rollback_chapter(
    db,
    user_id,
    project_id,
    number,
    version_no
):

    own_project(db, user_id, project_id)

    chapter = _chapter(
        db,
        project_id,
        number
    )

    version = _version(
        db,
        chapter,
        version_no
    )

    # Rollback disimpan sebagai versi baru
    return save_chapter(
        db,
        user_id,
        project_id,
        number,
        version.title,
        version.content,
        source="user",
        note=f"Rollback ke versi {version_no}"
    )


# Menghapus bab dan riwayat versinya
def delete_chapter(
    db,
    user_id,
    project_id,
    number
):

    own_project(db, user_id, project_id)

    chapter = _chapter(
        db,
        project_id,
        number
    )

    snapshot = {
        "number": chapter.number,
        "title": chapter.title,
        "content": chapter.content
    }

    db.execute(
        delete(m.ChapterVersion).where(
            m.ChapterVersion.chapter_id == chapter.id
        )
    )

    db.delete(chapter)
    db.commit()

    # Simpan salinan data bab di audit log
    audit(
        db,
        user_id,
        project_id,
        "system",
        "chapter_deleted_snapshot",
        snapshot
    )

    return {
        "deleted_chapter": number
    }

# ==========================================
# LAPORAN KONSISTENSI CERITA
# ==========================================

# Menyimpan laporan hasil pemeriksaan AI
def save_continuity_report(
    db,
    user_id,
    project_id,
    chapter_from,
    chapter_to,
    summary,
    findings
):

    own_project(db, user_id, project_id)

    report = m.ContinuityReport(
        project_id=project_id,
        chapter_from=chapter_from,
        chapter_to=chapter_to,
        summary=summary,
        findings=findings
    )

    db.add(report)
    db.commit()
    db.refresh(report)

    return {
        "report_id": report.id,
        "findings": len(findings)
    }


# Mengambil semua laporan konsistensi
def list_reports(
    db,
    user_id,
    project_id
):

    own_project(db, user_id, project_id)

    reports = db.scalars(
        select(m.ContinuityReport).where(
            m.ContinuityReport.project_id == project_id
        )
    ).all()

    return [
        {
            "id": report.id,
            "range": [
                report.chapter_from,
                report.chapter_to
            ],
            "summary": report.summary,
            "findings": report.findings
        }
        for report in reports
    ]


# ==========================================
# EKSPOR NASKAH CERITA
# ==========================================

def export_story(
    db,
    user_id,
    project_id
):

    project = own_project(
        db,
        user_id,
        project_id
    )

    chapters = get_chapters(
        db,
        user_id,
        project_id
    )

    # Membuat isi dokumen Markdown
    lines = [
        f"# {project.title}",
        f"*{project.genre} - {project.format}*",
        ""
    ]

    for chapter in chapters:

        lines += [
            f"## Bab {chapter['number']}: {chapter['title']}",
            "",
            chapter["content"],
            ""
        ]

    # Membuat folder ekspor jika belum ada
    os.makedirs(
        settings.export_dir,
        exist_ok=True
    )

    # Menyimpan file Markdown
    path = os.path.join(
        settings.export_dir,
        f"{project_id}.md"
    )

    Path(path).write_text(
        "\n".join(lines),
        encoding="utf-8"
    )

    return {
        "file": path,
        "chapters": len(chapters)
    }


import os

from difflib import unified_diff
from pathlib import Path

from sqlalchemy import select, delete, or_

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

    if project.deleted_at is not None:
        raise ServiceError(
            "Proyek telah dihapus; pulihkan terlebih dahulu"
        )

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
            m.StoryProject.user_id == user_id,
            m.StoryProject.deleted_at.is_(None)
        )
    ).all()

    return [
        {
            **_d(
                project,
                ["id", "title", "genre", "format", "is_completed"]
            ),
            "cover_url": asset_url(
                get_asset(db, "project", project.id)
            ),
        }
        for project in rows
    ]


def list_deleted_projects(db, user_id):
    rows = db.scalars(
        select(m.StoryProject)
        .where(
            m.StoryProject.user_id == user_id,
            m.StoryProject.deleted_at.is_not(None)
        )
        .order_by(m.StoryProject.deleted_at.desc())
    ).all()

    return [
        {
            **_d(
                project,
                [
                    "id",
                    "title",
                    "genre",
                    "format",
                    "is_completed",
                    "deleted_at"
                ]
            ),
            "cover_url": asset_url(
                get_asset(db, "project", project.id)
            ),
        }
        for project in rows
    ]


# Memperbarui informasi proyek
def update_project(
    db,
    user_id,
    project_id,
    **changes
):

    project = own_project(
        db,
        user_id,
        project_id
    )

    allowed_fields = (
        "title",
        "genre",
        "theme",
        "target_reader",
        "is_completed"
    )

    allowed = {
        key: value
        for key, value in changes.items()
        if key in allowed_fields
        and value is not None
    }

    if not allowed:
        raise ServiceError(
            "Tidak ada field proyek yang valid"
        )

    for key, value in allowed.items():
        setattr(project, key, value)

    db.commit()
    db.refresh(project)

    context = get_story_context(
        db,
        user_id,
        project_id
    )

    return context["project"]


def delete_project(db, user_id, project_id):
    project = (
        db.get(m.StoryProject, project_id)
        if project_id
        else None
    )

    if not project or project.user_id != user_id:
        raise ServiceError("Proyek tidak ditemukan")

    if project.deleted_at is None:
        project.deleted_at = m.utcnow()
        db.commit()

    return {"deleted": True}


def restore_project(db, user_id, project_id):
    project = (
        db.get(m.StoryProject, project_id)
        if project_id
        else None
    )

    if not project or project.user_id != user_id:
        raise ServiceError("Proyek tidak ditemukan")

    if project.deleted_at is None:
        raise ServiceError("Proyek tidak dalam status terhapus")

    project.deleted_at = None
    db.commit()

    return get_story_context(
        db,
        user_id,
        project_id
    )["project"]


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


def _relationship(db, project_id, relationship_id):
    relationship = db.scalar(
        select(m.CharacterRelationship).where(
            m.CharacterRelationship.id == relationship_id,
            m.CharacterRelationship.project_id == project_id
        )
    )
    if not relationship:
        raise ServiceError("Relasi karakter tidak ditemukan")
    return relationship


def _relationship_data(relationship, fields=None):
    fields = fields or [
        "id",
        "char_a_id",
        "char_b_id",
        "relation_type",
        "description"
    ]
    return _d(relationship, fields)


def get_relationship(db, user_id, project_id, relationship_id):
    own_project(db, user_id, project_id)
    return _relationship_data(
        _relationship(db, project_id, relationship_id)
    )


def update_relationship(
    db,
    user_id,
    project_id,
    relationship_id,
    changes
):
    own_project(db, user_id, project_id)
    if not isinstance(changes, dict) or not changes:
        raise ServiceError("Kirim minimal satu field relasi")

    allowed_fields = {
        "char_a_id",
        "char_b_id",
        "relation_type",
        "description"
    }
    invalid_fields = set(changes) - allowed_fields
    if invalid_fields:
        raise ServiceError(
            "Field relasi tidak dapat diubah: "
            + ", ".join(sorted(invalid_fields))
        )
    if any(value is None for value in changes.values()):
        raise ServiceError("Field relasi tidak boleh bernilai null")

    relationship = _relationship(db, project_id, relationship_id)
    before = _relationship_data(
        relationship,
        list(changes)
    )

    resulting_char_ids = {
        "char_a_id": changes.get("char_a_id", relationship.char_a_id),
        "char_b_id": changes.get("char_b_id", relationship.char_b_id)
    }
    for character_id in resulting_char_ids.values():
        if not isinstance(character_id, str) or not character_id:
            raise ServiceError("ID karakter relasi tidak valid")
        character = db.scalar(
            select(m.Character).where(
                m.Character.id == character_id,
                m.Character.project_id == project_id
            )
        )
        if not character:
            raise ServiceError(
                "Karakter relasi tidak ditemukan pada proyek ini"
            )

    relation_type = changes.get("relation_type")
    if relation_type is not None and (
        not isinstance(relation_type, str)
        or not relation_type.strip()
    ):
        raise ServiceError("Jenis relasi tidak boleh kosong")

    description = changes.get("description")
    if description is not None and not isinstance(description, str):
        raise ServiceError("Deskripsi relasi harus berupa teks")

    for field, value in changes.items():
        setattr(relationship, field, value)

    db.commit()
    db.refresh(relationship)
    return {
        "id": relationship.id,
        "before": before,
        "after": _relationship_data(
            relationship,
            list(changes)
        )
    }


def delete_relationship(db, user_id, project_id, relationship_id):
    own_project(db, user_id, project_id)
    relationship = _relationship(db, project_id, relationship_id)
    db.delete(relationship)
    db.commit()
    return {"deleted": True}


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
                "is_completed",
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
                    "id",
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


def get_plot_suggestion_context(
    db,
    user_id,
    project_id
):
    project = own_project(db, user_id, project_id)
    bible = db.scalar(
        select(m.StoryBible).where(
            m.StoryBible.project_id == project_id
        )
    )
    plot = db.scalar(
        select(m.PlotOutline).where(
            m.PlotOutline.project_id == project_id
        )
    )
    events = db.scalars(
        select(m.StoryEvent)
        .where(m.StoryEvent.project_id == project_id)
        .order_by(m.StoryEvent.order_index)
    ).all()
    concept = (
        project.concept
        if isinstance(project.concept, dict)
        else {}
    )

    return {
        "project": _d(
            project,
            ["title", "genre", "theme", "format"]
        ),
        "story_bible": (
            _d(bible, ["world", "rules", "notes"])
            if bible else None
        ),
        "story_summary": {
            "premise": concept.get("premise", ""),
            "main_conflict": concept.get("main_conflict", ""),
            "directions": concept.get("directions", [])
        },
        "plot_outline": plot.structure if plot else None,
        "events": [
            _d(event, [
                "order_index",
                "title",
                "description",
                "chapter_no",
                "story_time"
            ])
            for event in events
        ]
    }


def get_character_suggestion_context(
    db,
    user_id,
    project_id,
    character_id
):
    own_project(db, user_id, project_id)
    if not character_id:
        characters = db.scalars(
            select(m.Character)
            .where(m.Character.project_id == project_id)
            .order_by(m.Character.name)
        ).all()
        relationships = db.scalars(
            select(m.CharacterRelationship).where(
                m.CharacterRelationship.project_id == project_id
            )
        ).all()
        plot = db.scalar(
            select(m.PlotOutline).where(
                m.PlotOutline.project_id == project_id
            )
        )
        events = db.scalars(
            select(m.StoryEvent)
            .where(m.StoryEvent.project_id == project_id)
            .order_by(m.StoryEvent.order_index)
        ).all()
        names = [character.name.casefold() for character in characters]

        return {
            "characters": [
                _d(character, CHARACTER_FIELDS)
                for character in characters
            ],
            "relationships": [
                _d(relation, [
                    "char_a_id",
                    "char_b_id",
                    "relation_type",
                    "description"
                ])
                for relation in relationships
            ],
            "plot_outline": plot.structure if plot else None,
            "related_events": [
                _d(event, ["title", "description", "chapter_no"])
                for event in events
                if any(
                    name in (
                        f"{event.title} {event.description}"
                    ).casefold()
                    for name in names
                )
            ]
        }

    character = db.scalar(
        select(m.Character).where(
            m.Character.id == character_id,
            m.Character.project_id == project_id
        )
    )

    if not character:
        raise ServiceError("Karakter tidak ditemukan")

    relationships = db.scalars(
        select(m.CharacterRelationship)
        .where(
            m.CharacterRelationship.project_id == project_id,
            or_(
                m.CharacterRelationship.char_a_id == character_id,
                m.CharacterRelationship.char_b_id == character_id
            )
        )
    ).all()
    other_ids = {
        relation.char_b_id
        if relation.char_a_id == character_id
        else relation.char_a_id
        for relation in relationships
    }
    other_characters = db.scalars(
        select(m.Character).where(
            m.Character.project_id == project_id,
            m.Character.id.in_(other_ids)
        )
    ).all() if other_ids else []
    plot = db.scalar(
        select(m.PlotOutline).where(
            m.PlotOutline.project_id == project_id
        )
    )
    events = db.scalars(
        select(m.StoryEvent)
        .where(m.StoryEvent.project_id == project_id)
        .order_by(m.StoryEvent.order_index)
    ).all()
    character_name = character.name.casefold()
    related_events = [
        _d(event, ["title", "description", "chapter_no"])
        for event in events
        if character_name in (
            f"{event.title} {event.description}"
        ).casefold()
    ]

    return {
        "character": _d(character, CHARACTER_FIELDS),
        "relationships": [
            _d(relation, [
                "char_a_id",
                "char_b_id",
                "relation_type",
                "description"
            ])
            for relation in relationships
        ],
        "related_characters": [
            _d(other, ["id", "name", "personality", "goal", "arc"])
            for other in other_characters
        ],
        "plot_outline": plot.structure if plot else None,
        "related_events": related_events
    }


def get_location_suggestion_context(
    db,
    user_id,
    project_id,
    location_id
):
    own_project(db, user_id, project_id)
    if not location_id:
        locations = db.scalars(
            select(m.Location)
            .where(m.Location.project_id == project_id)
            .order_by(m.Location.name)
        ).all()
        plot = db.scalar(
            select(m.PlotOutline).where(
                m.PlotOutline.project_id == project_id
            )
        )
        events = db.scalars(
            select(m.StoryEvent)
            .where(m.StoryEvent.project_id == project_id)
            .order_by(m.StoryEvent.order_index)
        ).all()
        names = [location.name.casefold() for location in locations]

        return {
            "locations": [
                _d(location, ["name", "description"])
                for location in locations
            ],
            "plot_outline": plot.structure if plot else None,
            "related_events": [
                _d(event, ["title", "description", "chapter_no", "story_time"])
                for event in events
                if any(
                    name in (
                        f"{event.title} {event.description}"
                    ).casefold()
                    for name in names
                )
            ]
        }

    location = db.scalar(
        select(m.Location).where(
            m.Location.id == location_id,
            m.Location.project_id == project_id
        )
    )

    if not location:
        raise ServiceError("Lokasi tidak ditemukan")

    plot = db.scalar(
        select(m.PlotOutline).where(
            m.PlotOutline.project_id == project_id
        )
    )
    events = db.scalars(
        select(m.StoryEvent)
        .where(m.StoryEvent.project_id == project_id)
        .order_by(m.StoryEvent.order_index)
    ).all()
    location_name = location.name.casefold()
    related_events = [
        _d(event, ["title", "description", "chapter_no", "story_time"])
        for event in events
        if location_name in (
            f"{event.title} {event.description}"
        ).casefold()
    ]

    return {
        "location": _d(location, ["name", "description"]),
        "plot_outline": plot.structure if plot else None,
        "related_events": related_events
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


def get_chapters_in_range(
    db,
    user_id,
    project_id,
    first,
    last
):
    own_project(db, user_id, project_id)

    if first < 1 or last < first:
        raise ServiceError("Rentang bab tidak valid")

    chapters = db.scalars(
        select(m.Chapter)
        .where(
            m.Chapter.project_id == project_id,
            m.Chapter.number >= first,
            m.Chapter.number <= last
        )
        .order_by(m.Chapter.number)
    ).all()

    return [
        _d(chapter, ["number", "title", "content", "version_no"])
        for chapter in chapters
    ]


# Mengambil satu bab berdasarkan nomor
def _chapter(
    db,
    project_id,
    number
):

    chapter = db.scalar(
        select(m.Chapter)
        .where(
            m.Chapter.project_id == project_id,
            m.Chapter.number == number
        )
        .with_for_update()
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
        resolved_title = title or chapter.title

        if (
            chapter.title == resolved_title
            and chapter.content == content
        ):
            return {
                "number": chapter.number,
                "version_no": chapter.version_no
            }

        chapter.title = resolved_title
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
            "note": version.note,
            "created_at": version.created_at
        }
        for version in versions
    ]


# Mengambil isi lengkap satu versi bab
def get_chapter_version(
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

    return {
        "version_no": version.version_no,
        "title": version.title,
        "content": version.content,
        "source": version.source,
        "note": version.note,
        "created_at": version.created_at
    }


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
    version_no,
    source="user",
    note=None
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
        source=source,
        note=(
            note
            if note is not None
            else f"Rollback ke versi {version_no}"
        )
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

    conversations = db.scalars(
        select(m.Conversation).where(
            m.Conversation.chapter_id == chapter.id
        )
    ).all()
    for conversation in conversations:
        conversation.chapter_id = None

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
        findings=[]
    )

    db.add(report)
    db.flush()

    finding_rows = []
    for finding in findings:
        chapter_no = finding.get("chapter")
        if isinstance(chapter_no, bool) or not isinstance(chapter_no, int):
            chapter_no = None

        row = m.ContinuityFinding(
            report_id=report.id,
            type=str(finding.get("type") or ""),
            severity=str(finding.get("severity") or ""),
            chapter_no=chapter_no,
            quote=str(finding.get("quote") or ""),
            chapters=finding.get("chapters") or [],
            evidence=str(finding.get("evidence") or ""),
            suggestion=str(finding.get("suggestion") or ""),
            verified=bool(finding.get("verified", False)),
            verification_error=str(
                finding.get("verification_error") or ""
            ),
            actual_source_chapters=(
                finding.get("actual_source_chapters") or []
            ),
            status="open"
        )
        db.add(row)
        finding_rows.append(row)

    db.commit()
    db.refresh(report)

    return {
        "report_id": report.id,
        "findings": len(finding_rows),
        "finding_ids": [finding.id for finding in finding_rows]
    }


def _continuity_finding_out(finding):
    return {
        "id": finding.id,
        "type": finding.type,
        "severity": finding.severity,
        "chapter": finding.chapter_no,
        "quote": finding.quote,
        "chapters": finding.chapters,
        "evidence": finding.evidence,
        "suggestion": finding.suggestion,
        "verified": finding.verified,
        "verification_error": finding.verification_error,
        "actual_source_chapters": finding.actual_source_chapters,
        "status": finding.status,
        "created_at": finding.created_at,
        "updated_at": finding.updated_at
    }


def _continuity_report_out(report, findings):
    return {
        "id": report.id,
        "range": [
            report.chapter_from,
            report.chapter_to
        ],
        "summary": report.summary,
        "findings": [
            _continuity_finding_out(finding)
            for finding in findings
        ],
        "created_at": report.created_at
    }


def _report_findings(db, report_ids):
    if not report_ids:
        return {}

    rows = db.scalars(
        select(m.ContinuityFinding)
        .where(m.ContinuityFinding.report_id.in_(report_ids))
        .order_by(
            m.ContinuityFinding.created_at,
            m.ContinuityFinding.id
        )
    ).all()
    grouped = {report_id: [] for report_id in report_ids}
    for finding in rows:
        grouped[finding.report_id].append(finding)
    return grouped


# Mengambil semua laporan konsistensi
def list_reports(db, user_id, project_id):
    own_project(db, user_id, project_id)

    reports = db.scalars(
        select(m.ContinuityReport)
        .where(m.ContinuityReport.project_id == project_id)
        .order_by(
            m.ContinuityReport.created_at.desc(),
            m.ContinuityReport.id
        )
    ).all()
    grouped = _report_findings(
        db,
        [report.id for report in reports]
    )

    return [
        _continuity_report_out(report, grouped[report.id])
        for report in reports
    ]


def get_continuity_report(db, user_id, project_id, report_id):
    own_project(db, user_id, project_id)
    report = db.scalar(
        select(m.ContinuityReport).where(
            m.ContinuityReport.id == report_id,
            m.ContinuityReport.project_id == project_id
        )
    )
    if not report:
        raise ServiceError("Laporan konsistensi tidak ditemukan")

    grouped = _report_findings(db, [report.id])
    return _continuity_report_out(report, grouped[report.id])


def update_continuity_finding_status(
    db,
    user_id,
    project_id,
    report_id,
    finding_id,
    status
):
    own_project(db, user_id, project_id)
    if status not in ("open", "resolved", "dismissed"):
        raise ServiceError("Status finding tidak valid")

    report = db.scalar(
        select(m.ContinuityReport).where(
            m.ContinuityReport.id == report_id,
            m.ContinuityReport.project_id == project_id
        )
    )
    if not report:
        raise ServiceError("Laporan konsistensi tidak ditemukan")

    finding = db.scalar(
        select(m.ContinuityFinding).where(
            m.ContinuityFinding.id == finding_id,
            m.ContinuityFinding.report_id == report.id
        )
    )
    if not finding:
        raise ServiceError("Finding tidak ditemukan")

    finding.status = status
    finding.updated_at = m.utcnow()
    db.commit()
    db.refresh(finding)
    return _continuity_finding_out(finding)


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


import uuid

from datetime import datetime, timezone

from sqlalchemy import (
    String,
    Text,
    Integer,
    Boolean,
    ForeignKey,
    DateTime,
    JSON,
    UniqueConstraint,
    CheckConstraint
)

from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow():
    return datetime.now(timezone.utc)


def fk(table, nullable=False):

    return mapped_column(
        ForeignKey(f"{table}.id"),
        index=True,
        nullable=nullable
    )


def txt():

    return mapped_column(
        Text,
        default=""
    )


class IdMixin:

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow
    )


class User(IdMixin, Base):

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True
    )

    name: Mapped[str] = mapped_column(
        String(100)
    )

    password_hash: Mapped[str] = mapped_column(
        String(255)
    )


class StoryProject(IdMixin, Base):

    __tablename__ = "story_projects"

    user_id: Mapped[str] = fk("users")

    title: Mapped[str] = mapped_column(
        String(200)
    )

    genre: Mapped[str] = mapped_column(
        String(100),
        default=""
    )

    theme: Mapped[str] = mapped_column(
        String(200),
        default=""
    )

    target_reader: Mapped[str] = mapped_column(
        String(100),
        default=""
    )

    is_completed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False
    )

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    format: Mapped[str] = mapped_column(
        String(20),
        default="cerpen"
    )

    concept: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True
    )


class StoryBible(IdMixin, Base):

    __tablename__ = "story_bibles"

    project_id: Mapped[str] = mapped_column(
        ForeignKey("story_projects.id"),
        unique=True
    )

    world: Mapped[str] = txt()

    rules: Mapped[str] = txt()

    notes: Mapped[str] = txt()


class Character(IdMixin, Base):

    __tablename__ = "characters"

    project_id: Mapped[str] = fk("story_projects")

    name: Mapped[str] = mapped_column(
        String(100)
    )

    age: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    background: Mapped[str] = txt()

    personality: Mapped[str] = txt()

    goal: Mapped[str] = txt()

    strengths: Mapped[str] = txt()

    weaknesses: Mapped[str] = txt()

    secret: Mapped[str] = txt()

    arc: Mapped[str] = txt()


class CharacterRelationship(IdMixin, Base):

    __tablename__ = "character_relationships"

    project_id: Mapped[str] = fk("story_projects")

    char_a_id: Mapped[str] = fk("characters")

    char_b_id: Mapped[str] = fk("characters")

    relation_type: Mapped[str] = mapped_column(
        String(100)
    )

    description: Mapped[str] = txt()


class Location(IdMixin, Base):

    __tablename__ = "locations"

    project_id: Mapped[str] = fk("story_projects")

    name: Mapped[str] = mapped_column(
        String(150)
    )

    description: Mapped[str] = txt()


class PlotOutline(IdMixin, Base):

    __tablename__ = "plot_outlines"

    project_id: Mapped[str] = mapped_column(
        ForeignKey("story_projects.id"),
        unique=True
    )

    structure: Mapped[dict] = mapped_column(
        JSON,
        default=dict
    )


class StoryEvent(IdMixin, Base):

    __tablename__ = "story_events"

    project_id: Mapped[str] = fk("story_projects")

    order_index: Mapped[int] = mapped_column(
        Integer,
        default=0
    )

    title: Mapped[str] = mapped_column(
        String(200)
    )

    description: Mapped[str] = txt()

    chapter_no: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    story_time: Mapped[str] = mapped_column(
        String(100),
        default=""
    )


class Chapter(IdMixin, Base):

    __tablename__ = "chapters"

    __table_args__ = (
        UniqueConstraint("project_id", "number"),
    )

    project_id: Mapped[str] = fk("story_projects")

    number: Mapped[int] = mapped_column(Integer)

    title: Mapped[str] = mapped_column(
        String(200),
        default=""
    )

    content: Mapped[str] = txt()

    version_no: Mapped[int] = mapped_column(
        Integer,
        default=1
    )


class ChapterVersion(IdMixin, Base):

    __tablename__ = "chapter_versions"
    __table_args__ = (
        UniqueConstraint("chapter_id", "version_no"),
    )

    chapter_id: Mapped[str] = fk("chapters")

    version_no: Mapped[int] = mapped_column(
        Integer
    )

    title: Mapped[str] = mapped_column(
        String(200),
        default=""
    )

    content: Mapped[str] = txt()

    source: Mapped[str] = mapped_column(
        String(30),
        default="user"
    )

    note: Mapped[str] = txt()


class ContinuityReport(IdMixin, Base):

    __tablename__ = "continuity_reports"

    project_id: Mapped[str] = fk("story_projects")

    chapter_from: Mapped[int] = mapped_column(Integer)

    chapter_to: Mapped[int] = mapped_column(Integer)

    summary: Mapped[str] = txt()

    findings: Mapped[list] = mapped_column(
        JSON,
        default=list
    )


class ContinuityFinding(IdMixin, Base):

    __tablename__ = "continuity_findings"

    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'resolved', 'dismissed')",
            name="ck_continuity_finding_status"
        ),
    )

    report_id: Mapped[str] = fk("continuity_reports")

    type: Mapped[str] = mapped_column(Text, default="")

    severity: Mapped[str] = mapped_column(Text, default="")

    chapter_no: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    quote: Mapped[str] = txt()

    chapters: Mapped[list] = mapped_column(JSON, default=list)

    evidence: Mapped[str] = txt()

    suggestion: Mapped[str] = txt()

    verified: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False
    )

    verification_error: Mapped[str] = txt()

    actual_source_chapters: Mapped[list] = mapped_column(
        JSON,
        default=list
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="open"
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow
    )


class AITask(IdMixin, Base):

    __tablename__ = "ai_tasks"

    user_id: Mapped[str] = fk("users")

    project_id: Mapped[str | None] = fk(
        "story_projects",
        nullable=True
    )

    instruction: Mapped[str] = txt()

    status: Mapped[str] = mapped_column(
        String(30),
        default="running"
    )

    plan: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True
    )

    steps: Mapped[list] = mapped_column(
        JSON,
        default=list
    )

    final_answer: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )


class Conversation(IdMixin, Base):

    __tablename__ = "conversations"

    project_id: Mapped[str] = fk("story_projects")

    chapter_id: Mapped[str | None] = mapped_column(
        ForeignKey("chapters.id", ondelete="SET NULL"),
        index=True,
        nullable=True
    )

    title: Mapped[str] = mapped_column(
        String(200),
        default="Percakapan baru"
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow
    )


class ConversationMessage(IdMixin, Base):

    __tablename__ = "conversation_messages"

    conversation_id: Mapped[str] = fk("conversations")

    task_id: Mapped[str | None] = fk(
        "ai_tasks",
        nullable=True
    )

    role: Mapped[str] = mapped_column(String(20))

    content: Mapped[str] = mapped_column(Text)


class ApprovalRequest(IdMixin, Base):

    __tablename__ = "approval_requests"

    user_id: Mapped[str] = fk("users")

    project_id: Mapped[str | None] = fk(
        "story_projects",
        nullable=True
    )

    task_id: Mapped[str | None] = fk(
        "ai_tasks",
        nullable=True
    )

    tool_name: Mapped[str] = mapped_column(
        String(60)
    )

    payload: Mapped[dict] = mapped_column(
        JSON,
        default=dict
    )

    preview: Mapped[dict] = mapped_column(
        JSON,
        default=dict
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="pending"
    )

    result: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True
    )

    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )


class AuditLog(IdMixin, Base):

    __tablename__ = "audit_logs"

    user_id: Mapped[str] = fk("users")

    project_id: Mapped[str | None] = fk(
        "story_projects",
        nullable=True
    )

    actor: Mapped[str] = mapped_column(
        String(20)
    )

    action: Mapped[str] = mapped_column(
        String(100)
    )

    detail: Mapped[dict] = mapped_column(
        JSON,
        default=dict
    )


class ImageAsset(IdMixin, Base):

    __tablename__ = "image_assets"

    __table_args__ = (
        UniqueConstraint("entity_type", "entity_id"),
    )

    entity_type: Mapped[str] = mapped_column(String(30))

    entity_id: Mapped[str] = mapped_column(String(36), index=True)

    file_name: Mapped[str] = mapped_column(String(255))

    original_name: Mapped[str] = mapped_column(String(255), default="")

    content_type: Mapped[str] = mapped_column(String(100))

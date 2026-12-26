
from typing import Any, Literal, Optional
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


# Data untuk pendaftaran akun
class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=8, max_length=72)


# Data untuk membuat proyek cerita
class ProjectIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    genre: str = ""
    theme: str = ""
    target_reader: str = ""
    format: Literal["cerpen", "novel", "berseri"] = "cerpen"


class ProjectPatch(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    genre: Optional[str] = Field(default=None, max_length=100)
    theme: Optional[str] = Field(default=None, max_length=200)
    target_reader: Optional[str] = Field(default=None, max_length=100)
    is_completed: Optional[bool] = None


class ConceptIn(BaseModel):
    concept: dict


# Data untuk Story Bible
class BibleIn(BaseModel):
    world: str = ""
    rules: str = ""
    notes: str = ""


# Data untuk membuat karakter
class CharacterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    age: Optional[int] = None
    background: str = ""
    personality: str = ""
    goal: str = ""
    strengths: str = ""
    weaknesses: str = ""
    secret: str = ""
    arc: str = ""


# Data untuk mengubah karakter
class CharacterPatch(BaseModel):
    changes: dict


# Data hubungan antar karakter
class RelationshipIn(BaseModel):
    char_a_id: str
    char_b_id: str
    relation_type: str
    description: str = ""


class RelationshipPatch(BaseModel):
    char_a_id: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=36
    )
    char_b_id: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=36
    )
    relation_type: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=100
    )
    description: Optional[str] = None


# Data lokasi cerita
class LocationIn(BaseModel):
    name: str
    description: str = ""


# Data struktur plot
class PlotIn(BaseModel):
    structure: dict = Field(default_factory=dict)
    events: list[dict] = Field(default_factory=list)


# Data bab cerita
class ChapterIn(BaseModel):
    title: str = ""
    content: str
    note: str = ""


# Instruksi untuk AI Agent
class AgentRunIn(BaseModel):
    instruction: str = Field(
        min_length=3,
        max_length=2000
    )


# Data keputusan approval
class DecisionIn(BaseModel):
    edited_args: Optional[dict] = None


class ErrorOut(BaseModel):
    detail: str


class HealthOut(BaseModel):
    status: str


class RegisterOut(BaseModel):
    id: str
    email: EmailStr
    name: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str


class UserProfileOut(BaseModel):
    id: str
    email: EmailStr
    name: str
    photo_url: Optional[str] = None


class PhotoOut(BaseModel):
    photo_url: str
    file_name: str
    content_type: str


class DeletedOut(BaseModel):
    deleted: bool


class ProjectCreatedOut(BaseModel):
    id: str
    title: str


class ProjectListOut(BaseModel):
    id: str
    title: str
    genre: str
    format: str
    is_completed: bool
    cover_url: Optional[str] = None


class DeletedProjectOut(BaseModel):
    id: str
    title: str
    genre: str
    format: str
    is_completed: bool
    deleted_at: datetime
    cover_url: Optional[str] = None


class StoryProjectOut(BaseModel):
    id: str
    title: str
    genre: str
    theme: str
    target_reader: str
    format: str
    is_completed: bool
    concept: Any = None
    cover_url: Optional[str] = None


class StoryBibleOut(BaseModel):
    world: str
    rules: str
    notes: str


class CharacterOut(BaseModel):
    id: str
    name: str
    age: Optional[int] = None
    background: str
    personality: str
    goal: str
    strengths: str
    weaknesses: str
    secret: str
    arc: str
    photo_url: Optional[str] = None


class RelationshipOut(BaseModel):
    id: str
    char_a_id: str
    char_b_id: str
    relation_type: str
    description: str


class LocationOut(BaseModel):
    id: str
    name: str
    description: str
    photo_url: Optional[str] = None


class StoryEventOut(BaseModel):
    order_index: int
    title: str
    description: str
    chapter_no: Optional[int] = None
    story_time: str


class ChapterSummaryOut(BaseModel):
    number: int
    title: str
    version_no: int
    words: int


class StoryContextOut(BaseModel):
    project: StoryProjectOut
    bible: Optional[StoryBibleOut] = None
    characters: list[CharacterOut]
    relationships: list[RelationshipOut]
    locations: list[LocationOut]
    plot: Any = None
    events: list[StoryEventOut]
    chapters: list[ChapterSummaryOut]


class SavedOut(BaseModel):
    saved: bool


class CharacterCreatedOut(BaseModel):
    id: str
    name: str


class CharacterUpdatedOut(BaseModel):
    id: str
    before: dict[str, Any]
    after: dict[str, Any]


class IdOut(BaseModel):
    id: str


class PlotSavedOut(BaseModel):
    stages: int
    events: int


class ChapterOut(BaseModel):
    number: int
    title: str
    content: str
    version_no: int


class ChapterSavedOut(BaseModel):
    number: int
    version_no: int


class ChapterVersionOut(BaseModel):
    version_no: int
    source: str
    note: str
    created_at: datetime


class ChapterVersionDetailOut(BaseModel):
    version_no: int
    title: str
    content: str
    source: str
    note: str
    created_at: datetime


class ChapterCompareOut(BaseModel):
    number: int
    from_: int = Field(alias="from")
    to: int
    diff: str

    model_config = {"populate_by_name": True}


class ChapterDeletedOut(BaseModel):
    deleted_chapter: int


class ContinuityFindingOut(BaseModel):
    id: str
    type: str
    severity: str
    chapter: Optional[int] = None
    quote: str
    chapters: list[int]
    evidence: str
    suggestion: str
    verified: bool
    verification_error: str
    actual_source_chapters: list[int]
    status: Literal["open", "resolved", "dismissed"]
    created_at: datetime
    updated_at: datetime


class ContinuityFindingStatusIn(BaseModel):
    status: Literal["open", "resolved", "dismissed"]


class ContinuityReportOut(BaseModel):
    id: str
    range: list[int]
    summary: str
    findings: list[ContinuityFindingOut]
    created_at: datetime


class AuditOut(BaseModel):
    actor: str
    action: str
    detail: dict[str, Any]
    at: str


class ApprovalOut(BaseModel):
    id: str
    proposal_id: Optional[str] = None
    task_id: Optional[str] = None
    task_status: Optional[str] = None
    tool: str
    status: str
    project_id: Optional[str] = None
    preview: dict[str, Any]
    payload: dict[str, Any]
    result: Any = None


class ChapterDraftTargetOut(BaseModel):
    start_offset: int
    end_offset: int
    offset_unit: Literal["utf16_code_units"]
    expected_text: str
    base_version_no: Optional[int] = None


class ChapterDraftOut(BaseModel):
    number: int
    draft: str
    operation: Literal["append", "replace"]
    target: ChapterDraftTargetOut
    metadata: dict[str, Any]


class AgentStepOut(BaseModel):
    tool: str
    args: dict[str, Any]
    status: str
    approval_id: Optional[str] = None
    proposal_id: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None
    draft_result: Optional[ChapterDraftOut] = None


class AgentTaskOut(BaseModel):
    id: str
    status: str
    instruction: str
    plan: Any = None
    steps: list[AgentStepOut]
    final_answer: Optional[str] = None
    approvals: list[ApprovalOut]


class ConversationCreateIn(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    chapter_no: Optional[int] = Field(default=None, ge=1)


class ConversationMessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=20000)


class ConversationMessageOut(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    content: str
    task_id: Optional[str] = None
    created_at: datetime


class ConversationOut(BaseModel):
    id: str
    project_id: str
    title: str
    chapter_no: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class ConversationDetailOut(ConversationOut):
    messages: list[ConversationMessageOut]


class ConversationTurnOut(BaseModel):
    conversation_id: str
    user_message: ConversationMessageOut
    assistant_message: ConversationMessageOut
    task_id: str
    task_status: str
    steps: list[AgentStepOut]
    approvals: list[ApprovalOut]


AUTH_ERROR_RESPONSES = {
    401: {
        "model": ErrorOut,
        "description": "Kredensial tidak valid atau token tidak valid/kedaluwarsa.",
    }
}

STORY_ERROR_RESPONSES = {
    400: {
        "model": ErrorOut,
        "description": "Permintaan tidak dapat diproses.",
    },
    401: {
        "model": ErrorOut,
        "description": "Token tidak valid atau kedaluwarsa.",
    },
    404: {
        "model": ErrorOut,
        "description": "Resource tidak ditemukan.",
    },
}

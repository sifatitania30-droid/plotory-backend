
from typing import Literal, Optional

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

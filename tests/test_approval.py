
import pytest
import asyncio
import io
from starlette.datastructures import Headers, UploadFile
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models as m
from app.agent import engine
from app.agent.tools import ToolContext
from app.database import Base
from app.services import story as s
from app.uploads import delete_image, save_image


@pytest.fixture
def env():
    eng = create_engine("sqlite://")

    Base.metadata.create_all(eng)

    db = sessionmaker(
        bind=eng,
        expire_on_commit=False
    )()

    user = m.User(
        email="a@b.co",
        name="A",
        password_hash="x"
    )

    other = m.User(
        email="c@d.co",
        name="C",
        password_hash="x"
    )

    db.add_all([user, other])
    db.commit()

    pid = s.create_project(
        db,
        user.id,
        "Uji"
    )["id"]

    return db, user, other, pid


SAVE = {
    "number": 1,
    "title": "Bab 1",
    "content": "Isi bab"
}


def test_write_tool_waits_for_approval(env):
    db, user, _, pid = env

    res = engine.run_tool(
        ToolContext(db, user.id, pid),
        "save_chapter_revision",
        SAVE
    )

    assert res["status"] == "pending_approval"

    assert s.get_chapters(
        db,
        user.id,
        pid
    ) == []

    engine.decide(
        db,
        user,
        res["approval_id"],
        approve=True
    )

    assert len(
        s.get_chapters(db, user.id, pid)
    ) == 1


def test_reject_changes_nothing(env):
    db, user, _, pid = env

    res = engine.run_tool(
        ToolContext(db, user.id, pid),
        "save_chapter_revision",
        SAVE
    )

    engine.decide(
        db,
        user,
        res["approval_id"],
        approve=False
    )

    assert s.get_chapters(
        db,
        user.id,
        pid
    ) == []


def test_other_user_cannot_approve(env):
    db, user, other, pid = env

    res = engine.run_tool(
        ToolContext(db, user.id, pid),
        "save_chapter_revision",
        SAVE
    )

    with pytest.raises(s.ServiceError):
        engine.decide(
            db,
            other,
            res["approval_id"],
            approve=True
        )


def test_cannot_approve_twice(env):
    db, user, _, pid = env

    res = engine.run_tool(
        ToolContext(db, user.id, pid),
        "save_chapter_revision",
        SAVE
    )

    engine.decide(
        db,
        user,
        res["approval_id"],
        approve=True
    )

    with pytest.raises(s.ServiceError):
        engine.decide(
            db,
            user,
            res["approval_id"],
            approve=True
        )


def test_agent_cannot_touch_other_users_project(env):
    db, user, other, pid = env

    res = engine.run_tool(
        ToolContext(db, other.id, pid),
        "get_story_context",
        {}
    )

    assert res["status"] == "error"


def test_read_tool_runs_directly(env):
    db, user, _, pid = env

    res = engine.run_tool(
        ToolContext(db, user.id, pid),
        "get_story_context",
        {}
    )

    assert res["status"] == "ok"


def test_save_and_delete_image_asset(env):
    db, user, _, pid = env

    png = (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR"
        b"\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    )
    upload = UploadFile(
        file=io.BytesIO(png),
        filename="avatar.png",
        headers=Headers({"content-type": "image/png"}),
    )

    result = asyncio.run(
        save_image(db, "project", pid, upload)
    )

    assert result["photo_url"].startswith("/media/")
    assert result["content_type"] == "image/png"

    assert delete_image(db, "project", pid)["deleted"] is True

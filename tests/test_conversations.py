import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models as m, schemas as sc
from app.agent import orchestrator
from app.database import Base
from app.routers import conversation as conversation_router
from app.services import conversation as c
from app.services import story as s


@pytest.fixture
def env():
    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    db = sessionmaker(bind=eng, expire_on_commit=False)()

    user = m.User(
        email="conversation@test.local",
        name="Writer",
        password_hash="x"
    )
    db.add(user)
    db.commit()
    project_id = s.create_project(
        db,
        user.id,
        "Project"
    )["id"]
    s.save_chapter(
        db,
        user.id,
        project_id,
        1,
        "Bab 1",
        "Teks bab"
    )

    yield eng, db, user, project_id

    db.close()
    eng.dispose()


def test_conversation_messages_persist_and_keep_project_chapter_link(env):
    eng, db, user, project_id = env
    conversation = c.create_conversation(
        db,
        user.id,
        project_id,
        chapter_no=1
    )
    task = m.AITask(
        user_id=user.id,
        project_id=project_id,
        instruction="Review Bab 1",
        status="completed",
        steps=[],
        final_answer="Saya sudah meninjau bab."
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    user_message = c.add_message(
        db,
        user.id,
        project_id,
        conversation["id"],
        "user",
        "Tolong tinjau bab ini."
    )
    assistant_message = c.add_message(
        db,
        user.id,
        project_id,
        conversation["id"],
        "assistant",
        task.final_answer,
        task_id=task.id
    )
    db.close()

    reopened_db = sessionmaker(bind=eng, expire_on_commit=False)()
    reopened = c.get_conversation(
        reopened_db,
        user.id,
        project_id,
        conversation["id"]
    )

    assert reopened["chapter_no"] == 1
    assert reopened["title"] == "Tolong tinjau bab ini."
    assert [message["role"] for message in reopened["messages"]] == [
        "user",
        "assistant"
    ]
    assert reopened["messages"][0]["id"] == user_message["id"]
    assert reopened["messages"][1]["id"] == assistant_message["id"]
    assert reopened["messages"][1]["task_id"] == task.id
    reopened_db.close()


def test_conversation_rejects_chapter_from_another_project(env):
    _, db, user, project_id = env
    other_project_id = s.create_project(
        db,
        user.id,
        "Other project"
    )["id"]

    with pytest.raises(s.ServiceError, match="Bab 1 tidak ditemukan"):
        c.create_conversation(
            db,
            user.id,
            other_project_id,
            chapter_no=1
        )


def test_deleting_linked_chapter_keeps_conversation_and_clears_link(env):
    _, db, user, project_id = env
    conversation = c.create_conversation(
        db,
        user.id,
        project_id,
        chapter_no=1
    )

    s.delete_chapter(db, user.id, project_id, 1)

    restored_conversation = c.get_conversation(
        db,
        user.id,
        project_id,
        conversation["id"]
    )
    assert restored_conversation["chapter_no"] is None


def test_send_message_uses_persisted_history_and_saves_agent_reply(
    env,
    monkeypatch
):
    _, db, user, project_id = env
    conversation = c.create_conversation(
        db,
        user.id,
        project_id,
        chapter_no=1
    )
    c.add_message(
        db,
        user.id,
        project_id,
        conversation["id"],
        "user",
        "Pesan sebelumnya"
    )
    c.add_message(
        db,
        user.id,
        project_id,
        conversation["id"],
        "assistant",
        "Balasan sebelumnya"
    )
    captured = {}

    def fake_run_agent(
        db,
        current_user,
        instruction,
        current_project_id,
        conversation_history=None,
        chapter_no=None
    ):
        captured["instruction"] = instruction
        captured["history"] = conversation_history
        captured["chapter_no"] = chapter_no
        task = m.AITask(
            user_id=current_user.id,
            project_id=current_project_id,
            instruction=instruction,
            status="completed",
            steps=[],
            final_answer="Balasan Plo baru."
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        return task

    monkeypatch.setattr(
        conversation_router,
        "run_agent",
        fake_run_agent
    )

    response = conversation_router.send_message(
        project_id,
        conversation["id"],
        sc.ConversationMessageIn(content="Pesan terbaru"),
        db,
        user
    )
    validated = sc.ConversationTurnOut.model_validate(response)

    assert captured["instruction"] == "Pesan terbaru"
    assert [item["content"] for item in captured["history"]] == [
        "Pesan sebelumnya",
        "Balasan sebelumnya"
    ]
    assert captured["chapter_no"] == 1
    assert validated.assistant_message.content == "Balasan Plo baru."
    assert validated.task_status == "completed"
    assert len(c.get_conversation(
        db,
        user.id,
        project_id,
        conversation["id"]
    )["messages"]) == 4


def test_agent_conversation_history_maps_assistant_to_model_role(
    env,
    monkeypatch
):
    _, db, user, project_id = env
    captured = {}

    monkeypatch.setattr(orchestrator, "make_plan", lambda instruction: {})

    class FakeResponse:
        function_calls = []
        text = "Plo melanjutkan percakapan."

    class FakeModels:
        def generate_content(self, **kwargs):
            captured["contents"] = kwargs["contents"]
            return FakeResponse()

    class FakeClient:
        models = FakeModels()

    monkeypatch.setattr(orchestrator.llm, "client", lambda: FakeClient())

    task = orchestrator.run_agent(
        db,
        user,
        "Pertanyaan baru",
        project_id,
        conversation_history=[
            {"role": "user", "content": "Pertanyaan lama"},
            {"role": "assistant", "content": "Jawaban lama"}
        ],
        chapter_no=1
    )

    assert [item.role for item in captured["contents"]] == [
        "user",
        "model",
        "user"
    ]
    assert captured["contents"][0].parts[0].text == "Pertanyaan lama"
    assert captured["contents"][1].parts[0].text == "Jawaban lama"
    assert "Bab 1" in captured["contents"][2].parts[0].text
    assert task.final_answer == "Plo melanjutkan percakapan."


def test_agent_falls_back_to_groq_when_gemini_quota_is_exceeded(
    env,
    monkeypatch
):
    _, db, user, project_id = env
    captured = {}

    class RateLimitError(Exception):
        code = 429

    class FakeModels:
        def generate_content(self, **kwargs):
            raise RateLimitError("Gemini quota exceeded")

    class FakeClient:
        models = FakeModels()

    def fake_groq(messages, tools):
        captured["messages"] = messages
        captured["tools"] = tools
        return {
            "message": {"role": "assistant", "content": "Jawaban dari Groq."},
            "text": "Jawaban dari Groq.",
            "function_calls": []
        }

    monkeypatch.setattr(orchestrator, "make_plan", lambda instruction: {})
    monkeypatch.setattr(orchestrator.llm, "client", lambda: FakeClient())
    monkeypatch.setattr(
        orchestrator.llm,
        "generate_agent_with_groq",
        fake_groq
    )

    task = orchestrator.run_agent(
        db,
        user,
        "Lanjutkan adegan",
        project_id
    )

    assert task.status == "completed"
    assert task.final_answer == "Jawaban dari Groq."
    assert captured["messages"][-1] == {
        "role": "user",
        "content": "Instruksi: Lanjutkan adegan\n\nRencana: {}"
    }
    assert captured["tools"]

from sqlalchemy import func, select

from app import models as m
from app.services.story import ServiceError, own_project


def _out(conversation, chapter_no=None):
    return {
        "id": conversation.id,
        "project_id": conversation.project_id,
        "title": conversation.title,
        "chapter_no": chapter_no,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at
    }


def _conversation(db, user_id, project_id, conversation_id):
    own_project(db, user_id, project_id)
    conversation = db.scalar(
        select(m.Conversation).where(
            m.Conversation.id == conversation_id,
            m.Conversation.project_id == project_id
        )
    )

    if not conversation:
        raise ServiceError("Percakapan tidak ditemukan")

    return conversation


def create_conversation(
    db,
    user_id,
    project_id,
    title=None,
    chapter_no=None
):
    own_project(db, user_id, project_id)

    chapter_id = None
    if chapter_no is not None:
        chapter = db.scalar(
            select(m.Chapter).where(
                m.Chapter.project_id == project_id,
                m.Chapter.number == chapter_no
            )
        )
        if not chapter:
            raise ServiceError(
                f"Bab {chapter_no} tidak ditemukan"
            )
        chapter_id = chapter.id

    conversation = m.Conversation(
        project_id=project_id,
        chapter_id=chapter_id,
        title=(title or "").strip() or "Percakapan baru"
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)

    return _out(conversation, chapter_no)


def list_conversations(db, user_id, project_id):
    own_project(db, user_id, project_id)
    rows = db.execute(
        select(m.Conversation, m.Chapter.number)
        .outerjoin(
            m.Chapter,
            m.Chapter.id == m.Conversation.chapter_id
        )
        .where(m.Conversation.project_id == project_id)
        .order_by(
            m.Conversation.updated_at.desc(),
            m.Conversation.created_at.desc()
        )
    ).all()

    return [
        _out(conversation, chapter_no)
        for conversation, chapter_no in rows
    ]


def get_conversation(db, user_id, project_id, conversation_id):
    conversation = _conversation(
        db,
        user_id,
        project_id,
        conversation_id
    )
    chapter_no = (
        db.scalar(
            select(m.Chapter.number).where(
                m.Chapter.id == conversation.chapter_id
            )
        )
        if conversation.chapter_id
        else None
    )
    messages = db.scalars(
        select(m.ConversationMessage)
        .where(
            m.ConversationMessage.conversation_id == conversation.id
        )
        .order_by(
            m.ConversationMessage.created_at,
            m.ConversationMessage.id
        )
    ).all()

    return {
        **_out(conversation, chapter_no),
        "messages": [
            {
                "id": message.id,
                "role": message.role,
                "content": message.content,
                "task_id": message.task_id,
                "created_at": message.created_at
            }
            for message in messages
        ]
    }


def add_message(
    db,
    user_id,
    project_id,
    conversation_id,
    role,
    content,
    task_id=None
):
    if role not in ("user", "assistant"):
        raise ServiceError("Role pesan tidak valid")
    if not content or not content.strip():
        raise ServiceError("Isi pesan tidak boleh kosong")
    if role == "user" and len(content) > 20000:
        raise ServiceError("Isi pesan melebihi batas 20000 karakter")

    conversation = _conversation(
        db,
        user_id,
        project_id,
        conversation_id
    )

    if task_id is not None:
        task = db.get(m.AITask, task_id)
        if (
            role != "assistant"
            or not task
            or task.project_id != project_id
            or task.user_id != user_id
        ):
            raise ServiceError("Task percakapan tidak valid")

    if role == "user" and conversation.title == "Percakapan baru":
        message_count = db.scalar(
            select(func.count())
            .select_from(m.ConversationMessage)
            .where(
                m.ConversationMessage.conversation_id == conversation.id
            )
        )
        if message_count == 0:
            conversation.title = content.strip()[:200]

    message = m.ConversationMessage(
        conversation_id=conversation.id,
        task_id=task_id,
        role=role,
        content=content
    )
    conversation.updated_at = m.utcnow()
    db.add(message)
    db.commit()
    db.refresh(message)

    return {
        "id": message.id,
        "role": message.role,
        "content": message.content,
        "task_id": message.task_id,
        "created_at": message.created_at
    }


def conversation_history(db, user_id, project_id, conversation_id):
    conversation = _conversation(
        db,
        user_id,
        project_id,
        conversation_id
    )
    messages = db.scalars(
        select(m.ConversationMessage)
        .where(
            m.ConversationMessage.conversation_id == conversation.id
        )
        .order_by(
            m.ConversationMessage.created_at.desc(),
            m.ConversationMessage.id.desc()
        )
        .limit(40)
    ).all()
    return [
        {"role": message.role, "content": message.content}
        for message in reversed(messages)
    ]

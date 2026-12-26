from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m, schemas as sc
from app.agent.orchestrator import run_agent
from app.database import get_db
from app.deps import current_user
from app.services import conversation as c


router = APIRouter(
    tags=["conversations"],
    responses=sc.STORY_ERROR_RESPONSES,
)


def _approval_out(approval, task_status):
    return {
        "id": approval.id,
        "proposal_id": approval.id,
        "task_id": approval.task_id,
        "task_status": task_status,
        "tool": approval.tool_name,
        "status": approval.status,
        "project_id": approval.project_id,
        "preview": approval.preview,
        "payload": approval.payload,
        "result": approval.result
    }


@router.post(
    "/projects/{pid}/conversations",
    status_code=201,
    response_model=sc.ConversationOut,
)
def create_conversation(
    pid: str,
    body: sc.ConversationCreateIn,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return c.create_conversation(
        db,
        user.id,
        pid,
        body.title,
        body.chapter_no
    )


@router.get(
    "/projects/{pid}/conversations",
    response_model=list[sc.ConversationOut],
)
def list_conversations(
    pid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return c.list_conversations(db, user.id, pid)


@router.get(
    "/projects/{pid}/conversations/{cid}",
    response_model=sc.ConversationDetailOut,
)
def get_conversation(
    pid: str,
    cid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return c.get_conversation(db, user.id, pid, cid)


@router.post(
    "/projects/{pid}/conversations/{cid}/messages",
    response_model=sc.ConversationTurnOut,
)
def send_message(
    pid: str,
    cid: str,
    body: sc.ConversationMessageIn,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    conversation = c.get_conversation(
        db,
        user.id,
        pid,
        cid
    )
    history = c.conversation_history(
        db,
        user.id,
        pid,
        cid
    )
    user_message = c.add_message(
        db,
        user.id,
        pid,
        cid,
        "user",
        body.content
    )

    task = run_agent(
        db,
        user,
        body.content,
        pid,
        conversation_history=history,
        chapter_no=conversation["chapter_no"]
    )
    assistant_message = c.add_message(
        db,
        user.id,
        pid,
        cid,
        "assistant",
        task.final_answer or "Plo belum menghasilkan balasan.",
        task_id=task.id
    )
    approvals = db.scalars(
        select(m.ApprovalRequest)
        .where(m.ApprovalRequest.task_id == task.id)
        .order_by(m.ApprovalRequest.created_at)
    ).all()

    return {
        "conversation_id": cid,
        "user_message": user_message,
        "assistant_message": assistant_message,
        "task_id": task.id,
        "task_status": task.status,
        "steps": task.steps,
        "approvals": [
            _approval_out(item, task.status)
            for item in approvals
        ]
    }

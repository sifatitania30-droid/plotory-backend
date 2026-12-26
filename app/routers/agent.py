
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy import select, desc
from sqlalchemy.orm import Session

from app import models as m, schemas as sc
from app.agent import engine
from app.agent.orchestrator import run_agent
from app.database import get_db
from app.deps import current_user
from app.services import story as s


router = APIRouter(
    tags=["agent"],
    responses=sc.STORY_ERROR_RESPONSES,
)


class AgentRunBody(sc.AgentRunIn):
    project_id: Optional[str] = None


def approval_out(a, db):
    task = db.get(m.AITask, a.task_id) if a.task_id else None
    return {
        "id": a.id,
        "proposal_id": a.id,
        "task_id": a.task_id,
        "task_status": task.status if task else None,
        "tool": a.tool_name,
        "status": a.status,
        "project_id": a.project_id,
        "preview": a.preview,
        "payload": a.payload,
        "result": a.result
    }


def task_out(db, t):
    aps = db.scalars(
        select(m.ApprovalRequest).where(
            m.ApprovalRequest.task_id == t.id
        )
    ).all()

    return {
        "id": t.id,
        "status": t.status,
        "instruction": t.instruction,
        "plan": t.plan,
        "steps": t.steps,
        "final_answer": t.final_answer,
        "approvals": [
            approval_out(a, db) for a in aps
        ]
    }


@router.post("/agent/run", response_model=sc.AgentTaskOut)
def run(
    body: AgentRunBody,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    task = run_agent(
        db,
        user,
        body.instruction,
        body.project_id
    )

    return task_out(db, task)


@router.get("/agent/tasks/{task_id}", response_model=sc.AgentTaskOut)
def get_task(
    task_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    t = db.get(m.AITask, task_id)

    if not t or t.user_id != user.id:
        raise s.ServiceError(
            "Tugas tidak ditemukan"
        )

    return task_out(db, t)


@router.get(
    "/projects/{pid}/agent/tasks",
    response_model=list[sc.AgentTaskOut],
)
def list_tasks(
    pid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    s.own_project(db, user.id, pid)

    q = (
        select(m.AITask)
        .where(m.AITask.project_id == pid)
        .order_by(desc(m.AITask.created_at))
        .limit(50)
    )

    return [
        task_out(db, t)
        for t in db.scalars(q)
    ]


@router.get("/approvals", response_model=list[sc.ApprovalOut])
def list_approvals(
    status: str = "pending",
    project_id: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    q = select(m.ApprovalRequest).where(
        m.ApprovalRequest.user_id == user.id,
        m.ApprovalRequest.status == status
    )

    if project_id:
        q = q.where(
            m.ApprovalRequest.project_id == project_id
        )

    rows = db.scalars(
        q.order_by(desc(m.ApprovalRequest.created_at))
    )

    return [
        approval_out(a, db)
        for a in rows
    ]


@router.post("/approvals/{aid}/approve", response_model=sc.ApprovalOut)
def approve(
    aid: str,
    body: Optional[sc.DecisionIn] = None,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    edited = body.edited_args if body else None

    return approval_out(
        engine.decide(
            db,
            user,
            aid,
            True,
            edited
        ),
        db
    )


@router.post("/approvals/{aid}/reject", response_model=sc.ApprovalOut)
def reject(
    aid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return approval_out(
        engine.decide(
            db,
            user,
            aid,
            False
        ),
        db
    )

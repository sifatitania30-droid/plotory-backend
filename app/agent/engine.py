
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app import models as m
from app.config import settings
from app.services import story as s
from app.agent.tools import REGISTRY, Tool, ToolContext


SAFE_ERRORS = (
    s.ServiceError,
    ValueError,
    KeyError,
    TypeError
)


def normalize(x):
    """
    Mengubah angka float bulat menjadi integer.
    Gemini terkadang mengirim angka 1.0,
    padahal parameter membutuhkan integer 1.
    """

    if isinstance(x, float) and x.is_integer():
        return int(x)

    if isinstance(x, dict):
        return {
            k: normalize(v)
            for k, v in x.items()
        }

    if isinstance(x, list):
        return [
            normalize(v)
            for v in x
        ]

    return x


def _missing(tool: Tool, args: dict):
    """
    Memeriksa parameter wajib yang belum dikirim.
    """

    return [
        k
        for k in tool.parameters.get('required', [])
        if k not in args
    ]


def _aware(dt):
    """
    Memastikan datetime memiliki timezone.
    """

    return (
        dt
        if dt.tzinfo
        else dt.replace(tzinfo=timezone.utc)
    )


def _update_task_status(db, task_id):
    if not task_id:
        return

    task = db.get(m.AITask, task_id)
    if not task:
        return

    approvals = db.scalars(
        select(m.ApprovalRequest).where(
            m.ApprovalRequest.task_id == task_id
        )
    ).all()
    if any(approval.status == "pending" for approval in approvals):
        task.status = "waiting_approval"
    elif any(
        approval.status in ("rejected", "expired")
        for approval in approvals
    ):
        task.status = "failed"
    else:
        task.status = "completed"


def create_approval(ctx, tool, args):

    preview = (
        tool.preview(ctx, args)
        if tool.preview
        else {
            'title': tool.name,
            'after': args
        }
    )

    req = m.ApprovalRequest(
        user_id=ctx.user_id,
        project_id=ctx.project_id,
        task_id=ctx.task_id,
        tool_name=tool.name,
        payload=args,
        preview=preview,
        status='pending'
    )

    ctx.db.add(req)
    ctx.db.commit()

    s.audit(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        'agent',
        'approval_requested',
        {
            'approval_id': req.id,
            'tool': tool.name
        }
    )

    return req

def run_tool(ctx, name, args):

    tool = REGISTRY.get(name)

    # Memeriksa apakah tool terdaftar
    if not tool:
        return {
            'status': 'error',
            'message': f'Tool {name} tidak ada'
        }

    args = normalize(args)

    # Memeriksa parameter wajib
    missing = _missing(tool, args)

    if missing:
        return {
            'status': 'error',
            'message': f'Argumen wajib belum ada: {missing}'
        }

    # Semua tool selain create_story_project
    # membutuhkan proyek aktif
    if name != 'create_story_project' and not ctx.project_id:
        return {
            'status': 'error',
            'message': 'Tool ini membutuhkan proyek aktif'
        }

    try:

        if name != 'create_story_project':
            s.own_project(
                ctx.db,
                ctx.user_id,
                ctx.project_id
            )

        # Jika membutuhkan approval,
        # jangan langsung jalankan handler
        if tool.requires_approval:

            req = create_approval(
                ctx,
                tool,
                args
            )

            return {
                'status': 'pending_approval',
                'approval_id': req.id,
                'message': (
                    'Aksi BELUM dijalankan. '
                    'Menunggu persetujuan penulis. '
                    'Jangan memanggil ulang tool ini.'
                )
            }

        # Jika tidak membutuhkan approval,
        # jalankan tool secara langsung
        data = tool.handler(
            ctx,
            args
        )

        s.audit(
            ctx.db,
            ctx.user_id,
            ctx.project_id,
            'agent',
            'tool:' + name,
            {
                'args': args
            }
        )

        return {
            'status': 'ok',
            'data': data
        }

    except SAFE_ERRORS as e:

        ctx.db.rollback()

        return {
            'status': 'error',
            'message': str(e)
        }

def decide(
    db,
    user,
    approval_id,
    approve,
    edited_args=None
):

    # Mengambil approval dan mengunci baris database
    # agar tidak diproses dua kali secara bersamaan
    req = db.get(
        m.ApprovalRequest,
        approval_id,
        with_for_update=True
    )

    if not req or req.user_id != user.id:
        raise s.ServiceError(
            'Permintaan persetujuan tidak ditemukan'
        )

    # Memastikan status masih pending
    if req.status != 'pending':
        raise s.ServiceError(
            f'Permintaan sudah berstatus {req.status}'
        )

    now = datetime.now(timezone.utc)

    # Memeriksa masa berlaku approval
    if (
        now - _aware(req.created_at)
        > timedelta(hours=settings.approval_ttl_hours)
    ):

        req.status = 'expired'
        req.decided_at = now
        _update_task_status(db, req.task_id)
        db.commit()

        raise s.ServiceError(
            'Permintaan kedaluwarsa, minta agent membuatnya ulang'
        )

    # Jika penulis menolak
    if not approve:

        req.status = 'rejected'
        req.decided_at = now
        _update_task_status(db, req.task_id)

        db.commit()

        s.audit(
            db,
            user.id,
            req.project_id,
            'user',
            'approval_rejected',
            {
                'approval_id': req.id,
                'tool': req.tool_name
            }
        )

        return req

    # Mengambil tool yang sebelumnya diminta AI
    tool = REGISTRY.get(req.tool_name)

    if not tool:
        raise s.ServiceError(
            'Tool tidak ditemukan'
        )

    # Menggunakan argumen hasil edit jika tersedia
    args = (
        normalize(edited_args)
        if edited_args is not None
        else req.payload
    )

    # Validasi kembali argumen
    missing = _missing(tool, args)

    if missing:
        raise s.ServiceError(
            f'Argumen wajib belum ada: {missing}'
        )

    # Membuat konteks untuk menjalankan tool
    ctx = ToolContext(
        db,
        user.id,
        req.project_id,
        req.task_id
    )

    # Menjalankan handler setelah disetujui
    try:

        if req.project_id:
            s.own_project(
                db,
                user.id,
                req.project_id
            )

        output = tool.handler(
            ctx,
            args
        )

    except SAFE_ERRORS as e:

        db.rollback()

        raise s.ServiceError(
            f'Gagal menjalankan aksi: {e}'
        )

    # Memperbarui status approval
    req.status = (
        'approved'
        if edited_args is None
        else 'approved_edited'
    )

    req.result = {
        'final_args': args,
        'output': output
    }

    req.decided_at = now
    _update_task_status(db, req.task_id)

    db.commit()

    # Mencatat aktivitas pengguna
    s.audit(
        db,
        user.id,
        req.project_id,
        'user',
        'approval_approved',
        {
            'approval_id': req.id,
            'tool': req.tool_name,
            'edited': edited_args is not None
        }
    )

    return req


import json

from sqlalchemy import select, func
from google.genai import types

from app import models as m
from app.config import settings
from app.services import story as s
from app.agent import llm
from app.agent.tools import REGISTRY, ToolContext
from app.agent.engine import run_tool


SYSTEM = (
    'Kamu adalah Plotory Agent, rekan pengembang cerita fiksi '
    'untuk penulis Indonesia. '

    'Aturan: '

    '(1) Ambil konteks dengan get_story_context sebelum '
    'menganalisis atau mengusulkan. '

    '(2) Kerjakan tugas bertahap sesuai rencana dan gunakan tool, '
    'jangan menebak isi cerita. '

    '(3) Tool yang mengubah data tidak langsung dijalankan: '
    'hasilnya pending_approval. Jangan memanggilnya ulang; '
    'jelaskan bahwa usulan menunggu persetujuan penulis. '

    '(4) Jangan membuat temuan tanpa bukti bab. '

    '(5) Jawab ringkas dalam Bahasa Indonesia: sebutkan tool '
    'yang dipakai dan apa yang menunggu persetujuan.'
)

def tool_declarations():

    decls = []

    for t in REGISTRY.values():

        has_args = bool(
            t.parameters['properties']
        )

        decls.append(
            types.FunctionDeclaration(
                name=t.name,
                description=t.description,
                parameters_json_schema=(
                    t.parameters
                    if has_args
                    else None
                )
            )
        )

    return [
        types.Tool(
            function_declarations=decls
        )
    ]

def make_plan(instruction: str) -> dict:

    shape = {
        'goal': '...',
        'steps': [
            {
                'step': 1,
                'action': '...',
                'tool': 'nama_tool atau null',
                'needs_approval': False
            }
        ]
    }

    prompt = (
        'Instruksi penulis: '
        + instruction
        + '\nTool tersedia: '
        + ','.join(REGISTRY)
        + '\nBuat rencana kerja maksimal 6 langkah. '
        + 'Balas JSON: '
        + json.dumps(shape)
    )

    return llm.generate_json(
        'Kamu adalah perencana tugas untuk agent penulisan cerita.',
        prompt
    )

def run_agent(
    db,
    user,
    instruction: str,
    project_id=None
):

    # Memastikan proyek benar-benar milik pengguna
    if project_id:
        s.own_project(
            db,
            user.id,
            project_id
        )

    # Membuat task baru
    task = m.AITask(
        user_id=user.id,
        project_id=project_id,
        instruction=instruction,
        status='running',
        steps=[]
    )

    db.add(task)
    db.commit()
    db.refresh(task)

    # Membuat konteks tool
    ctx = ToolContext(
        db,
        user.id,
        project_id,
        task.id
    )

    steps = []

    try:

        # 1. Membuat rencana kerja
        task.plan = make_plan(instruction)
        db.commit()

        first = (
            'Instruksi: '
            + instruction
            + '\n\nRencana: '
            + json.dumps(
                task.plan,
                ensure_ascii=False
            )
        )

        contents = [
            types.Content(
                role='user',
                parts=[
                    types.Part.from_text(
                        text=first
                    )
                ]
            )
        ]

        # 2. Konfigurasi Gemini
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM,
            tools=tool_declarations(),
            temperature=0.4,
            automatic_function_calling=(
                types.AutomaticFunctionCallingConfig(
                    disable=True
                )
            )
        )

        answer = ''

        # 3. Loop pemanggilan tool
        for _ in range(settings.agent_max_steps):

            resp = llm.client().models.generate_content(
                model=settings.gemini_model,
                contents=contents,
                config=config
            )

            calls = resp.function_calls or []

            # Jika Gemini tidak meminta tool lagi
            if not calls:
                answer = resp.text or ''
                break

            # Menambahkan respons model secara utuh
            # ke riwayat percakapan
            contents.append(
                resp.candidates[0].content
            )

            parts = []

            # 4. Menjalankan setiap tool yang diminta
            for call in calls:

                args = dict(
                    call.args or {}
                )

                result = run_tool(
                    ctx,
                    call.name,
                    args
                )

                # Mencatat langkah agent
                steps.append({
                    'tool': call.name,
                    'args': args,
                    'status': result['status'],
                    'approval_id': result.get(
                        'approval_id'
                    )
                })

                # Mengirim hasil tool kembali ke Gemini
                parts.append(
                    types.Part.from_function_response(
                        name=call.name,
                        response=result
                    )
                )

            contents.append(
                types.Content(
                    role='user',
                    parts=parts
                )
            )

            # Menyimpan riwayat langkah
            task.steps = list(steps)
            db.commit()

        else:

            answer = (
                'Agent berhenti karena batas langkah tercapai.'
            )

        # 5. Menghitung approval yang masih pending
        pending = db.scalar(
            select(func.count())
            .select_from(m.ApprovalRequest)
            .where(
                m.ApprovalRequest.task_id == task.id,
                m.ApprovalRequest.status == 'pending'
            )
        )

        # 6. Menentukan status akhir task
        task.status = (
            'waiting_approval'
            if pending
            else 'completed'
        )

        task.final_answer = answer

    except Exception as e:

        db.rollback()

        task.status = 'failed'
        task.final_answer = f'Agent gagal: {e}'

    # Menyimpan seluruh langkah dan hasil akhir
    task.steps = list(steps)

    db.commit()

    # Mencatat penyelesaian task
    s.audit(
        db,
        user.id,
        project_id,
        'agent',
        'task_finished',
        {
            'task_id': task.id,
            'status': task.status
        }
    )

    return task

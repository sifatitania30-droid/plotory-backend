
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

    '(1) Pilih tool sesuai permintaan dan gunakan konteks sesempit '
    'mungkin. Saran plot memakai generate_plot_outline; saran karakter '
    'memakai suggest_character_development; saran lokasi memakai '
    'suggest_location_development; kontinuitas memakai '
    'analyze_story_continuity; analisis bab memakai analyze_chapter; '
    'ringkasan memakai summarize_story. '

    '(2) Jangan mengambil semua isi bab untuk saran plot, karakter, '
    'atau lokasi. Gunakan get_chapter_content hanya untuk nomor bab '
    'yang diminta. Ringkas seluruh cerita hanya jika diminta secara '
    'eksplisit dan kirim nomor bab yang relevan ke summarize_story. '
    'Jika rentang atau nomor bab belum jelas, gunakan metadata bab dari '
    'get_story_context; jangan mengambil isi bab untuk memilih nomor. '
    'Untuk saran karakter atau lokasi tanpa target tertentu, gunakan '
    'tool saran tanpa ID agar backend menyediakan konteks terbatas. '

    '(3) Kerjakan tugas bertahap sesuai rencana dan gunakan tool, '
    'jangan menebak isi cerita. '

    '(4) Untuk mengubah relasi, gunakan '
    'update_character_relationship; untuk menghapus gunakan '
    'delete_character_relationship. Baca get_story_context untuk '
    'menemukan relationship_id dan jangan menebak ID. Penghapusan '
    'relasi selalu menunggu persetujuan penulis. '

    '(5) Tool yang mengubah data tidak langsung dijalankan: '
    'hasilnya pending_approval. Jangan memanggilnya ulang; '
    'jelaskan bahwa usulan menunggu persetujuan penulis. '

    '(6) Untuk kontinuitas, tampilkan temuan sebagai terverifikasi '
    'hanya jika verified bernilai true. Jangan menyajikan temuan '
    'yang gagal validasi kutipan sebagai fakta. '

    '(7) Jawab ringkas dalam Bahasa Indonesia: sebutkan tool '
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
    project_id=None,
    conversation_history=None,
    chapter_no=None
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

        if chapter_no is not None:
            first += (
                '\n\nPercakapan ini dikaitkan dengan Bab '
                + str(chapter_no)
                + '. Gunakan bab tersebut sebagai konteks '
                'jika instruksi membutuhkannya.'
            )

        history = []
        remaining_chars = 24000
        for message in reversed((conversation_history or [])[-40:]):
            content = message["content"]
            if remaining_chars <= 0:
                break
            if len(content) > remaining_chars:
                content = content[-remaining_chars:]
            history.append({
                "role": message["role"],
                "content": content
            })
            remaining_chars -= len(content)
        history.reverse()

        groq_messages = [
            {"role": "system", "content": SYSTEM}
        ]
        groq_messages.extend(history)

        contents = [
            types.Content(
                role=(
                    'model'
                    if message['role'] == 'assistant'
                    else 'user'
                ),
                parts=[
                    types.Part.from_text(
                        text=message['content']
                    )
                ]
            )
            for message in history
        ]
        contents.append(
            types.Content(
                role='user',
                parts=[
                    types.Part.from_text(
                        text=first
                    )
                ]
            )
        )
        groq_messages.append({
            "role": "user",
            "content": first
        })
        groq_tools = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters
                }
            }
            for tool in REGISTRY.values()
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
        use_groq = False
        gemini_tool_call_id = 0

        # 3. Loop pemanggilan tool
        for _ in range(settings.agent_max_steps):

            if use_groq:
                groq_response = llm.generate_agent_with_groq(
                    groq_messages,
                    groq_tools
                )
                calls = groq_response["function_calls"]
                answer = groq_response["text"]
            else:
                try:
                    resp = llm.client().models.generate_content(
                        model=settings.gemini_model,
                        contents=contents,
                        config=config
                    )
                except Exception as gemini_error:
                    if not llm._should_fallback(gemini_error):
                        raise

                    print(
                        "Gemini mengalami gangguan sementara. "
                        "Mencoba Groq sebagai fallback."
                    )
                    use_groq = True
                    groq_response = llm.generate_agent_with_groq(
                        groq_messages,
                        groq_tools
                    )
                    calls = groq_response["function_calls"]
                    answer = groq_response["text"]
                else:
                    calls = [
                        {
                            "name": call.name,
                            "args": dict(call.args or {}),
                            "id": None
                        }
                        for call in (resp.function_calls or [])
                    ]
                    answer = resp.text or ''

            # Jika Gemini tidak meminta tool lagi
            if not calls:
                break

            if use_groq:
                groq_messages.append(groq_response["message"])
            else:
                contents.append(
                    resp.candidates[0].content
                )
                gemini_tool_calls = []
                for call in calls:
                    gemini_tool_call_id += 1
                    call["id"] = f"gemini_tool_{gemini_tool_call_id}"
                    gemini_tool_calls.append({
                        "id": call["id"],
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": json.dumps(
                                call["args"],
                                ensure_ascii=False
                            )
                        }
                    })
                groq_messages.append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": gemini_tool_calls
                })

            parts = []

            # 4. Menjalankan setiap tool yang diminta
            for call in calls:
                args = call["args"]

                result = run_tool(
                    ctx,
                    call["name"],
                    args
                )

                # Mencatat langkah agent
                step = {
                    'tool': call["name"],
                    'args': args,
                    'status': result['status'],
                    'approval_id': result.get(
                        'approval_id'
                    )
                }
                if step['approval_id']:
                    step['proposal_id'] = step['approval_id']

                data = result.get('data')
                if isinstance(data, dict) and 'metadata' in data:
                    step['metadata'] = data['metadata']
                if (
                    call["name"] == 'generate_chapter_draft'
                    and result['status'] == 'ok'
                ):
                    step['draft_result'] = data

                steps.append(step)

                # Mengirim hasil tool kembali ke Gemini
                if use_groq:
                    groq_messages.append({
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": json.dumps(
                            result,
                            ensure_ascii=False
                        )
                    })
                else:
                    parts.append(
                        types.Part.from_function_response(
                            name=call["name"],
                            response=result
                        )
                    )

            if not use_groq:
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

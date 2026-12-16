import json
from dataclasses import dataclass
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.services import story as s
from app.agent import llm


@dataclass
class ToolContext:
    db: Session
    user_id: str
    project_id: Optional[str] = None
    task_id: Optional[str] = None


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    handler: Callable
    requires_approval: bool = False
    preview: Optional[Callable] = None


REGISTRY: dict = {}

STR, INT = {'type': 'string'}, {'type': 'integer'}


def arr(item):
    return {
        'type': 'array',
        'items': item
    }


def obj(props, required=()):
    out = {
        'type': 'object',
        'properties': props
    }

    if required:
        out['required'] = list(required)

    return out


def tool(
    name,
    description,
    properties=None,
    required=(),
    approval=False,
    preview=None
):
    def deco(fn):
        REGISTRY[name] = Tool(
            name,
            description,
            obj(properties or {}, required),
            fn,
            approval,
            preview
        )
        return fn

    return deco
# ---------- skema objek yang dipakai berulang ----------

CHAR_PROPS = {
    'name': STR,
    'age': INT,
    'background': STR,
    'personality': STR,
    'goal': STR,
    'strengths': STR,
    'weaknesses': STR,
    'secret': STR,
    'arc': STR
}


STRUCTURE = obj({
    'stages': arr(obj({
        'name': STR,
        'summary': STR
    })),

    'conflicts': arr(obj({
        'type': STR,
        'between': STR,
        'description': STR
    })),

    'twists': arr(obj({
        'idea': STR,
        'setup_chapter': INT,
        'reveal_chapter': INT
    })),

    'branches': arr(obj({
        'ending': STR,
        'condition': STR
    }))
})


EVENTS = arr(obj({
    'title': STR,
    'description': STR,
    'chapter_no': INT,
    'story_time': STR
}))


FINDINGS = arr(obj({
    'type': STR,
    'severity': STR,
    'chapters': arr(INT),
    'evidence': STR,
    'suggestion': STR
}))


CONCEPT = obj({
    'premise': STR,
    'genre': STR,
    'themes': arr(STR),
    'main_conflict': STR,
    'directions': arr(obj({
        'title': STR,
        'summary': STR
    }))
})


# ---------- helper prompt ----------

def dump(x):
    return json.dumps(x, ensure_ascii=False)


def prompt_of(**sections):
    return '\n\n'.join(
        f'## {k}\n{v}'
        for k, v in sections.items()
    )


SYS_PLOT = (
    'Kamu adalah Plot Architect untuk penulis fiksi '
    'berbahasa Indonesia. Balas hanya JSON valid.'
)


SYS_CONT = (
    'Kamu adalah Story Continuity Checker. '
    'Bandingkan isi bab dengan profil karakter, bible, '
    'lokasi, dan alur. Laporkan hanya temuan yang punya '
    'bukti konkret dari teks bab. Jangan mengarang. '
    'Respons WAJIB berupa satu JSON object, bukan JSON array. '
    'Gunakan tepat dua properti utama: summary dan findings. '
    'summary harus berupa string. '
    'findings harus berupa array berisi JSON object. '
    'Setiap temuan harus memiliki type, severity, chapters, '
    'evidence, dan suggestion. '
    'Jika tidak ada temuan, gunakan findings berupa array kosong. '
    'Jangan menambahkan markdown atau teks di luar JSON.'
)


SYS_DRAFT = (
    'Kamu adalah Chapter Writing Agent. '
    'Tulis dalam Bahasa Indonesia, konsisten dengan '
    'karakter dan alur. Hasilmu hanya usulan draf '
    'yang akan ditinjau penulis.'
)


PLOT_SHAPE = {
    'structure': {
        'stages': [
            {
                'name': 'Pembukaan',
                'summary': '...'
            }
        ],
        'conflicts': [
            {
                'type': '...',
                'between': '...',
                'description': '...'
            }
        ],
        'twists': [
            {
                'idea': '...',
                'setup_chapter': 1,
                'reveal_chapter': 4
            }
        ],
        'branches': [
            {
                'ending': '...',
                'condition': '...'
            }
        ]
    },
    'events': [
        {
            'title': '...',
            'description': '...',
            'chapter_no': 1,
            'story_time': '...'
        }
    ]
}


CONT_SHAPE = {
    'summary': '...',
    'findings': [
        {
            'type': 'character|timeline|location|plot',
            'severity': 'low|medium|high',
            'chapters': [1, 4],
            'evidence': 'uraian bukti dari teks bab',
            'suggestion': '...'
        }
    ]
}
# ---------- preview untuk layar persetujuan ----------

def preview_chapter(ctx, a):
    cur = s.get_chapters(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        [a['number']]
    )

    return {
        'title': 'Bab {}: {}'.format(
            a['number'],
            a.get('title', '')
        ),
        'before': cur[0]['content'] if cur else '',
        'after': a['content'],
        'source': a.get('note', '')
    }


def preview_character(ctx, a):
    chars = s.get_story_context(
        ctx.db,
        ctx.user_id,
        ctx.project_id
    )['characters']

    cur = next(
        (
            c for c in chars
            if c['id'] == a['character_id']
        ),
        None
    )

    if not cur:
        raise s.ServiceError(
            'Karakter tidak ditemukan'
        )

    return {
        'title': 'Ubah karakter ' + cur['name'],
        'before': {
            k: cur.get(k)
            for k in a['changes']
        },
        'after': a['changes']
    }


def preview_delete(ctx, a):
    cur = s.get_chapters(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        [a['number']]
    )

    if not cur:
        raise s.ServiceError(
            'Bab {} tidak ditemukan'.format(a['number'])
        )

    return {
        'title': 'Hapus Bab {}'.format(a['number']),
        'before': cur[0]['content'],
        'after': None
    }
# ================= TOOL =================

@tool(
    'create_story_project',
    'Membuat proyek cerita baru.',
    {
        'title': STR,
        'genre': STR,
        'theme': STR,
        'target_reader': STR,
        'format': {
            'type': 'string',
            'enum': ['cerpen', 'novel', 'berseri']
        }
    },
    ['title'],
    approval=True
)
def create_story_project(ctx, a):
    keys = (
        'title',
        'genre',
        'theme',
        'target_reader',
        'format'
    )

    return s.create_project(
        ctx.db,
        ctx.user_id,
        **{
            k: a[k]
            for k in keys
            if k in a
        }
    )


@tool(
    'get_story_context',
    'Mengambil konteks cerita: proyek, bible, karakter, '
    'relasi, lokasi, alur, event, daftar bab.'
)
def get_story_context(ctx, a):
    return s.get_story_context(
        ctx.db,
        ctx.user_id,
        ctx.project_id
    )


@tool(
    'save_story_concept',
    'Menyimpan Story Concept (premis, tema, konflik utama, '
    'arah cerita) yang dipilih penulis.',
    {'concept': CONCEPT},
    ['concept'],
    approval=True
)
def save_story_concept(ctx, a):
    return s.save_story_concept(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a['concept']
    )


@tool(
    'save_story_bible',
    'Menyimpan informasi dunia dan aturan cerita.',
    {
        'world': STR,
        'rules': STR,
        'notes': STR
    },
    approval=True
)
def save_story_bible(ctx, a):
    return s.save_story_bible(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a.get('world', ''),
        a.get('rules', ''),
        a.get('notes', '')
    )


@tool(
    'create_character',
    'Membuat profil karakter baru.',
    CHAR_PROPS,
    ['name'],
    approval=True
)
def create_character(ctx, a):
    return s.create_character(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a
    )


@tool(
    'update_character',
    'Mengubah profil karakter yang sudah ada.',
    {
        'character_id': STR,
        'changes': obj(CHAR_PROPS)
    },
    ['character_id', 'changes'],
    approval=True,
    preview=preview_character
)
def update_character(ctx, a):
    return s.update_character(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a['character_id'],
        a['changes']
    )
@tool(
    'generate_plot_outline',
    'Membuat DRAF rancangan alur (tahap, konflik, '
    'plot twist, cabang ending, event). Tidak disimpan.',
    {'premise': STR}
)
def generate_plot_outline(ctx, a):
    context = s.get_story_context(
        ctx.db,
        ctx.user_id,
        ctx.project_id
    )

    prompt = prompt_of(
        KONTEKS=dump(context),
        PREMIS=a.get('premise') or 'gunakan concept pada proyek',
        FORMAT_JSON=dump(PLOT_SHAPE)
    )

    return llm.generate_json(
        SYS_PLOT,
        prompt
    )


@tool(
    'save_plot_outline',
    'Menyimpan rancangan alur dan daftar event ke proyek.',
    {
        'structure': STRUCTURE,
        'events': EVENTS
    },
    ['structure', 'events'],
    approval=True
)
def save_plot_outline(ctx, a):
    return s.save_plot_outline(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a['structure'],
        a['events']
    )


@tool(
    'get_chapter_content',
    'Mengambil isi bab. Kosongkan numbers untuk semua bab.',
    {'numbers': arr(INT)}
)
def get_chapter_content(ctx, a):
    return {
        'chapters': s.get_chapters(
            ctx.db,
            ctx.user_id,
            ctx.project_id,
            a.get('numbers')
        )
    }


@tool(
    'analyze_story_continuity',
    'Memeriksa konsistensi karakter, waktu, lokasi, dan alur '
    'pada rentang bab.',
    {
        'chapter_from': INT,
        'chapter_to': INT
    },
    ['chapter_from', 'chapter_to']
)
def analyze_story_continuity(ctx, a):
    first = int(a['chapter_from'])
    last = int(a['chapter_to'])

    if first > last:
        raise s.ServiceError(
            'chapter_from tidak boleh lebih besar dari chapter_to'
        )

    chapters = [
        c for c in s.get_chapters(
            ctx.db,
            ctx.user_id,
            ctx.project_id
        )
        if first <= c['number'] <= last
    ]

    if not chapters:
        raise s.ServiceError(
            'Tidak ada bab pada rentang tersebut'
        )

    context = s.get_story_context(
        ctx.db,
        ctx.user_id,
        ctx.project_id
    )

    prompt = prompt_of(
        KONTEKS=dump(context),
        BAB=dump(chapters),
        FORMAT_JSON=dump(CONT_SHAPE)
    )

    result = llm.generate_json(
        SYS_CONT,
        prompt,
        temperature=0.1
    )

    # Pastikan hasil AI berupa dictionary
    if isinstance(result, list):
        if len(result) == 1 and isinstance(result[0], dict):
            result = result[0]
        else:
            raise ValueError(
                'Format hasil analisis AI tidak sesuai: '
                'diharapkan JSON object, tetapi menerima list.'
            )

    if not isinstance(result, dict):
        raise ValueError(
            'Format hasil analisis AI harus berupa JSON object.'
        )

    # Pastikan findings berupa list
    findings = result.get('findings', [])

    if not isinstance(findings, list):
        raise ValueError(
            'Format findings harus berupa JSON array.'
        )

    # Ambil hanya temuan berbentuk object dengan bukti
    result['findings'] = [
        f for f in findings
        if isinstance(f, dict)
        and f.get('evidence')
        and f.get('chapters')
    ]

    result['range'] = [first, last]

    return result
@tool(
    'save_continuity_report',
    'Menyimpan laporan konsistensi ke proyek.',
    {
        'chapter_from': INT,
        'chapter_to': INT,
        'summary': STR,
        'findings': FINDINGS
    },
    [
        'chapter_from',
        'chapter_to',
        'summary',
        'findings'
    ],
    approval=True
)
def save_continuity_report(ctx, a):
    return s.save_continuity_report(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        int(a['chapter_from']),
        int(a['chapter_to']),
        a['summary'],
        a['findings']
    )


@tool(
    'generate_chapter_draft',
    'Membuat DRAF bab atau mengembangkan bagian tertentu. '
    'Tidak disimpan.',
    {
        'number': INT,
        'instruction': STR,
        'selection': STR
    },
    ['number', 'instruction']
)
def generate_chapter_draft(ctx, a):
    n = int(a['number'])

    context = s.get_story_context(
        ctx.db,
        ctx.user_id,
        ctx.project_id
    )

    prev = (
        s.get_chapters(
            ctx.db,
            ctx.user_id,
            ctx.project_id,
            [n - 1]
        )
        if n > 1 else []
    )

    cur = s.get_chapters(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        [n]
    )

    prompt = prompt_of(
        KONTEKS=dump(context),
        BAB_SEBELUMNYA=(
            prev[0]['content']
            if prev else '(tidak ada)'
        ),
        BAB_SAAT_INI=(
            cur[0]['content']
            if cur else '(belum ada)'
        ),
        BAGIAN_YANG_DIKEMBANGKAN=(
            a.get('selection') or '(seluruh bab)'
        ),
        INSTRUKSI=a['instruction']
    )

    return {
        'number': n,
        'draft': llm.generate_text(
            SYS_DRAFT,
            prompt
        )
    }


@tool(
    'save_chapter_revision',
    'Menyimpan bab baru atau revisi bab sebagai versi baru.',
    {
        'number': INT,
        'title': STR,
        'content': STR,
        'note': STR
    },
    ['number', 'content'],
    approval=True,
    preview=preview_chapter
)
def save_chapter_revision(ctx, a):
    return s.save_chapter(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        int(a['number']),
        a.get('title', ''),
        a['content'],
        source='ai',
        note=a.get('note', '')
    )


@tool(
    'compare_chapter_versions',
    'Membandingkan dua versi sebuah bab (diff).',
    {
        'number': INT,
        'version_a': INT,
        'version_b': INT
    },
    [
        'number',
        'version_a',
        'version_b'
    ]
)
def compare_chapter_versions(ctx, a):
    return s.compare_chapter_versions(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        int(a['number']),
        int(a['version_a']),
        int(a['version_b'])
    )


@tool(
    'delete_chapter',
    'Menghapus sebuah bab beserta riwayat versinya.',
    {'number': INT},
    ['number'],
    approval=True,
    preview=preview_delete
)
def delete_chapter(ctx, a):
    return s.delete_chapter(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        int(a['number'])
    )


@tool(
    'request_approval',
    'Meminta penulis memilih atau mengonfirmasi sesuatu '
    '(checkpoint) sebelum agent melanjutkan.',
    {
        'title': STR,
        'summary': STR
    },
    ['title', 'summary'],
    approval=True,
    preview=lambda ctx, a: {
        'title': a['title'],
        'after': a['summary']
    }
)
def request_approval(ctx, a):
    return {
        'acknowledged': True
    }


@tool(
    'export_story',
    'Menulis seluruh naskah ke berkas Markdown di server.'
)
def export_story(ctx, a):
    return s.export_story(
        ctx.db,
        ctx.user_id,
        ctx.project_id
    )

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

STR, INT, BOOL = (
    {'type': 'string'},
    {'type': 'integer'},
    {'type': 'boolean'}
)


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
    'chapter': INT,
    'quote': STR,
    'chapters': arr(INT),
    'evidence': STR,
    'suggestion': STR,
    'verified': BOOL,
    'verification_error': STR,
    'actual_source_chapters': arr(INT)
}, [
    'type',
    'severity',
    'chapter',
    'quote',
    'evidence',
    'suggestion'
]))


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


def chapter_metadata(chapters):
    return [
        {
            "number": chapter["number"],
            "title": chapter["title"],
            "version_no": chapter["version_no"],
            "words": len(chapter["content"].split())
        }
        for chapter in chapters
    ]


def requested_chapters(ctx, numbers):
    if not isinstance(numbers, list) or not numbers:
        raise s.ServiceError(
            "Sebutkan setidaknya satu nomor bab"
        )

    normalized = list(dict.fromkeys(int(number) for number in numbers))
    if any(number < 1 for number in normalized):
        raise s.ServiceError("Nomor bab minimal 1")

    chapters = s.get_chapters(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        normalized
    )
    found = {chapter["number"] for chapter in chapters}
    missing = [number for number in normalized if number not in found]

    if missing:
        raise s.ServiceError(
            "Bab tidak ditemukan: {}".format(
                ", ".join(str(number) for number in missing)
            )
        )

    return chapters


def validate_continuity_findings(findings, chapters):
    content_by_number = {
        chapter["number"]: chapter["content"]
        for chapter in chapters
    }
    validated = []

    for finding in findings:
        if not isinstance(finding, dict):
            continue

        chapter_no = finding.get("chapter")
        if isinstance(chapter_no, float) and chapter_no.is_integer():
            chapter_no = int(chapter_no)
        if isinstance(chapter_no, bool) or not isinstance(chapter_no, int):
            chapter_no = None

        quote = finding.get("quote")
        quote = quote.strip() if isinstance(quote, str) else ""
        matching_chapters = (
            [
                number
                for number, content in content_by_number.items()
                if quote and quote in content
            ]
            if quote else []
        )
        verified = (
            chapter_no in matching_chapters
            if chapter_no is not None
            else False
        )

        item = {
            key: finding.get(key, "")
            for key in ("type", "severity", "evidence", "suggestion")
        }
        item.update({
            "chapter": chapter_no,
            "quote": quote,
            "chapters": matching_chapters,
            "verified": verified
        })

        if not verified:
            if not quote:
                reason = "AI tidak memberikan kutipan"
            elif not matching_chapters:
                reason = "Kutipan tidak ditemukan persis pada bab yang dianalisis"
            elif chapter_no is None:
                reason = "Nomor bab sumber tidak valid"
            else:
                reason = "Nomor bab tidak sesuai dengan sumber kutipan"

            item["verification_error"] = reason
            if matching_chapters:
                item["actual_source_chapters"] = matching_chapters

        validated.append(item)

    return validated


def prompt_of(**sections):
    return '\n\n'.join(
        f'## {k}\n{v}'
        for k, v in sections.items()
    )


SYS_PLOT = (
    'Kamu adalah Plot Architect untuk penulis fiksi '
    'berbahasa Indonesia. Balas hanya JSON valid.'
)

SYS_ADVICE = (
    'Kamu adalah konsultan cerita berbahasa Indonesia. '
    'Berikan saran spesifik berdasarkan konteks yang diberikan. '
    'Jangan mengarang detail yang tidak ada di konteks.'
)


SYS_CONT = (
    'Kamu adalah Story Continuity Checker. '
    'Gunakan hanya isi bab yang diberikan. Untuk setiap temuan, '
    'wajib sertakan nomor chapter dan kutipan verbatim yang '
    'mendukungnya. Jangan menulis ulang atau memperbaiki kutipan. '
    'Laporkan hanya temuan yang punya bukti konkret dari teks bab. '
    'Jangan mengarang. '
    'Respons WAJIB berupa satu JSON object, bukan JSON array. '
    'Gunakan tepat dua properti utama: summary dan findings. '
    'summary harus berupa string. '
    'findings harus berupa array berisi JSON object. '
    'Setiap temuan harus memiliki type, severity, chapter, quote, '
    'evidence, dan suggestion. '
    'Jika tidak ada temuan, gunakan findings berupa array kosong. '
    'Jangan menambahkan markdown atau teks di luar JSON.'
)

SYS_CHAPTER_ANALYSIS = (
    'Kamu adalah editor cerita berbahasa Indonesia. Analisis hanya '
    'isi bab yang diberikan sesuai instruksi. Jangan mengarang '
    'detail di luar teks dan jangan meminta isi bab lain.'
)

SYS_SUMMARY = (
    'Kamu adalah peringkas cerita berbahasa Indonesia. Ringkas hanya '
    'isi bab yang diberikan. Pertahankan fakta dan urutan cerita; '
    'jangan menambahkan detail yang tidak ada dalam teks.'
)


SYS_DRAFT = (
    'Kamu adalah Chapter Writing Agent. '
    'Tulis dalam Bahasa Indonesia, konsisten dengan '
    'karakter dan alur. Hasilkan prosa cerita yang langsung '
    'bisa ditempel ke naskah. Jangan memberi ringkasan, analisis, '
    'judul, pengantar, penjelasan, atau komentar di luar prosa. '
    'Untuk operasi append, lanjutkan adegan tepat dari akhir bab. '
    'Untuk operasi replace, tulis prosa pengganti hanya untuk '
    'teks yang dipilih.'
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
            'chapter': 1,
            'quote': 'Kutipan persis yang ditemukan dalam isi bab 1',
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


def preview_relationship(ctx, a):
    relationship = s.get_relationship(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a["relationship_id"]
    )
    changes = a["changes"]
    return {
        "title": "Ubah relasi karakter",
        "before": {
            key: relationship[key]
            for key in changes
        },
        "after": changes
    }


def preview_relationship_delete(ctx, a):
    relationship = s.get_relationship(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a["relationship_id"]
    )
    return {
        "title": "Hapus relasi karakter",
        "before": relationship,
        "after": None
    }


def preview_project(ctx, a):
    project = s.get_story_context(
        ctx.db,
        ctx.user_id,
        ctx.project_id
    )['project']

    changes = {
        k: v
        for k, v in a.items()
        if k in ('title', 'genre', 'theme', 'target_reader')
    }

    return {
        'title': 'Ubah informasi proyek',
        'before': {
            k: project.get(k)
            for k in changes
        },
        'after': changes
    }


def preview_rollback(ctx, a):
    current = s.get_chapters(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        [a['number']]
    )
    target = s.get_chapter_version(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        int(a['number']),
        int(a['version'])
    )

    return {
        'title': 'Rollback Bab {} ke versi {}'.format(
            a['number'],
            a['version']
        ),
        'before': current[0]['content'] if current else '',
        'after': target['content'],
        'source': 'ai'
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
    'update_story_project',
    'Memperbarui judul, genre, tema, target pembaca, atau status selesai proyek.',
    {
        'title': STR,
        'genre': STR,
        'theme': STR,
        'target_reader': STR,
        'is_completed': BOOL
    },
    approval=True,
    preview=preview_project
)
def update_story_project(ctx, a):
    return s.update_project(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        **a
    )


@tool(
    'get_story_context',
    'Mengambil ringkasan konteks seluruh proyek tanpa isi bab lengkap. '
    'Gunakan hanya jika tugas memang membutuhkan gambaran proyek luas.'
)
def get_story_context(ctx, a):
    context = s.get_story_context(
        ctx.db,
        ctx.user_id,
        ctx.project_id
    )
    context["metadata"] = {
        "used_chapters": [],
        "chapter_summaries": context["chapters"]
    }
    return context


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
    'update_character_relationship',
    'Mengubah pasangan karakter, jenis, atau deskripsi relasi. '
    'Perubahan menunggu persetujuan penulis.',
    {
        'relationship_id': STR,
        'changes': obj({
            'char_a_id': STR,
            'char_b_id': STR,
            'relation_type': STR,
            'description': STR
        })
    },
    ['relationship_id', 'changes'],
    approval=True,
    preview=preview_relationship
)
def update_character_relationship(ctx, a):
    return s.update_relationship(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a['relationship_id'],
        a['changes']
    )


@tool(
    'delete_character_relationship',
    'Menghapus relasi karakter setelah penulis menyetujui proposal.',
    {'relationship_id': STR},
    ['relationship_id'],
    approval=True,
    preview=preview_relationship_delete
)
def delete_character_relationship(ctx, a):
    return s.delete_relationship(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a['relationship_id']
    )


@tool(
    'suggest_character_development',
    'Memberi saran karakter memakai profil, relasi, event, dan plot '
    'relevan; character_id opsional untuk memilih karakter tertentu. '
    'Tidak membaca isi bab.',
    {
        'character_id': STR,
        'instruction': STR
    },
    ['instruction']
)
def suggest_character_development(ctx, a):
    context = s.get_character_suggestion_context(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a.get("character_id")
    )
    suggestion = llm.generate_text(
        SYS_ADVICE,
        prompt_of(
            KONTEKS=dump(context),
            INSTRUKSI=a["instruction"]
        )
    )
    return {
        "suggestion": suggestion,
        "metadata": {
            "used_chapters": [],
            "context_sources": [
                "character",
                "relationships",
                "plot_outline",
                "related_events"
            ]
        }
    }


@tool(
    'create_location',
    'Mengusulkan lokasi baru ke proyek; perubahan menunggu persetujuan.',
    {
        'name': STR,
        'description': STR
    },
    ['name'],
    approval=True
)
def create_location(ctx, a):
    return s.create_location(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a["name"],
        a.get("description", "")
    )


@tool(
    'suggest_location_development',
    'Memberi saran lokasi memakai deskripsi, plot, dan event relevan; '
    'location_id opsional untuk memilih lokasi tertentu. '
    'Tidak membaca isi bab.',
    {
        'location_id': STR,
        'instruction': STR
    },
    ['instruction']
)
def suggest_location_development(ctx, a):
    context = s.get_location_suggestion_context(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        a.get("location_id")
    )
    suggestion = llm.generate_text(
        SYS_ADVICE,
        prompt_of(
            KONTEKS=dump(context),
            INSTRUKSI=a["instruction"]
        )
    )
    return {
        "suggestion": suggestion,
        "metadata": {
            "used_chapters": [],
            "context_sources": [
                "location",
                "plot_outline",
                "related_events"
            ]
        }
    }
@tool(
    'generate_plot_outline',
    'Memberi saran plot dari Story Bible, ringkasan konsep, outline, '
    'dan event; tidak membaca isi bab.',
    {'premise': STR}
)
def generate_plot_outline(ctx, a):
    context = s.get_plot_suggestion_context(
        ctx.db,
        ctx.user_id,
        ctx.project_id
    )

    prompt = prompt_of(
        KONTEKS=dump(context),
        PREMIS=a.get('premise') or 'gunakan concept pada proyek',
        FORMAT_JSON=dump(PLOT_SHAPE)
    )

    result = llm.generate_json(
        SYS_PLOT,
        prompt
    )
    result["metadata"] = {"used_chapters": []}
    return result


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
    'Mengambil isi bab yang disebutkan secara eksplisit; tidak mengambil '
    'seluruh naskah secara implisit.',
    {'numbers': arr(INT)},
    ['numbers']
)
def get_chapter_content(ctx, a):
    chapters = requested_chapters(ctx, a.get("numbers"))
    return {
        "chapters": chapters,
        "metadata": {
            "used_chapters": chapter_metadata(chapters)
        }
    }


@tool(
    'analyze_story_continuity',
    'Memeriksa kontinuitas hanya dari isi bab dalam rentang yang diminta. '
    'Setiap temuan wajib menyertakan kutipan verbatim dan nomor bab sumber.',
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

    chapters = s.get_chapters_in_range(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        first,
        last
    )

    if not chapters:
        raise s.ServiceError(
            'Tidak ada bab pada rentang tersebut'
        )

    prompt = prompt_of(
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

    result["findings"] = validate_continuity_findings(
        findings,
        chapters
    )

    result["range"] = [first, last]
    result["metadata"] = {
        "used_chapters": chapter_metadata(chapters)
    }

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
    first = int(a["chapter_from"])
    last = int(a["chapter_to"])
    chapters = s.get_chapters_in_range(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        first,
        last
    )
    if not chapters:
        raise s.ServiceError(
            "Tidak ada bab pada rentang tersebut"
        )

    findings = validate_continuity_findings(
        a["findings"],
        chapters
    )
    result = s.save_continuity_report(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        first,
        last,
        a['summary'],
        findings
    )
    result["metadata"] = {
        "used_chapters": chapter_metadata(chapters)
    }
    return result


@tool(
    'analyze_chapter',
    'Menganalisis satu bab yang diminta, hanya menggunakan isi bab itu.',
    {
        'number': INT,
        'instruction': STR
    },
    ['number', 'instruction']
)
def analyze_chapter(ctx, a):
    chapter = requested_chapters(ctx, [a["number"]])[0]
    analysis = llm.generate_text(
        SYS_CHAPTER_ANALYSIS,
        prompt_of(
            BAB=dump(chapter),
            INSTRUKSI=a["instruction"]
        )
    )
    return {
        "number": chapter["number"],
        "analysis": analysis,
        "metadata": {
            "used_chapters": chapter_metadata([chapter])
        }
    }


@tool(
    'summarize_story',
    'Meringkas isi bab yang dipilih. Untuk ringkasan seluruh cerita, '
    'kirim nomor semua bab secara eksplisit.',
    {'numbers': arr(INT)},
    ['numbers']
)
def summarize_story(ctx, a):
    chapters = requested_chapters(ctx, a["numbers"])
    summary = llm.generate_text(
        SYS_SUMMARY,
        prompt_of(BAB=dump(chapters))
    )
    return {
        "summary": summary,
        "metadata": {
            "used_chapters": chapter_metadata(chapters)
        }
    }


@tool(
    'generate_chapter_draft',
    'Menghasilkan prosa adegan untuk ditambahkan di akhir bab '
    'atau mengganti selection yang persis ada di bab. Tidak disimpan.',
    {
        'number': INT,
        'instruction': STR,
        'operation': {
            'type': 'string',
            'enum': ['append', 'replace']
        },
        'selection': STR
    },
    ['number', 'instruction']
)
def generate_chapter_draft(ctx, a):
    n = int(a['number'])
    operation = a.get('operation', 'append')
    if operation not in ('append', 'replace'):
        raise s.ServiceError(
            "Operation harus append atau replace"
        )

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
    current_content = cur[0]["content"] if cur else ""
    selection = a.get("selection") or ""

    if operation == "replace":
        if not selection:
            raise s.ServiceError(
                "Selection wajib diisi untuk operasi replace"
            )
        if current_content.count(selection) != 1:
            raise s.ServiceError(
                "Selection harus cocok tepat satu kali dengan teks bab"
            )
        start = current_content.index(selection)
        end = start + len(selection)
    else:
        start = len(current_content)
        end = start

    def utf16_offset(index):
        return len(current_content[:index].encode("utf-16-le")) // 2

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
        OPERASI=operation,
        BAGIAN_YANG_DITAMBAHKAN_ATAU_DIGANTI=(
            selection
            if operation == "replace"
            else selection or "(lanjutkan dari akhir bab)"
        ),
        INSTRUKSI=a['instruction']
    )

    prose = llm.generate_text(
        SYS_DRAFT,
        prompt
    ).strip()
    if not prose:
        raise ValueError("AI menghasilkan prosa kosong")

    return {
        'number': n,
        'draft': prose,
        'operation': operation,
        'target': {
            'start_offset': utf16_offset(start),
            'end_offset': utf16_offset(end),
            'offset_unit': 'utf16_code_units',
            'expected_text': selection if operation == 'replace' else '',
            'base_version_no': cur[0]['version_no'] if cur else None
        },
        'metadata': {
            'used_chapters': chapter_metadata(prev + cur),
            'chapter_summaries': context['chapters']
        }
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
    'list_chapter_versions',
    'Menampilkan daftar riwayat versi sebuah bab beserta waktu dan sumbernya.',
    {'number': INT},
    ['number']
)
def list_chapter_versions(ctx, a):
    return s.list_versions(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        int(a['number'])
    )


@tool(
    'get_chapter_version',
    'Mengambil judul dan isi lengkap satu versi lama sebuah bab.',
    {
        'number': INT,
        'version': INT
    },
    ['number', 'version']
)
def get_chapter_version(ctx, a):
    return s.get_chapter_version(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        int(a['number']),
        int(a['version'])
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
    'rollback_chapter',
    'Mengembalikan isi dan judul bab ke versi lama sebagai versi baru.',
    {
        'number': INT,
        'version': INT
    },
    ['number', 'version'],
    approval=True,
    preview=preview_rollback
)
def rollback_chapter_version(ctx, a):
    return s.rollback_chapter(
        ctx.db,
        ctx.user_id,
        ctx.project_id,
        int(a['number']),
        int(a['version']),
        source='ai',
        note='Rollback AI ke versi {}'.format(a['version'])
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

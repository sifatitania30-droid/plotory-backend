
import pytest
import asyncio
import io
from types import SimpleNamespace
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, UploadFile
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app import models as m, schemas as sc
from app.agent import engine, orchestrator
from app.agent.orchestrator import run_agent
from app.agent import tools as agent_tools
from app.agent.tools import ToolContext
from app.database import (
    Base,
    ensure_project_lifecycle_columns,
    migrate_legacy_continuity_findings,
    verify_database_encoding
)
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


def test_identical_chapter_save_does_not_create_duplicate_version(env):
    db, user, _, pid = env

    first = s.save_chapter(
        db,
        user.id,
        pid,
        1,
        "Bab 1",
        "Isi bab"
    )
    duplicate = s.save_chapter(
        db,
        user.id,
        pid,
        1,
        "Bab 1",
        "Isi bab"
    )

    assert first["version_no"] == 1
    assert duplicate["version_no"] == 1
    assert len(s.list_versions(db, user.id, pid, 1)) == 1


def test_chapter_changed_save_creates_next_version(env):
    db, user, _, pid = env

    s.save_chapter(
        db,
        user.id,
        pid,
        1,
        "Bab 1",
        "Isi lama"
    )
    changed = s.save_chapter(
        db,
        user.id,
        pid,
        1,
        "Bab 1",
        "Isi baru"
    )

    assert changed["version_no"] == 2


def test_chapter_version_has_metadata_and_full_content(env):
    db, user, _, pid = env

    s.save_chapter(
        db,
        user.id,
        pid,
        1,
        "Bab 1",
        "Isi bab",
        source="ai",
        note="Draf awal"
    )

    versions = s.list_versions(db, user.id, pid, 1)
    assert len(versions) == 1
    assert versions[0]["source"] == "ai"
    assert versions[0]["created_at"] is not None

    detail = s.get_chapter_version(
        db,
        user.id,
        pid,
        1,
        1
    )
    assert detail["title"] == "Bab 1"
    assert detail["content"] == "Isi bab"
    assert detail["source"] == "ai"
    assert detail["note"] == "Draf awal"


def test_project_patch_updates_allowed_fields(env):
    db, user, _, pid = env

    project = s.update_project(
        db,
        user.id,
        pid,
        title="Judul Baru",
        genre="Romance",
        theme="Persahabatan",
        target_reader="Remaja"
    )

    assert project["title"] == "Judul Baru"
    assert project["genre"] == "Romance"
    assert project["theme"] == "Persahabatan"
    assert project["target_reader"] == "Remaja"


def test_project_concept_can_be_saved_directly(env):
    db, user, _, pid = env

    concept = {
        "premise": "Seorang penulis menemukan surat misterius",
        "genre": "Misteri",
        "themes": ["Rahasia", "Keberanian"],
        "main_conflict": "Mengungkap pengirim",
        "directions": [
            {"title": "Awal", "summary": "Tokoh menemukan surat"}
        ]
    }

    result = s.save_story_concept(
        db,
        user.id,
        pid,
        concept
    )

    assert result == {
        "project_id": pid,
        "concept_saved": True
    }
    assert s.get_story_context(
        db,
        user.id,
        pid
    )["project"]["concept"] == concept


def test_project_and_version_tools_require_approval(env):
    db, user, _, pid = env

    project_update = engine.run_tool(
        ToolContext(db, user.id, pid),
        "update_story_project",
        {"title": "Judul dari Agent"}
    )
    assert project_update["status"] == "pending_approval"

    s.save_chapter(
        db,
        user.id,
        pid,
        1,
        "Bab 1",
        "Isi awal"
    )
    s.save_chapter(
        db,
        user.id,
        pid,
        1,
        "Bab 1",
        "Isi revisi"
    )

    rollback = engine.run_tool(
        ToolContext(db, user.id, pid),
        "rollback_chapter",
        {"number": 1, "version": 1}
    )
    assert rollback["status"] == "pending_approval"


def test_agent_can_list_and_read_chapter_versions(env):
    db, user, _, pid = env

    s.save_chapter(
        db,
        user.id,
        pid,
        1,
        "Bab 1",
        "Isi awal",
        source="ai"
    )

    listed = engine.run_tool(
        ToolContext(db, user.id, pid),
        "list_chapter_versions",
        {"number": 1}
    )
    detail = engine.run_tool(
        ToolContext(db, user.id, pid),
        "get_chapter_version",
        {"number": 1, "version": 1}
    )

    assert listed["status"] == "ok"
    assert listed["data"][0]["source"] == "ai"
    assert detail["status"] == "ok"
    assert detail["data"]["content"] == "Isi awal"


def test_project_completion_soft_delete_and_restore(env):
    db, user, _, pid = env

    updated = s.update_project(
        db,
        user.id,
        pid,
        is_completed=True
    )
    assert updated["is_completed"] is True
    assert s.list_projects(db, user.id)[0]["is_completed"] is True

    assert s.delete_project(db, user.id, pid) == {"deleted": True}
    assert s.list_projects(db, user.id) == []
    deleted = s.list_deleted_projects(db, user.id)
    assert len(deleted) == 1
    assert deleted[0]["id"] == pid
    assert deleted[0]["deleted_at"] is not None

    with pytest.raises(s.ServiceError, match="pulihkan"):
        s.get_story_context(db, user.id, pid)

    restored = s.restore_project(db, user.id, pid)
    assert restored["is_completed"] is True
    assert len(s.list_projects(db, user.id)) == 1
    assert s.list_deleted_projects(db, user.id) == []


def test_agent_cannot_run_or_execute_approval_for_deleted_project(env):
    db, user, _, pid = env

    approval = engine.run_tool(
        ToolContext(db, user.id, pid),
        "save_chapter_revision",
        SAVE
    )
    assert approval["status"] == "pending_approval"

    s.delete_project(db, user.id, pid)

    with pytest.raises(s.ServiceError, match="pulihkan"):
        run_agent(db, user, "Baca isi cerita", pid)

    blocked = engine.run_tool(
        ToolContext(db, user.id, pid),
        "get_story_context",
        {}
    )
    assert blocked["status"] == "error"
    assert "pulihkan" in blocked["message"]

    with pytest.raises(s.ServiceError, match="pulihkan"):
        engine.decide(
            db,
            user,
            approval["approval_id"],
            approve=True
        )

    s.restore_project(db, user.id, pid)
    assert s.get_chapters(db, user.id, pid) == []
    engine.decide(
        db,
        user,
        approval["approval_id"],
        approve=True
    )
    assert len(s.get_chapters(db, user.id, pid)) == 1


def test_existing_project_table_gets_lifecycle_columns():
    legacy_engine = create_engine("sqlite://")
    with legacy_engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE story_projects (id VARCHAR(36) PRIMARY KEY)"
        )

    ensure_project_lifecycle_columns(legacy_engine)
    ensure_project_lifecycle_columns(legacy_engine)

    columns = {
        column["name"]
        for column in inspect(legacy_engine).get_columns("story_projects")
    }
    assert {"is_completed", "deleted_at"} <= columns


def test_continuity_reads_requested_range_and_verifies_source_quotes(
    env,
    monkeypatch
):
    db, user, _, pid = env
    for number, content in (
        (1, "Teks bab yang tidak dipilih."),
        (2, "Naya menemukan ruang arsip lama."),
        (3, "Raka membaca surat di perpustakaan.")
    ):
        s.save_chapter(
            db,
            user.id,
            pid,
            number,
            f"Bab {number}",
            content
        )

    def unexpected_all_chapters(*args, **kwargs):
        raise AssertionError("Kontinuitas tidak boleh mengambil semua bab")

    captured = {}

    def fake_generate_json(system, prompt, temperature=0.3):
        captured["prompt"] = prompt
        return {
            "summary": "Ada satu temuan terverifikasi.",
            "findings": [
                {
                    "type": "location",
                    "severity": "low",
                    "chapter": 2,
                    "quote": "menemukan ruang arsip lama",
                    "evidence": "Kutipan sumber menunjukkan lokasi.",
                    "suggestion": "Pertahankan detail lokasi."
                },
                {
                    "type": "timeline",
                    "severity": "high",
                    "chapter": 3,
                    "quote": "kutipan yang tidak ada",
                    "evidence": "Klaim tanpa sumber.",
                    "suggestion": "Periksa kembali."
                },
                {
                    "type": "plot",
                    "severity": "medium",
                    "chapter": 3,
                    "quote": "Naya menemukan ruang arsip lama",
                    "evidence": "Kutipan ini berasal dari bab berbeda.",
                    "suggestion": "Periksa atribusi bab."
                }
            ]
        }

    monkeypatch.setattr(s, "get_chapters", unexpected_all_chapters)
    monkeypatch.setattr(agent_tools.llm, "generate_json", fake_generate_json)

    result = agent_tools.analyze_story_continuity(
        ToolContext(db, user.id, pid),
        {"chapter_from": 2, "chapter_to": 3}
    )

    assert "Teks bab yang tidak dipilih" not in captured["prompt"]
    assert result["findings"][0]["verified"] is True
    assert result["findings"][0]["chapters"] == [2]
    assert result["findings"][1]["verified"] is False
    assert "tidak ditemukan" in result["findings"][1]["verification_error"]
    assert result["findings"][2]["verified"] is False
    assert result["findings"][2]["actual_source_chapters"] == [2]
    assert [
        chapter["number"]
        for chapter in result["metadata"]["used_chapters"]
    ] == [2, 3]


def test_chapter_content_tool_requires_explicit_chapter_numbers(env):
    db, user, _, pid = env

    s.save_chapter(db, user.id, pid, 1, "Bab 1", "Isi bab 1")
    s.save_chapter(db, user.id, pid, 2, "Bab 2", "Isi bab 2")

    with pytest.raises(s.ServiceError, match="nomor bab"):
        agent_tools.get_chapter_content(
            ToolContext(db, user.id, pid),
            {"numbers": []}
        )

    result = agent_tools.get_chapter_content(
        ToolContext(db, user.id, pid),
        {"numbers": [2]}
    )
    assert [chapter["number"] for chapter in result["chapters"]] == [2]
    assert result["metadata"]["used_chapters"][0]["version_no"] == 1


def test_agent_registers_focused_analysis_and_location_tools():
    assert {
        "suggest_character_development",
        "suggest_location_development",
        "create_location",
        "analyze_chapter",
        "summarize_story"
    } <= agent_tools.REGISTRY.keys()
    assert agent_tools.REGISTRY["create_location"].requires_approval is True


def test_character_and_location_suggestions_use_focused_context(
    env,
    monkeypatch
):
    db, user, _, pid = env
    character = s.create_character(
        db,
        user.id,
        pid,
        {"name": "Naya", "goal": "Menjaga rahasia"}
    )
    location = s.create_location(
        db,
        user.id,
        pid,
        "Perpustakaan",
        "Gedung tua dengan ruang arsip"
    )
    db.add(m.StoryEvent(
        project_id=pid,
        order_index=0,
        title="Penemuan",
        description="Naya mencari petunjuk di Perpustakaan",
        chapter_no=1
    ))
    db.commit()
    s.save_chapter(
        db,
        user.id,
        pid,
        1,
        "Bab 1",
        "NASKAH LENGKAP YANG TIDAK BOLEH DIKIRIM"
    )

    prompts = []

    def fake_generate_text(system, prompt, temperature=0.7):
        prompts.append(prompt)
        return "Saran terfokus"

    monkeypatch.setattr(agent_tools.llm, "generate_text", fake_generate_text)

    character_result = agent_tools.suggest_character_development(
        ToolContext(db, user.id, pid),
        {"character_id": character["id"], "instruction": "Perdalam motivasi"}
    )
    location_result = agent_tools.suggest_location_development(
        ToolContext(db, user.id, pid),
        {"location_id": location["id"], "instruction": "Kembangkan suasana"}
    )

    assert all(
        "NASKAH LENGKAP YANG TIDAK BOLEH DIKIRIM" not in prompt
        for prompt in prompts
    )
    assert "Menjaga rahasia" in prompts[0]
    assert "Gedung tua dengan ruang arsip" in prompts[1]
    assert character_result["metadata"]["used_chapters"] == []
    assert location_result["metadata"]["used_chapters"] == []


def test_chapter_analysis_and_summary_only_send_requested_chapters(
    env,
    monkeypatch
):
    db, user, _, pid = env
    s.save_chapter(db, user.id, pid, 1, "Bab 1", "Teks bab satu")
    s.save_chapter(db, user.id, pid, 2, "Bab 2", "Teks bab dua")
    prompts = []

    def fake_generate_text(system, prompt, temperature=0.7):
        prompts.append(prompt)
        return "Hasil"

    monkeypatch.setattr(agent_tools.llm, "generate_text", fake_generate_text)

    analysis = agent_tools.analyze_chapter(
        ToolContext(db, user.id, pid),
        {"number": 2, "instruction": "Tinjau alurnya"}
    )
    summary = agent_tools.summarize_story(
        ToolContext(db, user.id, pid),
        {"numbers": [1]}
    )

    assert "Teks bab dua" in prompts[0]
    assert "Teks bab satu" not in prompts[0]
    assert "Teks bab satu" in prompts[1]
    assert "Teks bab dua" not in prompts[1]
    assert analysis["metadata"]["used_chapters"][0]["number"] == 2
    assert summary["metadata"]["used_chapters"][0]["number"] == 1


def test_saving_continuity_report_rechecks_quotes(env):
    db, user, _, pid = env
    s.save_chapter(db, user.id, pid, 1, "Bab 1", "Kutipan benar dari bab.")

    result = agent_tools.save_continuity_report(
        ToolContext(db, user.id, pid),
        {
            "chapter_from": 1,
            "chapter_to": 1,
            "summary": "Ada temuan.",
            "findings": [
                {
                    "type": "plot",
                    "severity": "low",
                    "chapter": 1,
                    "quote": "Kutipan palsu",
                    "evidence": "Klaim AI",
                    "suggestion": "Periksa ulang"
                }
            ]
        }
    )

    report = s.list_reports(db, user.id, pid)[0]
    assert result["metadata"]["used_chapters"][0]["number"] == 1
    assert report["findings"][0]["verified"] is False
    finding = report["findings"][0]
    assert finding["id"] == result["finding_ids"][0]
    assert finding["status"] == "open"

    updated = s.update_continuity_finding_status(
        db,
        user.id,
        pid,
        report["id"],
        finding["id"],
        "resolved"
    )
    assert updated["status"] == "resolved"
    assert s.get_continuity_report(
        db,
        user.id,
        pid,
        report["id"]
    )["findings"][0]["status"] == "resolved"


def test_legacy_continuity_findings_are_migrated(env):
    db, user, _, pid = env
    report = m.ContinuityReport(
        project_id=pid,
        chapter_from=1,
        chapter_to=1,
        summary="Riwayat",
        findings=[{
            "type": "plot",
            "severity": "high",
            "chapter": 1,
            "quote": "Bukti lama",
            "evidence": "Klaim lama",
            "suggestion": "Tinjau lagi",
            "verified": True
        }]
    )
    db.add(report)
    db.commit()

    migrate_legacy_continuity_findings(db.get_bind())

    migrated = s.get_continuity_report(
        db,
        user.id,
        pid,
        report.id
    )["findings"][0]
    assert migrated["quote"] == "Bukti lama"
    assert migrated["status"] == "open"
    assert migrated["verified"] is True
    assert migrated["verification_error"] == ""


def test_character_relationship_can_be_updated_and_deleted(env):
    db, user, _, pid = env
    first = s.create_character(
        db, user.id, pid, {"name": "Zelin"}
    )
    second = s.create_character(
        db, user.id, pid, {"name": "Nadia"}
    )
    relationship = s.create_relationship(
        db,
        user.id,
        pid,
        {
            "char_a_id": first["id"],
            "char_b_id": second["id"],
            "relation_type": "Sahabat",
            "description": "Saling percaya"
        }
    )

    listed = s.get_story_context(db, user.id, pid)["relationships"][0]
    assert listed["id"] == relationship["id"]

    updated = s.update_relationship(
        db,
        user.id,
        pid,
        relationship["id"],
        {"relation_type": "Rival"}
    )
    assert updated["before"] == {"relation_type": "Sahabat"}
    assert updated["after"] == {"relation_type": "Rival"}
    assert s.get_story_context(db, user.id, pid)[
        "relationships"
    ][0]["relation_type"] == "Rival"

    assert s.delete_relationship(
        db,
        user.id,
        pid,
        relationship["id"]
    ) == {"deleted": True}
    assert s.get_story_context(db, user.id, pid)["relationships"] == []

    with pytest.raises(s.ServiceError, match="tidak ditemukan"):
        s.get_relationship(db, user.id, pid, relationship["id"])


def test_agent_relationship_update_and_delete_require_approval(env):
    db, user, _, pid = env
    first = s.create_character(
        db, user.id, pid, {"name": "Zelin"}
    )
    second = s.create_character(
        db, user.id, pid, {"name": "Nadia"}
    )
    relationship = s.create_relationship(
        db,
        user.id,
        pid,
        {
            "char_a_id": first["id"],
            "char_b_id": second["id"],
            "relation_type": "Sahabat",
            "description": ""
        }
    )

    update = engine.run_tool(
        ToolContext(db, user.id, pid),
        "update_character_relationship",
        {
            "relationship_id": relationship["id"],
            "changes": {"relation_type": "Rival"}
        }
    )
    assert update["status"] == "pending_approval"
    assert s.get_relationship(
        db, user.id, pid, relationship["id"]
    )["relation_type"] == "Sahabat"
    engine.decide(db, user, update["approval_id"], approve=True)
    assert s.get_relationship(
        db, user.id, pid, relationship["id"]
    )["relation_type"] == "Rival"

    delete = engine.run_tool(
        ToolContext(db, user.id, pid),
        "delete_character_relationship",
        {"relationship_id": relationship["id"]}
    )
    assert delete["status"] == "pending_approval"
    assert s.get_relationship(
        db, user.id, pid, relationship["id"]
    )["id"] == relationship["id"]
    engine.decide(db, user, delete["approval_id"], approve=True)
    with pytest.raises(s.ServiceError, match="tidak ditemukan"):
        s.get_relationship(db, user.id, pid, relationship["id"])


def test_relationship_agent_tools_are_registered_as_write_actions():
    assert agent_tools.REGISTRY[
        "update_character_relationship"
    ].requires_approval is True
    assert agent_tools.REGISTRY[
        "delete_character_relationship"
    ].requires_approval is True


def test_database_encoding_and_unicode_story_round_trip(env):
    db, user, _, pid = env
    verify_database_encoding(db.get_bind())
    text = "🌙 中文 café — 日本語"
    s.save_chapter(db, user.id, pid, 1, "Bab Unicode", text)

    loaded = s.get_chapters(db, user.id, pid, [1])[0]["content"]
    assert loaded == text

    s.save_continuity_report(
        db,
        user.id,
        pid,
        1,
        1,
        "Ringkasan 🌙",
        [{
            "type": "plot",
            "severity": "low",
            "chapter": 1,
            "quote": text,
            "chapters": [1],
            "evidence": "Bukti 中文",
            "suggestion": "Catatan café",
            "verified": True,
            "verification_error": "",
            "actual_source_chapters": [1]
        }]
    )
    report = s.list_reports(db, user.id, pid)[0]
    response_model = sc.ContinuityReportOut.model_validate(report)
    response_body = JSONResponse(
        content=response_model.model_dump(mode="json")
    ).body
    assert text.encode("utf-8") in response_body
    assert "Bukti 中文".encode("utf-8") in response_body


def test_chapter_draft_returns_utf16_replace_target(env, monkeypatch):
    db, user, _, pid = env
    content = "🌙 Awal. Pilihan lama."
    s.save_chapter(db, user.id, pid, 1, "Bab 1", content)
    prompts = []

    def fake_generate_text(system, prompt, temperature=0.7):
        prompts.append(prompt)
        return "Ia melangkah ke dalam hujan."

    monkeypatch.setattr(
        agent_tools.llm,
        "generate_text",
        fake_generate_text
    )
    draft = agent_tools.generate_chapter_draft(
        ToolContext(db, user.id, pid),
        {
            "number": 1,
            "instruction": "Buat adegan lebih tegang",
            "operation": "replace",
            "selection": "Pilihan lama."
        }
    )

    start = content.index("Pilihan lama.")
    assert draft["draft"] == "Ia melangkah ke dalam hujan."
    assert draft["operation"] == "replace"
    assert draft["target"]["start_offset"] == (
        len(content[:start].encode("utf-16-le")) // 2
    )
    assert draft["target"]["expected_text"] == "Pilihan lama."
    assert draft["target"]["base_version_no"] == 1
    assert "BAGIAN_YANG_DITAMBAHKAN_ATAU_DIGANTI" in prompts[0]
    assert draft["metadata"]["used_chapters"][0]["number"] == 1


def test_approval_updates_task_status_after_all_proposals(env):
    db, user, _, pid = env
    task = m.AITask(
        user_id=user.id,
        project_id=pid,
        instruction="Simpan dua revisi",
        status="running",
        steps=[]
    )
    db.add(task)
    db.commit()

    ctx = ToolContext(db, user.id, pid, task.id)
    first = engine.run_tool(ctx, "save_chapter_revision", SAVE)
    second = engine.run_tool(ctx, "save_chapter_revision", {
        **SAVE,
        "number": 2
    })
    task.status = "waiting_approval"
    db.commit()

    engine.decide(db, user, first["approval_id"], approve=True)
    assert db.get(m.AITask, task.id).status == "waiting_approval"

    engine.decide(db, user, second["approval_id"], approve=True)
    assert db.get(m.AITask, task.id).status == "completed"

    rejected_task = m.AITask(
        user_id=user.id,
        project_id=pid,
        instruction="Simpan revisi",
        status="running",
        steps=[]
    )
    db.add(rejected_task)
    db.commit()
    rejected = engine.run_tool(
        ToolContext(db, user.id, pid, rejected_task.id),
        "save_chapter_revision",
        SAVE
    )
    rejected_task.status = "waiting_approval"
    db.commit()
    engine.decide(db, user, rejected["approval_id"], approve=False)
    assert db.get(m.AITask, rejected_task.id).status == "failed"


def test_agent_task_exposes_generated_draft_target(env, monkeypatch):
    db, user, _, pid = env
    content = "🌙 Naskah"
    s.save_chapter(db, user.id, pid, 1, "Bab 1", content)
    monkeypatch.setattr(
        agent_tools.llm,
        "generate_text",
        lambda *args, **kwargs: "Lanjut."
    )

    call = SimpleNamespace(
        name="generate_chapter_draft",
        args={
            "number": 1,
            "instruction": "Lanjutkan adegan",
            "operation": "append"
        }
    )

    class FakeResponse:
        def __init__(self, function_calls, text=""):
            self.function_calls = function_calls
            self.text = text
            self.candidates = [
                SimpleNamespace(content=SimpleNamespace(parts=[]))
            ]

    class FakeModels:
        def __init__(self):
            self.responses = [
                FakeResponse([call]),
                FakeResponse([], "Selesai")
            ]

        def generate_content(self, **kwargs):
            return self.responses.pop(0)

    class FakeClient:
        models = FakeModels()

    monkeypatch.setattr(orchestrator, "make_plan", lambda instruction: {})
    monkeypatch.setattr(orchestrator.llm, "client", lambda: FakeClient())
    task = orchestrator.run_agent(
        db,
        user,
        "Lanjutkan bab",
        pid
    )

    draft_step = task.steps[0]
    assert draft_step["draft_result"]["draft"] == "Lanjut."
    assert draft_step["draft_result"]["target"]["start_offset"] == (
        len(content.encode("utf-16-le")) // 2
    )
    assert draft_step["metadata"]["used_chapters"][0]["number"] == 1

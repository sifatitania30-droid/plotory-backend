
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select, desc
from sqlalchemy.orm import Session

from app import models as m, schemas as sc
from app.database import get_db
from app.deps import current_user
from app.services import story as s
from app.uploads import delete_image, save_image


router = APIRouter(
    tags=["story"],
    responses=sc.STORY_ERROR_RESPONSES,
)


@router.post(
    "/projects",
    status_code=201,
    response_model=sc.ProjectCreatedOut,
)
def create_project(
    body: sc.ProjectIn,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.create_project(
        db,
        user.id,
        **body.model_dump()
    )


@router.get("/projects", response_model=list[sc.ProjectListOut])
def list_projects(
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.list_projects(db, user.id)


@router.get(
    "/projects/deleted",
    response_model=list[sc.DeletedProjectOut],
)
def list_deleted_projects(
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.list_deleted_projects(db, user.id)


@router.patch(
    "/projects/{pid}",
    response_model=sc.StoryProjectOut,
)
def patch_project(
    pid: str,
    body: sc.ProjectPatch,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.update_project(
        db,
        user.id,
        pid,
        **body.model_dump(exclude_unset=True)
    )


@router.put(
    "/projects/{pid}/concept",
    response_model=sc.SavedOut,
)
def put_project_concept(
    pid: str,
    body: sc.ConceptIn,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.save_story_concept(
        db,
        user.id,
        pid,
        body.concept
    )


@router.delete(
    "/projects/{pid}",
    response_model=sc.DeletedOut,
)
def delete_project(
    pid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.delete_project(
        db,
        user.id,
        pid
    )


@router.post(
    "/projects/{pid}/restore",
    response_model=sc.StoryProjectOut,
)
def restore_project(
    pid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.restore_project(
        db,
        user.id,
        pid
    )


@router.post(
    "/projects/{pid}/cover",
    response_model=sc.PhotoOut,
    responses={
        413: {
            "model": sc.ErrorOut,
            "description": "Ukuran file melebihi batas.",
        }
    },
)
async def upload_project_cover(
    pid: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    s.own_project(db, user.id, pid)
    return await save_image(db, "project", pid, file)


@router.delete("/projects/{pid}/cover", response_model=sc.DeletedOut)
def remove_project_cover(
    pid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    s.own_project(db, user.id, pid)
    return delete_image(db, "project", pid)


@router.get("/projects/{pid}", response_model=sc.StoryContextOut)
def project_context(
    pid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.get_story_context(db, user.id, pid)


@router.put("/projects/{pid}/bible", response_model=sc.SavedOut)
def put_bible(
    pid: str,
    body: sc.BibleIn,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.save_story_bible(
        db,
        user.id,
        pid,
        **body.model_dump()
    )


@router.post(
    "/projects/{pid}/characters",
    status_code=201,
    response_model=sc.CharacterCreatedOut,
)
def add_character(
    pid: str,
    body: sc.CharacterIn,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.create_character(
        db,
        user.id,
        pid,
        body.model_dump()
    )


@router.patch(
    "/projects/{pid}/characters/{cid}",
    response_model=sc.CharacterUpdatedOut,
)
def patch_character(
    pid: str,
    cid: str,
    body: sc.CharacterPatch,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.update_character(
        db,
        user.id,
        pid,
        cid,
        body.changes
    )


@router.post(
    "/projects/{pid}/characters/{cid}/photo",
    response_model=sc.PhotoOut,
    responses={
        413: {
            "model": sc.ErrorOut,
            "description": "Ukuran file melebihi batas.",
        }
    },
)
async def upload_character_photo(
    pid: str,
    cid: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    s.own_project(db, user.id, pid)
    character = db.get(m.Character, cid)
    if not character or character.project_id != pid:
        raise HTTPException(404, "Karakter tidak ditemukan")
    return await save_image(db, "character", cid, file)


@router.delete(
    "/projects/{pid}/characters/{cid}/photo",
    response_model=sc.DeletedOut,
)
def remove_character_photo(
    pid: str,
    cid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    s.own_project(db, user.id, pid)
    character = db.get(m.Character, cid)
    if not character or character.project_id != pid:
        raise HTTPException(404, "Karakter tidak ditemukan")
    return delete_image(db, "character", cid)


@router.post(
    "/projects/{pid}/relationships",
    status_code=201,
    response_model=sc.IdOut,
)
def add_relationship(
    pid: str,
    body: sc.RelationshipIn,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.create_relationship(
        db,
        user.id,
        pid,
        body.model_dump()
    )


@router.patch(
    "/projects/{pid}/relationships/{rid}",
    response_model=sc.CharacterUpdatedOut,
)
def patch_relationship(
    pid: str,
    rid: str,
    body: sc.RelationshipPatch,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.update_relationship(
        db,
        user.id,
        pid,
        rid,
        body.model_dump(exclude_unset=True)
    )


@router.delete(
    "/projects/{pid}/relationships/{rid}",
    response_model=sc.DeletedOut,
)
def remove_relationship(
    pid: str,
    rid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.delete_relationship(
        db,
        user.id,
        pid,
        rid
    )


@router.post(
    "/projects/{pid}/locations",
    status_code=201,
    response_model=sc.IdOut,
)
def add_location(
    pid: str,
    body: sc.LocationIn,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.create_location(
        db,
        user.id,
        pid,
        body.name,
        body.description
    )


@router.post(
    "/projects/{pid}/locations/{lid}/photo",
    response_model=sc.PhotoOut,
    responses={
        413: {
            "model": sc.ErrorOut,
            "description": "Ukuran file melebihi batas.",
        }
    },
)
async def upload_location_photo(
    pid: str,
    lid: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    s.own_project(db, user.id, pid)
    location = db.get(m.Location, lid)
    if not location or location.project_id != pid:
        raise HTTPException(404, "Lokasi tidak ditemukan")
    return await save_image(db, "location", lid, file)


@router.delete(
    "/projects/{pid}/locations/{lid}/photo",
    response_model=sc.DeletedOut,
)
def remove_location_photo(
    pid: str,
    lid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    s.own_project(db, user.id, pid)
    location = db.get(m.Location, lid)
    if not location or location.project_id != pid:
        raise HTTPException(404, "Lokasi tidak ditemukan")
    return delete_image(db, "location", lid)


@router.put("/projects/{pid}/plot", response_model=sc.PlotSavedOut)
def put_plot(
    pid: str,
    body: sc.PlotIn,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.save_plot_outline(
        db,
        user.id,
        pid,
        body.structure,
        body.events
    )


@router.get(
    "/projects/{pid}/chapters",
    response_model=list[sc.ChapterOut],
)
def list_chapters(
    pid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.get_chapters(db, user.id, pid)


@router.get("/projects/{pid}/chapters/{n}", response_model=sc.ChapterOut)
def get_chapter(
    pid: str,
    n: int,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    rows = s.get_chapters(
        db,
        user.id,
        pid,
        [n]
    )

    if not rows:
        raise s.ServiceError(
            f"Bab {n} tidak ditemukan"
        )

    return rows[0]


@router.put(
    "/projects/{pid}/chapters/{n}",
    response_model=sc.ChapterSavedOut,
)
def put_chapter(
    pid: str,
    n: int,
    body: sc.ChapterIn,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.save_chapter(
        db,
        user.id,
        pid,
        n,
        body.title,
        body.content,
        "user",
        body.note
    )


@router.delete(
    "/projects/{pid}/chapters/{n}",
    response_model=sc.ChapterDeletedOut,
)
def remove_chapter(
    pid: str,
    n: int,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    # Frontend sebaiknya menampilkan dialog konfirmasi
    # sebelum memanggil endpoint penghapusan ini.
    return s.delete_chapter(
        db,
        user.id,
        pid,
        n
    )


@router.get(
    "/projects/{pid}/chapters/{n}/versions",
    response_model=list[sc.ChapterVersionOut],
)
def versions(
    pid: str,
    n: int,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.list_versions(
        db,
        user.id,
        pid,
        n
    )


@router.get(
    "/projects/{pid}/chapters/{n}/versions/{version}",
    response_model=sc.ChapterVersionDetailOut,
)
def get_version(
    pid: str,
    n: int,
    version: int,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.get_chapter_version(
        db,
        user.id,
        pid,
        n,
        version
    )


@router.get(
    "/projects/{pid}/chapters/{n}/compare",
    response_model=sc.ChapterCompareOut,
)
def compare(
    pid: str,
    n: int,
    a: int,
    b: int,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.compare_chapter_versions(
        db,
        user.id,
        pid,
        n,
        a,
        b
    )


@router.post(
    "/projects/{pid}/chapters/{n}/rollback/{version}",
    response_model=sc.ChapterSavedOut,
)
def rollback(
    pid: str,
    n: int,
    version: int,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.rollback_chapter(
        db,
        user.id,
        pid,
        n,
        version
    )


@router.get(
    "/projects/{pid}/continuity-reports",
    response_model=list[sc.ContinuityReportOut],
)
def reports(
    pid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.list_reports(
        db,
        user.id,
        pid
    )


@router.get(
    "/projects/{pid}/continuity-reports/{rid}",
    response_model=sc.ContinuityReportOut,
)
def report_detail(
    pid: str,
    rid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.get_continuity_report(
        db,
        user.id,
        pid,
        rid
    )


@router.patch(
    "/projects/{pid}/continuity-reports/{rid}/findings/{fid}",
    response_model=sc.ContinuityFindingOut,
)
def patch_continuity_finding(
    pid: str,
    rid: str,
    fid: str,
    body: sc.ContinuityFindingStatusIn,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    return s.update_continuity_finding_status(
        db,
        user.id,
        pid,
        rid,
        fid,
        body.status
    )


@router.get(
    "/projects/{pid}/export",
    response_class=FileResponse,
    responses={
        200: {
            "description": "File naskah dalam format Markdown.",
            "content": {
                "text/markdown": {
                    "schema": {
                        "type": "string",
                        "format": "binary",
                    }
                }
            },
        }
    },
)
def export(
    pid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    out = s.export_story(
        db,
        user.id,
        pid
    )

    return FileResponse(
        out["file"],
        media_type="text/markdown",
        filename="naskah.md"
    )


@router.get(
    "/projects/{pid}/audit",
    response_model=list[sc.AuditOut],
)
def audit_log(
    pid: str,
    db: Session = Depends(get_db),
    user=Depends(current_user)
):
    s.own_project(db, user.id, pid)

    q = (
        select(m.AuditLog)
        .where(m.AuditLog.project_id == pid)
        .order_by(desc(m.AuditLog.created_at))
        .limit(100)
    )

    return [
        {
            "actor": a.actor,
            "action": a.action,
            "detail": a.detail,
            "at": a.created_at.isoformat()
        }
        for a in db.scalars(q)
    ]

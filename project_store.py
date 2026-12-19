"""Project and media foundation for Evidence Video Studio.

Project metadata is stored as JSON under EVIDENCE_DATA_DIR (default: ./data).
For durable production use, mount a persistent disk at that directory.
"""
import json
import os
import re
import secrets
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

router = APIRouter(prefix="/v1", tags=["projects"])
DATA_DIR = Path(os.environ.get("EVIDENCE_DATA_DIR", "./data")).resolve()
PROJECTS_DIR = DATA_DIR / "projects"
MEDIA_DIR = DATA_DIR / "media"
MAX_MEDIA_BYTES = 500 * 1024 * 1024
_store_lock = threading.RLock()


def _check_key(key: Optional[str]) -> None:
    expected = os.environ.get("EVIDENCE_API_KEY", "")
    if not expected:
        raise HTTPException(503, "Set EVIDENCE_API_KEY before using project endpoints.")
    if not key or not secrets.compare_digest(key, expected):
        raise HTTPException(401, "Invalid API key.")


def _project_path(project_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", project_id):
        raise HTTPException(404, "Project not found.")
    return PROJECTS_DIR / f"{project_id}.json"


def _read_project(project_id: str) -> dict:
    path = _project_path(project_id)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise HTTPException(404, "Project not found.")
    except json.JSONDecodeError:
        raise HTTPException(500, "Project data is damaged.")


def _write_project(project: dict) -> None:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    path = _project_path(project["id"])
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(project, indent=2), encoding="utf-8")
    temp.replace(path)


class ProjectCreate(BaseModel):
    name: str = Field(default="Untitled project", min_length=1, max_length=120)


class ProjectRename(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ClipCreate(BaseModel):
    media_id: str = Field(min_length=1, max_length=64)
    start: float = Field(default=0, ge=0)
    duration: float = Field(gt=0)
    source_start: float = Field(default=0, ge=0)
    track: int = Field(default=0, ge=0, le=20)


@router.post("/projects")
def create_project(body: ProjectCreate, x_api_key: Optional[str] = Header(default=None)):
    _check_key(x_api_key)
    now = datetime.now(timezone.utc).isoformat()
    project = {
        "id": uuid.uuid4().hex,
        "name": body.name.strip() or "Untitled project",
        "created_at": now,
        "updated_at": now,
        "version": 1,
        "media": [],
        "timeline": {"clips": [], "audio_tracks": [], "duration": 0},
        "settings": {"aspect": "original", "resolution": "1080p", "fps": 30},
    }
    with _store_lock:
        _write_project(project)
    return project


@router.get("/projects")
def list_projects(x_api_key: Optional[str] = Header(default=None)):
    _check_key(x_api_key)
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    with _store_lock:
        projects = []
        for path in PROJECTS_DIR.glob("*.json"):
            try:
                project = json.loads(path.read_text(encoding="utf-8"))
                projects.append({k: project[k] for k in ("id", "name", "created_at", "updated_at", "version")})
            except (OSError, ValueError, KeyError):
                continue
    return {"projects": sorted(projects, key=lambda item: item["updated_at"], reverse=True)}


@router.get("/projects/{project_id}")
def get_project(project_id: str, x_api_key: Optional[str] = Header(default=None)):
    _check_key(x_api_key)
    with _store_lock:
        return _read_project(project_id)


@router.patch("/projects/{project_id}")
def rename_project(project_id: str, body: ProjectRename, x_api_key: Optional[str] = Header(default=None)):
    _check_key(x_api_key)
    with _store_lock:
        project = _read_project(project_id)
        project["name"] = body.name.strip()
        project["updated_at"] = datetime.now(timezone.utc).isoformat()
        project["version"] += 1
        _write_project(project)
    return project


@router.post("/projects/{project_id}/media")
async def upload_project_media(
    project_id: str,
    file: UploadFile = File(...),
    x_api_key: Optional[str] = Header(default=None),
):
    _check_key(x_api_key)
    with _store_lock:
        project = _read_project(project_id)
    original_name = Path(file.filename or "upload").name
    suffix = Path(original_name).suffix.lower()[:12]
    media_id = uuid.uuid4().hex
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    destination = MEDIA_DIR / f"{media_id}{suffix}"
    size = 0
    try:
        with destination.open("wb") as output:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_MEDIA_BYTES:
                    raise HTTPException(413, "Media exceeds the 500 MB per-file limit.")
                output.write(chunk)
        if size == 0:
            raise HTTPException(400, "Uploaded file was empty.")
        media = {
            "id": media_id,
            "filename": original_name,
            "content_type": file.content_type or "application/octet-stream",
            "size_bytes": size,
            "storage_name": destination.name,
        }
        with _store_lock:
            project = _read_project(project_id)
            project["media"].append(media)
            project["updated_at"] = datetime.now(timezone.utc).isoformat()
            project["version"] += 1
            _write_project(project)
        return {"media": media, "project_version": project["version"]}
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await file.close()


@router.post("/projects/{project_id}/clips")
def add_timeline_clip(
    project_id: str,
    body: ClipCreate,
    x_api_key: Optional[str] = Header(default=None),
):
    _check_key(x_api_key)
    with _store_lock:
        project = _read_project(project_id)
        if not any(item["id"] == body.media_id for item in project["media"]):
            raise HTTPException(404, "Media asset not found in this project.")
        clip = {
            "id": uuid.uuid4().hex,
            "media_id": body.media_id,
            "start": body.start,
            "duration": body.duration,
            "source_start": body.source_start,
            "track": body.track,
        }
        project["timeline"]["clips"].append(clip)
        project["timeline"]["duration"] = max(
            (item["start"] + item["duration"] for item in project["timeline"]["clips"]),
            default=0,
        )
        project["updated_at"] = datetime.now(timezone.utc).isoformat()
        project["version"] += 1
        _write_project(project)
    return {"clip": clip, "timeline": project["timeline"], "project_version": project["version"]}


@router.delete("/projects/{project_id}/clips/{clip_id}")
def remove_timeline_clip(
    project_id: str,
    clip_id: str,
    x_api_key: Optional[str] = Header(default=None),
):
    _check_key(x_api_key)
    with _store_lock:
        project = _read_project(project_id)
        before = len(project["timeline"]["clips"])
        project["timeline"]["clips"] = [
            clip for clip in project["timeline"]["clips"] if clip["id"] != clip_id
        ]
        if len(project["timeline"]["clips"]) == before:
            raise HTTPException(404, "Timeline clip not found.")
        project["timeline"]["duration"] = max(
            (item["start"] + item["duration"] for item in project["timeline"]["clips"]),
            default=0,
        )
        project["updated_at"] = datetime.now(timezone.utc).isoformat()
        project["version"] += 1
        _write_project(project)
    return {"timeline": project["timeline"], "project_version": project["version"]}


@router.get("/projects/{project_id}/media/{media_id}")
def download_project_media(
    project_id: str,
    media_id: str,
    x_api_key: Optional[str] = Header(default=None),
):
    _check_key(x_api_key)
    with _store_lock:
        project = _read_project(project_id)
        media = next((item for item in project["media"] if item["id"] == media_id), None)
    if not media:
        raise HTTPException(404, "Media asset not found.")
    path = (MEDIA_DIR / media["storage_name"]).resolve()
    if path.parent != MEDIA_DIR.resolve() or not path.is_file():
        raise HTTPException(404, "Media file not found.")
    return FileResponse(path, media_type=media["content_type"], filename=media["filename"])

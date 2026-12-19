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
from starlette.background import BackgroundTask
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


class ProjectSettingsUpdate(BaseModel):
    aspect: str = Field(default="original")
    resolution: str = Field(default="1080p")
    fps: int = Field(default=30)


class ClipCreate(BaseModel):
    media_id: str = Field(min_length=1, max_length=64)
    start: float = Field(default=0, ge=0)
    duration: float = Field(gt=0)
    source_start: float = Field(default=0, ge=0)
    track: int = Field(default=0, ge=0, le=20)
    fade_in: float = Field(default=0, ge=0, le=10)
    fade_out: float = Field(default=0, ge=0, le=10)


class CaptionAttach(BaseModel):
    media_id: str = Field(min_length=1, max_length=64)
    font_size: int = Field(default=24, ge=12, le=72)
    position: str = Field(default="bottom")


class AudioTrackCreate(BaseModel):
    media_id: str = Field(min_length=1, max_length=64)
    start: float = Field(default=0, ge=0)
    duration: float = Field(gt=0)
    source_start: float = Field(default=0, ge=0)
    volume: float = Field(default=1.0, ge=0, le=2)
    fade_in: float = Field(default=0, ge=0, le=30)
    fade_out: float = Field(default=0, ge=0, le=30)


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


@router.patch("/projects/{project_id}/settings")
def update_project_settings(
    project_id: str,
    body: ProjectSettingsUpdate,
    x_api_key: Optional[str] = Header(default=None),
):
    _check_key(x_api_key)
    if body.aspect not in {"original", "9:16", "1:1", "16:9"}:
        raise HTTPException(400, "aspect must be original, 9:16, 1:1 or 16:9.")
    if body.resolution not in {"720p", "1080p", "4k"}:
        raise HTTPException(400, "resolution must be 720p, 1080p or 4k.")
    if body.fps not in {24, 25, 30, 50, 60}:
        raise HTTPException(400, "fps must be 24, 25, 30, 50 or 60.")
    with _store_lock:
        project = _read_project(project_id)
        project["settings"].update({"aspect": body.aspect, "resolution": body.resolution, "fps": body.fps})
        project["updated_at"] = datetime.now(timezone.utc).isoformat()
        project["version"] += 1
        _write_project(project)
    return {"settings": project["settings"], "project_version": project["version"]}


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
            "fade_in": body.fade_in,
            "fade_out": body.fade_out,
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


@router.put("/projects/{project_id}/captions")
def attach_project_captions(
    project_id: str,
    body: CaptionAttach,
    x_api_key: Optional[str] = Header(default=None),
):
    _check_key(x_api_key)
    with _store_lock:
        project = _read_project(project_id)
        media = next((item for item in project["media"] if item["id"] == body.media_id), None)
        if not media:
            raise HTTPException(404, "Caption asset not found in this project.")
        if Path(media["filename"]).suffix.lower() != ".srt":
            raise HTTPException(400, "Captions must be uploaded as an .srt file.")
        if body.position not in {"top", "bottom"}:
            raise HTTPException(400, "Caption position must be top or bottom.")
        project["settings"]["captions"] = {
            "media_id": body.media_id,
            "font_size": body.font_size,
            "position": body.position,
        }
        project["updated_at"] = datetime.now(timezone.utc).isoformat()
        project["version"] += 1
        _write_project(project)
    return {"captions": project["settings"]["captions"], "project_version": project["version"]}


@router.delete("/projects/{project_id}/captions")
def remove_project_captions(
    project_id: str,
    x_api_key: Optional[str] = Header(default=None),
):
    _check_key(x_api_key)
    with _store_lock:
        project = _read_project(project_id)
        project["settings"].pop("captions", None)
        project["updated_at"] = datetime.now(timezone.utc).isoformat()
        project["version"] += 1
        _write_project(project)
    return {"captions": None, "project_version": project["version"]}


@router.post("/projects/{project_id}/audio")
def add_audio_track(
    project_id: str,
    body: AudioTrackCreate,
    x_api_key: Optional[str] = Header(default=None),
):
    _check_key(x_api_key)
    with _store_lock:
        project = _read_project(project_id)
        if not any(item["id"] == body.media_id for item in project["media"]):
            raise HTTPException(404, "Media asset not found in this project.")
        track = {
            "id": uuid.uuid4().hex,
            "media_id": body.media_id,
            "start": body.start,
            "duration": body.duration,
            "source_start": body.source_start,
            "volume": body.volume,
            "fade_in": body.fade_in,
            "fade_out": body.fade_out,
        }
        project["timeline"].setdefault("audio_tracks", []).append(track)
        project["timeline"]["duration"] = max(
            [clip["start"] + clip["duration"] for clip in project["timeline"].get("clips", [])]
            + [item["start"] + item["duration"] for item in project["timeline"]["audio_tracks"]]
            + [0]
        )
        project["updated_at"] = datetime.now(timezone.utc).isoformat()
        project["version"] += 1
        _write_project(project)
    return {"audio_track": track, "timeline": project["timeline"], "project_version": project["version"]}


@router.delete("/projects/{project_id}/audio/{track_id}")
def remove_audio_track(
    project_id: str,
    track_id: str,
    x_api_key: Optional[str] = Header(default=None),
):
    _check_key(x_api_key)
    with _store_lock:
        project = _read_project(project_id)
        tracks = project["timeline"].setdefault("audio_tracks", [])
        before = len(tracks)
        project["timeline"]["audio_tracks"] = [track for track in tracks if track["id"] != track_id]
        if len(project["timeline"]["audio_tracks"]) == before:
            raise HTTPException(404, "Audio track not found.")
        project["timeline"]["duration"] = max(
            [clip["start"] + clip["duration"] for clip in project["timeline"].get("clips", [])]
            + [item["start"] + item["duration"] for item in project["timeline"]["audio_tracks"]]
            + [0]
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


def _run_ffmpeg(command: list[str], timeout: int = 1800) -> None:
    import subprocess
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise HTTPException(503, "FFmpeg/FFprobe is not installed on the server.")
    except subprocess.TimeoutExpired:
        raise HTTPException(408, "Timeline render timed out.")
    if result.returncode != 0:
        # Keep server paths and command details out of the API response.
        raise HTTPException(422, "FFmpeg could not render the project. Check that every clip has a valid video stream and trim range.")


@router.post("/projects/{project_id}/render")
def render_project(
    project_id: str,
    x_api_key: Optional[str] = Header(default=None),
):
    """Render the video timeline, captions and mixed audio tracks to an MP4."""
    import shutil
    import subprocess
    import tempfile

    _check_key(x_api_key)
    with _store_lock:
        project = _read_project(project_id)

    clips = sorted(project.get("timeline", {}).get("clips", []), key=lambda item: (item["start"], item["id"]))
    if not clips:
        raise HTTPException(400, "Add at least one video clip to the timeline before rendering.")
    if len(clips) > 100:
        raise HTTPException(400, "A project can contain at most 100 clips per render.")

    media_by_id = {item["id"]: item for item in project.get("media", [])}
    settings = project.get("settings", {})
    resolution = settings.get("resolution", "1080p")
    height = {"720p": 720, "1080p": 1080, "4k": 2160}.get(resolution)
    fps = settings.get("fps", 30)
    if height is None or fps not in {24, 25, 30, 50, 60}:
        raise HTTPException(400, "Project export settings are invalid.")
    aspect = settings.get("aspect", "original")
    if aspect not in {"original", "9:16", "1:1", "16:9"}:
        raise HTTPException(400, "Project aspect setting is invalid.")

    temp_dir = Path(tempfile.mkdtemp(prefix="evidence-project-render-"))
    output_path = temp_dir / "evidence-project.mp4"
    segment_paths = []
    cursor = 0.0
    try:
        for index, clip in enumerate(clips):
            media = media_by_id.get(clip.get("media_id"))
            if not media:
                raise HTTPException(400, f"Timeline clip {index + 1} refers to missing media.")
            source = (MEDIA_DIR / media.get("storage_name", "")).resolve()
            if source.parent != MEDIA_DIR.resolve() or not source.is_file():
                raise HTTPException(400, f"Source media for clip {index + 1} is missing.")
            start = float(clip.get("start", 0))
            duration = float(clip.get("duration", 0))
            source_start = float(clip.get("source_start", 0))
            if start < 0 or duration <= 0 or source_start < 0 or duration > 7200:
                raise HTTPException(400, f"Timeline clip {index + 1} has an invalid trim range.")
            if start < cursor - 0.001:
                raise HTTPException(400, "Overlapping clips are not supported by this first renderer. Place clips sequentially.")
            gap = start - cursor
            if gap > 0.001:
                gap_path = temp_dir / f"segment_{len(segment_paths):03d}.mp4"
                if aspect == "9:16":
                    width = int(height * 9 / 16)
                elif aspect == "1:1":
                    width = height
                elif aspect == "16:9":
                    width = int(height * 16 / 9)
                else:
                    width = int(height * 16 / 9)
                _run_ffmpeg([
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={fps}:d={gap:.6f}",
                    "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(gap_path),
                ], timeout=300)
                segment_paths.append(gap_path)

            if float(clip.get("fade_in", 0)) > duration or float(clip.get("fade_out", 0)) > duration:
                raise HTTPException(400, f"Timeline clip {index + 1} fade duration exceeds clip duration.")
            segment_path = temp_dir / f"segment_{len(segment_paths):03d}.mp4"
            if aspect == "9:16":
                vf = f"scale={int(height*9/16)}:{height}:force_original_aspect_ratio=increase,crop={int(height*9/16)}:{height},setsar=1,fps={fps},format=yuv420p"
            elif aspect == "1:1":
                vf = f"scale={height}:{height}:force_original_aspect_ratio=increase,crop={height}:{height},setsar=1,fps={fps},format=yuv420p"
            elif aspect == "16:9":
                width = int(height * 16 / 9)
                vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,fps={fps},format=yuv420p"
            else:
                vf = f"scale=-2:{height}:force_original_aspect_ratio=decrease,pad=ceil(iw/2)*2:ceil(ih/2)*2,setsar=1,fps={fps},format=yuv420p"
            clip_fades = []
            if clip.get("fade_in", 0):
                clip_fades.append(f"fade=t=in:st=0:d={float(clip['fade_in'])}")
            if clip.get("fade_out", 0):
                clip_fades.append(f"fade=t=out:st={max(0, duration - float(clip['fade_out']))}:d={float(clip['fade_out'])}")
            if clip_fades:
                vf += "," + ",".join(clip_fades)
            _run_ffmpeg([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-ss", str(source_start), "-i", str(source), "-t", str(duration),
                "-map", "0:v:0", "-vf", vf, "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-pix_fmt", "yuv420p", "-r", str(fps), "-movflags", "+faststart",
                str(segment_path),
            ])
            segment_paths.append(segment_path)
            cursor = start + duration

        concat_file = temp_dir / "concat.txt"
        concat_file.write_text(
            "".join(f"file '{path.name}'\n" for path in segment_paths),
            encoding="utf-8",
        )
        video_only_path = temp_dir / "video-only.mp4"
        concat_command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "1", "-i", str(concat_file),
        ]
        caption_settings = settings.get("captions")
        if caption_settings:
            caption_media = media_by_id.get(caption_settings.get("media_id"))
            if not caption_media or Path(caption_media.get("filename", "")).suffix.lower() != ".srt":
                raise HTTPException(400, "Project caption file is missing or invalid.")
            caption_path = (MEDIA_DIR / caption_media.get("storage_name", "")).resolve()
            if caption_path.parent != MEDIA_DIR.resolve() or not caption_path.is_file():
                raise HTTPException(400, "Project caption file is missing.")
            font_size = int(caption_settings.get("font_size", 24))
            alignment = 8 if caption_settings.get("position") == "top" else 2
            safe_caption_path = str(caption_path).replace("\\", "\\\\").replace(":", "\\:")
            concat_command += [
                "-vf",
                f"subtitles=filename='{safe_caption_path}':force_style='FontName=DejaVu Sans,FontSize={font_size},Outline=2,Shadow=1,Alignment={alignment}'",
            ]
        concat_command += [
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart",
            str(video_only_path),
        ]
        _run_ffmpeg(concat_command)

        audio_tracks = project.get("timeline", {}).get("audio_tracks", [])
        if audio_tracks:
            if len(audio_tracks) > 20:
                raise HTTPException(400, "A project can contain at most 20 audio tracks per render.")
            audio_inputs = []
            filters = []
            for audio_index, track in enumerate(audio_tracks):
                media = media_by_id.get(track.get("media_id"))
                if not media:
                    raise HTTPException(400, f"Audio track {audio_index + 1} refers to missing media.")
                source = (MEDIA_DIR / media.get("storage_name", "")).resolve()
                if source.parent != MEDIA_DIR.resolve() or not source.is_file():
                    raise HTTPException(400, f"Audio source for track {audio_index + 1} is missing.")
                start = float(track.get("start", 0))
                duration = float(track.get("duration", 0))
                source_start = float(track.get("source_start", 0))
                volume = float(track.get("volume", 1))
                fade_in = float(track.get("fade_in", 0))
                fade_out = float(track.get("fade_out", 0))
                if start < 0 or source_start < 0 or duration <= 0 or duration > 7200:
                    raise HTTPException(400, f"Audio track {audio_index + 1} has an invalid trim range.")
                if not 0 <= volume <= 2 or fade_in > duration or fade_out > duration:
                    raise HTTPException(400, f"Audio track {audio_index + 1} has invalid volume or fade settings.")
                audio_inputs.extend(["-ss", str(source_start), "-i", str(source)])
                input_number = audio_index + 1
                delay_ms = round(start * 1000)
                chain = f"[{input_number}:a]atrim=duration={duration},asetpts=PTS-STARTPTS,volume={volume},adelay={delay_ms}:all=1"
                if fade_in:
                    chain += f",afade=t=in:st=0:d={fade_in}"
                if fade_out:
                    chain += f",afade=t=out:st={max(0, duration - fade_out)}:d={fade_out}"
                label = f"a{audio_index}"
                filters.append(chain + f"[{label}]")
            mix_inputs = "".join(f"[a{i}]" for i in range(len(audio_tracks)))
            filters.append(f"{mix_inputs}amix=inputs={len(audio_tracks)}:duration=longest:dropout_transition=2,alimiter=limit=0.95[aout]")
            audio_output = temp_dir / "audio-mix.mp4"
            _run_ffmpeg([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(video_only_path), *audio_inputs,
                "-filter_complex", ";".join(filters),
                "-map", "0:v:0", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-t", str(cursor), "-movflags", "+faststart", str(audio_output),
            ])
            final_path = audio_output
        else:
            final_path = video_only_path

        return FileResponse(
            str(final_path),
            media_type="video/mp4",
            filename=f"{project.get('name', 'evidence-project')}.mp4",
            background=BackgroundTask(shutil.rmtree, str(temp_dir), ignore_errors=True),
        )
    except HTTPException:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(500, "Project rendering failed.")

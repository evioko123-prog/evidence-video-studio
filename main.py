import os
import secrets
import subprocess
import tempfile
import shutil
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Header
from fastapi.responses import HTMLResponse
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

app = FastAPI(title="Evidence Video Studio", version="0.2.0",
              description="Starter video editor API powered by FFmpeg.")

API_KEY = os.environ.get("EVIDENCE_API_KEY", "")
MAX_UPLOAD_BYTES = 500 * 1024 * 1024


def check_key(key: Optional[str]):
    if not API_KEY:
        raise HTTPException(503, "Set EVIDENCE_API_KEY in Render before using editing endpoints.")
    if not key or not secrets.compare_digest(key, API_KEY):
        raise HTTPException(401, "Invalid API key.")


def clean(path: str):
    shutil.rmtree(path, ignore_errors=True)


async def save_upload(upload: UploadFile, path: Path, limit=MAX_UPLOAD_BYTES):
    size = 0
    with path.open("wb") as dst:
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                raise HTTPException(413, "Upload exceeds the 500 MB per-file starter limit.")
            dst.write(chunk)
    if size == 0:
        raise HTTPException(400, "An uploaded file was empty.")


@app.get("/", response_class=HTMLResponse)
def home():
    with open("index.html", "r", encoding="utf-8") as file:
        return file.read()


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/v1/edit")
async def edit_video(
    video: UploadFile = File(...),
    subtitle_file: Optional[UploadFile] = File(None),
    start_seconds: float = Form(0),
    end_seconds: Optional[float] = Form(None),
    aspect: str = Form("original"),
    resolution: str = Form("1080p"),
    fps: int = Form(30),
    overlay_text: str = Form(""),
    text_position: str = Form("bottom"),
    fade_in_seconds: float = Form(0),
    fade_out_seconds: float = Form(0),
    x_api_key: Optional[str] = Header(default=None),
):
    check_key(x_api_key)
    if start_seconds < 0 or (end_seconds is not None and end_seconds <= start_seconds):
        raise HTTPException(400, "Invalid trim range.")
    if aspect not in {"original", "9:16", "1:1", "16:9"}:
        raise HTTPException(400, "aspect must be original, 9:16, 1:1 or 16:9.")
    if resolution not in {"720p", "1080p", "4k"}:
        raise HTTPException(400, "resolution must be 720p, 1080p or 4k.")
    if fps not in {24, 25, 30, 50, 60}:
        raise HTTPException(400, "fps must be 24, 25, 30, 50 or 60.")
    if text_position not in {"top", "center", "bottom"}:
        raise HTTPException(400, "text_position must be top, center or bottom.")
    if fade_in_seconds < 0 or fade_out_seconds < 0 or fade_in_seconds > 10 or fade_out_seconds > 10:
        raise HTTPException(400, "Fade durations must be between 0 and 10 seconds.")
    if subtitle_file and not subtitle_file.filename.lower().endswith((".srt", ".ass", ".ssa")):
        raise HTTPException(400, "Subtitles must be an SRT, ASS or SSA file.")

    workdir = tempfile.mkdtemp(prefix="evidence-video-")
    input_path = Path(workdir) / "input_video"
    output_path = Path(workdir) / "evidence-video-studio.mp4"
    subtitle_path = Path(workdir) / "captions.srt"
    text_path = Path(workdir) / "overlay.txt"

    try:
        await save_upload(video, input_path)
        if subtitle_file:
            await save_upload(subtitle_file, subtitle_path, limit=10 * 1024 * 1024)
        if overlay_text:
            if len(overlay_text) > 500:
                raise HTTPException(400, "Overlay text is limited to 500 characters.")
            text_path.write_text(overlay_text, encoding="utf-8")

        height = {"720p": 720, "1080p": 1080, "4k": 2160}[resolution]
        if aspect == "9:16":
            w, h = f"trunc(ih*9/16/2)*2", "ih"
            scale_crop = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
            scale_crop = f"scale=-2:{height}:force_original_aspect_ratio=increase,crop={int(height*9/16)}:{height}"
        elif aspect == "1:1":
            scale_crop = f"scale={height}:{height}:force_original_aspect_ratio=increase,crop={height}:{height}"
        elif aspect == "16:9":
            width = int(height * 16 / 9)
            scale_crop = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
        else:
            scale_crop = f"scale=-2:{height}:force_original_aspect_ratio=decrease"

        filters = [scale_crop, f"fps={fps}"]
        if fade_in_seconds:
            filters.append(f"fade=t=in:st=0:d={fade_in_seconds}")
        if fade_out_seconds:
            # A fixed fade-out start is not safe without knowing duration; use a fade at the end.
            filters.append(f"fade=t=out:st=999999:d={fade_out_seconds}")

        if subtitle_file:
            # The uploaded subtitle file is kept in the private temporary work directory.
            filters.append(f"subtitles={subtitle_path}:force_style='FontName=DejaVu Sans,FontSize=22,Outline=2,Shadow=1,Alignment=2'")

        if overlay_text:
            y = "h*0.08" if text_position == "top" else "(h-text_h)/2" if text_position == "center" else "h-text_h-h*0.08"
            filters.append(
                f"drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:"
                f"textfile={text_path}:fontcolor=white:fontsize=h/18:"
                f"borderw=3:bordercolor=black: x=(w-text_w)/2:y={y}"
            )

        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
        if start_seconds:
            cmd += ["-ss", str(start_seconds)]
        cmd += ["-i", str(input_path)]
        if end_seconds is not None:
            cmd += ["-t", str(end_seconds - start_seconds)]
        cmd += ["-vf", ",".join(filters), "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", str(output_path)]

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        if result.returncode != 0 or not output_path.exists():
            raise HTTPException(422, "FFmpeg could not process this video. Check the video and subtitle files.")
        return FileResponse(str(output_path), media_type="video/mp4",
                            filename="evidence-video-studio.mp4",
                            background=BackgroundTask(clean, workdir))
    except HTTPException:
        clean(workdir)
        raise
    except subprocess.TimeoutExpired:
        clean(workdir)
        raise HTTPException(408, "Video processing timed out.")
    except Exception:
        clean(workdir)
        raise HTTPException(500, "Video processing failed.")
    finally:
        await video.close()
        if subtitle_file:
            await subtitle_file.close()


# Project, media-library and timeline metadata API.
from project_store import router as project_router
app.include_router(project_router)

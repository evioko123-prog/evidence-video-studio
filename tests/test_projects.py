import io
import os

import pytest
from fastapi.testclient import TestClient

import project_store
from main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("EVIDENCE_API_KEY", "test-secret")
    monkeypatch.setattr(project_store, "PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.setattr(project_store, "MEDIA_DIR", tmp_path / "media")
    return TestClient(app)


def headers():
    return {"X-API-Key": "test-secret"}


def create_project(client):
    response = client.post("/v1/projects", headers=headers(), json={"name": "Test edit"})
    assert response.status_code == 200
    return response.json()


def upload_media(client, project_id, filename="clip.mp4", content=b"not-a-real-video"):
    response = client.post(
        f"/v1/projects/{project_id}/media",
        headers=headers(),
        files={"file": (filename, io.BytesIO(content), "video/mp4")},
    )
    assert response.status_code == 200
    return response.json()["media"]


def test_project_lifecycle_and_timeline(client):
    project = create_project(client)
    media = upload_media(client, project["id"])
    clip_response = client.post(
        f"/v1/projects/{project['id']}/clips",
        headers=headers(),
        json={"media_id": media["id"], "start": 0, "duration": 5, "source_start": 1},
    )
    assert clip_response.status_code == 200
    clip = clip_response.json()["clip"]
    assert clip["duration"] == 5

    fetched = client.get(f"/v1/projects/{project['id']}", headers=headers()).json()
    assert fetched["timeline"]["duration"] == 5
    assert len(fetched["timeline"]["clips"]) == 1

    removed = client.delete(
        f"/v1/projects/{project['id']}/clips/{clip['id']}", headers=headers()
    )
    assert removed.status_code == 200
    assert removed.json()["timeline"]["clips"] == []


def test_audio_track_lifecycle(client):
    project = create_project(client)
    audio = upload_media(client, project["id"], "music.mp3", b"fake-audio")
    added = client.post(
        f"/v1/projects/{project['id']}/audio",
        headers=headers(),
        json={
            "media_id": audio["id"],
            "start": 2,
            "duration": 10,
            "source_start": 0,
            "volume": 0.65,
            "fade_in": 1,
            "fade_out": 2,
        },
    )
    assert added.status_code == 200
    track = added.json()["audio_track"]
    assert track["volume"] == 0.65
    assert added.json()["timeline"]["duration"] == 12

    removed = client.delete(
        f"/v1/projects/{project['id']}/audio/{track['id']}", headers=headers()
    )
    assert removed.status_code == 200
    assert removed.json()["timeline"]["audio_tracks"] == []


def test_render_builds_mp4_and_mixes_audio(client, monkeypatch):
    project = create_project(client)
    video = upload_media(client, project["id"], "clip.mp4", b"fake-video")
    audio = upload_media(client, project["id"], "music.mp3", b"fake-audio")
    clip = client.post(
        f"/v1/projects/{project['id']}/clips",
        headers=headers(),
        json={"media_id": video["id"], "duration": 3, "fade_in": 0.5, "fade_out": 0.5},
    )
    assert clip.status_code == 200
    captions = upload_media(client, project["id"], "captions.srt", ("1\n00:00:00,000 --> 00:00:02,000\nTest caption\n").encode())
    caption_response = client.put(
        f"/v1/projects/{project['id']}/captions",
        headers=headers(),
        json={"media_id": captions["id"], "font_size": 24, "position": "bottom"},
    )
    assert caption_response.status_code == 200

    track = client.post(
        f"/v1/projects/{project['id']}/audio",
        headers=headers(),
        json={"media_id": audio["id"], "duration": 3, "volume": 0.5},
    )
    assert track.status_code == 200

    commands = []

    def fake_ffmpeg(command, timeout=1800):
        commands.append(command)
        output = command[-1]
        with open(output, "wb") as handle:
            handle.write(b"fake-mp4")

    monkeypatch.setattr(project_store, "_run_ffmpeg", fake_ffmpeg)
    response = client.post(f"/v1/projects/{project['id']}/render", headers=headers())
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert response.content == b"fake-mp4"
    assert len(commands) == 3
    assert any("amix=inputs=1" in str(command) for command in commands)
    assert any("subtitles=filename=" in str(command) for command in commands)
    assert any("fade=t=in" in str(command) and "fade=t=out" in str(command) for command in commands)


def test_project_endpoints_require_api_key(client):
    response = client.get("/v1/projects")
    assert response.status_code == 401


def test_update_export_settings(client):
    project = create_project(client)
    response = client.patch(
        f"/v1/projects/{project['id']}/settings",
        headers=headers(),
        json={"aspect": "9:16", "resolution": "720p", "fps": 25},
    )
    assert response.status_code == 200
    assert response.json()["settings"] == {"aspect": "9:16", "resolution": "720p", "fps": 25}

    invalid = client.patch(
        f"/v1/projects/{project['id']}/settings",
        headers=headers(),
        json={"aspect": "3:2", "resolution": "8k", "fps": 23},
    )
    assert invalid.status_code == 400

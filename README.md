# Evidence Video Studio — starter v0.2

FastAPI + FFmpeg starter API for a cloud video editor.

## Included
- Trim a video using start/end times
- Original, vertical 9:16, square 1:1 and landscape 16:9 framing
- 720p, 1080p and 4K output settings
- 24, 25, 30, 50 and 60 FPS settings
- Burn in uploaded SRT, ASS or SSA subtitle files
- Add a simple text overlay at top, centre or bottom
- Basic fade-in support

## Deploy to Render
1. Upload the files in this folder to the root of your GitHub repository.
2. Create a Render Web Service connected to that repository.
3. Select **Docker** runtime. Render will use the included Dockerfile.
4. Add environment variable `EVIDENCE_API_KEY` with a long random secret. Keep it private.
5. Deploy.

## API
`POST /v1/edit` with multipart form fields:
- `video` (required)
- `subtitle_file` (optional .srt, .ass, .ssa)
- `start_seconds`, `end_seconds`
- `aspect`: original, 9:16, 1:1, 16:9
- `resolution`: 720p, 1080p, 4k
- `fps`: 24, 25, 30, 50, 60
- `overlay_text` (optional, max 500 chars)
- `text_position`: top, center, bottom
- `fade_in_seconds`: 0 to 10

Pass the secret in the `X-API-Key` HTTP header.

## Important
This is an early processing backend, not a complete CapCut replacement or ChatGPT connector yet. It does not yet implement a multi-clip timeline, transitions, background music mixing, auto-caption transcription, animated text templates, stickers, keyframes, or a graphical timeline. The `fade_out_seconds` field is reserved in this starter and needs duration-aware implementation before use.

Render free instances have limited CPU, memory and ephemeral storage. Large files, 4K and 60 FPS may exceed the available resources. Do not upload sensitive footage until storage, deletion and access controls have been reviewed.


## Project and timeline foundation (v0.3)

The first multi-project foundation is now available:
- Create, list, inspect and rename projects
- Upload and retain multiple media assets per project
- Add and remove timeline clip references with source in-points, timeline positions and track numbers
- Read back project/timeline metadata over authenticated API endpoints

All project endpoints use the same `X-API-Key` header as `/v1/edit`.

### New endpoints
- `POST /v1/projects` — JSON body: `{"name":"My project"}`
- `GET /v1/projects` — list projects
- `GET /v1/projects/{project_id}` — project and timeline
- `PATCH /v1/projects/{project_id}` — JSON body: `{"name":"New name"}`
- `POST /v1/projects/{project_id}/media` — multipart field `file`
- `GET /v1/projects/{project_id}/media/{media_id}` — retrieve an uploaded asset
- `POST /v1/projects/{project_id}/clips` — JSON body with `media_id`, `start`, `duration`, optional `source_start` and `track`
- `DELETE /v1/projects/{project_id}/clips/{clip_id}` — remove a timeline clip

### Storage and current limitations
Project JSON is stored in `EVIDENCE_DATA_DIR` (default `./data`); uploaded media is stored in its `media` subdirectory. Configure a persistent Render disk and set `EVIDENCE_DATA_DIR` to its mount path before relying on projects surviving deploys/restarts. Without a persistent disk, local container storage may be lost.

This is an early project editor backend. It supports sequential video timeline rendering, uploaded audio-track mixing, SRT caption burn-in and per-clip fades. It is not yet a full multi-track video compositor and does not yet include automatic transcription, cross-dissolve transitions, project deletion, per-user accounts or a ChatGPT action connector. Keep the API key private; this starter does not yet provide per-user accounts or project-level authorization.


### Project timeline rendering

The project renderer now exports the current video timeline:
- `POST /v1/projects/{project_id}/render` returns an MP4 download.
- Clips are rendered in timeline order using each clip's source in-point and duration.
- Gaps between clips are filled with black frames.
- Export uses the project's resolution, aspect ratio and frame-rate settings.
- Clips are normalized and joined into one H.264 MP4.

This renderer is deliberately limited: video clips must not overlap, and clip fades currently fade to/from black rather than cross-dissolving between clips. Uploaded audio tracks are mixed into the export; original camera audio is not yet extracted automatically. The endpoint may take a long time for large or 4K source files. Configure persistent storage using `EVIDENCE_DATA_DIR`; rendering uses temporary server disk space and cleans it after the download completes.


### Audio tracks and music mixing

Audio assets can be uploaded using the existing project media endpoint, then placed on the timeline:
- `POST /v1/projects/{project_id}/audio` — JSON body: `{"media_id":"...","start":0,"duration":30,"source_start":0,"volume":0.7,"fade_in":1,"fade_out":2}`
- `DELETE /v1/projects/{project_id}/audio/{track_id}` — remove a track.

Audio tracks are mixed together during project rendering, positioned by timeline start time, trimmed to their source range, and support volume (0–2) plus fade-in/fade-out (seconds). The output video is retained for its full duration even when an audio track ends earlier. The first version uses uploaded audio files; it does not yet duck music automatically under speech, extract source clip audio, or provide a waveform UI.


### Captions and clip fades

Upload an SRT file with `POST /v1/projects/{project_id}/media`, then attach it:
- `PUT /v1/projects/{project_id}/captions` — JSON body: `{"media_id":"...","font_size":24,"position":"bottom"}`
- `DELETE /v1/projects/{project_id}/captions` — remove burned-in captions.

Captions are burned into the exported picture. SRT position can be top or bottom and font size can be set from 12 to 72.

Video clip entries also accept `fade_in` and `fade_out` values in seconds (up to 10 seconds each, not longer than the clip). These fades go to/from black; they are not yet cross-dissolves between two clips.

### Automated checks

GitHub Actions runs Python compilation and the API test suite for feature branches and pull requests. CI tests set the repository root on Python's import path. Install local development dependencies with `pip install -r requirements-dev.txt`, then run `pytest -q`.


### Export settings

Set a project's export profile with `PATCH /v1/projects/{project_id}/settings` and JSON body `{"aspect":"9:16","resolution":"1080p","fps":30}`. Supported aspect ratios are original, 9:16, 1:1 and 16:9; resolutions are 720p, 1080p and 4k; frame rates are 24, 25, 30, 50 and 60.

### ChatGPT Actions

An importable OpenAPI schema is provided in `openapi.yaml`. Follow `CHATGPT_SETUP.md` to connect a custom GPT Action after deploying the service and setting the API key. Replace the example Render URL in the schema with the real service URL before importing it.

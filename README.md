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

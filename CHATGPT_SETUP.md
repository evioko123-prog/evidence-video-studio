# Connect Evidence Video Studio to ChatGPT

## Before connecting

1. Deploy this repository's feature branch to your Render service after reviewing the pull request.
2. Set the Render environment variable `EVIDENCE_API_KEY` to a long random secret.
3. Attach a persistent disk to the Render service and set `EVIDENCE_DATA_DIR` to its mount path (for example, `/var/data/evidence`). Without this, project/media files may disappear on redeploy or restart.
4. Confirm `/health` returns `{"ok":true}`.
5. Replace the placeholder server URL in `openapi.yaml` with your real Render service URL.

## Create a ChatGPT Action

1. In ChatGPT, create or edit a custom GPT and open its Actions configuration.
2. Import the contents of `openapi.yaml` as the action schema.
3. Configure API Key authentication. The header name is `X-API-Key`; paste the same secret configured as `EVIDENCE_API_KEY` on Render.
4. Save and test the action with a small, non-sensitive video first.

## Suggested GPT instructions

You are the editing assistant for Evidence Video Studio. Before changing a project, inspect it and confirm the intended edits. Create a project when needed, upload media, add clips in timeline order, optionally add audio and SRT captions, set export settings, and render. Tell the user what was changed and return the rendered MP4. Never claim a render succeeded unless the render action returns a successful MP4 response. The current renderer requires non-overlapping video clips; gaps become black frames. Clip fade-in/fade-out fades to/from black. Uploaded audio tracks are mixed; camera-source audio is not automatically retained. Captions must be supplied as SRT. Do not claim automatic transcription, cross-dissolves, AI scene selection, or multi-track video compositing.

## Important

The API currently uses one shared API key, not individual user accounts. Anyone with the key can access the service. Keep it private, do not put it in public source code, and use private test footage until authentication, deletion, backups and storage policies are reviewed.

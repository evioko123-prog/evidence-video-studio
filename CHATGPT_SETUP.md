# Use Evidence Video Studio with ChatGPT

## What this version does

The app includes a browser-based editing control panel at the root of your Render service. It lets you create projects, upload media, build a sequential video timeline, set export settings and render an MP4.

It also supports a ChatGPT-assisted workflow that does not require a paid ChatGPT plan or an AI API key:

1. Open the public URL of your Render service in a browser.
2. Enter the private `EVIDENCE_API_KEY` in the control panel. It stays in the current browser tab and is not saved by the page.
3. Connect and create or select a project.
4. Upload your video, audio and optional SRT caption files.
5. Click **Copy project brief for ChatGPT**.
6. Paste that brief into a ChatGPT conversation and add your editing request. ChatGPT should return a JSON edit plan.
7. Paste the JSON into **ChatGPT edit plan** and click **Review and apply edit plan**.
8. Confirm the actions. The page sends them to your editor API and can download the rendered MP4.

The project brief includes the actual uploaded media IDs so ChatGPT can refer to the correct files. ChatGPT should ask for missing clip durations rather than inventing them.

## Supported edit-plan actions

The JSON plan uses `{"version":1,"actions":[...]}` and supports:

- `settings`: set aspect, resolution and FPS.
- `add_clip`: add a video clip with media ID, timeline start, duration and optional source in-point/fades.
- `add_audio`: add an uploaded audio asset with timeline start, duration, source in-point, volume and fades.
- `captions`: attach an uploaded SRT file with font size and top/bottom placement.
- `render`: render the project to MP4. Put this last in the action list.

Example shape (replace the media ID and timing with values from your project):

```json
{
  "version": 1,
  "actions": [
    {"type": "settings", "aspect": "9:16", "resolution": "1080p", "fps": 30},
    {"type": "add_clip", "media_id": "YOUR_VIDEO_MEDIA_ID", "start": 0, "duration": 12, "source_start": 3},
    {"type": "render"}
  ]
}
```

## API key and privacy

Set `EVIDENCE_API_KEY` in the Render environment settings. Enter that same key into the control panel. **Never paste the key into ChatGPT, a project brief, a prompt, or public code.** The browser sends it directly to your editor service over HTTPS.

The control panel does not store the key persistently. It remains in the current page session; closing or refreshing the page means you may need to enter it again.

## Free hosting limitations

This workflow is designed to avoid paid ChatGPT/API subscriptions and additional paid services. Render's free service has limited CPU, memory and temporary disk space. Free instances can sleep and may restart. Without persistent storage, uploaded media and project metadata can disappear after a restart or redeploy. This repository does not silently add or require a paid disk.

Large files, 4K and high-FPS exports may exceed free instance resources or time limits. Use short, small test videos and 720p/1080p exports to start. Hosting-provider free-tier terms and limits can change.

## Current editing limitations

- Video clips must be sequential and cannot overlap; timeline gaps render as black.
- Clip fade-in/fade-out fades to/from black, not cross-dissolves.
- Uploaded audio tracks are mixed; original camera audio is not automatically retained.
- Captions are supplied as SRT; automatic speech transcription is not included.
- This is not yet a full multi-track compositor and does not include AI scene selection, keyframes or animated templates.
- The API uses one shared API key, not individual user accounts.

## Direct ChatGPT connector status

A custom MCP server cannot currently be added as a direct connector on an ordinary personal ChatGPT Free account. The browser workflow above is the no-additional-subscription alternative: ChatGPT plans the edits, and the user explicitly applies the resulting plan in the control panel. It is not a background connection and does not let ChatGPT independently click or operate the page.

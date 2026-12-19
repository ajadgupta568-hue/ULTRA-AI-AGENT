# ULTRA AI AGENT

One Android app with two tools: **ULTRA AI Assistant** for text and voice chat,
and **AI Studio APK Downloader** for checking official AI Studio share links
and building hosted-app wrappers.

The app is built with React, TypeScript, Capacitor, and Android. The FastAPI
backend provides Gemini chat, best-effort public-link inspection, and optional
GitHub Actions build/download support.

## Features and boundaries

- Chat in Hindi, Hinglish, or English; voice input uses the device's available
  speech-recognition service and spoken replies use Android text-to-speech.
- Chat history is stored locally on the device and can be cleared in Settings.
- AI Studio links must use `https://ai.studio/apps/<id>` or
  `https://aistudio.google.com/apps/<id>`.
- Share URLs are hosted previews, not source-code exports. A generated APK
  wraps the public hosted app; it does not extract project files or bypass
  Google sign-in.
- Gemini and GitHub credentials stay on the backend, never in the app APK.

## Configure the backend

Deploy `render.yaml` to Render (service root: `backend`) or run locally:

```sh
uvicorn app:app --app-dir backend --host 0.0.0.0 --port 8000
```

In the backend environment, set:

- `GEMINI_API_KEY` to a server-side Gemini API key to enable chat.
- `GEMINI_MODEL` (optional; defaults to `gemini-2.5-flash`).
- `GITHUB_TOKEN` with Actions read/write access to the target repository for
  server-assisted APK creation and download.
- `GITHUB_REPOSITORY` (default configured in `render.yaml`).
- `GITHUB_BUILD_BRANCH` to the branch that contains the build workflow.

In app **Settings**, enter the backend's HTTPS URL and save. This value is
stored locally on that device. The client never asks for or stores Gemini or
GitHub secrets.

## Build Android APK

The `Build ULTRA AI AGENT APK` workflow installs dependencies, builds the React
interface, syncs Capacitor, assembles the Android APK, and uploads an artifact.
The app can request a link-specific wrapper from the backend; the backend
dispatches this workflow and streams the completed APK artifact to the app.

For local development, set `GEMINI_API_KEY` in the backend environment and run
`npm install`, `npm run build`, and `npx cap sync android`. Do not put keys in
Vite `VITE_*` variables or commit them.

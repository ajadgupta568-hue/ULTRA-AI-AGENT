# ULTRA APP DOWNLOADER

This project packages a React/TypeScript downloader UI as an Android app with
Capacitor. It accepts official Google AI Studio share links such as
`https://ai.studio/apps/<app-id>` and
`https://aistudio.google.com/apps/<app-id>`.

## What it can and cannot do

- **Check link:** the optional FastAPI service makes a bounded public request to
  the official AI Studio URL and reports whether it appears public, restricted,
  or requires Google sign-in. This is best-effort; Google may require an
  interactive browser sign-in even when an automated check cannot determine it.
- **Download app:** opens the hosted AI Studio app in the device browser. The
  browser is used intentionally so Google authentication is not bypassed or
  embedded in an unsupported WebView.
- **Build Android APK:** opens the GitHub Actions workflow and copies the
  entered share link. Sign in to GitHub, choose **Build AI Studio APK**, paste
  the `app_url` input, then download the APK artifact from the completed run.
  GitHub credentials are never stored in the app.
- **Source code:** a share link is not a source export. This project does not
  scrape private source or claim that a wrapper contains the original app's
  source code.

The APK is a compatible launcher/wrapper, not a way to extract an AI Studio
project. App features that require Google sign-in, APIs, cookies, or unsupported
browser capabilities continue to depend on Google's hosted app and browser.
Never put Gemini API keys in a client app; keys found in a public preview should
be considered exposed and rotated.

## Build the Android app

Push to `main` or run **Build AI Studio APK** from Actions. For a link-specific
default screen, manually dispatch the workflow with the optional `app_url`
input. The workflow builds the React UI, syncs Capacitor, assembles the Android
APK, and uploads it as an artifact.

## Enable public link inspection

Deploy `render.yaml` to Render to create the FastAPI inspector. Then set the
repository Actions variable `AI_STUDIO_API_URL` to the deployed service URL.
Without that variable, link syntax is still checked locally, but public access
cannot be independently confirmed by the APK.

The inspector only requests HTTPS URLs on the official AI Studio app-share
hosts, follows redirects only to approved Google hosts, has a response size
limit, and never accepts credentials or cookies. It does not fetch/export
project source. The original ULTRA AI AGENT project remains in
[`ULTRA_AI_AGENT_V4_APK_Ready.zip`](ULTRA_AI_AGENT_V4_APK_Ready.zip).

## Enable server-assisted APK downloads

Set these Render environment variables to allow `BUILD ANDROID APK` to start
and poll GitHub Actions, then stream the finished APK to the app:

- `GITHUB_TOKEN`: a fine-grained GitHub token with Actions read/write permission
  for this repository.
- `GITHUB_REPOSITORY`: `ajadgupta568-hue/ULTRA-AI-AGENT`.
- `GITHUB_BUILD_BRANCH`: the branch containing the Android workflow.

When `VITE_API_BASE_URL` is set to the deployed inspector, the button starts a
real workflow and polls it. The backend extracts `app-debug.apk` from the
GitHub Actions artifact ZIP and streams it to the browser. It never receives or
stores Google passwords or AI Studio source. The token remains on the server.

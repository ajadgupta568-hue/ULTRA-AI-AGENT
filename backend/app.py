import asyncio
import io
import os
import re
import zipfile
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

AI_STUDIO_HOSTS = {"ai.studio", "aistudio.google.com"}
GOOGLE_LOGIN_HOSTS = {"accounts.google.com", "accounts.googleusercontent.com"}
APP_PATH = re.compile(r"^/apps/([A-Za-z0-9_-]{6,128})/?$")
API_KEY_PATTERN = re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")
MAX_REDIRECTS = 5
MAX_HTML_BYTES = 512_000

app = FastAPI(title="AI Studio Share Link Inspector", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class InspectRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class TitleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "title":
            self.in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.parts.append(data)


def validate_share_url(raw_url: str) -> str:
    try:
        parsed = urlsplit(raw_url.strip())
        host = (parsed.hostname or "").lower()
        path = parsed.path or ""
        if (
            parsed.scheme != "https"
            or host not in AI_STUDIO_HOSTS
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 443)
            or not APP_PATH.fullmatch(path)
        ):
            raise ValueError
    except (ValueError, UnicodeError):
        raise HTTPException(
            status_code=400,
            detail="Use an official HTTPS Google AI Studio app share link.",
        ) from None
    return parsed.geturl()


def safe_redirect_url(current: str, location: str) -> str | None:
    target = urljoin(current, location)
    try:
        parsed = urlsplit(target)
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or host not in AI_STUDIO_HOSTS | GOOGLE_LOGIN_HOSTS
        or port not in (None, 443)
    ):
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    return target


async def read_limited(response: httpx.Response) -> bytes:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        remaining = MAX_HTML_BYTES - len(body)
        body.extend(chunk[:remaining])
        if len(body) >= MAX_HTML_BYTES:
            break
    return bytes(body)


def github_config() -> tuple[str, str, str] | None:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    repository = os.getenv("GITHUB_REPOSITORY", "").strip()
    branch = os.getenv("GITHUB_BUILD_BRANCH", "main").strip()
    if not token or not repository:
        return None
    return token, repository, branch


class BuildRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class ChatTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=4000)


class AssistantChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)


def make_result(
    status: str,
    app_name: str | None,
    warning: str | None = None,
) -> dict:
    return {
        "access_status": status,
        "app_name": app_name,
        "source_available": False,
        "source_message": (
            "The public share page does not provide an authorized source-code export. "
            "No source was downloaded."
        ),
        "apk_method": (
            "A hosted preview can be opened in the signed-in browser or wrapped as "
            "a WebView/Capacitor app. The wrapper does not contain the original source."
        ),
        "warning": warning,
    }


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/assistant/status")
async def assistant_status() -> dict[str, str | bool]:
    return {
        "configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "model": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
    }


@app.post("/api/assistant/chat")
async def assistant_chat(request: AssistantChatRequest) -> dict[str, str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Assistant is not configured. Add GEMINI_API_KEY to the backend environment.",
        )

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    contents = [
        {
            "role": "model" if turn.role == "assistant" else "user",
            "parts": [{"text": turn.content.strip()}],
        }
        for turn in request.history[-16:]
    ]
    contents.append({"role": "user", "parts": [{"text": request.message.strip()}]})
    payload = {
        "systemInstruction": {
            "parts": [
                {
                    "text": (
                        "You are ULTRA AI Agent, a helpful personal assistant. "
                        "Reply naturally and concisely in the language used by the user, "
                        "including Hindi or Hinglish. Do not claim to control the device "
                        "or perform actions unless a tool explicitly confirms it."
                    )
                }
            ]
        },
        "contents": contents,
        "generationConfig": {"temperature": 0.6, "maxOutputTokens": 2048},
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0)) as client:
            response = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": api_key},
                json=payload,
            )
        if response.status_code == 429:
            raise HTTPException(
                status_code=429,
                detail="Gemini request limit reached. Try again shortly.",
            )
        if response.status_code in (401, 403):
            raise HTTPException(
                status_code=503,
                detail="Gemini backend credentials are invalid or not authorized.",
            )
        response.raise_for_status()
        data = response.json()
        answer = "".join(
            part.get("text", "")
            for part in data["candidates"][0]["content"]["parts"]
            if isinstance(part.get("text"), str)
        ).strip()
        if not answer:
            raise HTTPException(
                status_code=502,
                detail="Gemini returned no text for this reply.",
            )
        return {"reply": answer, "model": model}
    except HTTPException:
        raise
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Gemini response timed out.") from None
    except httpx.HTTPStatusError:
        raise HTTPException(
            status_code=502,
            detail="Gemini could not complete the request.",
        ) from None
    except (KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(
            status_code=502,
            detail="Gemini returned an unreadable response.",
        ) from None


@app.post("/api/inspect")
async def inspect_link(request: InspectRequest) -> dict:
    current = validate_share_url(request.url)

    try:
        async with asyncio.timeout(20.0):
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(8.0),
                follow_redirects=False,
                headers={"User-Agent": "UltraAppDownloader-LinkCheck/1.0"},
            ) as client:
                for _ in range(MAX_REDIRECTS + 1):
                    if (urlsplit(current).hostname or "").lower() in GOOGLE_LOGIN_HOSTS:
                        return make_result(
                            "login_required",
                            None,
                            "Google sign-in is required. Sign in through Google's official page.",
                        )

                    async with client.stream("GET", current) as response:
                        if response.is_redirect:
                            location = response.headers.get("location")
                            if not location:
                                return make_result("unknown", None, "The preview returned an incomplete redirect.")
                            next_url = safe_redirect_url(current, location)
                            if next_url is None:
                                return make_result(
                                    "unknown",
                                    None,
                                    "The preview redirected outside the supported Google domains; it was not followed.",
                                )
                            current = next_url
                            continue

                        if response.status_code in (401, 403):
                            return make_result(
                                "restricted",
                                None,
                                "The server denied public access. Owner authorization may be needed.",
                            )
                        if response.status_code == 404:
                            return make_result("unavailable", None, "The shared app was not found.")
                        if response.status_code >= 400:
                            return make_result(
                                "unknown",
                                None,
                                f"Google returned HTTP {response.status_code}; access could not be confirmed.",
                            )

                        content_type = response.headers.get("content-type", "").lower()
                        if "text/html" not in content_type:
                            return make_result("unknown", None, "The preview did not return an HTML page.")

                        page = (await read_limited(response)).decode("utf-8", errors="replace")
                        lower_page = page.lower()
                        login_indicators = (
                            "sign in to continue",
                            "sign in with google",
                            "/v3/signin/identifier",
                            "name=\"identifier\"",
                            "you need access",
                        )
                        if any(indicator in lower_page for indicator in login_indicators):
                            return make_result(
                                "login_required",
                                None,
                                "The response appears to require Google sign-in. No sign-in was attempted.",
                            )

                        title = TitleParser()
                        title.feed(page)
                        app_name = " ".join(" ".join(title.parts).split())[:160] or None
                        warning = (
                            "A Gemini API-key-shaped value appears in the public page. "
                            "Treat it as exposed and rotate it; this service does not return the value."
                            if API_KEY_PATTERN.search(page)
                            else "Credential scanning was limited to the initial HTML; referenced scripts and backend traffic were not inspected."
                        )
                        return make_result("public", app_name, warning)
    except TimeoutError:
        return make_result("unknown", None, "The public preview request exceeded the inspection time limit.")
    except httpx.TimeoutException:
        return make_result("unknown", None, "The public preview request timed out.")
    except httpx.HTTPError:
        return make_result("unknown", None, "The public preview could not be reached.")

    return make_result("unknown", None, "The preview exceeded the redirect limit.")


@app.post("/api/build")
async def start_build(request: BuildRequest) -> dict:
    app_url = validate_share_url(request.url)
    config = github_config()
    if config is None:
        raise HTTPException(
            status_code=503,
            detail="Server build is not configured. Configure GITHUB_TOKEN and GITHUB_REPOSITORY.",
        )
    token, repository, branch = config
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(15.0),
        headers=headers,
    ) as client:
        list_response = await client.get(
            f"https://api.github.com/repos/{repository}/actions/runs",
            params={"branch": branch, "event": "workflow_dispatch", "per_page": 5},
        )
        list_response.raise_for_status()
        previous_ids = {
            int(run["id"])
            for run in list_response.json().get("workflow_runs", [])
        }

        dispatch_response = await client.post(
            f"https://api.github.com/repos/{repository}/actions/workflows/android.yml/dispatches",
            json={"ref": branch, "inputs": {"app_url": app_url}},
        )
        if dispatch_response.status_code not in (204, 201):
            raise HTTPException(
                status_code=502,
                detail=f"GitHub could not start the APK build (HTTP {dispatch_response.status_code}).",
            )

        run_id: int | None = None
        for _ in range(12):
            await asyncio.sleep(2)
            latest_response = await client.get(
                f"https://api.github.com/repos/{repository}/actions/runs",
                params={"branch": branch, "event": "workflow_dispatch", "per_page": 10},
            )
            latest_response.raise_for_status()
            for run in latest_response.json().get("workflow_runs", []):
                run_id_candidate = int(run["id"])
                if run_id_candidate not in previous_ids:
                    run_id = run_id_candidate
                    break
            if run_id is not None:
                break

    if run_id is None:
        raise HTTPException(
            status_code=202,
            detail="The APK build was requested, but GitHub has not exposed its run ID yet.",
        )
    return {
        "run_id": run_id,
        "status_url": f"/api/build/{run_id}",
        "download_url": f"/api/build/{run_id}/download",
    }


@app.get("/api/build/{run_id}")
async def get_build_status(run_id: int) -> dict:
    config = github_config()
    if config is None:
        raise HTTPException(status_code=503, detail="Server build is not configured.")
    token, repository, _ = config
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0), headers=headers) as client:
        response = await client.get(
            f"https://api.github.com/repos/{repository}/actions/runs/{run_id}"
        )
        response.raise_for_status()
        run = response.json()
        artifact = None
        if run.get("status") == "completed" and run.get("conclusion") == "success":
            artifacts_response = await client.get(
                f"https://api.github.com/repos/{repository}/actions/runs/{run_id}/artifacts",
                params={"per_page": 100},
            )
            artifacts_response.raise_for_status()
            for item in artifacts_response.json().get("artifacts", []):
                if not item.get("expired") and str(item.get("name", "")).startswith(
                    "ULTRA-AI-AGENT-APK"
                ):
                    artifact = {
                        "id": int(item["id"]),
                        "name": item["name"],
                        "size": int(item.get("size_in_bytes", 0)),
                    }
                    break
    return {
        "run_id": run_id,
        "status": run.get("status"),
        "conclusion": run.get("conclusion"),
        "web_url": run.get("html_url"),
        "artifact": artifact,
        "download_url": (
            f"/api/build/{run_id}/download" if artifact is not None else None
        ),
    }


@app.get("/api/build/{run_id}/download")
async def download_build(run_id: int) -> StreamingResponse:
    status = await get_build_status(run_id)
    artifact = status.get("artifact")
    if status.get("status") != "completed" or status.get("conclusion") != "success":
        raise HTTPException(status_code=409, detail="The APK build is not complete.")
    if artifact is None:
        raise HTTPException(status_code=404, detail="The APK artifact was not found.")

    config = github_config()
    if config is None:
        raise HTTPException(status_code=503, detail="Server build is not configured.")
    token, repository, _ = config
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(60.0),
        headers=headers,
        follow_redirects=True,
    ) as client:
        artifact_response = await client.get(
            f"https://api.github.com/repos/{repository}/actions/artifacts/{artifact['id']}/zip"
        )
        artifact_response.raise_for_status()

    try:
        with zipfile.ZipFile(io.BytesIO(artifact_response.content)) as archive:
            candidates = [
                name
                for name in archive.namelist()
                if name.lower().endswith(".apk")
            ]
            if not candidates:
                raise HTTPException(status_code=404, detail="The artifact contains no APK.")
            apk = archive.read(candidates[0])
    except zipfile.BadZipFile:
        raise HTTPException(status_code=502, detail="GitHub returned an invalid artifact ZIP.") from None

    return StreamingResponse(
        io.BytesIO(apk),
        media_type="application/vnd.android.package-archive",
        headers={"Content-Disposition": 'attachment; filename="ultra-app-downloader.apk"'},
    )

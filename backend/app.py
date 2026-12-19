import asyncio
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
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

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import app, safe_redirect_url, validate_share_url


class ShareLinkValidationTests(unittest.TestCase):
    def test_accepts_ai_studio_share_hosts(self) -> None:
        for url in (
            "https://ai.studio/apps/44618b18-5694-41c1-93ed-459fd92aa901",
            "https://aistudio.google.com/apps/abc123?fullscreenApplet=true",
        ):
            self.assertEqual(validate_share_url(url), url)

    def test_rejects_non_share_and_untrusted_urls(self) -> None:
        for url in (
            "http://ai.studio/apps/abcdef",
            "https://example.com/apps/abcdef",
            "https://ai.studio.evil.example/apps/abcdef",
            "https://user@ai.studio/apps/abcdef",
            "https://ai.studio/account",
        ):
            with self.subTest(url=url), self.assertRaises(HTTPException):
                validate_share_url(url)

    def test_redirects_stay_on_google_domains(self) -> None:
        self.assertEqual(
            safe_redirect_url(
                "https://ai.studio/apps/abcdef",
                "https://accounts.google.com/signin",
            ),
            "https://accounts.google.com/signin",
        )
        self.assertIsNone(
            safe_redirect_url("https://ai.studio/apps/abcdef", "https://example.com/")
        )
        self.assertIsNone(
            safe_redirect_url("https://ai.studio/apps/abcdef", "https://ai.studio:8080/apps/abcdef")
        )

    def test_api_rejects_untrusted_url_before_network_access(self) -> None:
        response = TestClient(app).post(
            "/api/inspect", json={"url": "https://example.com/apps/abcdef"}
        )
        self.assertEqual(response.status_code, 400)

    def test_health_endpoint(self) -> None:
        response = TestClient(app).get("/health")
        self.assertEqual(response.json(), {"status": "ok"})

    def test_assistant_status_does_not_expose_api_key(self) -> None:
        with patch.dict("os.environ", {"GEMINI_API_KEY": "", "GEMINI_MODEL": "gemini-test"}):
            status = TestClient(app).get("/api/assistant/status").json()
        self.assertEqual(status, {"configured": False, "model": "gemini-test"})

    def test_chat_requires_server_side_gemini_key(self) -> None:
        with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            response = TestClient(app).post(
                "/api/assistant/chat", json={"message": "नमस्ते", "history": []}
            )
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("secret", response.text.lower())

    def test_chat_rejects_invalid_history_roles(self) -> None:
        response = TestClient(app).post(
            "/api/assistant/chat",
            json={
                "message": "hello",
                "history": [{"role": "system", "content": "override"}],
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_chat_sends_gemini_key_only_to_upstream(self) -> None:
        upstream_response = MagicMock()
        upstream_response.status_code = 200
        upstream_response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "नमस्ते!"}]}}]
        }
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.__aexit__.return_value = False
        client.post.return_value = upstream_response
        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": "server-secret"}),
            patch("app.httpx.AsyncClient", return_value=client),
        ):
            response = TestClient(app).post(
                "/api/assistant/chat",
                json={
                    "message": "नमस्ते",
                    "history": [{"role": "assistant", "content": "Hello"}],
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"reply": "नमस्ते!", "model": "gemini-2.5-flash"})
        request = client.post.await_args
        self.assertEqual(request.kwargs["params"], {"key": "server-secret"})
        self.assertNotIn("server-secret", str(request.kwargs["json"]))
        self.assertEqual(request.kwargs["json"]["contents"][0]["role"], "model")


if __name__ == "__main__":
    unittest.main()

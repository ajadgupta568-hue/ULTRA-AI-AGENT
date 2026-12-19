import unittest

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


if __name__ == "__main__":
    unittest.main()

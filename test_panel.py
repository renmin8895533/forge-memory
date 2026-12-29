"""Run without network access. The public panel is a strict allowlist, not the archive API."""

import hashlib
import os
import secrets
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from panel.server import COOKIE, app


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.key = secrets.token_urlsafe(24)
        self.origin = "https://reader.example:8443"
        self.token = secrets.token_hex(32)
        self.enterContext(
            patch.dict(
                os.environ,
                PANEL_ORIGIN=self.origin,
                FORGE_TOKEN=self.token,
                PANEL_LOGIN_SHA256=hashlib.sha256(self.key.encode()).hexdigest(),
            )
        )
        self.client = self.enterContext(TestClient(app, base_url=self.origin))
        self.backend = AsyncMock(return_value=httpx.Response(200, json={"ready": True}))
        self.enterContext(patch.object(app.state.api, "post", self.backend))
        self.headers = {"Origin": self.origin, "X-Forge-Panel": "1"}

    def post(self, path="request", payload=None):
        return self.client.post(
            "/forge/" + path, headers=self.headers, json=payload or {"book": "书", "action": "status"}
        )

    def test_revalidate_assets_only(self):
        asset = self.client.get("/forge/app.js", headers={"Accept-Encoding":"gzip"})
        self.assertEqual(asset.headers["content-encoding"], "gzip")
        self.assertIn("must-revalidate", asset.headers["cache-control"])
        etag = asset.headers["etag"]
        cached = self.client.get("/forge/app.js", headers={"If-None-Match": "W/"+etag})
        self.assertEqual((cached.status_code, cached.content), (304,b""))
        for path in ("", "session"):
            self.assertIn("no-store", self.client.get("/forge/"+path).headers["cache-control"])
        self.login()
        self.assertIn("no-store", self.post().headers["cache-control"])

    def login(self):
        r = self.post("login", {"code": self.key})
        self.assertEqual(r.status_code, 200)
        self.headers["X-Forge-CSRF"] = r.json()["csrf"]
        return r

    def test_static_files_and_no_secrets(self):
        for name in ("", "app.js", "antigravity.js", "style.css", "river.svg", "mark.svg"):
            r = self.client.get("/forge/" + name)
            self.assertEqual(r.status_code, 200)
            self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
            self.assertNotIn(self.token, r.text)
            self.assertNotIn(self.key, r.text)
        for name in ("server.py", "memory", "health", "bridge/claim", "../.env", "openapi.json"):
            self.assertEqual(self.client.get("/forge/" + name).status_code, 404)
        self.assertEqual(self.post().status_code, 401)
        self.assertEqual(self.client.get("/forge/session").json()["csrf"], "")
        self.backend.assert_not_called()

    def test_login_origin_expiry_and_logout(self):
        self.headers["Origin"] = "https://evil.example"
        self.assertEqual(self.post("login", {"code": self.key}).status_code, 403)
        self.headers["Origin"] = self.origin
        r = self.login()
        for flag in ("HttpOnly", "Secure", "SameSite=strict", "Path=/forge/"):
            self.assertIn(flag, r.headers["set-cookie"])
        good = self.headers.pop("X-Forge-CSRF")
        self.assertEqual(self.post().status_code, 403)
        self.headers["X-Forge-CSRF"] = good
        self.assertEqual(self.post().json(), {"ready": True})
        session = self.client.cookies.get(COOKIE)
        app.state.access.sessions[session].seen -= 2800
        self.assertEqual(self.post().status_code, 401)
        self.login()
        self.assertEqual(self.post("logout").status_code, 200)
        self.assertEqual(self.post().status_code, 401)

    def test_lockout(self):
        for _ in range(8):
            self.assertEqual(self.post("login", {"code": "bad"}).status_code, 401)
        self.assertEqual(self.post("login", {"code": "bad"}).status_code, 429)

    def test_no_host_writes_or_implicit_model_calls(self):
        self.login()
        for op in (
            "record",
            "draft",
            "blind",
            "sync",
            "accept",
            "done",
            "begin",
            "batch",
            "/bridge/claim",
        ):
            self.assertEqual(self.post(payload={"action": op}).status_code, 403)
        for op in ("resume", "extract", "probe"):
            self.assertEqual(self.post(payload={"action": op}).status_code, 409)
        self.assertEqual(self.post(payload={"action": "extract", "confirm": True}).status_code, 422)
        self.backend.assert_not_called()
        self.backend.return_value = httpx.Response(500, text=self.token)
        res = self.post()
        self.assertEqual(res.status_code, 502)
        self.assertNotIn(self.token, res.text)

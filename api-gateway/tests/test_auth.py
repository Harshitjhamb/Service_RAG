"""Run from api-gateway/:  python -m unittest discover -s tests

Uses the real settings service from this repository, so the two services cannot drift apart.
"""

import importlib.util
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

from fastapi.testclient import TestClient
import h11
import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(HERE, "..", "..", "settings-service")
sys.path.insert(0, os.path.join(HERE, ".."))

import dependencies  # noqa: E402
import main  # noqa: E402
from routers import auth as auth_routes  # noqa: E402

OWNER = {"username": "asha", "password": "correct horse"}
SITE = {"Origin": "http://localhost:3000"}


class StrictTransport(httpx.ASGITransport):
    """Refuses what a real connection refuses, such as the header "Authorization: Bearer " without a token"""

    async def handle_async_request(self, request):
        h11.Request(method=request.method, target=request.url.raw_path, headers=request.headers.raw)
        return await super().handle_async_request(request)


def load_settings_service():
    sys.path.append(SETTINGS)
    spec = importlib.util.spec_from_file_location("settings_main", os.path.join(SETTINGS, "main.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GatewayAuthTests(unittest.TestCase):
    def setUp(self):
        folder, start = tempfile.TemporaryDirectory(), os.getcwd()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, start)
        os.chdir(folder.name)  # the settings service keeps its files in ./data
        os.mkdir("data")
        settings = load_settings_service()
        import auth
        auth.init_auth_tables()
        auth.throttle, auth.recovery_throttle = auth.LoginThrottle(), auth.LoginThrottle()
        self.use_settings(StrictTransport(app=settings.app))
        self.browser = TestClient(main.app, headers=SITE)

    def use_settings(self, transport):
        client = httpx.AsyncClient(transport=transport, base_url="http://settings-service:8007")
        for module in (dependencies, auth_routes):
            patcher = mock.patch.object(module, "auth_client", client)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_every_route_needs_a_login(self):
        checked = 0
        for route in main.app.routes:
            path = re.sub(r"\{[^}]+\}", "1", route.path)
            if path in ("/", "/health") or path.startswith("/api/auth/"):
                continue
            for method in route.methods - {"HEAD", "OPTIONS"}:
                reply = self.browser.request(method, path, json={})
                self.assertEqual(reply.status_code, 401, f"{method} {path}")
                checked += 1
        self.assertGreater(checked, 20)

    def test_sign_up_login_and_logout(self):
        self.assertEqual(self.browser.get("/api/auth/status").json(), {"setup_needed": True, "username": None})
        created = self.browser.post("/api/auth/setup", json=OWNER)
        self.assertEqual(set(created.json()), {"username", "recovery_code"})  # the token is only in the cookie
        cookie = created.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertEqual(self.browser.get("/api/auth/status").json(), {"setup_needed": False, "username": "asha"})
        self.assertEqual(self.browser.get("/api/chat/info").status_code, 200)

        stolen = dict(self.browser.cookies)
        self.assertEqual(self.browser.post("/api/auth/logout").status_code, 200)
        self.assertEqual(self.browser.get("/api/chat/info").status_code, 401)
        self.assertEqual(TestClient(main.app, cookies=stolen).get("/api/chat/info").status_code, 401)

        self.assertEqual(self.browser.post("/api/auth/login", json=OWNER).status_code, 200)
        self.assertEqual(self.browser.get("/api/chat/info").status_code, 200)

    def test_refusals_keep_their_message(self):
        self.browser.post("/api/auth/setup", json=OWNER)
        other = TestClient(main.app, headers=SITE)
        second = other.post("/api/auth/setup", json={"username": "intruder", "password": "long enough"})
        self.assertEqual(second.status_code, 409)
        wrong = other.post("/api/auth/login", json={**OWNER, "password": "wrong"})
        self.assertEqual((wrong.status_code, wrong.json()["detail"]), (401, "Wrong username or password."))
        self.assertNotIn("set-cookie", wrong.headers)
        for _ in range(4):
            other.post("/api/auth/login", json={**OWNER, "password": "wrong"})
        self.assertEqual(other.post("/api/auth/login", json=OWNER).status_code, 429)

    def test_forgotten_password(self):
        code = self.browser.post("/api/auth/setup", json=OWNER).json()["recovery_code"]
        other = TestClient(main.app, headers=SITE)
        wrong = other.post("/api/auth/recover", json={"code": "WRONG", "password": "a new password"})
        self.assertEqual((wrong.status_code, wrong.json()["detail"]), (400, "That recovery code is not right."))
        self.assertNotIn("set-cookie", wrong.headers)
        reply = other.post("/api/auth/recover", json={"code": code, "password": "a new password"})
        self.assertEqual((reply.status_code, reply.json()["username"]), (200, "asha"))
        self.assertNotIn(reply.json()["recovery_code"], (None, code))
        self.assertEqual(other.get("/api/chat/info").status_code, 200)
        self.assertEqual(self.browser.get("/api/chat/info").status_code, 401)  # logged out everywhere else
        again = other.post("/api/auth/login", json={**OWNER, "password": "a new password"})
        self.assertEqual((again.status_code, again.json()["recovery_code"]), (200, None))

    def test_account_changes_need_a_login_and_the_password(self):
        change = {"current_password": OWNER["password"], "new_password": "a new password"}
        confirm = {"password": OWNER["password"]}
        old_code = self.browser.post("/api/auth/setup", json=OWNER).json()["recovery_code"]
        stranger = TestClient(main.app, headers=SITE)
        for path, body in (("change-password", change), ("recovery-code", confirm)):
            self.assertEqual(stranger.post(f"/api/auth/{path}", json=body).status_code, 401)
        wrong = self.browser.post("/api/auth/change-password", json={**change, "current_password": "wrong"})
        self.assertEqual((wrong.status_code, wrong.json()["detail"]), (403, "The current password is wrong."))
        self.assertEqual(self.browser.post("/api/auth/recovery-code", json={"password": "wrong"}).status_code, 403)

        new_code = self.browser.post("/api/auth/recovery-code", json=confirm).json()["recovery_code"]
        self.assertNotIn(new_code, (None, old_code))
        self.assertEqual(self.browser.post("/api/auth/change-password", json=change).status_code, 200)
        self.assertEqual(self.browser.get("/api/chat/info").status_code, 200)  # still logged in here
        self.assertEqual(stranger.post("/api/auth/login", json=OWNER).status_code, 401)

    def test_made_up_cookies_are_refused(self):
        forged = TestClient(main.app, cookies={dependencies.SESSION_COOKIE: "made-up"})
        self.assertEqual(forged.get("/api/documents").status_code, 401)

    def test_other_websites_cannot_act_for_the_user(self):
        self.browser.post("/api/auth/setup", json=OWNER)
        reply = self.browser.post("/api/cache/clear", headers={"Origin": "https://evil.example"})
        self.assertEqual(reply.status_code, 403)
        reply = self.browser.get("/api/chat/info", headers={"Origin": "https://evil.example"})
        self.assertNotIn("access-control-allow-origin", reply.headers)

    def test_refusals_are_readable_by_the_frontend(self):
        reply = self.browser.get("/api/documents")
        self.assertEqual(reply.headers["access-control-allow-origin"], SITE["Origin"])

    def test_nobody_gets_in_while_the_settings_service_is_down(self):
        self.browser.post("/api/auth/setup", json=OWNER)

        def down(request):
            raise httpx.ConnectError("down")

        self.use_settings(httpx.MockTransport(down))
        for path in ("/api/chat/info", "/api/auth/status"):
            self.assertEqual(self.browser.get(path).status_code, 503)
        self.assertEqual(self.browser.post("/api/auth/login", json=OWNER).status_code, 503)


if __name__ == "__main__":
    unittest.main()

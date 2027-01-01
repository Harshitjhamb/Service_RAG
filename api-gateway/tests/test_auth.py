"""Run from api-gateway/:  python -m unittest discover -s tests

Uses the real settings and storage services from this repository, so the services cannot drift apart.
"""

import importlib
import json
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
sys.path.insert(0, os.path.join(HERE, ".."))

import dependencies  # noqa: E402
import main  # noqa: E402
from routers import auth as auth_routes  # noqa: E402

PASSWORD = "correct horse"
SITE = {"Origin": "http://localhost:3000"}


class StrictTransport(httpx.ASGITransport):
    """Refuses what a real connection refuses, such as the header "Authorization: Bearer " without a token"""

    async def handle_async_request(self, request):
        h11.Request(method=request.method, target=request.url.raw_path, headers=request.headers.raw)
        return await super().handle_async_request(request)


def load_service(folder, *names):
    """Import another service's modules. Both services have a main.py, a models.py and so on."""
    path = os.path.join(HERE, "..", "..", folder)
    hidden = {name: sys.modules.pop(name) for name in list(sys.modules)
              if name.split(".")[0] in ("main", "models", "database", "routes", "middleware")}
    sys.path.insert(0, path)
    try:
        return [importlib.import_module(name) for name in names]
    finally:
        sys.path.remove(path)
        for name in list(sys.modules):
            if name.split(".")[0] in ("main", "models", "database", "routes", "middleware"):
                del sys.modules[name]
        sys.modules.update(hidden)


SETTINGS, ACCOUNTS = load_service("settings-service", "main", "auth")
STORAGE, DATABASE = load_service("storage-service", "main", "database")


class GatewayTests(unittest.TestCase):
    def setUp(self):
        folder, start = tempfile.TemporaryDirectory(), os.getcwd()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, start)
        os.chdir(folder.name)  # the services keep their files in ./data
        os.mkdir("data")
        ACCOUNTS.init_auth_tables()
        DATABASE.init_storage()
        ACCOUNTS.password_throttle, ACCOUNTS.answer_throttle = ACCOUNTS.Throttle(60), ACCOUNTS.Throttle(900)
        self.use_settings(StrictTransport(app=SETTINGS.app))

        self.forwarded = []
        main.service_registry.services.clear()
        for name in ("storage", "documents", "trees", "queries", "chat", "cache", "settings"):
            client = main.service_registry.register(name, f"http://{name}")
            transport = StrictTransport(app=STORAGE.app) if name == "storage" else httpx.MockTransport(self.other_service)
            client.async_client = httpx.AsyncClient(transport=transport, base_url=f"http://{name}")

        self.asha, self.ben = self.browser(), self.browser()

    def other_service(self, request):
        self.forwarded.append((request.url.host, request.url.path, dict(request.url.params)))
        return httpx.Response(200, json={})

    def use_settings(self, transport):
        client = httpx.AsyncClient(transport=transport, base_url="http://settings-service:8007")
        for module in (dependencies, auth_routes):
            patcher = mock.patch.object(module, "auth_client", client)
            patcher.start()
            self.addCleanup(patcher.stop)

    def browser(self):
        return TestClient(main.app, headers=SITE)

    def sign_up(self, browser, username):
        form = {"username": username, "password": PASSWORD, "question": "First pet?", "answer": "Rex"}
        return browser.post("/api/auth/signup", json=form)

    def log_in(self, browser, username, password=PASSWORD):
        return browser.post("/api/auth/login", json={"username": username, "password": password})

    def storage(self, path, **body):
        return TestClient(STORAGE.app).post(path, json=body).json()["id"]

    def routes(self):
        for path, methods in main.app.openapi()["paths"].items():
            for method in methods:
                yield method.upper(), path
        for path in ("/docs", "/docs/oauth2-redirect", "/openapi.json", "/redoc"):
            yield "GET", path

    # ---- logging in

    def test_every_route_needs_a_login(self):
        checked = 0
        for method, path in self.routes():
            if path in ("/", "/health") or path.startswith("/api/auth/"):
                continue
            reply = self.asha.request(method, re.sub(r"\{[^}]+\}", "1", path), json={})
            self.assertEqual(reply.status_code, 401, f"{method} {path}")
            checked += 1
        self.assertGreater(checked, 20)
        self.assertEqual(self.forwarded, [])

    def test_sign_up_login_and_logout(self):
        self.assertEqual(self.asha.get("/api/auth/status").json(), {"has_accounts": False, "needs_signup_code": False, "user": None})
        created = self.sign_up(self.asha, "asha")
        asha = {"id": 1, "username": "asha", "is_admin": True, "has_security_question": True}
        self.assertEqual(created.json(), asha)  # the token is only in the cookie
        cookie = created.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertEqual(self.asha.get("/api/auth/status").json(), {"has_accounts": True, "needs_signup_code": False, "user": asha})
        self.assertEqual(self.asha.get("/api/chat/info").status_code, 200)

        stolen = dict(self.asha.cookies)
        self.assertEqual(self.asha.post("/api/auth/logout").status_code, 200)
        self.assertEqual(self.asha.get("/api/chat/info").status_code, 401)
        self.assertEqual(TestClient(main.app, cookies=stolen).get("/api/chat/info").status_code, 401)

        self.assertEqual(self.log_in(self.asha, "asha").status_code, 200)
        self.assertEqual(self.asha.get("/api/chat/info").status_code, 200)

    def test_refusals_keep_their_message(self):
        self.sign_up(self.asha, "asha")
        taken = self.sign_up(self.ben, "ASHA")
        self.assertEqual((taken.status_code, taken.json()["detail"]), (409, "That username is taken."))
        wrong = self.log_in(self.ben, "asha", "wrong")
        self.assertEqual((wrong.status_code, wrong.json()["detail"]), (401, "Wrong username or password."))
        self.assertNotIn("set-cookie", wrong.headers)
        for _ in range(4):
            self.log_in(self.ben, "asha", "wrong")
        self.assertEqual(self.log_in(self.ben, "asha").status_code, 429)

    def test_the_sign_up_form_is_checked_without_a_login(self):
        self.sign_up(self.asha, "asha")
        for username, password, expected in (("Asha", "asha2027", {"username_taken": True, "easy_to_guess": True}),
                                             ("ben", PASSWORD, {"username_taken": False, "easy_to_guess": False})):
            reply = self.ben.post("/api/auth/check", json={"username": username, "password": password})
            self.assertEqual((reply.status_code, reply.json()), (200, expected))

    def test_forgotten_password(self):
        self.sign_up(self.asha, "asha")
        other = self.browser()
        reply = other.post("/api/auth/forgot-password", json={"username": "asha"})
        self.assertEqual(reply.json(), {"question": "First pet?"})
        form = {"username": "asha", "answer": "Tom", "password": "a new password"}
        wrong = other.post("/api/auth/reset-password", json=form)
        self.assertEqual((wrong.status_code, wrong.json()["detail"]), (400, "That answer is not right."))
        self.assertNotIn("set-cookie", wrong.headers)
        reply = other.post("/api/auth/reset-password", json={**form, "answer": "rex"})
        self.assertEqual((reply.status_code, reply.json()["username"]), (200, "asha"))
        self.assertEqual(other.get("/api/chat/info").status_code, 200)
        self.assertEqual(self.asha.get("/api/chat/info").status_code, 401)  # logged out everywhere else

    def test_account_changes_need_a_login_and_the_password(self):
        self.sign_up(self.asha, "asha")
        change = {"current_password": PASSWORD, "new_password": "a new password"}
        question = {"question": "City?", "answer": "Pune", "password": PASSWORD}
        for path, form, password in (("security-question", question, "password"),
                                     ("change-password", change, "current_password")):
            self.assertEqual(self.ben.post(f"/api/auth/{path}", json=form).status_code, 401)
            wrong = self.asha.post(f"/api/auth/{path}", json={**form, password: "wrong"})
            self.assertEqual((wrong.status_code, wrong.json()["detail"]), (403, "The current password is wrong."))
            self.assertEqual(self.asha.post(f"/api/auth/{path}", json=form).status_code, 200)
        self.assertEqual(self.asha.get("/api/chat/info").status_code, 200)  # still logged in here
        self.assertEqual(self.log_in(self.ben, "asha").status_code, 401)

    def test_made_up_cookies_are_refused(self):
        forged = TestClient(main.app, cookies={dependencies.SESSION_COOKIE: "made-up"})
        self.assertEqual(forged.get("/api/documents").status_code, 401)

    def test_other_websites_cannot_act_for_the_user(self):
        self.sign_up(self.asha, "asha")
        reply = self.asha.post("/api/cache/clear", headers={"Origin": "https://evil.example"})
        self.assertEqual(reply.status_code, 403)
        reply = self.asha.get("/api/chat/info", headers={"Origin": "https://evil.example"})
        self.assertNotIn("access-control-allow-origin", reply.headers)

    def test_refusals_are_readable_by_the_frontend(self):
        reply = self.asha.get("/api/documents")
        self.assertEqual(reply.headers["access-control-allow-origin"], SITE["Origin"])

    def test_nobody_gets_in_while_the_settings_service_is_down(self):
        self.sign_up(self.asha, "asha")

        def down(request):
            raise httpx.ConnectError("down")

        self.use_settings(httpx.MockTransport(down))
        for path in ("/api/chat/info", "/api/auth/status"):
            self.assertEqual(self.asha.get(path).status_code, 503)
        self.assertEqual(self.log_in(self.asha, "asha").status_code, 503)

    # ---- what belongs to whom

    def test_users_see_only_their_own_documents_and_chats(self):
        self.sign_up(self.asha, "asha")
        self.sign_up(self.ben, "ben")
        doc = self.storage("/documents", owner_id=1, filename="resume.pdf", file_path="x", size=1)
        tree = self.storage("/trees", doc_id=doc, tree_data=[{"title": "Resume"}])
        # An owner in the request must not count
        chat = self.asha.post("/api/conversations", json={"title": "Hi", "doc_id": doc, "owner_id": 2}).json()["id"]
        self.storage(f"/conversations/{chat}/messages", role="user", content="Hi")

        def listed(browser):
            return (len(browser.get("/api/documents").json()["documents"]),
                    len(browser.get("/api/conversations").json()["conversations"]))

        self.assertEqual((listed(self.asha), listed(self.ben)), ((1, 1), (0, 0)))

        # Every route with an ID in it, so a new one cannot be forgotten
        ids = {"doc_id": doc, "tree_id": tree, "conv_id": chat, "page": 1}
        checked = 0
        for method, path in sorted(self.routes()):
            if "{" not in path or "/emit/" in path:
                continue
            theirs = self.ben.request(method, path.format(**ids))
            missing = self.ben.request(method, re.sub(r"\{[^}]+\}", "999", path))
            self.assertEqual((theirs.status_code, theirs.json()), (404, missing.json()), f"{method} {path}")
            checked += 1
        self.assertEqual(checked, 10)
        question = {"question": "Name?", "document_id": doc}
        self.assertEqual(self.ben.post("/api/query", json=question).status_code, 404)
        self.assertEqual(self.forwarded, [])

        for path in (f"/api/documents/{doc}", f"/api/trees/{tree}", f"/api/trees/document/{doc}",
                     f"/api/conversations/{chat}"):
            self.assertEqual(self.asha.get(path).status_code, 200, path)
        self.assertEqual(self.asha.post("/api/query", json=question).status_code, 200)
        self.assertEqual(self.asha.post(f"/api/trees/generate/{doc}").status_code, 200)
        self.assertEqual(self.asha.delete(f"/api/conversations/{chat}").status_code, 200)
        self.assertEqual(self.asha.delete(f"/api/documents/{doc}").status_code, 200)
        self.assertEqual(listed(self.asha), (0, 0))

    def test_the_owner_can_read_the_pages(self):
        self.sign_up(self.asha, "asha")
        with open("data/book.pdf", "wb") as file:
            file.write(b"%PDF-1.7 pages")
        doc = self.storage("/documents", owner_id=1, filename="Füße & more.pdf", file_path="data/book.pdf", size=14)

        file = self.asha.get(f"/api/documents/{doc}/file")
        self.assertEqual((file.status_code, file.content), (200, b"%PDF-1.7 pages"))
        self.assertEqual(file.headers["content-type"], "application/pdf")
        self.assertEqual(file.headers["content-disposition"], "inline; filename*=UTF-8''F%C3%BC%C3%9Fe%20%26%20more.pdf")

        image = self.asha.get(f"/api/documents/{doc}/pages/3/image?width=800")
        self.assertEqual((image.status_code, image.headers["content-type"]), (200, "image/jpeg"))
        self.assertIn("private", image.headers["cache-control"])
        search = {"text": "An answer", "start": 1, "end": 2}
        self.assertEqual(self.asha.post(f"/api/documents/{doc}/passages", json=search).status_code, 200)
        self.assertEqual(self.forwarded, [("documents", f"/documents/{doc}/pages/3/image", {"width": "800"}),
                                          ("documents", f"/documents/{doc}/passages", {})])

        os.remove("data/book.pdf")
        self.assertEqual(self.asha.get(f"/api/documents/{doc}/file").status_code, 404)

    def test_uploads_belong_to_the_user(self):
        self.sign_up(self.asha, "asha")
        self.sign_up(self.ben, "ben")
        self.ben.post("/api/documents/upload?owner_id=1", files={"file": ("a.pdf", b"%PDF", "application/pdf")})
        self.assertEqual(self.forwarded, [("documents", "/upload", {"owner_id": "2"})])

    def test_only_the_admin_manages_the_shared_settings(self):
        self.sign_up(self.asha, "asha")
        self.sign_up(self.ben, "ben")
        checked = 0
        for method, path in self.routes():
            if path.startswith(("/api/settings", "/api/usage", "/api/cache", "/api/stats", "/api/chat/emit")):
                path = path.format(event_type="tree-started")
                self.assertEqual(self.ben.request(method, path, json={}).status_code, 403, f"{method} {path}")
                checked += 1
        self.assertEqual(checked, 13)
        self.assertEqual(self.forwarded, [])
        self.assertEqual(self.asha.get("/api/settings/model").status_code, 200)

    def test_drive_is_offered_only_when_it_is_set_up(self):
        self.sign_up(self.asha, "asha")
        self.assertIsNone(self.asha.get("/api/drive/config").json())
        with mock.patch.multiple("routers.drive", CLIENT_ID="12-ab.apps.googleusercontent.com", API_KEY="key"):
            self.assertEqual(self.asha.get("/api/drive/config").json(),
                             {"client_id": "12-ab.apps.googleusercontent.com", "api_key": "key"})

    def test_outlines_come_without_text(self):
        self.sign_up(self.asha, "asha")
        doc = self.storage("/documents", owner_id=1, filename="resume.pdf", file_path="x", size=1)
        self.storage("/trees", doc_id=doc, tree_data=[{"title": "Resume", "text": "long"}])
        for query, tree in (("", [{"title": "Resume", "text": "long"}]), ("?outline=true", [{"title": "Resume"}])):
            self.assertEqual(self.asha.get(f"/api/trees/document/{doc}{query}").json()["tree_data"], tree)

    def test_a_failed_document_says_why(self):
        self.sign_up(self.asha, "asha")
        doc = self.storage("/documents", owner_id=1, filename="scan.pdf", file_path="x", size=1)
        scanned = httpx.MockTransport(lambda _: httpx.Response(422, json={"detail": "This PDF has no text layer."}))
        main.service_registry.get("trees").async_client = httpx.AsyncClient(transport=scanned, base_url="http://trees")
        reply = self.asha.post(f"/api/trees/generate/{doc}")
        self.assertEqual((reply.status_code, reply.json()["detail"]), (422, "This PDF has no text layer."))

    def test_a_daily_limit_says_so_and_is_asked_only_once(self):
        self.sign_up(self.asha, "asha")
        doc, asked = self.storage("/documents", owner_id=1, filename="a.pdf", file_path="x", size=1), []

        def refuse(request):
            asked.append(json.loads(request.content))
            return httpx.Response(429, json={"detail": "Limit reached."})

        main.service_registry.get("queries").async_client = httpx.AsyncClient(
            transport=httpx.MockTransport(refuse), base_url="http://queries")
        # An account cannot ask in the name of another one
        reply = self.asha.post("/api/query", json={"question": "Why?", "document_id": doc, "user_id": 2})
        self.assertEqual((reply.status_code, reply.json()["detail"]), (429, "Limit reached."))
        self.assertEqual([body["user_id"] for body in asked], [1])

    def test_paid_requests_are_never_repeated(self):
        with TestClient(main.app):
            for name in ("trees", "queries"):
                transport = main.service_registry.get(name).async_client._transport
                self.assertEqual(transport.retry.total, 0, name)

    def test_asking_for_missing_items_does_not_cut_off_everyone(self):
        self.sign_up(self.asha, "asha")
        for _ in range(8):
            self.assertEqual(self.asha.get("/api/documents/999").status_code, 404)
        self.assertEqual(self.asha.get("/api/documents").status_code, 200)


if __name__ == "__main__":
    unittest.main()

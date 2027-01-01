"""Run from chat-service/:  python -m unittest discover -s tests"""

import os
import sys
import unittest
from unittest import mock

from fastapi.testclient import TestClient
import httpx
from socketio.exceptions import ConnectionRefusedError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import main  # noqa: E402
import session  # noqa: E402
from handlers.connection import handle_connect  # noqa: E402
from handlers.query import handle_query  # noqa: E402

REAL_CLIENT = httpx.AsyncClient
COOKIE = {"HTTP_COOKIE": "theme=dark; service_rag_session=good"}


class ChatLoginTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.valid = {"good"}
        self.requests = []

        def answer(request):
            self.requests.append(request.url.path)
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            return httpx.Response(200 if token in self.valid else 401, json={})

        self.use_transport(httpx.MockTransport(answer))
        self.sio = mock.AsyncMock()
        self.sio.get_session.return_value = {"token": "good"}

    def use_transport(self, transport):
        patcher = mock.patch.object(httpx, "AsyncClient", lambda **kw: REAL_CLIENT(transport=transport, **kw))
        patcher.start()
        self.addCleanup(patcher.stop)

    def events(self):
        return [call.args[0] for call in self.sio.emit.await_args_list]

    async def test_connection_with_a_login(self):
        await handle_connect(self.sio, "s1", COOKIE)
        self.sio.save_session.assert_awaited_once_with("s1", {"token": "good"})
        self.assertEqual(self.events(), ["connected"])

    async def test_connection_without_a_login_is_refused(self):
        for environ in ({}, {"HTTP_COOKIE": "theme=dark"}, {"HTTP_COOKIE": "service_rag_session=made-up"}):
            with self.assertRaises(ConnectionRefusedError):
                await handle_connect(self.sio, "s1", environ)
        self.assertEqual(self.events(), [])

    async def test_nobody_gets_in_while_the_settings_service_is_down(self):
        def down(request):
            raise httpx.ConnectError("down")

        self.use_transport(httpx.MockTransport(down))
        self.assertFalse(await session.is_logged_in("good"))

    async def test_questions_stop_when_the_login_ends(self):
        self.valid.clear()
        await handle_query(self.sio, "s1", {"question": "Hi?", "document_id": 1, "conversation_id": 1})
        self.assertEqual(self.events(), ["auth:expired"])
        self.sio.disconnect.assert_awaited_once_with("s1")
        self.assertEqual(self.requests, ["/auth/session"])  # the question was not sent on

    def test_only_other_services_can_send_events(self):
        for host, status in (("localhost:8004", 404), ("evil.example", 404), ("chat-service:8004", 200)):
            reply = TestClient(main.app).post("/emit/tree-started", json={}, headers={"Host": host})
            self.assertEqual(reply.status_code, status, host)

    def test_only_the_frontend_may_connect(self):
        self.assertEqual(main.sio.eio.cors_allowed_origins, ["http://localhost:3000"])


if __name__ == "__main__":
    unittest.main()

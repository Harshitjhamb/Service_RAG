"""Run from chat-service/:  python -m unittest discover -s tests"""

import json
import os
import sys
import unittest
from unittest import mock

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from handlers import query  # noqa: E402

QUESTION = {"question": "What grade?", "document_id": 3, "conversation_id": 77}
RESULT = {"question": "What grade?", "answer": "An A.", "thinking": "look", "relevant_nodes": ["0001"],
          "citations": [{"node_id": "0001"}], "tokens_used": 120, "cost": 0.0058, "cached": False}


class FakeSocket:
    def __init__(self, log):
        self.log = log

    async def get_session(self, sid):
        return {"token": "t"}

    async def emit(self, event, data, to=None):
        self.log.append((event, data))


class QueryTests(unittest.IsolatedAsyncioTestCase):
    async def ask(self, storage_status=200, query_reply=httpx.Response(200, json=RESULT), owners=(1, 1)):
        """Returns everything that happened, in order: events sent and messages saved"""
        log = []

        def services(request):
            if request.url.host == "query-service":
                log.append(("asked", json.loads(request.content)))
                return query_reply
            if request.method == "GET":
                return httpx.Response(200, json={"owner_id": owners["conversations" in request.url.path]})
            log.append(("saved", {"path": request.url.path, **json.loads(request.content)}))
            return httpx.Response(storage_status, json={"id": len(log)})

        client = httpx.AsyncClient
        with mock.patch.object(query, "current_user", mock.AsyncMock(return_value={"id": 1})), \
                mock.patch.object(query.asyncio, "sleep", mock.AsyncMock()), \
                mock.patch.object(httpx, "AsyncClient",
                                  lambda **options: client(transport=httpx.MockTransport(services), **options)):
            await query.handle_query(FakeSocket(log), "sid", QUESTION)
        return log

    async def test_question_and_answer_are_saved(self):
        log = await self.ask()
        question, answer = [data for event, data in log if event == "saved"]
        self.assertEqual(question, {"path": "/conversations/77/messages", "role": "user",
                                    "content": "What grade?", "doc_id": 3})
        self.assertEqual(answer, {"path": "/conversations/77/messages", "role": "assistant", "content": "An A.",
                                  "tokens": 120, "cost": 0.0058,
                                  "metadata": {"citations": [{"node_id": "0001"}], "cached": False,
                                               "relevant_nodes": ["0001"]}})

    async def test_the_question_counts_for_the_user_who_asks(self):
        self.assertEqual(dict(await self.ask())["asked"]["user_id"], 1)

    async def test_the_answer_is_saved_before_it_is_streamed(self):
        events = [event for event, _ in await self.ask()]
        self.assertEqual(events[:4], ["saved", "query:started", "asked", "saved"])
        self.assertIn("query:answer_stream", events[4:])

    async def test_the_finished_answer_carries_its_saved_id(self):
        complete = dict(await self.ask())["query:answer_complete"]
        self.assertEqual((complete["answer"], complete["conversation_id"]), ("An A.", 77))
        self.assertIsInstance(complete["message_id"], int)

    async def test_an_answer_that_cannot_be_saved_is_still_shown(self):
        for status in (422, 500):
            with self.assertLogs(query.logger, "ERROR"):
                complete = dict(await self.ask(storage_status=status))["query:answer_complete"]
            self.assertEqual((complete["answer"], complete["message_id"]), ("An A.", None))

    async def test_other_peoples_documents_and_chats_are_refused(self):
        for owners, kind in (((2, 1), "document"), ((1, 2), "conversation")):
            log = await self.ask(owners=owners)  # nothing saved, nothing asked
            self.assertEqual(log, [("query:error", {"message": f"This {kind} was not found.", "conversation_id": 77})])

    async def test_a_failed_query_keeps_the_question(self):
        log = await self.ask(query_reply=httpx.Response(500, json={"detail": "No key"}))
        self.assertEqual([event for event, _ in log], ["saved", "query:started", "asked", "query:error"])
        self.assertEqual(log[-1][1], {"message": "No key", "conversation_id": 77})


if __name__ == "__main__":
    unittest.main()

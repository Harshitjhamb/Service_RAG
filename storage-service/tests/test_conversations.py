"""Run from storage-service/:  python -m unittest discover -s tests"""

import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import conversations  # noqa: E402
import database  # noqa: E402

ANSWER = {"role": "assistant", "content": "An A.", "tokens": 120, "cost": 0.0058,
          "metadata": {"citations": [{"node_id": "0001", "section": "Grades", "start_page": 1, "end_page": 1}],
                       "cached": False}}


class ConversationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = mock.patch.object(database, "DB_PATH", os.path.join(folder.name, "storage.db"))
        patcher.start()
        self.addCleanup(patcher.stop)
        # IDs come from the clock, so give each conversation its own millisecond
        clock = mock.patch.object(conversations.time, "time", side_effect=range(1_800_000_000, 1_800_000_100))
        clock.start()
        self.addCleanup(clock.stop)
        database.init_db()
        app = FastAPI()
        app.include_router(conversations.router)
        self.client = TestClient(app)

    def create(self, title="Grades", doc_id=3):
        return self.client.post("/conversations", json={"title": title, "doc_id": doc_id}).json()["id"]

    def add(self, conversation, **message):
        return self.client.post(f"/conversations/{conversation}/messages", json=message)

    def listed(self):
        return [c["id"] for c in self.client.get("/conversations").json()["conversations"]]

    def test_messages_are_saved_and_come_back_in_order(self):
        chat = self.create()
        self.assertEqual(self.add(chat, role="user", content="What grade?", doc_id=3).status_code, 200)
        self.assertEqual(self.add(chat, **ANSWER).status_code, 200)
        saved = self.client.get(f"/conversations/{chat}").json()
        self.assertEqual((saved["id"], saved["title"], saved["doc_id"]), (chat, "Grades", 3))
        question, answer = saved["messages"]
        self.assertEqual((question["role"], question["content"], question["metadata"]), ("user", "What grade?", None))
        self.assertEqual({key: answer[key] for key in ANSWER}, ANSWER)

    def test_the_list_hides_empty_conversations_and_puts_the_latest_first(self):
        first, second, _empty = self.create(), self.create(), self.create()
        self.add(first, role="user", content="a")
        self.add(second, role="user", content="b")
        self.assertEqual(self.listed(), [second, first])
        with sqlite3.connect(database.DB_PATH) as conn:
            conn.execute("UPDATE conversations SET updated_at = '2020-01-01 00:00:00'")
        self.add(first, role="user", content="c")
        self.assertEqual(self.listed(), [first, second])

    def test_a_question_about_another_document_moves_the_chat_to_it(self):
        chat = self.create(doc_id=3)
        self.add(chat, role="user", content="a", doc_id=4)
        self.add(chat, **ANSWER)
        self.assertEqual(self.client.get(f"/conversations/{chat}").json()["doc_id"], 4)

    def test_messages_need_an_existing_conversation(self):
        self.assertEqual(self.add(123, role="user", content="a").status_code, 404)
        with sqlite3.connect(database.DB_PATH) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)

    def test_delete_removes_the_messages(self):
        chat, other = self.create(), self.create()
        self.add(chat, **ANSWER)
        self.add(other, **ANSWER)
        self.client.delete(f"/conversations/{chat}")
        self.assertEqual(self.client.get(f"/conversations/{chat}").status_code, 404)
        self.assertEqual(self.listed(), [other])
        with sqlite3.connect(database.DB_PATH) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 1)

    def test_an_older_database_is_upgraded_and_keeps_its_messages(self):
        chat = self.create()
        self.add(chat, role="user", content="old")
        with sqlite3.connect(database.DB_PATH) as conn:
            conn.execute("ALTER TABLE messages DROP COLUMN metadata")
        database.init_db()
        database.init_db()
        self.add(chat, **ANSWER)
        messages = self.client.get(f"/conversations/{chat}").json()["messages"]
        self.assertEqual([m["content"] for m in messages], ["old", "An A."])


if __name__ == "__main__":
    unittest.main()

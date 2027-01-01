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
import documents  # noqa: E402
import trees  # noqa: E402

ANSWER = {"role": "assistant", "content": "An A.", "tokens": 120, "cost": 0.0058,
          "metadata": {"citations": [{"node_id": "0001", "section": "Grades", "start_page": 1, "end_page": 1}],
                       "cached": False}}


class StorageTests(unittest.TestCase):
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
        app.include_router(documents.router)
        app.include_router(trees.router)
        self.client = TestClient(app)

    def create(self, title="Grades", doc_id=3, owner_id=1):
        conversation = {"title": title, "doc_id": doc_id, "owner_id": owner_id}
        return self.client.post("/conversations", json=conversation).json()["id"]

    def add(self, conversation, **message):
        return self.client.post(f"/conversations/{conversation}/messages", json=message)

    def listed(self, owner_id=1):
        reply = self.client.get("/conversations", params={"owner_id": owner_id})
        return [c["id"] for c in reply.json()["conversations"]]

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

    def test_every_user_has_their_own_list(self):
        mine, theirs = self.create(owner_id=1), self.create(owner_id=2)
        self.add(mine, role="user", content="a")
        self.add(theirs, role="user", content="b")
        self.assertEqual((self.listed(1), self.listed(2), self.listed(3)), ([mine], [theirs], []))
        self.assertEqual(self.client.get(f"/conversations/{theirs}").json()["owner_id"], 2)

        doc = {"owner_id": 2, "filename": "a.pdf", "file_path": "x", "size": 1}
        doc_id = self.client.post("/documents", json=doc).json()["id"]
        self.assertEqual(self.client.get(f"/documents/{doc_id}").json()["owner_id"], 2)
        for owner, count in ((1, 0), (2, 1)):
            listed = self.client.get("/documents", params={"owner_id": owner}).json()["documents"]
            self.assertEqual(len(listed), count)

    def test_nothing_is_stored_or_listed_without_an_owner(self):
        for path, body in (("/conversations", {"title": "a"}), ("/documents", {"filename": "a", "file_path": "x", "size": 1})):
            self.assertEqual(self.client.post(path, json=body).status_code, 422)
            self.assertEqual(self.client.get(path).status_code, 422)

    def test_an_outline_leaves_out_the_text_at_every_level(self):
        inner = {"title": "1.1", "start_index": 2, "end_index": 3, "node_id": "0002"}
        outer = {"title": "1", "start_index": 1, "end_index": 3, "node_id": "0001", "summary": "All of it."}
        full = [{**outer, "text": "long", "nodes": [{**inner, "text": "longer"}]}]
        self.client.post("/trees", json={"doc_id": 3, "tree_data": full})
        self.assertEqual(self.client.get("/trees/document/3").json()["tree_data"], full)
        outline = self.client.get("/trees/document/3", params={"outline": True}).json()
        self.assertEqual(outline["tree_data"], [{**outer, "nodes": [inner]}])

    def test_an_older_database_is_upgraded_and_belongs_to_the_first_account(self):
        chat = self.create(owner_id=5)
        self.add(chat, role="user", content="old")
        with sqlite3.connect(database.DB_PATH) as conn:
            conn.execute("ALTER TABLE messages DROP COLUMN metadata")
            conn.execute("ALTER TABLE conversations DROP COLUMN owner_id")
            conn.execute("ALTER TABLE documents DROP COLUMN owner_id")
            conn.execute("INSERT INTO documents (filename, file_path, size) VALUES ('old.pdf', 'x', 1)")
        database.init_db()
        database.init_db()
        self.add(chat, **ANSWER)
        messages = self.client.get(f"/conversations/{chat}").json()["messages"]
        self.assertEqual([m["content"] for m in messages], ["old", "An A."])
        self.assertEqual(self.listed(1), [chat])
        self.assertEqual(len(self.client.get("/documents", params={"owner_id": 1}).json()["documents"]), 1)


if __name__ == "__main__":
    unittest.main()

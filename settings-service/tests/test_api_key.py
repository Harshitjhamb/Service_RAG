"""Run from settings-service/:  python -m unittest discover -s tests"""

import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config  # noqa: E402
import database  # noqa: E402
from routes import api_keys  # noqa: E402


class ApiKeyTests(unittest.TestCase):
    def setUp(self):
        folder, start = tempfile.TemporaryDirectory(), os.getcwd()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, start)
        os.chdir(folder.name)  # the database is in ./data
        os.mkdir("data")

    def use_key(self, key):
        patcher = mock.patch.object(config, "OPENAI_API_KEY", key)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_key_comes_from_the_environment(self):
        app = FastAPI()
        app.include_router(api_keys.router)
        self.use_key("")
        self.assertEqual(TestClient(app).get("/get-key").status_code, 404)
        self.use_key("sk-test")
        self.assertEqual(TestClient(app).get("/get-key").json(), {"key": "sk-test"})

    def test_a_key_saved_by_an_earlier_version_is_removed_once_env_has_one(self):
        with sqlite3.connect("data/settings.db") as conn:
            conn.execute("CREATE TABLE api_keys (service TEXT, encrypted_key TEXT)")

        def tables():
            with sqlite3.connect("data/settings.db") as conn:
                return [row[0] for row in conn.execute("SELECT name FROM sqlite_master")]

        self.use_key("")
        database.init_db()
        self.assertIn("api_keys", tables())
        self.use_key("sk-test")
        database.init_db()
        self.assertNotIn("api_keys", tables())


if __name__ == "__main__":
    unittest.main()

"""Run from settings-service/:  python -m unittest discover -s tests"""

from concurrent.futures import ThreadPoolExecutor
import os
import sys
import tempfile
import unittest
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config  # noqa: E402
import database  # noqa: E402
from routes import usage  # noqa: E402


class UsageTests(unittest.TestCase):
    def setUp(self):
        folder, start = tempfile.TemporaryDirectory(), os.getcwd()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, start)
        os.chdir(folder.name)  # the database is in ./data
        os.mkdir("data")
        database.init_db()
        app = FastAPI()
        app.include_router(usage.router)
        self.client = TestClient(app)

    def limit(self, **limits):
        patcher = mock.patch.multiple(config, **limits)
        patcher.start()
        self.addCleanup(patcher.stop)

    def report(self, event, user_id=1, **details):
        return self.client.post(f"/usage/{event}", json={"user_id": user_id, **details})

    def test_each_user_has_their_own_questions(self):
        self.limit(DAILY_QUESTIONS=2)
        self.assertEqual([self.report("question").status_code for _ in range(3)], [200, 200, 429])
        self.assertIn("limit of 2 questions", self.report("question").json()["detail"])
        self.assertEqual(self.report("question", user_id=2).status_code, 200)

    def test_everyone_shares_the_budget(self):
        self.limit(DAILY_BUDGET=1.0)
        self.assertEqual(self.report("start", cost=0.6).status_code, 200)
        self.assertEqual(self.report("start", user_id=2, cost=0.6).status_code, 200)
        self.assertEqual(self.report("start", user_id=3, cost=0.001).status_code, 429)

    def test_the_real_cost_replaces_the_expected_one(self):
        self.limit(DAILY_BUDGET=1.0)
        self.report("start", cost=1.0)
        self.assertEqual(self.report("start", cost=0.1).status_code, 429)
        self.assertEqual(self.report("finish", cost=-0.75).status_code, 200)
        self.assertEqual(self.report("start", cost=0.1).status_code, 200)
        self.assertEqual(self.report("finish", cost=5).status_code, 200)  # never refused, because it is already spent
        self.assertEqual(self.client.get("/usage/current-month").json(), {"total_queries": 0, "total_cost": 5.35})

    def test_limits_end_with_the_day(self):
        self.limit(DAILY_QUESTIONS=1, DAILY_BUDGET=1.0)
        self.report("question"), self.report("start", cost=2)
        self.assertEqual((self.report("question").status_code, self.report("start", cost=1).status_code), (429, 429))
        with mock.patch.object(usage, "datetime") as clock:
            clock.now.return_value.strftime.return_value = "2999-01-01"
            self.assertEqual((self.report("question").status_code, self.report("start", cost=1).status_code), (200, 200))

    def test_questions_at_the_same_moment_cannot_pass_the_limit(self):
        self.limit(DAILY_QUESTIONS=5)
        with ThreadPoolExecutor(12) as pool:
            codes = list(pool.map(lambda _: self.report("question").status_code, range(24)))
        self.assertEqual((codes.count(200), codes.count(429)), (5, 19))

    def test_without_limits_nothing_is_refused(self):
        self.limit(DAILY_QUESTIONS=0, DAILY_BUDGET=0.0)
        self.assertEqual({self.report("question").status_code for _ in range(30)}, {200})
        self.assertEqual({self.report("start", cost=50).status_code for _ in range(3)}, {200})


if __name__ == "__main__":
    unittest.main()

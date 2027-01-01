"""Run from query-service/:  python -m unittest discover -s tests

Uses the real usage counter of the settings service, so the two services cannot drift apart.
"""

import asyncio
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from fastapi import FastAPI, HTTPException
import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
REPOSITORY = os.path.join(HERE, "..", "..")
SETTINGS_FOLDER = os.path.join(REPOSITORY, "settings-service")
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.append(SETTINGS_FOLDER)

import budget  # noqa: E402
import main  # noqa: E402

TREE = {"id": 1, "tree_data": [
    {"title": "Paging", "start_index": 1, "end_index": 1, "node_id": "0000",
     "text": "<physical_index_1>\nPaging maps pages to frames.\n</physical_index_1>\n"}]}


@unittest.skipUnless(os.path.exists(SETTINGS_FOLDER), "needs the full repository")
class BudgetTests(unittest.TestCase):
    def setUp(self):
        import config
        import database
        from routes import usage

        folder, start = tempfile.TemporaryDirectory(), os.getcwd()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, start)
        os.chdir(folder.name)  # the settings service keeps its database in ./data
        os.mkdir("data")
        database.init_db()
        self.config, self.usage = config, usage
        app = FastAPI()
        app.include_router(usage.router)

        self.openai_calls, self.openai_fails = 0, False
        real_client = httpx.AsyncClient
        for target, name, value in (
            (main, "get_api_key", mock.AsyncMock(return_value="sk-test")),
            (main, "get_model_config", mock.AsyncMock(return_value={"model": "gpt-4o"})),
            (main, "get_query_settings", mock.AsyncMock(return_value={})),
            (main, "get_tree_from_storage", mock.AsyncMock(return_value=TREE)),
            (main, "AsyncOpenAI", lambda api_key: SimpleNamespace(
                chat=SimpleNamespace(completions=SimpleNamespace(create=self.openai)))),
            (httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.ASGITransport(app=app), **kw)),
        ):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    async def openai(self, messages, **options):
        self.openai_calls += 1
        if self.openai_fails:
            raise RuntimeError("OpenAI is down")
        content = '{"node_list": ["0000"]}' if "outline of a document" in messages[1]["content"] else "An answer."
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=20_000, completion_tokens=5_000))  # 10 cents

    def limit(self, **limits):
        patcher = mock.patch.multiple(self.config, **limits)
        patcher.start()
        self.addCleanup(patcher.stop)

    def ask(self, user_id=1):
        request = main.QueryRequest(question="What is paging?", document_id=7, user_id=user_id, use_cache=False)
        return asyncio.run(main.query_document(request))

    def refused(self, **who):
        with self.assertRaises(HTTPException) as caught:
            self.ask(**who)
        self.assertEqual(caught.exception.status_code, 429)
        return caught.exception.detail

    def test_a_user_at_the_limit_costs_nothing(self):
        self.limit(DAILY_QUESTIONS=1)
        self.ask()
        self.assertEqual(self.openai_calls, 2)
        self.assertIn("limit of 1 question.", self.refused())
        self.assertEqual(self.openai_calls, 2)
        self.ask(user_id=2)

    def test_openai_is_not_called_once_the_budget_is_spent(self):
        self.limit(DAILY_BUDGET=0.15)
        self.assertEqual(self.ask().cost, 0.2)  # the second call began while there was still money left
        self.assertIn("budget", self.refused(user_id=2))
        self.assertEqual(self.openai_calls, 2)

    def test_the_budget_also_stops_a_question_halfway(self):
        self.limit(DAILY_BUDGET=0.1)
        self.assertIn("budget", self.refused())
        self.assertEqual(self.openai_calls, 1)

    def test_the_month_shows_what_openai_charged(self):
        self.ask()
        self.assertEqual(self.usage.get_current_month_usage(), {"total_queries": 1, "total_cost": 0.2})

    def test_a_failed_call_costs_nothing(self):
        self.openai_fails = True
        with self.assertRaises(HTTPException), self.assertLogs(main.logger, "ERROR"):
            self.ask()
        self.assertEqual(self.usage.get_current_month_usage()["total_cost"], 0)

    def test_nothing_is_spent_while_the_counter_is_down(self):
        with mock.patch.object(budget, "report", mock.AsyncMock(side_effect=httpx.ConnectError("down"))), \
                self.assertRaises(HTTPException), self.assertLogs(main.logger, "ERROR"):
            self.ask()
        self.assertEqual(self.openai_calls, 0)

    def test_the_tree_service_has_the_same_copy(self):
        with open(budget.__file__) as ours, open(os.path.join(REPOSITORY, "tree-service", "budget.py")) as theirs:
            self.assertEqual(ours.read(), theirs.read())


if __name__ == "__main__":
    unittest.main()

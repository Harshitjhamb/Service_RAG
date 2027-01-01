"""Run from query-service/:  python -m unittest discover -s tests

Uses the real cache service from this repository, so the two services cannot drift apart.
"""

import asyncio
import importlib.util
import json
import os
import sys
import unittest
from collections import Counter
from unittest import mock

import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import main  # noqa: E402

CACHE_SERVICE_FILE = os.path.join(HERE, "..", "..", "cache-service", "main.py")


def load_cache_service():
    spec = importlib.util.spec_from_file_location("cache_service_main", CACHE_SERVICE_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(os.path.exists(CACHE_SERVICE_FILE), "needs the full repository")
class CacheTests(unittest.TestCase):
    def setUp(self):
        self.cache = load_cache_service()
        self.llm_calls = 0
        self.tree = {"id": 1, "tree_data": [
            {"title": "Paging", "start_index": 1, "end_index": 1, "node_id": "0000",
             "text": "<physical_index_1>\nPaging maps pages to frames.\n</physical_index_1>\n"}]}
        self.model = {"model": "gpt-4o", "temperature": 0.7, "max_tokens": 1000}
        self.settings = {"max_context_nodes": 5, "citation_style": "inline", "cache_ttl_hours": 2}

        async def call_llm(prompt, *args, **kwargs):
            self.llm_calls += 1
            if "outline of a document" in prompt:
                return json.dumps({"thinking": "t", "node_list": ["0000"]}), Counter(input=8, output=2)
            return f"Answer {self.llm_calls}", Counter(input=8, output=2)

        real_client = httpx.AsyncClient
        transport = httpx.ASGITransport(app=self.cache.app)
        for name, value in {
            "call_llm": call_llm,
            "get_api_key": mock.AsyncMock(return_value="sk-test"),
            "get_model_config": mock.AsyncMock(side_effect=lambda: self.model),
            "get_query_settings": mock.AsyncMock(side_effect=lambda: self.settings),
            "get_tree_from_storage": mock.AsyncMock(side_effect=lambda doc_id: self.tree),
        }.items():
            self.patch(main, name, value)
        self.patch(main.budget, "report", mock.AsyncMock())  # see test_budget.py
        self.patch(main.httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw))
        main._index_cache.clear()

    def patch(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def ask(self, question="What is paging?", **kwargs):
        request = main.QueryRequest(question=question, document_id=7, user_id=1, **kwargs)
        return asyncio.run(main.query_document(request))

    def test_repeated_question_is_free(self):
        first, second = self.ask(), self.ask()
        self.assertEqual(self.llm_calls, 2)
        self.assertFalse(first.cached)
        self.assertGreater(first.cost, 0)
        self.assertTrue(second.cached)
        self.assertEqual((second.tokens_used, second.cost), (0, 0))
        main.budget.report.assert_awaited_once_with("question")
        for field in ("question", "answer", "citations", "relevant_nodes", "thinking"):
            self.assertEqual(getattr(second, field), getattr(first, field))

    def test_lifetime_comes_from_the_settings(self):
        self.ask()
        item = next(iter(self.cache.cache.values()))
        created, expires = (self.cache.datetime.fromisoformat(item[k]) for k in ("created_at", "expires_at"))
        self.assertAlmostEqual((expires - created).total_seconds(), 2 * 3600, delta=1)

    def test_anything_that_changes_the_answer_misses_the_cache(self):
        self.ask()
        changes = {
            "other question": lambda: self.ask("What is a frame?"),
            "without citations": lambda: self.ask(include_citations=False),
            "re-indexed": lambda: self.tree.update(id=2) or self.ask(),
            "other model": lambda: self.model.update(model="gpt5") or self.ask(),
            "other citation style": lambda: self.settings.update(citation_style="footnote") or self.ask(),
        }
        for name, ask in changes.items():
            with self.subTest(name):
                self.assertFalse(ask().cached)
                self.assertTrue(ask().cached)

    def test_cache_can_be_skipped(self):
        self.ask()
        self.assertFalse(self.ask(use_cache=False).cached)

    def test_cached_answers_do_not_need_an_api_key(self):
        self.ask()
        main.get_api_key.side_effect = main.HTTPException(status_code=500, detail="no key")
        self.assertTrue(self.ask().cached)

    def test_query_works_when_the_cache_is_down(self):
        def refuse(**kwargs):
            raise httpx.ConnectError("down")
        with mock.patch.object(main.httpx, "AsyncClient", refuse):
            self.assertFalse(self.ask().cached)


if __name__ == "__main__":
    unittest.main()

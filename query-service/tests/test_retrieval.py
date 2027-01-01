"""Run from query-service/:  python -m unittest discover -s tests"""

import asyncio
import json
import os
import sys
import unittest
from collections import Counter
from unittest import mock

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import main  # noqa: E402
from retrieval import TreeIndex, tokenize  # noqa: E402


def pages(**texts):
    return "".join(f"<physical_index_{n[1:]}>\n{t}\n</physical_index_{n[1:]}>\n" for n, t in texts.items())


def make_tree():
    return [
        {"title": "1 Memory", "start_index": 1, "end_index": 1, "node_id": "0000",
         "summary": "Introduces memory.", "text": pages(p1="Memory is divided into frames."), "nodes": [
             {"title": "1.1 Paging", "start_index": 2, "end_index": 3, "node_id": "0001",
              "summary": "How paging works.",
              "text": pages(p2="1.1 Paging\nPaging maps pages to frames. The TLB caches them, see Equation 2.1.",
                            p3="[Figure 1.1] Figure 1.1: page walk\nErrors raise ERR_PAGE_42.\n1.2 Swapping\nSwap moves pages to disk.")
              + "\n<cross_references>\nEquation 2.1 -> node 0004 \"2.1 Cost\" (page 5)\n</cross_references>\n"},
             {"title": "1.2 Swapping", "start_index": 3, "end_index": 3, "node_id": "0002",
              "text": pages(p3="[Figure 1.1] Figure 1.1: page walk\nErrors raise ERR_PAGE_42.\n1.2 Swapping\nSwap moves pages to disk.")},
         ]},
        {"title": "2 Performance", "start_index": 4, "end_index": 4, "node_id": "0003",
         "text": pages(p4="Performance depends on many things."), "nodes": [
             {"title": "2.1 Cost", "start_index": 5, "end_index": 5, "node_id": "0004",
              "text": pages(p5="[Equation 2.1] t = h + m^{2}\nwhere h is the hit time and 2^{32} is the limit.")}]},
    ]


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.index = TreeIndex(make_tree())

    def first(self, query):
        hit = self.index.search(query)[0]
        return hit.node_id, hit.exact

    def test_exact_lookups(self):
        self.assertEqual(self.first("What is Equation 2.1?"), ("0004", True))  # definition, not the mention
        self.assertEqual(self.first("explain fig. 1.1"), ("0001", True))
        self.assertEqual(self.first("what causes ERR_PAGE_42"), ("0001", True))
        self.assertEqual(self.first('where does it say "moves pages to disk"'), ("0002", True))
        self.assertEqual(self.first("summarise section 1.2"), ("0002", True))

    def test_keyword_search(self):
        self.assertEqual(self.first("how is the hit time used"), ("0004", False))
        self.assertEqual(self.index.search("zebra"), [])

    def test_markup_does_not_hide_words(self):
        self.assertIn("m2", tokenize("t = m^{2}"))
        self.assertIn("memory", tokenize("mem-\nory"))

    def test_outline_respects_budget(self):
        hits = self.index.search("hit time")
        full = self.index.outline(hits, 1000)
        self.assertIn("How paging works.", full)
        self.assertEqual(len(full.split("\n")), 5)
        tight = self.index.outline(hits, 32)
        self.assertLessEqual(len(tight), 32 * 4)
        self.assertIn("[0004]", tight)        # keyword match survives folding
        self.assertNotIn("[0001]", tight)
        self.assertIn("+2 subsections", tight)

    def test_context_includes_shared_pages_once(self):
        text, used = self.index.context(["0001", "0002"], "swap", 1000)
        self.assertEqual(text.count("Swap moves pages to disk."), 1)
        self.assertEqual(used, ["0001", "0002"])
        self.assertIn("Equation 2.1 is in node 0004", text)

    def test_context_keeps_the_most_relevant_pages(self):
        text, used = self.index.context(["0000", "0001", "0004"], "hit time limit", 25)
        self.assertEqual(used, ["0004"])
        self.assertIn("hit time", text)

    def test_related_sections(self):
        self.assertEqual(dict(self.index.related(["0001"])), {
            "0004": "defines Equation 2.1", "0002": "next section", "0000": "previous section"})

    def test_trees_without_page_tags(self):
        index = TreeIndex([{"title": "Old", "start_index": 1, "end_index": 2, "node_id": "0000", "text": "plain words"}])
        self.assertEqual(index.search("plain")[0].node_id, "0000")
        self.assertIn("plain words", index.context(["0000"], "plain", 100)[0])


class QueryFlowTests(unittest.TestCase):
    def ask(self, replies, question="How are pages mapped?", settings=None, tree=None):
        prompts = []

        async def call_llm(prompt, *args, **kwargs):
            prompts.append(prompt)
            return replies[len(prompts) - 1], Counter(input=90, output=10)

        async def value(result):
            return result

        main._index_cache.clear()
        with mock.patch.object(main.budget, "report", mock.AsyncMock()), mock.patch.multiple(
            main, call_llm=call_llm,
            get_api_key=lambda: value("sk-test"), get_model_config=lambda: value({"model": "gpt-4o"}),
            get_query_settings=lambda: value(settings or {}),
            get_tree_from_storage=lambda i: value({"id": 7, "tree_data": tree or make_tree()}),
        ):
            request = main.QueryRequest(question=question, document_id=1, user_id=1, use_cache=False)
            return asyncio.run(main.query_document(request)), prompts

    @staticmethod
    def pick(*ids):
        return "```json\n" + json.dumps({"thinking": "because", "node_list": ids}) + "\n```"

    def test_sufficient_context_takes_two_calls(self):
        response, prompts = self.ask([self.pick("0001", "9999"), "Pages map to frames (page 2)."])
        self.assertEqual(len(prompts), 2)
        self.assertEqual(response.answer, "Pages map to frames (page 2).")
        self.assertEqual(response.relevant_nodes, ["0001"])  # unknown ids are dropped
        self.assertEqual(response.citations, [
            {"node_id": "0001", "section": "1.1 Paging", "start_page": 2, "end_page": 3}])
        self.assertEqual(response.tokens_used, 200)
        # 180 input tokens at $2.50 and 20 output tokens at $10 per million
        self.assertAlmostEqual(response.cost, 0.00065)
        self.assertEqual(response.thinking, "because")

    def test_backtracks_to_requested_sections(self):
        need = json.dumps({"insufficient": True, "missing": "the cost formula", "node_ids": ["0004"], "search_terms": []})
        response, prompts = self.ask([self.pick("0001"), need, "The cost is t = h + m^2."])
        self.assertEqual(len(prompts), 3)
        self.assertIn("[0004] 2.1 Cost (defines Equation 2.1)", prompts[1])
        self.assertIn("hit time", prompts[2])
        self.assertEqual(response.relevant_nodes, ["0004", "0001"])
        self.assertIn("the cost formula", response.thinking)
        self.assertEqual(response.tokens_used, 300)

    def test_backtracks_to_neighbours_when_reply_is_cut_off(self):
        response, prompts = self.ask([self.pick("0002"), '{"insufficient": true, "miss', "Done."])
        self.assertEqual(response.answer, "Done.")
        self.assertGreater(len(response.relevant_nodes), 1)

    def test_backtracking_is_bounded_and_last_round_must_answer(self):
        need = json.dumps({"insufficient": True, "missing": "more", "node_ids": [], "search_terms": []})
        response, prompts = self.ask([self.pick("0001"), need, need, "Not in the document."])
        self.assertEqual(len(prompts), 2 + main.MAX_BACKTRACKS)
        self.assertNotIn('"insufficient"', prompts[-1])
        self.assertEqual(response.answer, "Not in the document.")

    def test_added_sections_are_limited_by_the_setting(self):
        need = json.dumps({"insufficient": True, "missing": "all", "node_ids": ["0000", "0002", "0003", "0004"]})
        response, _ = self.ask([self.pick("0001"), need, "Ok."], settings={"max_context_nodes": 2})
        self.assertEqual(response.relevant_nodes, ["0000", "0002", "0001"])

    def test_exact_match_is_added_even_if_the_llm_misses_it(self):
        response, _ = self.ask([self.pick("0000"), "Ok."], question="What is Equation 2.1?")
        self.assertEqual(response.relevant_nodes, ["0004", "0000"])

    def test_unreadable_selection_falls_back_to_keywords(self):
        response, _ = self.ask(["sorry, no JSON here", "Ok."], question="hit time")
        self.assertEqual(response.relevant_nodes[0], "0004")

    def test_section_saved_without_text_still_answers(self):
        tree = [
            {"title": "SUMMARY", "start_index": 1, "end_index": 1, "node_id": "0000", "text": pages(p1="CGPA: 8.1")},
            {"title": "EDUCATION", "start_index": 1, "end_index": 0, "node_id": "0001", "text": ""},
        ]
        response, prompts = self.ask([self.pick("0001"), "8.1 (page 1)"], question="What is the grade?", tree=tree)
        self.assertIn("CGPA: 8.1", prompts[1])
        self.assertEqual(response.answer, "8.1 (page 1)")

    def test_short_document_is_read_when_nothing_is_selected(self):
        response, prompts = self.ask([self.pick(), "Frames."], question="Anything unusual?")
        self.assertIn("Memory is divided into frames.", prompts[1])
        self.assertEqual(response.answer, "Frames.")

    def test_missing_api_key_says_what_to_do(self):
        reply = httpx.Response(404, json={"detail": "No API key found"})
        with mock.patch.object(httpx.AsyncClient, "get", mock.AsyncMock(return_value=reply)):
            with self.assertRaises(main.HTTPException) as caught:
                asyncio.run(main.get_api_key())
        self.assertEqual(caught.exception.status_code, 400)
        self.assertIn(".env", caught.exception.detail)


if __name__ == "__main__":
    unittest.main()

"""Run from tree-service/:  python -m unittest discover -s tests"""

import asyncio
import itertools
import os
import sys
import unittest
from unittest import mock

from fastapi import HTTPException
import httpx
import pymupdf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import budget  # noqa: E402
import page_index  # noqa: E402
import tree_builder  # noqa: E402
import utils  # noqa: E402
from pdf_layout import parse_pdf  # noqa: E402
from toc_tiers import Heading, headings_from_fonts, rejection_reason  # noqa: E402
from tree_enrichment import enrich_tree  # noqa: E402

NODE_KEYS = {"title", "start_index", "end_index", "nodes", "node_id", "text", "summary"}
BODY = ("The processor translates each virtual address into a physical address before the "
        "memory access completes, and the result is cached for later use.")


class Writer:
    """Lays out simple pages: text is a list of (string, size, bold)."""

    def __init__(self):
        self.doc = pymupdf.open()

    def page(self, rows):
        page = self.doc.new_page()
        y = 72
        for text, size, bold in rows:
            page.insert_text((72, y), text, fontsize=size, fontname="hebo" if bold else "helv")
            y += size * 1.2 + (14 if size > 10 or bold else 2)
        return page

    def bytes(self, toc=None):
        if toc:
            self.doc.set_toc(toc)
        return self.doc.tobytes()


_counter = itertools.count(1)


def body(lines=12):
    """Prose that differs on every page, as real text does."""
    words = BODY.split()
    return [(f"case {next(_counter)} where " + " ".join(words[i % 8:i % 8 + 12]), 10, False)
            for i in range(lines)]


def build(pdf, config=None, api_key=None, **kwargs):
    return asyncio.run(tree_builder.build_tree(pdf, config or {}, api_key, **kwargs))


def flat(tree):
    return utils.structure_to_list(tree)


def outline(tree, depth=0):
    for node in tree:
        yield depth, node["title"], node["start_index"], node["end_index"]
        yield from outline(node.get("nodes", []), depth + 1)


def styled_book(chapters=3, contents=False):
    """Each chapter: a title page with an intro, then two one-page sections."""
    writer = Writer()
    if contents:
        rows = [("Contents", 20, True)]
        for c in range(1, chapters + 1):
            rows += [(f"Chapter {c} Topic {c} .......... {c * 3 - 1}", 10, True),
                     (f"{c}.1 First part {c} .......... {c * 3}", 10, False),
                     (f"{c}.2 Second part {c} .......... {c * 3 + 1}", 10, False)]
        writer.page(rows)
    for c in range(1, chapters + 1):
        writer.page([(f"Chapter {c} Topic {c}", 20, True)] + body())
        writer.page([(f"{c}.1 First part {c}", 14, True)] + body())
        writer.page([(f"{c}.2 Second part {c}", 14, True)] + body())
    return writer


class TierTests(unittest.TestCase):
    def assert_schema(self, tree):
        for node in flat(tree):
            self.assertLessEqual(set(node), NODE_KEYS)
            self.assertLessEqual({"title", "start_index", "end_index", "node_id", "text"}, set(node))
            self.assertIsInstance(node["node_id"], str)
            self.assertLessEqual(node["start_index"], node["end_index"])
        self.assertEqual([n["node_id"] for n in flat(tree)],
                         [str(i).zfill(4) for i in range(len(flat(tree)))])

    def test_bookmarks_are_used_first(self):
        toc = [[1, "Alpha", 1], [2, "Beta", 2], [2, "Gamma", 3], [1, "Delta", 4], [1, "Omega", 7]]
        result = build(styled_book().bytes(toc))
        self.assertEqual(result["tier"], "bookmarks")
        self.assertEqual([(d, t) for d, t, _, _ in outline(result["tree"])],
                         [(0, "Alpha"), (1, "Beta"), (1, "Gamma"), (0, "Delta"), (0, "Omega")])
        self.assert_schema(result["tree"])

    def test_page_label_bookmarks_are_rejected(self):
        toc = [[1, f"Page {i}", i] for i in range(1, 10)]
        self.assertEqual(build(styled_book().bytes(toc))["tier"], "fonts")

    def test_fonts_build_nested_sections(self):
        result = build(styled_book().bytes())
        self.assertEqual(result["tier"], "fonts")
        self.assertEqual(list(outline(result["tree"]))[:4], [
            # As with the LLM tier, a parent covers only what precedes its first child.
            (0, "Chapter 1 Topic 1", 1, 1), (1, "1.1 First part 1", 2, 2),
            (1, "1.2 Second part 1", 3, 3), (0, "Chapter 2 Topic 2", 4, 4)])
        self.assert_schema(result["tree"])
        self.assertIn("<physical_index_2>", result["tree"][0]["nodes"][0]["text"])

    def test_printed_contents_page_is_not_a_section_source(self):
        result = build(styled_book(contents=True).bytes())
        starts = {title: start for _, title, start, _ in outline(result["tree"])}
        self.assertEqual(starts["1.1 First part 1"], 3)
        self.assertEqual(starts["Chapter 3 Topic 3"], 8)

    def test_patterns_handle_uniform_fonts(self):
        writer = Writer()
        for c in range(1, 4):
            writer.page([(f"CHAPTER {c}", 10, False), (f"Topic Number {c}", 10, False)] + body()
                        + [("3. Press the button", 10, False)])
            writer.page([(f"{c}.1 First part", 10, False)] + body())
        result = build(writer.bytes())
        self.assertEqual(result["tier"], "patterns")
        self.assertEqual([t for _, t, _, _ in outline(result["tree"])][:3],
                         ["CHAPTER 1 Topic Number 1", "1.1 First part", "CHAPTER 2 Topic Number 2"])
        self.assertNotIn("3. Press the button", [n["title"] for n in flat(result["tree"])])

    def test_llm_runs_only_when_nothing_else_works(self):
        writer = Writer()
        for _ in range(4):
            writer.page(body())
        pdf = writer.bytes()
        with self.assertRaisesRegex(tree_builder.TreeBuildError, "API key"):
            build(pdf)

        async def fake_llm(page_list, config, api_key, progress):
            self.assertEqual(len(page_list), 4)
            return [{"title": "From LLM", "start_index": 1, "end_index": 4}]

        with mock.patch.object(tree_builder, "page_index_main", fake_llm), \
                mock.patch.object(tree_builder, "count_tokens", lambda text, model: len(text) // 4):
            result = build(pdf, api_key="sk-test")
        self.assertEqual(result["tier"], "llm")
        self.assert_schema(result["tree"])

    def build_with_llm(self, pages, replies, config=None):
        """Run the real Tier 4 code with only the OpenAI call replaced.

        replies maps the first words of a prompt to the reply, or to a function of the prompt.
        """
        async def fake_openai(model, prompt, api_key, max_retries=3):
            for start, reply in replies.items():
                if prompt.startswith(start):
                    return reply(prompt) if callable(reply) else reply
            raise AssertionError(f"Unexpected prompt: {prompt[:60]}")

        writer = Writer()
        for _ in range(pages):
            writer.page(body())
        count = lambda text, model: len(text) // 4  # noqa: E731 (tiktoken needs a download)
        with mock.patch.object(page_index, "ChatGPT_API_async", fake_openai), \
                mock.patch.object(page_index, "count_tokens", count), \
                mock.patch.object(tree_builder, "count_tokens", count):
            return build(writer.bytes(), config, api_key="sk-test")

    def test_llm_builds_a_tree_without_a_contents_page(self):
        result = self.build_with_llm(6, {
            "Your job is to detect": '{"toc_detected": "no"}',
            "Extract hierarchical": """```json
                [{"structure": "1", "title": "Setup", "physical_index": "<physical_index_1>"},
                 {"structure": "1.1", "title": "Parts", "physical_index": "<physical_index_3>"},
                 {"structure": "2", "title": "Use", "physical_index": "<physical_index_5>"}]```""",
            "Check if section starts": lambda prompt: '{"start_begin": "%s"}' % (
                "yes" if "Section title: Use" in prompt else "no"),
        })
        self.assertEqual(result["tier"], "llm")
        self.assert_schema(result["tree"])
        # "Use" starts its page, so "Parts" ends on the page before; "Parts" does not.
        self.assertEqual(list(outline(result["tree"])), [
            (0, "Setup", 1, 3), (1, "Parts", 3, 4), (0, "Use", 5, 6)])

    def test_llm_splits_large_sections(self):
        replies = iter(['[{"structure": "1", "title": "All", "physical_index": "<physical_index_1>"}]', """[
            {"structure": "1", "title": "All", "physical_index": "<physical_index_1>"},
            {"structure": "2", "title": "Early", "physical_index": "<physical_index_2>"},
            {"structure": "3", "title": "Late", "physical_index": "<physical_index_5>"}]"""])
        result = self.build_with_llm(6, {
            "Your job is to detect": '{"toc_detected": "no"}',
            "Extract hierarchical": lambda prompt: next(replies),
            "Check if section starts": '{"start_begin": "no"}',
        }, {"max_page_num_each_node": 3, "max_token_num_each_node": 10})
        self.assert_schema(result["tree"])
        self.assertEqual(list(outline(result["tree"]))[1:], [(1, "Early", 2, 5), (1, "Late", 5, 6)])

    def test_llm_failure_is_reported_instead_of_saving_an_empty_tree(self):
        with self.assertRaisesRegex(tree_builder.TreeBuildError, "AI fallback"):
            self.build_with_llm(4, {
                "Your job is to detect": "Error",  # what ChatGPT_API_async returns after retries
                "Extract hierarchical": "Error",
            })

    def test_the_daily_budget_stops_the_llm(self):
        spent, calls = [], 0

        async def report(event, cost):
            spent.append((event, round(cost, 4)))
            if event == "start" and len(spent) > 2:
                raise HTTPException(status_code=429, detail="No budget left.")

        def openai(request):
            nonlocal calls
            calls += 1
            return httpx.Response(200, json={"choices": [{"message": {"content": "no"}}],
                                             "usage": {"prompt_tokens": 2000, "completion_tokens": 100}})

        async def two_calls():
            self.assertEqual(await utils.ChatGPT_API_async("gpt-4o", "x" * 4000, "sk-test"), "no")
            await utils.ChatGPT_API_async("gpt-4o", "x", "sk-test")

        client = httpx.AsyncClient
        with mock.patch.object(budget, "report", report), \
                mock.patch.object(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(openai), **kw)), \
                self.assertRaisesRegex(HTTPException, "No budget left"):
            asyncio.run(two_calls())
        self.assertEqual(calls, 1)
        self.assertEqual(spent[:2], [("start", 0.0025), ("finish", 0.0035)])  # 0.6 cents in total

    def test_deterministic_tiers_never_call_openai(self):
        with mock.patch.object(utils, "ChatGPT_API_async", side_effect=AssertionError("LLM called")), \
                mock.patch.object(tree_builder, "page_index_main", side_effect=AssertionError("LLM called")):
            build(styled_book().bytes(), api_key="sk-test")

    def test_scanned_pdf_without_text_is_reported(self):
        writer = Writer()
        writer.page([])
        with self.assertRaisesRegex(tree_builder.TreeBuildError, "no text layer"):
            build(writer.bytes(), api_key="sk-test")

    def test_one_page_resume_needs_no_llm(self):
        sections = ["SUMMARY", "EDUCATION", "TECHNICAL SKILLS", "PROJECTS", "ACHIEVEMENTS", "LEADERSHIP"]
        w = Writer()
        w.page([("Asha Rao", 24, True)] + [row for s in sections for row in [(s, 12, True)] + body(3)])
        result = build(w.bytes())
        self.assertEqual(result["tier"], "fonts")
        self.assertEqual([n["title"] for n in flat(result["tree"])], ["Asha Rao"] + sections)
        for node in flat(result["tree"]):
            self.assertEqual((node["start_index"], node["end_index"]), (1, 1))
            self.assertIn("EDUCATION", node["text"])

    def test_sections_sharing_a_page_never_end_before_they_start(self):
        # The LLM can claim that several sections all start at the top of one page.
        items = [{"structure": str(i), "title": t, "physical_index": p, "appear_start": "yes"}
                 for i, (t, p) in enumerate([("A", 1), ("B", 1), ("C", 1), ("D", 3)], 1)]
        ranges = [(n["start_index"], n["end_index"]) for n in utils.post_processing(items, 4)]
        self.assertEqual(ranges, [(1, 1), (1, 1), (1, 2), (3, 4)])

    def test_large_bookmark_is_subdivided_without_llm(self):
        toc = [[1, "Everything", 1], [1, "Middle", 7], [1, "End", 9]]
        config = {"max_page_num_each_node": 3, "max_token_num_each_node": 10}
        result = build(styled_book().bytes(toc), config)
        self.assertEqual(result["tier"], "bookmarks")
        first = result["tree"][0]
        self.assertEqual(first["title"], "Everything")
        self.assertIn("1.1 First part 1", [n["title"] for n in flat(first["nodes"])])

    def test_max_tree_depth(self):
        result = build(styled_book().bytes(), {"max_tree_depth": 1})
        self.assertEqual({d for d, *_ in outline(result["tree"])}, {0})

    def test_sparse_or_early_structure_is_rejected(self):
        self.assertIsNotNone(rejection_reason([], 100))
        self.assertIsNotNone(rejection_reason([Heading(f"T{i}", i, 1) for i in range(1, 9)], 100))
        self.assertIsNone(rejection_reason([Heading(f"T{i}", i * 10, 1) for i in range(1, 10)], 100))


class MarkerTests(unittest.TestCase):
    MARKDOWN = "\n\n".join(
        "{%d}%s\n\n%s" % (i, "-" * 48, text) for i, text in enumerate([
            "# **1 Memory**\n\nIntro text about memory systems.\n\n```python\n# Load the data\n```",
            "## 1.1 Paging\n\n$$a = b + c \\tag{1.1}$$\n\nTable 1.1: Sizes\n\n| a | b |\n|---|---|\n| 1 | 2 |",
            "# 2 Storage\n\nDisks follow Equation 1.1 closely in this design.",
        ]))

    def pdf(self):
        writer = Writer()
        for _ in range(3):
            writer.page([])
        return writer.bytes()

    def test_markdown_headers(self):
        result = build(self.pdf(), marker_markdown=self.MARKDOWN)
        self.assertEqual(result["tier"], "patterns")
        self.assertEqual([(d, t, s) for d, t, s, _ in outline(result["tree"])],
                         [(0, "1 Memory", 1), (1, "1.1 Paging", 2), (0, "2 Storage", 3)])
        paging = result["tree"][0]["nodes"][0]
        self.assertIn("[Equation 1.1] $$a = b + c", paging["text"])
        self.assertIn("[Table 1.1]", paging["text"])
        self.assertIn('Equation 1.1 -> node 0001 "1.1 Paging" (page 2)', result["tree"][1]["text"])

    def test_page_separators_are_required(self):
        with self.assertRaisesRegex(tree_builder.TreeBuildError, "paginate_output"):
            build(self.pdf(), marker_markdown="# Title\n\ntext")


class LayoutTests(unittest.TestCase):
    def test_tables_become_markdown(self):
        writer = Writer()
        page = writer.page([("Table 2.1: Page sizes", 10, False)])
        for row, cells in enumerate([("Level", "Size"), ("PML4", "512 GB"), ("PDPT", "1 GB")]):
            for column, text in enumerate(cells):
                box = pymupdf.Rect(72 + 120 * column, 100 + 20 * row, 192 + 120 * column, 120 + 20 * row)
                page.draw_rect(box)
                page.insert_text((box.x0 + 5, box.y1 - 6), text, fontsize=10)
        text = parse_pdf(writer.bytes()).pages[0].text
        self.assertIn("[Table 2.1]", text)
        self.assertIn("| Level | Size |\n| --- | --- |\n| PML4 | 512 GB |", text)

    def test_rules_only_table(self):
        writer = Writer()
        page = writer.page([("Table 2.2: Latency", 10, False)])
        for y in (100, 118, 160):
            page.draw_line((72, y), (400, y))
        for row, cells in enumerate([("Level", "Cycles", "Size"), ("L1", "4", "32K"), ("L2", "12", "1M")]):
            for column, cell in enumerate(cells):
                page.insert_text((80 + 110 * column, 112 + 20 * row), cell, fontsize=10)
        self.assertIn("| L1 | 4 | 32K |", parse_pdf(writer.bytes()).pages[0].text)

    def test_superscripts_survive(self):
        writer = Writer()
        page = writer.page([])
        page.insert_text((72, 100), "The address space holds 2", fontsize=10)
        end = 72 + pymupdf.get_text_length("The address space holds 2", fontsize=10)
        page.insert_text((end, 96), "32", fontsize=6)
        page.insert_text((end + 8, 100), "bytes in total", fontsize=10)
        self.assertIn("2^{32}", parse_pdf(writer.bytes()).pages[0].text)

    def test_running_heads_are_not_headings(self):
        writer = Writer()
        for i in range(1, 13):
            page = writer.page([("", 10, False)] * 3 + ([(f"{i // 4 + 1} Unit", 16, True)] if i % 4 == 1 else []) + body())
            page.insert_text((72, 40), f"Operating Systems   {i}", fontsize=12, fontname="hebo")
        titles = [h.title for h in headings_from_fonts(parse_pdf(writer.bytes()))]
        self.assertEqual(titles, ["1 Unit", "2 Unit", "3 Unit"])


class EnrichmentTests(unittest.TestCase):
    def test_cross_references_and_summaries(self):
        writer = Writer()
        writer.page([("Chapter 1 Basics", 20, True), ("Memory is divided into frames of equal size.", 10, False),
                     ("See Figure 2.1 and Appendix A for the details.", 10, False)] + body())
        writer.page([("Chapter 2 Paging", 20, True), ("Paging maps every virtual page to a frame.", 10, False)] + body()
                    + [("Figure 2.1: The page table walk", 9, True)])
        writer.page([("Appendix A Tables", 20, True), ("Constants used in the book are listed.", 10, False)] + body())
        first, second, _ = build(writer.bytes())["tree"]
        self.assertIn('Figure 2.1 -> node 0001 "Chapter 2 Paging" (page 2)', first["text"])
        self.assertIn('Appendix A -> node 0002 "Appendix A Tables" (page 3)', first["text"])
        self.assertNotIn("<cross_references>", second["text"])
        self.assertTrue(first["summary"].startswith("Memory is divided into frames of equal size."))
        self.assertIn("Contains Figure 2.1.", second["summary"])

    def test_repeated_notices_are_not_used_as_summaries(self):
        notice = ("This material is published by Example University Press.", 8, False)
        writer = Writer()
        for part in range(1, 4):
            writer.page([(f"Part {part}", 20, True), notice])
            writer.page([(f"{part}.1 Topic", 14, True)] + body() + [notice])
        toc = [[level, title, page] for part in range(1, 4)
               for level, title, page in ((1, f"Part {part}", 2 * part - 1), (2, f"{part}.1 Topic", 2 * part))]
        nodes = flat(build(writer.bytes(toc))["tree"])
        self.assertEqual(nodes[0]["summary"], "Covers 1.1 Topic.")
        self.assertFalse([n["title"] for n in nodes if "University Press" in n["summary"]])
        self.assertIn("University Press", nodes[0]["text"])  # the text itself is untouched

    def test_summary_follows_a_title_that_shares_its_line(self):
        page = ("Traffic Planner | Live Demo Python\nTrained three models to predict how long roads stay closed.\n"
                "PrintShop | Live Demo React\nBuilt a campus printing application with local file uploads.")
        nodes = [{"title": t, "start_index": 1, "end_index": 1, "text": page, "node_id": str(i)}
                 for i, t in enumerate(["Traffic Planner", "PrintShop"])]
        enrich_tree(nodes, [page])
        self.assertIn("Trained three models", nodes[0]["summary"])
        self.assertIn("campus printing", nodes[1]["summary"])

    def test_failed_ai_summary_keeps_the_extractive_one(self):
        active = peak = 0

        async def fake_llm(model, prompt, api_key):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.001)
            active -= 1
            return "Error" if "First part 1" in prompt.split("Partial Document")[0] else "AI summary"

        with mock.patch.object(utils, "ChatGPT_API_async", fake_llm):
            tree = build(styled_book(20).bytes(), {"if_add_node_summary": True}, "sk-test")["tree"]
        self.assertEqual(tree[0]["summary"], "AI summary")
        self.assertNotIn(tree[0]["nodes"][0]["summary"], ("Error", "AI summary"))
        self.assertLessEqual(peak, utils.SUMMARY_CONCURRENCY)


if __name__ == "__main__":
    unittest.main()

"""
Tree construction: deterministic tiers first, the LLM only as a safety net.

Every tier ends in the same ``post_processing`` step, so the stored JSON has the same
fields and the same page-range meaning whichever tier produced it.
"""

import asyncio
import logging
import re
from typing import Any, Awaitable, Callable, Dict, List, Optional

from page_index import page_index_main
from pdf_layout import CAPTION, Page, ParsedDocument, parse_pdf
from toc_tiers import extract_toc, to_toc_items
from tree_enrichment import enrich_tree
from utils import (
    add_node_text, add_node_text_with_labels, add_preface_if_needed, count_tokens,
    generate_summaries_for_structure, post_processing, structure_to_list, write_node_id,
)

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "gpt-4o-2024-11-20"
ProgressCallback = Callable[[int, str], Awaitable[None]]


class TreeBuildError(Exception):
    """The document cannot be indexed; the message is safe to show to the user."""


async def build_tree(
    pdf_bytes: bytes,
    config: Dict[str, Any],
    api_key: Optional[str],
    progress_callback: Optional[ProgressCallback] = None,
    marker_markdown: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the section tree for a PDF.

    Args:
        pdf_bytes: the PDF file
        config: tree settings
        api_key: OpenAI key; only needed for Tier 4 and for AI summaries
        progress_callback: async callback taking (percent, message)
        marker_markdown: optional Marker output for the same PDF, created with
            ``--paginate_output``. It replaces the PDF's own text layer.
    """
    async def progress(percent: int, message: str) -> None:
        if progress_callback:
            await progress_callback(percent, message)

    model = config.get("model", DEFAULT_MODEL)

    await progress(35, "Reading text, fonts and layout...")
    doc = await asyncio.to_thread(parse_pdf, pdf_bytes)
    if marker_markdown:
        doc = apply_marker_markdown(doc, marker_markdown)

    await progress(50, f"Read {len(doc.pages)} pages, detecting sections...")
    toc = await asyncio.to_thread(extract_toc, doc, config)
    if toc:
        tier = toc.tier
        await progress(65, f"Found {len(toc.headings)} sections from {tier}")
        items = add_preface_if_needed(to_toc_items(toc.headings, doc))
        tree = post_processing(items, len(doc.pages))
    else:
        tier = "llm"
        logger.info("Tiers 1-3 found no usable structure, falling back to the LLM")
        if not any(page.text.strip() for page in doc.pages):
            raise TreeBuildError(
                "This PDF has no text layer and no bookmarks. Run OCR on it first."
            )
        if not api_key:
            raise TreeBuildError(
                "No structure found automatically and the AI fallback needs an OpenAI API key. "
                "Please add your API key in settings."
            )
        page_list = await asyncio.to_thread(
            lambda: [(page.text, count_tokens(page.text, model)) for page in doc.pages]
        )
        tree = await page_index_main(page_list, config, api_key, progress_callback)
        if not tree:
            raise TreeBuildError(
                "The AI fallback found no sections. Check that the OpenAI API key is valid."
            )

    if config.get("if_add_node_id", True):
        write_node_id(tree, 0)

    page_list = [(page.text, 0) for page in doc.pages]
    if config.get("if_add_node_text", False):
        add_node_text(tree, page_list)
    else:
        add_node_text_with_labels(tree, page_list)

    await progress(75, "Adding summaries and cross-references...")
    await asyncio.to_thread(enrich_tree, tree, [page.text for page in doc.pages])
    if config.get("if_add_node_summary", False):
        if api_key:
            await progress(77, "Generating AI summaries...")
            await generate_summaries_for_structure(tree, model, api_key)
        else:
            logger.warning("AI summaries are enabled but no API key is set; keeping extractive ones")

    num_nodes = len(structure_to_list(tree))
    logger.info("Built tree with %d nodes from %d pages using tier: %s", num_nodes, len(doc.pages), tier)
    return {"tree": tree, "num_pages": len(doc.pages), "num_nodes": num_nodes, "tier": tier}


# ----------------------------------------------------------------------------
# Marker input
# ----------------------------------------------------------------------------

MARKER_PAGE_BREAK = re.compile(r"^\{?(\d+)\}?-{20,}[ \t]*$", re.M)


def apply_marker_markdown(doc: ParsedDocument, markdown: str) -> ParsedDocument:
    """Use Marker's Markdown as page text. Without font data, Tier 2 is skipped."""
    breaks = list(MARKER_PAGE_BREAK.finditer(markdown))
    if not breaks:
        raise TreeBuildError(
            "marker_markdown has no page separators. Run Marker with --paginate_output."
        )
    texts: Dict[int, str] = {}
    for i, match in enumerate(breaks):
        end = breaks[i + 1].start() if i + 1 < len(breaks) else len(markdown)
        texts[int(match.group(1)) + 1] = _tag_markdown(markdown[match.end():end].strip())
    if max(texts) > len(doc.pages):
        raise TreeBuildError(
            f"marker_markdown has page {max(texts)} but the PDF has {len(doc.pages)} pages."
        )
    pages: List[Page] = [
        Page(number=page.number, text=texts.get(page.number, "")) for page in doc.pages
    ]
    return ParsedDocument(pages=pages, outline=doc.outline)


def _tag_markdown(text: str) -> str:
    """Add the same [Table N] / [Equation N] tags that the PDF parser produces."""
    out = []
    for line in text.split("\n"):
        caption = CAPTION.match(re.sub(r"[*_]|<[^>]+>", "", line).strip())
        equation = re.search(r"\\tag\{([^}]+)\}|\$\$\s*\(([\d.]+[a-z]?)\)\s*$", line)
        if caption:
            kind = caption.group(1).lower()
            kind = "Figure" if kind.startswith("fig") else kind.capitalize()
            line = f"[{kind} {caption.group(2)}] {line}"
        elif equation:
            line = f"[Equation {equation.group(1) or equation.group(2)}] {line}"
        out.append(line)
    return "\n".join(out)

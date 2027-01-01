"""
Post-extraction enrichment: node summaries and cross-references.

Node ``text`` covers whole pages, so neighbouring sections share their boundary pages.
Enrichment first works out the lines that belong to each section alone, which keeps one
section's summary and references from leaking into the next.

The node schema is unchanged: summaries use the existing ``summary`` field, and
cross-references are a tagged block at the end of ``text``, in the same spirit as the
``<physical_index_N>`` page tags already there.
"""

import logging
import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from pdf_layout import LABEL_NUMBER
from toc_tiers import numbering, title_key
from utils import structure_to_list

logger = logging.getLogger(__name__)

MAX_SUMMARY_SENTENCE = 220
MIN_NOTICE_LENGTH = 25
MIN_NOTICE_PAGES = 3
MAX_REFERENCES_PER_NODE = 25

ANCHOR = re.compile(
    r"^\[(Figure|Table|Equation|Listing|Algorithm|Theorem|Lemma|Definition|Corollary"
    rf"|Proposition|Example) ({LABEL_NUMBER})\]",
)
KINDS = {
    "fig": "Figure", "tab": "Table", "eq": "Equation", "lis": "Listing", "alg": "Algorithm",
    "the": "Theorem", "lem": "Lemma", "def": "Definition", "cor": "Corollary",
    "pro": "Proposition", "exa": "Example", "app": "Appendix", "ann": "Appendix",
    "sec": "Section", "cha": "Chapter", "ch.": "Chapter", "§": "Section",
}
REFERENCE = re.compile(
    r"(?:\b(Fig(?:ure|s?\.)s?|Tables?|Eq(?:uation|n?s?\.)s?|Listings?|Algorithms?|Theorems?"
    r"|Lemmas?|Definitions?|Corollar(?:y|ies)|Propositions?|Examples?|Appendi(?:x|ces)"
    r"|Annex(?:es)?|Sec(?:tion|\.)s?|Ch(?:apter|\.)s?)|(§))\s*"
    rf"(\(?{LABEL_NUMBER}\)?(?:\s*(?:,|and|or|to|–|-)\s*\(?{LABEL_NUMBER}\)?)*)(?![\w])",
    re.I,
)
BARE_EQUATION = re.compile(r"\((\d+\.\d+[a-z]?)\)")
PAGE_TAG = re.compile(r"^</?physical_index_\d+>$")

STOPWORDS = frozenset(
    "the and for are but not you all any can had her was one our out has have his how its may new now old see "
    "two who did get let put say she too use that this with from they will would there their what about which "
    "when make like time just him know take into year your good some could them than then look only come over "
    "think also back after work first well even want because these give most such where each between other "
    "more both been being does done very same must should shall might many much while here thus hence using "
    "used uses following given example figure table equation section chapter page note let case however since "
    "way set called see show shows shown above below another whether either within without under through "
    "value values number result results different often".split()
)


def enrich_tree(tree: List[Dict[str, Any]], page_texts: List[str]) -> None:
    """Add extractive summaries and cross-references to every node, in place."""
    nodes = structure_to_list(tree)
    sections = _section_lines(nodes, page_texts)
    _add_summaries(nodes, sections)
    _add_cross_references(nodes, sections)


# ----------------------------------------------------------------------------
# Which lines belong to which section
# ----------------------------------------------------------------------------

Lines = List[Tuple[int, str]]  # (page, text)


def _section_lines(nodes: List[Dict], page_texts: List[str]) -> List[Lines]:
    """Split the document at the section titles; result is parallel to ``nodes``."""
    pages = [text.split("\n") for text in page_texts]
    starts: List[Tuple[int, int]] = []  # (page index, line index)
    previous = (0, 0)
    for node in nodes:
        page = (node.get("start_index") or 1) - 1
        page = min(max(page, 0), len(pages) - 1)
        line = _title_line(node["title"], pages[page], previous[1] if previous[0] == page else 0)
        start = max((page, line), previous)
        starts.append(start)
        previous = start

    sections = []
    for i, (page, line) in enumerate(starts):
        end_page, end_line = starts[i + 1] if i + 1 < len(starts) else (len(pages) - 1, len(pages[-1]))
        lines: Lines = []
        for p in range(page, end_page + 1):
            first = line if p == page else 0
            last = end_line if p == end_page else len(pages[p])
            lines.extend((p + 1, text) for text in pages[p][first:last])
        sections.append(lines)
    return sections


def _title_line(title: str, lines: List[str], search_from: int) -> int:
    key = title_key(title)
    if key:
        for i in range(search_from, len(lines)):
            joined = ""
            for text in lines[i:i + 3]:
                joined += title_key(re.sub(r"[#*]|<[^>]+>", "", text))
                if joined == key:
                    return i
                if not joined or not key.startswith(joined):
                    break
        # "PrintEase" for the line "PrintEase | Live Demo | React.js"
        for i in range(search_from, len(lines)):
            if re.match(rf"\W*{re.escape(title.strip())}\s*[|:(\[–—-]", lines[i], re.I):
                return i
    return search_from


# ----------------------------------------------------------------------------
# Summaries
# ----------------------------------------------------------------------------

def _add_summaries(nodes: List[Dict], sections: List[Lines]) -> None:
    """Opening sentence, distinctive terms and numbered items. No LLM involved."""
    sections = _without_repeated_lines(sections)
    term_counts = [_term_counts(lines) for lines in sections]
    document_frequency = Counter(term for counts in term_counts for term in counts)
    for node, lines, counts in zip(nodes, sections, term_counts):
        parts = []
        opening = _opening_sentence(node["title"], lines)
        if opening:
            parts.append(opening)
        scored = {
            term: count * math.log((1 + len(nodes)) / document_frequency[term])
            for term, count in counts.items() if count >= 2
        }
        terms = [t for t in sorted(scored, key=lambda t: (-scored[t], t)) if scored[t] > 0][:6]
        if terms:
            parts.append(f"Key terms: {', '.join(terms)}.")
        labels: Dict[str, List[str]] = {}
        for _, text in lines:
            match = ANCHOR.match(text)
            if match and match.group(2) not in labels.setdefault(match.group(1), []):
                labels[match.group(1)].append(match.group(2))
        if labels:
            ranges = [f"{kind} {n[0]}" + (f" to {n[-1]}" if len(n) > 1 else "") for kind, n in labels.items()]
            parts.append(f"Contains {', '.join(ranges)}.")
        if not parts and node.get("nodes"):  # a heading followed directly by a subheading
            titles = [child["title"] for child in node["nodes"]]
            parts.append(f"Covers {'; '.join(titles)}"[:MAX_SUMMARY_SENTENCE] + ".")
        if parts:
            node["summary"] = " ".join(parts)


def _without_repeated_lines(sections: List[Lines]) -> List[Lines]:
    """Drop long lines found on several pages, such as copyright notices."""
    pages: Dict[str, set] = {}
    for lines in sections:
        for page, text in lines:
            if len(text) >= MIN_NOTICE_LENGTH:
                pages.setdefault(text.strip(), set()).add(page)
    notices = {text for text, found_on in pages.items() if len(found_on) >= MIN_NOTICE_PAGES}
    return [[(page, text) for page, text in lines if text.strip() not in notices] for lines in sections]


def _term_counts(lines: Lines) -> Counter:
    counts: Counter = Counter()
    upper: Counter = Counter()
    for _, text in lines:
        for word in re.findall(r"[A-Za-z][A-Za-z\-]{2,}", text):
            key = word.lower()
            if key not in STOPWORDS:
                counts[key] += 1
                upper[key] += word.isupper()
    # Show acronyms as written: "TLB", not "tlb".
    return Counter({
        key.upper() if upper[key] > count / 2 else key: count for key, count in counts.items()
    })


def _opening_sentence(title: str, lines: Lines) -> str:
    """First real sentence of the section, skipping the title, captions and tables."""
    key = title_key(title)
    prose: List[str] = []
    length = 0
    for _, text in lines:
        text = text.strip()
        words = re.findall(r"[A-Za-z]{2,}", text)
        if not prose:
            if title_key(text) and title_key(text) in key:
                continue
            if text.startswith(("[", "|", "<", "#", "$$", "```")) or len(words) < 5 or not text[0].isupper():
                continue
        elif text.startswith(("[", "|", "<", "#")):
            break
        prose.append(text)
        length += len(text)
        if length > 2 * MAX_SUMMARY_SENTENCE:
            break
    joined = re.sub(r"(\w)- (?=[a-z])", r"\1", " ".join(prose))
    sentence = re.split(r"(?<=[a-z\d\)][.!?])\s+(?=[A-Z])", joined, maxsplit=1)[0]
    if len(sentence) > MAX_SUMMARY_SENTENCE:
        sentence = sentence[:MAX_SUMMARY_SENTENCE].rsplit(" ", 1)[0] + "…"
    return sentence


# ----------------------------------------------------------------------------
# Cross-references
# ----------------------------------------------------------------------------

def _add_cross_references(nodes: List[Dict], sections: List[Lines]) -> None:
    """Resolve "see Eq. (3.2)" or "Appendix B" to the node that defines it."""
    if not all("node_id" in node for node in nodes):
        return  # node ids are disabled in the settings, so there is nothing to link to
    targets: Dict[Tuple[str, str], Tuple[Dict, int]] = {}
    for node, lines in zip(nodes, sections):
        for page, text in lines:
            match = ANCHOR.match(text)
            if match:
                targets.setdefault((match.group(1), match.group(2)), (node, page))
        number = _section_number(node, lines)
        if number:
            targets.setdefault(number, (node, node["start_index"]))

    linked = 0
    for node, lines in zip(nodes, sections):
        found: Dict[str, str] = {}
        for label in _references("\n".join(text for _, text in lines)):
            target = targets.get(label)
            if target and target[0] is not node and node.get("text"):
                name = f"{label[0]} {label[1]}"
                found[name] = (
                    f'{name} -> node {target[0]["node_id"]} "{target[0]["title"]}" (page {target[1]})'
                )
        if found:
            rows = list(found.values())[:MAX_REFERENCES_PER_NODE]
            node["text"] += "\n<cross_references>\n" + "\n".join(rows) + "\n</cross_references>\n"
            linked += len(rows)
    logger.info("Linked %d cross-references across %d nodes", linked, len(nodes))


def _section_number(node: Dict, lines: Lines) -> Optional[Tuple[str, str]]:
    """('Section', '4.2'), ('Chapter', '4') or ('Appendix', 'B') for a node.

    Bookmarks often omit the number, so the printed heading is checked as well.
    """
    for title in [node["title"]] + [text for _, text in lines[:2]]:
        if title_key(title) != title_key(node["title"]):
            continue
        number = numbering(title)
        if not number:
            continue
        first = chr(number[0] - 1000 + 64) if number[0] > 1000 else str(number[0])
        label = ".".join([first, *map(str, number[1:])])
        if len(number) > 1:
            return ("Section", label)
        return ("Appendix" if number[0] > 1000 else "Chapter", label)
    return None


def _references(text: str) -> List[Tuple[str, str]]:
    found = []
    for match in REFERENCE.finditer(text):
        word = (match.group(1) or match.group(2)).lower()
        kind = KINDS["eq" if word.startswith("eq") else word[:3]]
        for number in re.findall(LABEL_NUMBER, match.group(3)):
            found.append((kind, number))
            if kind == "Section" and "." not in number:
                found.append(("Chapter", number))  # papers call top-level units sections
    found.extend(("Equation", n) for n in BARE_EQUATION.findall(text))
    return list(dict.fromkeys(found))

"""
In-process search and context assembly over a stored document tree.

Complements the LLM's tree navigation with three things it is bad at:

* exact lookups ("Equation 3.14", an error code, a quoted phrase) and BM25 keyword search
* an outline that fits the prompt, however many sections the book has
* a context that fits the model, with shared pages included once

The ``[Equation N]`` style tags and ``<cross_references>`` blocks it reads are written by
tree-service (``pdf_layout`` and ``tree_enrichment``). Trees stored before those existed
still work; they just rely on plain text matches.
"""

import math
import re
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

CHARS_PER_TOKEN = 4
LABEL_NUMBER = r"(?:\d+|[A-Z])(?:[.\-–]\d+)*[a-z]?"

PAGE_BLOCK = re.compile(r"<physical_index_(\d+)>\n(.*?)\n?</physical_index_\1>", re.S)
REFERENCE_BLOCK = re.compile(r"\n?<cross_references>\n(.*?)</cross_references>\n?", re.S)
REFERENCE_ROW = re.compile(r"^(.+?) -> node (\S+) ", re.M)
SCRIPT_MARKS = re.compile(r"[_^]\{([^{}]*)\}")
LINE_HYPHEN = re.compile(r"(?<=[a-z])-\n(?=[a-z])")
WORD = re.compile(r"[A-Za-z0-9]+(?:[._\-][A-Za-z0-9]+)*")

QUOTED = re.compile(r"\"([^\"]{2,80})\"|“([^”]{2,80})”|`([^`]{2,80})`")
LABELLED = re.compile(
    r"\b(Figure|Fig\.?|Table|Equation|Eqn?\.?|Listing|Algorithm|Theorem|Lemma|Definition"
    rf"|Corollary|Proposition|Example)\s*\(?({LABEL_NUMBER})\)?(?!\w)", re.I)
SECTION = re.compile(rf"\b(Section|Sec\.|Chapter|Appendix|Annex)\s+({LABEL_NUMBER})(?!\w)", re.I)
# Codes and identifiers: 0x1F, ERR_TIMEOUT, getValue, O_RDONLY, RFC-2616, x86
IDENTIFIER = re.compile(
    r"(?<!\w)(?=\w*[A-Za-z])(?:\w*[A-Za-z]\w*[._\-]?\d[\w.\-]*|\d\w*[A-Za-z]\w*|\w+_\w+|[a-z]+[A-Z]\w*|[A-Z]{2,}\w*)")

STOPWORDS = frozenset(
    "a an and any are as at be by can could do does did explain describe for from give how i in into is it its "
    "list me my of on or show tell that the their them there these this those to was were what when where which "
    "who why will with would you your about between difference please find say says book document chapter section".split()
)


@dataclass
class Hit:
    node_id: str
    page: int
    score: float
    exact: bool
    match: str


def tokenize(text: str) -> List[str]:
    """Lower-case words; compounds such as 'page-table' also yield their parts."""
    tokens = []
    for word in WORD.findall(SCRIPT_MARKS.sub(r"\1", LINE_HYPHEN.sub("", text))):
        word = word.lower()
        parts = re.split(r"[._\-]", word) if re.search(r"[a-z]", word) else []
        for token in [word] + (parts if len(parts) > 1 else []):
            tokens.append(token[:-1] if len(token) > 4 and token[-1] == "s" and token[-2] != "s" else token)
    return tokens


def query_terms(query: str) -> List[str]:
    return [t for t in dict.fromkeys(tokenize(query)) if t not in STOPWORDS and (len(t) > 1 or t.isdigit())]


class TreeIndex:
    """Flattened tree plus a page-level BM25 index."""

    def __init__(self, tree: List[Dict[str, Any]]):
        self.nodes: Dict[str, Dict[str, Any]] = {}
        self.order: List[str] = []
        self.depth: Dict[str, int] = {}
        self.parent: Dict[str, Optional[str]] = {}
        self.pages: Dict[int, str] = {}
        self.node_pages: Dict[str, List[int]] = {}
        self.references: Dict[str, List[Tuple[str, str]]] = {}
        self._covering: Dict[int, List[str]] = defaultdict(list)
        self._flatten(tree if isinstance(tree, list) else [tree], 0, None)
        self._repair_empty_sections()

        self._postings: Dict[str, Dict[int, int]] = defaultdict(dict)
        self._lengths: Dict[int, int] = {}
        for page, text in self.pages.items():
            tokens = tokenize(text)
            self._lengths[page] = len(tokens)
            for token, count in Counter(tokens).items():
                self._postings[token][page] = count
        self._average_length = sum(self._lengths.values()) / max(1, len(self._lengths)) or 1.0
        self._title_tokens = {
            i: Counter(tokenize(f"{n.get('title', '')} {n.get('title', '')} {n.get('summary', '')}"))
            for i, n in self.nodes.items()
        }

    def _flatten(self, nodes: List[Dict[str, Any]], depth: int, parent: Optional[str]) -> None:
        for node in nodes:
            node_id = node.get("node_id")
            if node_id is not None:
                self.nodes[node_id] = node
                self.order.append(node_id)
                self.depth[node_id] = depth
                self.parent[node_id] = parent
                text = node.get("text") or ""
                block = REFERENCE_BLOCK.search(text)
                self.references[node_id] = REFERENCE_ROW.findall(block.group(1)) if block else []
                text = REFERENCE_BLOCK.sub("", text)
                pages = [(int(n), t) for n, t in PAGE_BLOCK.findall(text)]
                if not pages and text.strip():  # stored without page tags (if_add_node_text)
                    pages = [(-len(self.order), text)]
                self.node_pages[node_id] = [n for n, _ in pages]
                for number, page_text in pages:
                    self.pages.setdefault(number, page_text)
                    self._covering[number].append(node_id)
            self._flatten(node.get("nodes") or node.get("children") or [], depth + 1, node_id or parent)

    def _repair_empty_sections(self) -> None:
        """Older trees can end a section before its start page, which left it without text."""
        for node_id, node in self.nodes.items():
            page = node.get("start_index")
            if not self.node_pages[node_id] and page in self.pages:
                self.node_pages[node_id] = [page]
                self._covering[page].append(node_id)

    # -- search ---------------------------------------------------------------

    def page_scores(self, query: str) -> Dict[int, float]:
        k1, b, total = 1.2, 0.75, len(self.pages)
        scores: Dict[int, float] = defaultdict(float)
        for token in query_terms(query):
            postings = self._postings.get(token)
            if not postings:
                continue
            idf = math.log(1 + (total - len(postings) + 0.5) / (len(postings) + 0.5))
            for page, count in postings.items():
                norm = k1 * (1 - b + b * self._lengths[page] / self._average_length)
                scores[page] += idf * count * (k1 + 1) / (count + norm)
        return scores

    def search(self, query: str, limit: int = 8) -> List[Hit]:
        """Exact matches first, then BM25, one hit per section."""
        hits = self._exact_hits(query)
        seen = {hit.node_id for hit in hits}
        terms = [t for t in query_terms(query) if t in self._postings]
        terms.sort(key=lambda t: len(self._postings[t]))
        ranked = []
        for page, score in sorted(self.page_scores(query).items(), key=lambda i: -i[1])[:4 * limit]:
            matched = [t for t in terms if page in self._postings[t]]
            node_id = self._node_at(page, matched[0] if matched else "", terms)
            boost = sum(1 for t in terms if t in self._title_tokens[node_id]) / max(1, len(terms))
            ranked.append(Hit(node_id, page, score * (1 + boost), False, ", ".join(matched[:4])))
        for hit in sorted(ranked, key=lambda h: -h.score):
            if hit.node_id not in seen:
                seen.add(hit.node_id)
                hits.append(hit)
        return hits[:limit]

    def _exact_hits(self, query: str) -> List[Hit]:
        needles: List[Tuple[str, List[str]]] = []  # (label shown, strings to look for)
        for groups in QUOTED.findall(query):
            phrase = next(g for g in groups if g)
            needles.append((f'"{phrase}"', [phrase]))
        for kind, number in LABELLED.findall(query):
            kind = {"fig": "Figure", "eq": "Equation", "eqn": "Equation"}.get(
                kind.lower().rstrip("."), kind.capitalize())
            # The tag marks the definition; plain mentions are the fallback for old trees.
            plain = [f"({number})"] if kind == "Equation" else []
            needles.append((f"{kind} {number}", [f"[{kind} {number}]", f"{kind} {number}"] + plain))
        bare = SECTION.sub(" ", LABELLED.sub(" ", QUOTED.sub(" ", query)))
        needles += [(word, [word]) for word in dict.fromkeys(IDENTIFIER.findall(bare))]

        hits: List[Hit] = []
        for kind, number in SECTION.findall(query):
            node_id = self._section(kind, number)
            if node_id:
                hits.append(Hit(node_id, self.nodes[node_id].get("start_index") or 0, 100.0, True, f"{kind} {number}"))

        for label, variants in needles:
            for variant in variants:
                edge = r"(?!\d|\.\d)" if variant[-1].isalnum() else ""
                start = r"(?<![\w.])" if variant[0].isalnum() else ""
                pattern = re.compile(start + re.escape(variant).replace(r"\ ", r"\s+") + edge,
                                     re.I if " " in variant else 0)
                found = [(p, m) for p, text in self.pages.items() if (m := pattern.search(text))]
                # A term that is everywhere ("CPU" in an OS book) identifies nothing.
                if found and len(found) <= max(3, 0.05 * len(self.pages)):
                    for page, match in found[:3]:
                        hits.append(Hit(self._node_at(page, match.group(0)), page, 50.0, True, label))
                    break
        unique: "OrderedDict[str, Hit]" = OrderedDict()
        for hit in hits:
            unique.setdefault(hit.node_id, hit)
        return list(unique.values())

    def _section(self, kind: str, number: str) -> Optional[str]:
        words = {"sec.": r"(?:section\s+)?", "section": r"(?:section\s+)?", "chapter": r"(?:chapter\s+)?"}
        prefix = words.get(kind.lower(), r"(?:appendix|annex)\s+")
        pattern = re.compile(rf"^{prefix}{re.escape(number)}(?![\w]|\.\d)", re.I)
        return next((i for i in self.order if pattern.match(self.nodes[i].get("title", ""))), None)

    def _node_at(self, page: int, needle: str, terms: Iterable[str] = ()) -> str:
        """Section holding ``needle`` on a page that several sections share."""
        covering = self._covering[page]
        if len(covering) == 1:
            return covering[0]
        text = self.pages[page].lower()
        position = text.find(needle.lower()) if needle else -1
        best = None
        for node_id in covering:
            node = self.nodes[node_id]
            if (node.get("start_index") or 0) < page:
                best = node_id
                continue
            title = re.sub(r"^[\d.]+\s+", "", node.get("title", "")).lower()
            heading = text.find(title)
            if 0 <= heading <= position:
                best = node_id
        return best or max(covering, key=lambda i: sum(t in self._title_tokens[i] for t in terms))

    # -- prompt material --------------------------------------------------------

    def outline(self, hits: List[Hit], max_tokens: int) -> str:
        """One line per section. When space is short, summaries go to the best keyword
        matches first, and the deepest levels without a match are folded away."""
        budget = max_tokens * CHARS_PER_TOKEN

        def line(node_id: str) -> str:
            node = self.nodes[node_id]
            return (f"{'  ' * self.depth[node_id]}[{node_id}] {node.get('title', 'Untitled')} "
                    f"(p. {node.get('start_index', '?')}-{node.get('end_index', '?')})")

        keep = set(self.order)
        deepest = max(self.depth.values(), default=0)
        needed = {a for hit in hits for a in self._ancestry(hit.node_id)}
        while deepest > 0 and sum(len(line(i)) + 1 for i in keep) > budget:
            deepest -= 1
            keep = {i for i in self.order if self.depth[i] <= deepest} | needed

        hidden = Counter(self.parent[i] for i in self.order if i not in keep)
        lines = {i: line(i) + (f" (+{hidden[i]} subsections)" if hidden[i] else "")
                 for i in self.order if i in keep}
        remaining = budget - sum(len(text) + 1 for text in lines.values())
        scores = {hit.node_id: hit.score for hit in hits}
        for node_id in sorted(lines, key=lambda i: (-scores.get(i, 0), self.depth[i])):
            summary = self.nodes[node_id].get("summary")
            if summary and len(summary) + 3 <= remaining:
                lines[node_id] += f" - {summary}"
                remaining -= len(summary) + 3
        return "\n".join(lines.values())

    def _ancestry(self, node_id: Optional[str]) -> List[str]:
        chain = []
        while node_id is not None:
            chain.append(node_id)
            node_id = self.parent[node_id]
        return chain

    def related(self, node_ids: List[str], limit: int = 15) -> List[Tuple[str, str]]:
        """(node id, why) for sections worth checking when the context falls short."""
        found: "OrderedDict[str, str]" = OrderedDict()
        position = {i: n for n, i in enumerate(self.order)}
        for node_id in node_ids:
            for label, target in self.references.get(node_id, []):
                found.setdefault(target, f"defines {label}")
        for node_id in node_ids:
            at = position[node_id]
            for offset, reason in ((1, "next section"), (-1, "previous section")):
                if 0 <= at + offset < len(self.order):
                    found.setdefault(self.order[at + offset], reason)
            if self.parent[node_id] is not None:
                found.setdefault(self.parent[node_id], "parent section")
        return [(i, why) for i, why in found.items() if i in self.nodes and i not in node_ids][:limit]

    def context(self, node_ids: List[str], question: str, max_tokens: int) -> Tuple[str, List[str]]:
        """Text of the sections, each page once, and the ids that contributed text.

        If it does not fit, the pages that match the question best are kept.
        """
        owners: "OrderedDict[int, str]" = OrderedDict()
        for node_id in node_ids:
            for page in self.node_pages.get(node_id, []):
                owners.setdefault(page, node_id)

        budget = max_tokens * CHARS_PER_TOKEN
        if sum(len(self.pages[p]) for p in owners) > budget:
            scores = self.page_scores(question)
            kept, used = set(), 0
            for page in sorted(owners, key=lambda p: -scores.get(p, 0.0)):
                if used + len(self.pages[page]) <= budget:
                    kept.add(page)
                    used += len(self.pages[page])
            if not kept and owners:  # a single page larger than the whole budget
                kept.add(max(owners, key=lambda p: scores.get(p, 0.0)))
        else:
            kept = set(owners)

        parts, used_ids = [], []
        for node_id in node_ids:
            own_pages = self.node_pages.get(node_id, [])
            if not any(page in kept for page in own_pages):
                continue
            node = self.nodes[node_id]
            body = []
            for page in own_pages:
                if page in kept and owners[page] == node_id:
                    text = self.pages[page][:budget]
                    body.append(text if page < 0 else
                                f"<physical_index_{page}>\n{text}\n</physical_index_{page}>")
            shared = [page for page in own_pages if page in kept and owners[page] != node_id]
            if shared:
                body.append(f"(page {', '.join(map(str, shared))}: included under another section)")
            omitted = [page for page in own_pages if page not in kept]
            if omitted:
                body.append(f"({len(omitted)} less relevant pages of this section omitted)")
            links = [f"{label} is in node {target}" for label, target in self.references[node_id]]
            if links:
                body.append("Cross-references: " + "; ".join(links))
            start, end = node.get("start_index", "?"), node.get("end_index", "?")
            parts.append(f"[Node {node_id}: {node.get('title', 'Untitled')}, pages {start}-{end}]\n" + "\n".join(body))
            used_ids.append(node_id)
        return "\n\n".join(parts), used_ids

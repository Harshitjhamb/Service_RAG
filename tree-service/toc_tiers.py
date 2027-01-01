"""
Deterministic table-of-contents extraction (Tiers 1-3).

Each tier yields a flat list of ``Heading`` objects in reading order. The first list that
passes ``rejection_reason`` wins; if none does, the caller falls back to the LLM (Tier 4).

* Tier 1 - embedded PDF bookmarks
* Tier 2 - font size, weight and standalone lines, relative to the median body size
* Tier 3 - Markdown ``#`` headers and structural patterns ("Chapter 4", "4.2 Paging")
"""

import logging
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from statistics import median
from typing import Any, Callable, Dict, List, Optional, Tuple

from pdf_layout import CAPTION, STATEMENT, Line, Page, ParsedDocument

logger = logging.getLogger(__name__)

MAX_TITLE_LENGTH = 160

SHORT_DOCUMENT_PAGES = 5
NUMBER_WORDS = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty"
).split()
DIVISION = re.compile(
    rf"^(part|chapter|appendix|annex|unit|module)\s+(\d{{1,3}}|[ivxlc]+|[a-z]|{'|'.join(NUMBER_WORDS)})"
    r"(?=$|[\s:.\-–—])[\s:.\-–—]*(.*)$",
    re.I,
)
# "4.2.1 Paging", "A.3 Proofs". A single number needs the extra checks in _numbered().
SECTION_NUMBER = re.compile(r"^((?:\d{1,3}|[A-Z])(?:\.\d{1,3}){1,5})\.?\s+(\S.*)$")
CHAPTER_NUMBER = re.compile(r"^(\d{1,2})\.?\s+([A-Z].*)$")
STANDALONE = re.compile(
    r"^(preface|foreword|introduction|prologue|epilogue|conclusions?|glossary|bibliography"
    r"|references|index|acknowledge?ments?|list of (?:figures|tables|symbols)|abstract"
    r"|about the authors?|further reading)$",
    re.I,
)
PAGE_LABEL = re.compile(
    r"^(?:page|p\.?|slide|sheet|scan|img|image|blank|untitled)?[\s_\-]*(?:\d+|[ivxlc]+)?(?:\.\w{2,4})?$",
    re.I,
)
CONTENTS_LINE = re.compile(r"(?:\.\s?){3,}\s*\w{0,6}$|\s(?:\d{1,4}|[ivxl]{1,6})$")
MARKDOWN_HEADER = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")


@dataclass(slots=True)
class Heading:
    title: str
    page: int                  # 1-based physical page
    level: int                 # 1 = top; gaps are closed by nest_levels()
    y: Optional[float] = None  # position on the page, when known


@dataclass(slots=True)
class TocResult:
    tier: str
    headings: List[Heading]


def extract_toc(doc: ParsedDocument, config: Dict[str, Any]) -> Optional[TocResult]:
    """Run Tiers 1-3 in strict order; None means the LLM fallback is needed."""
    num_pages = len(doc.pages)
    tiers: List[Tuple[str, Callable[[ParsedDocument], List[Heading]]]] = [
        ("bookmarks", headings_from_bookmarks),
        ("fonts", headings_from_fonts),
        ("patterns", headings_from_patterns),
    ]
    for position, (name, extract) in enumerate(tiers):
        headings = extract(doc)
        reason = rejection_reason(headings, num_pages)
        if reason:
            logger.info("Tier %d (%s) rejected: %s", position + 1, name, reason)
            continue
        finer = [tier for _, tier in tiers[position + 1:]]
        headings = _subdivide_large_sections(headings, doc, finer, config)
        headings = nest_levels(headings, config.get("max_tree_depth", 5))
        logger.info("Tier %d (%s) accepted: %d headings", position + 1, name, len(headings))
        return TocResult(tier=name, headings=headings)
    return None


# ----------------------------------------------------------------------------
# Validation and shared clean-up
# ----------------------------------------------------------------------------

def rejection_reason(headings: List[Heading], num_pages: int) -> Optional[str]:
    """Why this list cannot be the document's structure, or None if it is usable."""
    needed = 3 if num_pages > 30 else 2
    if len(headings) < needed:
        return f"only {len(headings)} headings"
    if sum(bool(PAGE_LABEL.match(h.title)) for h in headings) > 0.5 * len(headings):
        return "titles are page labels"
    if Counter(h.title for h in headings).most_common(1)[0][1] > max(3, 0.5 * len(headings)):
        return "one title repeats"
    if len(headings) > (30 if num_pages <= SHORT_DOCUMENT_PAGES else 8) * num_pages:
        return "too many headings per page"
    if num_pages >= 10 and headings[-1].page < num_pages / 2:
        return "headings stop before the middle of the document"
    if num_pages >= 50:
        starts = [1] + [h.page for h in headings] + [num_pages]
        if max(b - a for a, b in zip(starts, starts[1:])) > 0.6 * num_pages:
            return "one section spans most of the document"
    return None


def nest_levels(headings: List[Heading], max_depth: int) -> List[Heading]:
    """Turn raw levels into gap-free nesting and drop anything below ``max_depth``."""
    result, stack = [], []
    for heading in headings:
        while stack and stack[-1] >= heading.level:
            stack.pop()
        stack.append(heading.level)
        if len(stack) <= max_depth:
            result.append(replace(heading, level=len(stack)))
    return result


def to_toc_items(headings: List[Heading], doc: ParsedDocument) -> List[Dict[str, Any]]:
    """Convert to the flat format consumed by ``utils.post_processing``."""
    items, counters, previous_page = [], [], 0
    for heading in headings:
        counters = counters[:heading.level] + [0] * (heading.level - len(counters))
        counters[-1] += 1
        # Only then does the previous section end on the page before.
        starts_page = heading.page > previous_page and _starts_page(heading, doc.pages[heading.page - 1])
        items.append({
            "structure": ".".join(map(str, counters)),
            "title": heading.title,
            "physical_index": heading.page,
            "appear_start": "yes" if starts_page else "no",
        })
        previous_page = heading.page
    return items


def clean_title(text: str) -> str:
    text = re.sub(r"(?:\.\s?){4,}\s*\w*$", "", text)  # dot leaders
    return re.sub(r"\s+", " ", text).strip()[:MAX_TITLE_LENGTH]


def title_key(text: str) -> str:
    """Comparison key that ignores numbering, case and punctuation."""
    text = text.strip()
    match = DIVISION.match(text)
    if match and match.group(3):
        text = match.group(3)
    else:
        text = re.sub(r"^(?:\d{1,3}|[A-Z])(?:\.\d{1,3})*\.?\s+(?=\S)", "", text)
    return re.sub(r"[\W_]+", "", text).lower()


def _starts_page(heading: Heading, page: Page) -> bool:
    """True when no body text precedes the heading on its page."""
    key = title_key(heading.title)
    lines = [l for l in page.lines if not l.furniture] if page.lines else None
    texts = [l.plain for l in lines] if lines is not None else [
        re.sub(r"<[^>]+>|[#*]", "", t) for t in page.text.split("\n") if t.strip()
    ]
    if lines is not None and heading.y is not None:
        above = [l for l in lines if l.bbox[3] <= heading.y + 2]
        return all(DIVISION.match(l.plain) or len(l.plain) <= 3 for l in above)
    joined = ""
    for text in texts[:4]:
        joined += title_key(text)
        if key and joined.endswith(key) and len(joined) <= len(key) + 12:
            return True
    return False


def _longest_ordered(values: list, strict: bool) -> List[int]:
    """Indices of the longest increasing (or non-decreasing) subsequence."""
    find = bisect_left if strict else bisect_right
    tails, tail_index, previous = [], [], [-1] * len(values)
    for i, value in enumerate(values):
        position = find(tails, value)
        previous[i] = tail_index[position - 1] if position else -1
        if position == len(tails):
            tails.append(value)
            tail_index.append(i)
        else:
            tails[position], tail_index[position] = value, i
    result, i = [], tail_index[-1] if tail_index else -1
    while i >= 0:
        result.append(i)
        i = previous[i]
    return result[::-1]


def numbering(title: str) -> Optional[Tuple[int, ...]]:
    """Sortable section number: '4.2 X' -> (4, 2); 'Appendix B' -> (1002,); else None."""
    match = DIVISION.match(title)
    if match:
        kind, label = match.group(1).lower(), match.group(2).lower()
        if kind in ("part", "unit", "module"):
            return None
        if kind in ("appendix", "annex"):
            return (1000 + (int(label) if label.isdigit() else ord(label[0]) - 96),)
        value = _to_int(label)
        return (value,) if value else None
    match = SECTION_NUMBER.match(title) or CHAPTER_NUMBER.match(title)
    if not match:
        return None
    head, *rest = match.group(1).split(".")
    first = int(head) if head.isdigit() else 1000 + ord(head) - 64
    return (first, *map(int, rest))


def _to_int(label: str) -> int:
    if label.isdigit():
        return int(label)
    if label in NUMBER_WORDS:
        return NUMBER_WORDS.index(label) + 1
    values = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
    total = 0
    for a, b in zip(label, label[1:] + " "):
        value = values.get(a, 0)
        total += -value if values.get(b, 0) > value else value
    return total


def _drop_misnumbered(headings: List[Heading]) -> List[Heading]:
    """Remove numbered lines that break the sequence: list items, citations, repeats.

    Skipped when it would remove a lot, because some books restart numbering per chapter.
    """
    numbered = [(i, numbering(h.title)) for i, h in enumerate(headings)]
    numbered = [(i, n) for i, n in numbered if n]
    kept = {numbered[k][0] for k in _longest_ordered([n for _, n in numbered], strict=True)}
    dropped = {i for i, _ in numbered} - kept
    if len(dropped) > 0.35 * len(numbered):
        return headings
    return [h for i, h in enumerate(headings) if i not in dropped]


def _contents_pages(pages: List[Page]) -> set:
    """Printed contents pages: their entries look like headings but are not."""
    found = set()
    for page in pages[:max(30, len(pages) // 8)]:
        texts = [l.plain for l in page.lines if not l.furniture] or page.text.split("\n")
        texts = [t for t in texts if t.strip()]
        entries = sum(bool(CONTENTS_LINE.search(t)) or t.strip().isdigit() for t in texts)
        if entries >= 5 and entries >= 0.4 * len(texts):
            found.add(page.number)
        elif entries >= 5 and entries >= 0.2 * len(texts) and page.number - 1 in found:
            found.add(page.number)  # last page of the listing, laid out more loosely
    return found


# ----------------------------------------------------------------------------
# Tier 1: bookmarks
# ----------------------------------------------------------------------------

def headings_from_bookmarks(doc: ParsedDocument) -> List[Heading]:
    num_pages = len(doc.pages)
    headings = []
    for level, title, page, *_ in doc.outline:
        title = clean_title(title)
        if title and 1 <= page <= num_pages:
            headings.append(Heading(title, page, level, _find_title(title, doc.pages[page - 1])))
    if not headings:
        return []

    ordered = _longest_ordered([h.page for h in headings], strict=False)
    if len(ordered) < 0.8 * len(headings):
        logger.info("Bookmarks point to pages out of order; ignoring them")
        return []
    return [headings[i] for i in ordered]


def _find_title(title: str, page: Page) -> Optional[float]:
    """Vertical position of a bookmark's heading on its page."""
    key = title_key(title)
    if not key:
        return None
    lines = [l for l in page.lines if not l.furniture]
    for i, line in enumerate(lines):
        joined = ""
        for part in lines[i:i + 3]:
            joined += title_key(part.plain)
            if joined == key:
                return line.bbox[1]
            if not key.startswith(joined):
                break
    return None


# ----------------------------------------------------------------------------
# Tier 2: fonts
# ----------------------------------------------------------------------------

Style = Tuple[float, bool]


def headings_from_fonts(doc: ParsedDocument) -> List[Heading]:
    if not doc.has_font_metadata:
        return []
    contents = _contents_pages(doc.pages)
    found: List[Tuple[Heading, Style]] = []
    for page in doc.pages:
        if page.number not in contents:
            found.extend(_styled_headings(page, doc.body_size, len(doc.pages) <= SHORT_DOCUMENT_PAGES))

    found = _drop_front_matter(found, len(doc.pages))
    found = _drop_noisy_styles(found, len(doc.pages))
    levels = _style_levels(found)
    headings = []
    for heading, style in found:
        depth = _depth(heading.title)
        headings.append(replace(heading, level=levels[style] if depth is None else depth))
    return _drop_repeats(_drop_misnumbered(headings))


def _is_heading_style(line: Line, body: float) -> bool:
    larger = line.size >= 1.1 * body
    return larger or (line.bold and line.size >= 0.95 * body)


def _looks_like_title(text: str) -> bool:
    if not 2 <= len(text) <= MAX_TITLE_LENGTH or CAPTION.match(text) or STATEMENT.match(text):
        return False
    if sum(c.isalpha() for c in text) < max(2, 0.4 * len(text)):
        return False
    numbered = SECTION_NUMBER.match(text)
    first_letter = (numbered.group(2) if numbered else text)[0]
    return not first_letter.islower() and text[-1] not in ".,;:=" and "@" not in text


def _styled_headings(page: Page, body: float, short: bool) -> List[Tuple[Heading, Style]]:
    lines = [l for l in page.lines if not (l.furniture or l.in_table or l.is_math)]
    result: List[Tuple[Heading, Style]] = []
    last: Optional[Line] = None     # last line merged into result[-1]
    merged = 0
    previous: Optional[Line] = None
    for line in lines:
        before, previous = previous, line
        if line.mono or not _is_heading_style(line, body):
            continue
        style = (line.size, line.bold)

        # "CHAPTER 3" or a large "3" set above the chapter title.
        label = bool(re.fullmatch(r"\d{1,2}|[A-Z]", line.plain)) and line.size >= 1.4 * body
        if last is not None and before is last:
            open_label = re.fullmatch(r"\d{1,2}|[A-Z]", last.plain) or (
                DIVISION.match(last.plain) and not DIVISION.match(last.plain).group(3))
            gap = line.bbox[1] - last.bbox[3]
            if open_label and merged == 1 and gap < 8 * body and len(line.plain) > 1:
                heading, _ = result[-1]
                prefix = heading.title if len(heading.title) > 2 else f"Chapter {heading.title}"
                result[-1] = (replace(heading, title=clean_title(f"{prefix} {line.plain}")), style)
                last, merged = line, 2
                continue
            # A long title wrapped over several lines.
            continues = (
                style == result[-1][1] and gap < 0.9 * line.size and merged < 4
                and numbering(line.plain) is None and not DIVISION.match(line.plain)
            )
            if continues:
                heading, _ = result[-1]
                result[-1] = (replace(heading, title=clean_title(f"{heading.title} {line.plain}")), style)
                last, merged = line, merged + 1
                continue

        # Standalone: not a bold or enlarged line inside a running paragraph. Short documents
        # are often set too tightly to tell, and there such a line is nearly always a heading.
        in_paragraph = (
            not short and before is not None and before.block == line.block
            and line.bbox[1] - before.bbox[3] < 0.5 * line.size
            and not _is_heading_style(before, body)
        )
        if in_paragraph or not (label or _looks_like_title(line.plain) or DIVISION.match(line.plain)):
            last = None
            continue
        result.append((Heading(clean_title(line.plain), page.number, 1, line.bbox[1]), style))
        last, merged = line, 1

    # Joined lines can turn out to be a sentence or a stray label.
    return [(h, s) for h, s in result if _looks_like_title(h.title)]


def _depth(title: str) -> Optional[int]:
    """Level implied by numbering: Part 0, Chapter 1, '4.2' 2, ..."""
    match = DIVISION.match(title)
    if match and match.group(1).lower() in ("part", "unit", "module"):
        return 0
    number = numbering(title)
    return len(number) if number else None


def _drop_front_matter(found, num_pages: int):
    """Drop the book title, authors and publisher: whatever precedes the first section."""
    for i, (heading, _) in enumerate(found):
        if heading.page > max(2, 0.1 * num_pages):
            break
        if numbering(heading.title) or DIVISION.match(heading.title) or STANDALONE.match(heading.title):
            return found[i:]
    return found


def _drop_noisy_styles(found, num_pages: int):
    """Keep the most prominent styles until the total stops looking like headings."""
    if num_pages <= SHORT_DOCUMENT_PAGES:
        return found  # a resume or a form has many real headings per page
    counts = Counter(style for _, style in found)
    keep, total = set(), 0
    for style in sorted(counts, reverse=True):
        numbered = sum(numbering(h.title) is not None for h, s in found if s == style)
        pages = len({h.page for h, s in found if s == style})
        if counts[style] >= 2.5 * pages and numbered < 0.2 * counts[style]:
            continue  # several per page: labels inside figures
        if total + counts[style] > 3 * num_pages and numbered < 0.5 * counts[style]:
            continue
        keep.add(style)
        total += counts[style]
    return [(h, s) for h, s in found if s in keep]


def _style_levels(found) -> Dict[Style, int]:
    """Level per style. Numbered headings calibrate the visual ranking."""
    by_style: Dict[Style, List[Optional[int]]] = defaultdict(list)
    for heading, style in found:
        by_style[style].append(_depth(heading.title))

    levels: Dict[Style, int] = {}
    current = 0
    for style in sorted(by_style, reverse=True):     # largest first, bold before regular
        depths = [d for d in by_style[style] if d is not None]
        if len(depths) >= max(2, 0.2 * len(by_style[style])):
            current = max(1, round(median(depths)))
        else:
            current += 1
        levels[style] = current
    return levels


def _drop_repeats(headings: List[Heading]) -> List[Heading]:
    """Drop a title seen again within two pages (running heads, 'continued' pages).

    "7.2.1 General" and "7.3.1 General" differ in number, and a chapter may share its
    name with its first section, so number and level are part of the comparison.
    """
    result, last_seen = [], {}
    for heading in headings:
        key = (title_key(heading.title), numbering(heading.title), heading.level)
        if key in last_seen and heading.page - last_seen[key] <= 2:
            last_seen[key] = heading.page
            continue
        last_seen[key] = heading.page
        result.append(heading)
    return result


# ----------------------------------------------------------------------------
# Tier 3: Markdown headers and structural patterns
# ----------------------------------------------------------------------------

def headings_from_patterns(doc: ParsedDocument) -> List[Heading]:
    markdown = _markdown_headings(doc)
    if not rejection_reason(markdown, len(doc.pages)):
        return markdown
    return _structural_headings(doc)


def _has_code_font(doc: ParsedDocument) -> bool:
    """True when monospaced text marks code, rather than being the body font."""
    lines = [l for page in doc.pages for l in page.lines]
    return sum(l.mono for l in lines) < 0.5 * len(lines)


def _page_texts(page: Page, skip_mono: bool) -> List[Tuple[str, Optional[float]]]:
    if page.lines:
        return [
            (l.plain, l.bbox[1]) for l in page.lines
            if not (l.furniture or l.in_table or l.is_math or (l.mono and skip_mono))
        ]
    return [(text.strip(), None) for text in page.text.split("\n") if text.strip()]


def _markdown_headings(doc: ParsedDocument) -> List[Heading]:
    headings, in_code = [], False
    skip_mono = _has_code_font(doc)
    for page in doc.pages:
        for text, y in _page_texts(page, skip_mono):
            if text.startswith(("```", "~~~")):
                in_code = not in_code
                continue
            match = None if in_code else MARKDOWN_HEADER.match(text)
            if not match:
                continue
            title = clean_title(re.sub(r"<[^>]+>|[*`]", "", match.group(2)))
            # '# compute the mean' is a code comment, not a title.
            if title and not title[0].islower() and title[-1] not in ";,{=":
                depth = _depth(title)
                level = len(match.group(1)) if depth is None else depth
                headings.append(Heading(title, page.number, level, y))
    return _drop_repeats(_drop_misnumbered(headings))


def _structural_headings(doc: ParsedDocument) -> List[Heading]:
    contents = _contents_pages(doc.pages)
    skip_mono = _has_code_font(doc)
    headings: List[Heading] = []
    single_numbers: List[Heading] = []
    for page in doc.pages:
        if page.number in contents:
            continue
        texts = _page_texts(page, skip_mono)
        for i, (text, y) in enumerate(texts):
            if len(text) > 120 or CONTENTS_LINE.search(text) and re.search(r"\.{3,}", text):
                continue
            division = DIVISION.match(text)
            if division:
                rest = division.group(3)
                if not rest and i + 1 < len(texts) and _looks_like_title(texts[i + 1][0]):
                    text = f"{text.rstrip(' :.-')} {texts[i + 1][0]}"
                elif rest and (rest[0].islower() or rest[-1] in ".,;"):
                    continue  # "Chapter 4 describes ..." is prose
                headings.append(Heading(clean_title(text), page.number, _depth(text) or 0, y))
            elif SECTION_NUMBER.match(text) and _looks_like_title(text):
                headings.append(Heading(clean_title(text), page.number, _depth(text), y))
            elif STANDALONE.match(text):
                headings.append(Heading(clean_title(text), page.number, 1, y))
            elif CHAPTER_NUMBER.match(text) and _looks_like_title(text):
                single_numbers.append(Heading(clean_title(text), page.number, 1, y))

    headings += _plausible_chapters(single_numbers, headings)
    headings.sort(key=lambda h: (h.page, h.y if h.y is not None else 0))
    return _drop_repeats(_drop_misnumbered(headings))


def _plausible_chapters(candidates: List[Heading], sections: List[Heading]) -> List[Heading]:
    """Accept '4 Memory' if '4.1 ...' follows soon after, or if it alone fills the gap
    between accepted chapters. Anything else is most likely a list item."""
    named = {numbering(s.title) for s in sections}  # "Chapter 4" already found
    candidates = [c for c in candidates if numbering(c.title) not in named]
    first_section: Dict[int, int] = {}
    for section in sections:
        number = numbering(section.title)
        if number and len(number) == 2:
            first_section.setdefault(number[0], section.page)
    best: Dict[int, Heading] = {}
    for candidate in candidates:
        number = numbering(candidate.title)[0]
        start = first_section.get(number)
        if start is not None and 0 <= start - candidate.page <= 12:
            best[number] = candidate  # the one closest to its first section

    numbers = [numbering(c.title)[0] for c in candidates]
    for step in (-1, 1):
        for number in sorted(best, reverse=step < 0):
            while number + step not in best:
                number += step
                low = best[number - 1].page if number - 1 in best else 1
                high = best[number + 1].page if number + 1 in best else float("inf")
                fits = [c for c, n in zip(candidates, numbers) if n == number and low <= c.page <= high]
                if len(fits) != 1:
                    break
                best[number] = fits[0]
    return list(best.values())


# ----------------------------------------------------------------------------
# Large sections
# ----------------------------------------------------------------------------

def _subdivide_large_sections(headings, doc: ParsedDocument, finer_tiers, config) -> List[Heading]:
    """Split oversized leaves with headings from the later tiers, without an LLM.

    Uses the same size limits as PageIndex's recursive LLM pass, which this replaces.
    """
    max_pages = config.get("max_page_num_each_node", 10)
    max_tokens = config.get("max_token_num_each_node", 20000)
    tokens = [len(page.text) // 4 for page in doc.pages]
    cache: Dict[int, List[Heading]] = {}
    result = []
    for i, heading in enumerate(headings):
        result.append(heading)
        following = headings[i + 1] if i + 1 < len(headings) else None
        end = following.page if following else len(doc.pages)
        is_leaf = following is None or following.level <= heading.level
        if not is_leaf or end - heading.page <= max_pages or sum(tokens[heading.page - 1:end]) < max_tokens:
            continue
        for t, tier in enumerate(finer_tiers):
            if t not in cache:
                cache[t] = tier(doc)
            inside = [h for h in cache[t] if _is_inside(h, heading, following)]
            if len(inside) >= 2:
                top = min(h.level for h in inside)
                result += [replace(h, level=heading.level + 1 + h.level - top) for h in inside]
                break
    return result


def _is_inside(candidate: Heading, start: Heading, following: Optional[Heading]) -> bool:
    if title_key(candidate.title) == title_key(start.title):
        return False
    if candidate.page < start.page or (following and candidate.page > following.page):
        return False
    if candidate.page == start.page and start.y is not None and candidate.y is not None:
        if candidate.y <= start.y:
            return False
    if following and candidate.page == following.page:
        return following.y is not None and candidate.y is not None and candidate.y < following.y
    return True

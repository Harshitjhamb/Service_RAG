"""
Layout-aware PDF parsing.

Turns a PDF into pages that carry two views of the same content:

* ``Page.text``  - readable text for node content. Tables become Markdown, display
  equations stay on one line with sub/superscripts marked, and numbered items get a
  stable tag such as ``[Table 3.1]`` or ``[Equation 2.4]`` that the cross-reference
  resolver and the query service can look up.
* ``Page.lines`` - positioned lines with font size and weight, used to find headings.

Limits: equations are linearised from glyph positions, not converted to LaTeX, and
figures are represented by their captions. Marker Markdown (see ``toc_tiers``) is the
route for documents that need real LaTeX.
"""

import ctypes
import logging
import multiprocessing
import os
import re
import sys
import threading
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from statistics import median
from typing import Dict, List, Optional, Tuple, Union

import pymupdf

logger = logging.getLogger(__name__)
pymupdf.no_recommend_layout()  # silences an advert printed to stdout by find_tables

BBox = Tuple[float, float, float, float]
PDF = Union[str, bytes]  # a path, which keeps large files out of memory, or the content

# MuPDF is not thread-safe, and requests are parsed in worker threads.
_MUPDF_LOCK = threading.Lock()
# Below this size, starting processes costs more than it saves.
PARALLEL_MIN_PAGES = 200
MAX_PARSE_PROCESSES = int(os.getenv("MAX_PARSE_PROCESSES", "4"))

# Ligatures are expanded ("fi", not a single glyph) so that keyword search works.
TEXT_FLAGS = (
    pymupdf.TEXTFLAGS_DICT
    & ~pymupdf.TEXT_PRESERVE_IMAGES
    & ~pymupdf.TEXT_PRESERVE_LIGATURES
)
LIGATURES = str.maketrans({
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl",
})
# Includes the private-use glyphs TeX and Word use to draw pieces of tall brackets.
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b\ufeff\uf8e0-\uf8ff]")

BOLD_FLAG, MONO_FLAG, SUPERSCRIPT_FLAG = 16, 8, 1
BOLD_FONT = re.compile(r"bold|black|heavy|semibold|demi|medi(?!um)|-bd|cmbx", re.I)
MONO_FONT = re.compile(r"mono|courier|consol|cmtt|typewriter|code", re.I)
MATH_FONT = re.compile(
    r"CMMI|CMSY|CMEX|CMBSY|MSAM|MSBM|EUFM|EUSM|RSFS|Math|Symbol|MT-?Extra"
    r"|txmi|txsy|txex|pxmi|pxsy|dsrom|stmary|Euclid",
    re.I,
)
# TeX's extension font has no Unicode map, so big operators decode as plain letters.
TEX_BIG_OPERATORS = str.maketrans({
    "X": "∑", "P": "∑", "Y": "∏", "Q": "∏", "Z": "∫", "R": "∫", "S": "∪", "T": "∩",
})
BIG_OPERATORS = set("∑∏∫∪∩")
MATH_CHARS = set("=≤≥≈≠≡∈∉⊂⊆∪∩∑∏∫∂∇√∞±×÷·→←↦⇒⇔∀∃∝⊗⊕⊤⊥‖∥<>+−")
RELATIONS = set("=≤≥≈≠≡∈⊂⊆→↦⇒⇔∝<>∼:")
BULLETS = set("•·◦▪■–-*")

LABEL_NUMBER = r"(?:\d+|[A-Z])(?:[.\-–]\d+)*[a-z]?"
EQUATION_NUMBER = re.compile(rf"^\(({LABEL_NUMBER})\)$")
CAPTION = re.compile(
    rf"^(Figure|Fig\.|Table|Listing|Algorithm)\s+({LABEL_NUMBER})(?=$|[\s:.\-–—|])", re.I
)
STATEMENT = re.compile(
    rf"^(Theorem|Lemma|Definition|Corollary|Proposition|Example)\s+({LABEL_NUMBER})(?=$|[\s:.(])"
)


@dataclass(slots=True)
class Line:
    page: int                # 1-based
    text: str                # with ^{...} / _{...} markers
    plain: str               # without markers
    size: float
    bold: bool
    mono: bool
    bbox: BBox
    block: int
    block_size: int = 1      # number of lines in the same block
    in_table: bool = False
    is_math: bool = False
    furniture: bool = False  # running header, footer or page number


@dataclass(slots=True)
class Page:
    number: int              # 1-based
    text: str
    lines: List[Line] = field(default_factory=list)
    height: float = 0.0


@dataclass(slots=True)
class ParsedDocument:
    pages: List[Page]
    outline: List[list]      # PyMuPDF get_toc(simple=False) rows
    body_size: float = 0.0

    @property
    def has_font_metadata(self) -> bool:
        return self.body_size > 0


@dataclass(slots=True)
class _Span:
    text: str
    size: float
    bold: bool
    mono: bool
    math: bool
    raised: bool
    y: float                 # baseline
    bbox: BBox


@dataclass(slots=True)
class _RawLine:
    spans: List[_Span]
    bbox: BBox
    block: int


def _open_pdf(pdf: PDF) -> pymupdf.Document:
    source = {"filename": pdf} if isinstance(pdf, str) else {"stream": pdf}
    return pymupdf.open(**source, filetype="pdf")


def release_memory() -> None:
    """Gives back what MuPDF and the C library keep for the next PDF. On a small server, other services need it."""
    with _MUPDF_LOCK:
        pymupdf.TOOLS.store_shrink(100)
    if sys.platform == "linux":
        ctypes.CDLL("libc.so.6").malloc_trim(0)


def parse_pdf(pdf: PDF) -> ParsedDocument:
    """Parse every page. CPU-bound: call it from a worker thread in async code."""
    with _MUPDF_LOCK:
        doc = _open_pdf(pdf)
        try:
            outline = doc.get_toc(simple=False)
            page_count = doc.page_count
        finally:
            doc.close()

    pages = None
    workers = min(MAX_PARSE_PROCESSES, os.cpu_count() or 1)
    if page_count >= PARALLEL_MIN_PAGES and workers > 1:
        try:
            pages = _parse_in_processes(pdf, page_count, workers)
        except Exception as exc:
            logger.warning("Parallel parsing failed (%s), retrying in one process", exc)
    if pages is None:
        with _MUPDF_LOCK:
            pages = _parse_range(pdf, 0, page_count)

    body_size = body_font_size(pages)
    _mark_furniture(pages, body_size)
    return ParsedDocument(pages=pages, outline=outline, body_size=body_size)


def _parse_in_processes(pdf: PDF, page_count: int, workers: int) -> List[Page]:
    step = -(-page_count // (workers * 4))  # small chunks, because tables cluster
    starts = range(0, page_count, step)
    context = multiprocessing.get_context("spawn")  # forking a threaded server can deadlock
    with ProcessPoolExecutor(workers, context, _init_worker, (pdf,)) as pool:
        chunks = pool.map(_parse_worker_range, starts, [min(s + step, page_count) for s in starts])
        return [page for chunk in chunks for page in chunk]


_worker_pdf: PDF = b""


def _init_worker(pdf: PDF) -> None:
    global _worker_pdf
    _worker_pdf = pdf


def _parse_worker_range(start: int, stop: int) -> List[Page]:
    return _parse_range(_worker_pdf, start, stop)


def _parse_range(pdf: PDF, start: int, stop: int) -> List[Page]:
    pages = []
    doc = _open_pdf(pdf)
    try:
        for index in range(start, stop):
            page = doc[index]
            try:
                pages.append(_parse_page(page))
            except Exception as exc:  # one malformed page must not lose the whole book
                logger.warning("Layout parsing failed on page %d: %s", index + 1, exc)
                pages.append(Page(number=index + 1, text=page.get_text()))
    finally:
        doc.close()
    return pages


def body_font_size(pages: List[Page]) -> float:
    """Median font size weighted by character count; 0 when there is no text."""
    weights: Counter = Counter()
    for page in pages:
        for line in page.lines:
            weights[line.size] += len(line.plain)
    half = sum(weights.values()) / 2
    running = 0
    for size in sorted(weights):
        running += weights[size]
        if running >= half:
            return size
    return 0.0


# ----------------------------------------------------------------------------
# Page assembly
# ----------------------------------------------------------------------------

def _parse_page(page: pymupdf.Page) -> Page:
    number = page.number + 1
    raw_lines = _read_raw_lines(page)
    tables = _extract_tables(page, raw_lines)

    def table_index(line: _RawLine) -> Optional[int]:
        cx = (line.bbox[0] + line.bbox[2]) / 2
        cy = (line.bbox[1] + line.bbox[3]) / 2
        for i, (box, _) in enumerate(tables):
            if box[0] - 1 <= cx <= box[2] + 1 and box[1] - 1 <= cy <= box[3] + 1:
                return i
        return None

    owners = [table_index(line) for line in raw_lines]
    equations = _find_display_equations(
        [line for line, owner in zip(raw_lines, owners) if owner is None]
    )

    out: List[str] = []
    lines: List[Line] = []
    emitted_tables, emitted_equations = set(), set()
    previous_block = None

    for raw, owner in _merge_rows(raw_lines, owners, equations):
        if owner is not None:
            if owner not in emitted_tables:
                emitted_tables.add(owner)
                out.append("\n" + tables[owner][1] + "\n")
            lines.append(_to_line(raw, number, in_table=True))
            continue

        equation = equations.get(id(raw))
        if equation is not None:
            if id(equation) not in emitted_equations:
                emitted_equations.add(id(equation))
                out.extend(equation)
            lines.append(_to_line(raw, number, is_math=True))
            continue

        line = _to_line(raw, number)
        if not line.plain:
            continue
        out.append(_tag_caption(line, starts_block=raw.block != previous_block))
        previous_block = raw.block
        lines.append(line)

    block_sizes = Counter(line.block for line in lines)
    for line in lines:
        line.block_size = block_sizes[line.block]

    return Page(number=number, text="\n".join(out).strip(), lines=lines, height=page.rect.height)


def _read_raw_lines(page: pymupdf.Page) -> List[_RawLine]:
    result = []
    for block in page.get_text("dict", flags=TEXT_FLAGS)["blocks"]:
        for line in block.get("lines", []):
            spans = []
            for s in line["spans"]:
                text = CONTROL_CHARS.sub("", s["text"]).replace("\n", " ").translate(LIGATURES)
                if not text:
                    continue
                font, flags = s["font"], s["flags"]
                if "CMEX" in font:
                    text = text.translate(TEX_BIG_OPERATORS)
                spans.append(_Span(
                    text=text,
                    size=round(s["size"] * 2) / 2,
                    bold=bool(flags & BOLD_FLAG) or bool(BOLD_FONT.search(font)),
                    mono=bool(flags & MONO_FLAG) or bool(MONO_FONT.search(font)),
                    math=bool(MATH_FONT.search(font)) and not set(text.strip()) <= BULLETS,
                    raised=bool(flags & SUPERSCRIPT_FLAG),
                    y=s["origin"][1],
                    bbox=s["bbox"],
                ))
            if any(s.text.strip() for s in spans):
                result.append(_RawLine(spans=spans, bbox=line["bbox"], block=block["number"]))
    return result


def _merge_rows(raw_lines, owners, equations):
    """Join pieces of one visual row, e.g. a section number and its title.

    MuPDF splits a row wherever there is a wide gap. Joining within a block also keeps
    the rows of undetected tables together instead of printing one cell per line.
    """
    current, current_owner = None, None
    for raw, owner in zip(raw_lines, owners):
        joinable = (
            current is not None
            and owner is None and current_owner is None
            and id(raw) not in equations and id(current) not in equations
            and raw.block == current.block
            and raw.bbox[0] >= current.bbox[2] - 1
            and abs(raw.spans[0].y - current.spans[-1].y) < 2
        )
        if joinable:
            gap = raw.bbox[0] - current.bbox[2]
            spacer = "   " if gap > 2.5 * raw.spans[0].size else " "
            first = raw.spans[0]
            pad = _Span(spacer, first.size, first.bold, first.mono, False, False, first.y, first.bbox)
            box = (current.bbox[0], min(current.bbox[1], raw.bbox[1]),
                   raw.bbox[2], max(current.bbox[3], raw.bbox[3]))
            current = _RawLine(current.spans + [pad] + raw.spans, box, current.block)
            continue
        if current is not None:
            yield current, current_owner
        current, current_owner = raw, owner
    if current is not None:
        yield current, current_owner


def _dominant_size(spans: List[_Span]) -> float:
    weights: Counter = Counter()
    for s in spans:
        weights[s.size] += len(s.text.strip())
    return max(weights, key=lambda size: (weights[size], size))


def _to_line(raw: _RawLine, page_number: int, in_table: bool = False, is_math: bool = False) -> Line:
    size = _dominant_size(raw.spans)
    main = [s for s in raw.spans if s.size == size and s.text.strip()]
    plain = re.sub(r"\s+", " ", "".join(s.text for s in raw.spans)).strip()
    chars = sum(len(s.text.strip()) for s in raw.spans) or 1
    return Line(
        page=page_number,
        text=_mark_scripts(raw.spans, size, median(s.y for s in main)),
        plain=plain,
        size=size,
        bold=sum(len(s.text.strip()) for s in raw.spans if s.bold) / chars > 0.8,
        mono=sum(len(s.text.strip()) for s in raw.spans if s.mono) / chars > 0.8,
        bbox=raw.bbox,
        block=raw.block,
        in_table=in_table,
        is_math=is_math,
    )


def _script_kind(span: _Span, size: float, baseline: float) -> str:
    """'^' for superscripts, '_' for subscripts, '' for normal text."""
    if span.size > 0.85 * size or span.text.strip() in ("", "√"):
        return ""
    offset = span.y - baseline
    if offset < -0.12 * size or (span.raised and offset < 0):
        return "^"
    if offset > 0.05 * size:
        return "_"
    return ""


def _mark_scripts(spans: List[_Span], size: float, baseline: float) -> str:
    """Concatenate spans, writing scripts as ``x^{2}`` / ``x_{i}``."""
    parts: List[str] = []
    open_kind = ""
    for span in spans:
        kind = _script_kind(span, size, baseline)
        if not span.text.strip() and open_kind:
            kind = open_kind if span.size <= 0.85 * size else ""
        if kind != open_kind:
            if open_kind:
                parts.append("}")
            if kind:
                parts.append(kind + "{")
            open_kind = kind
        parts.append(span.text)
    if open_kind:
        parts.append("}")
    text = "".join(parts)
    text = re.sub(r"\{\s+", "{", re.sub(r"\s+\}", "}", text))
    return re.sub(r"[ \t]{4,}", "   ", text).strip()


def _tag_caption(line: Line, starts_block: bool) -> str:
    """Prefix captions and numbered statements with a canonical tag."""
    match = CAPTION.match(line.plain)
    if match and starts_block:
        kind = match.group(1).lower()
        kind = "Figure" if kind.startswith("fig") else kind.capitalize()
        rest = line.plain[match.end():].lstrip()
        # "Figure 3.2 shows ..." opening a paragraph is a mention, not a caption.
        if not rest or not rest[0].islower():
            return f"[{kind} {match.group(2)}] {line.text}"
    match = STATEMENT.match(line.plain)
    if match and starts_block:
        rest = line.plain[match.end():].lstrip()
        if not rest or not rest[0].islower():
            return f"[{match.group(1)} {match.group(2)}] {line.text}"
    return line.text


# ----------------------------------------------------------------------------
# Display equations
# ----------------------------------------------------------------------------

def _math_ratio(line: _RawLine) -> float:
    total = math_chars = 0
    for s in line.spans:
        stripped = s.text.replace(" ", "")
        total += len(stripped)
        math_chars += len(stripped) if s.math else sum(
            c in MATH_CHARS or c.isdigit() or c in "()[]{}|,." for c in stripped
        )
    return math_chars / total if total else 0.0


def _find_display_equations(lines: List[_RawLine]) -> Dict[int, List[str]]:
    """Map ``id(raw_line)`` to the rendered rows of the equation it belongs to."""
    def has_math(line):
        return any(s.math for s in line.spans)

    def eq_number(line):
        match = EQUATION_NUMBER.match("".join(s.text for s in line.spans).strip())
        return match.group(1) if match else None

    numbers = [line for line in lines if eq_number(line)]

    def shares_row_with_number(line):
        return any(
            n.bbox[1] < line.bbox[3] and line.bbox[1] < n.bbox[3] and n.bbox[0] > line.bbox[0]
            for n in numbers
        )

    def words(line):
        return len(re.findall(r"[A-Za-z]{3,}", "".join(s.text for s in line.spans if not s.math)))

    members = []
    for line in lines:
        ratio = _math_ratio(line)
        if eq_number(line):
            members.append(line)
        elif has_math(line) and ratio >= 0.6 and words(line) <= 4:
            members.append(line)
        elif shares_row_with_number(line) and words(line) <= 6 and (has_math(line) or ratio >= 0.4):
            members.append(line)

    # Group vertically adjacent members into one region.
    members.sort(key=lambda l: (l.bbox[1], l.bbox[0]))
    regions: List[List[_RawLine]] = []
    for line in members:
        if regions and line.bbox[1] - max(m.bbox[3] for m in regions[-1]) < 6:
            regions[-1].append(line)
        else:
            regions.append([line])

    result: Dict[int, List[str]] = {}
    for region in regions:
        region_numbers = [(n.spans[0].y, eq_number(n)) for n in region if eq_number(n)]
        body = [line for line in region if not eq_number(line)]
        joined = "".join(s.text for line in body for s in line.spans)
        # Without a number, require a relation: a lone "x" or "0" is not an equation.
        if not body or not (region_numbers or (len(joined.strip()) >= 5 and set(joined) & RELATIONS)):
            continue
        rendered = _render_equation(body, region_numbers)
        for line in region:
            result[id(line)] = rendered
    return result


def _render_equation(lines: List[_RawLine], numbers: List[Tuple[float, str]]) -> List[str]:
    """Linearise an equation region into one tagged string per equation."""
    spans = [s for line in lines for s in line.spans if s.text.strip()]
    _attach_radicals(spans)
    size = _dominant_size(spans)
    full = [s for s in spans if s.size > 0.85 * size]
    small = [s for s in spans if s.size <= 0.85 * size]

    # The main baselines are those holding a relation sign or the equation number.
    anchors = sorted({round(y, 1) for y, _ in numbers} |
                     {round(s.y, 1) for s in full if set(s.text) & RELATIONS})
    rows: List[float] = []
    for y in anchors:
        if not rows or y - rows[-1] > 0.9 * size:
            rows.append(y)
    if not rows:
        rows = [median(s.y for s in full or spans)]

    def nearest_row(y):
        return min(range(len(rows)), key=lambda i: abs(rows[i] - y))

    row_items: List[list] = [[] for _ in rows]   # (x0, x1, text)
    offset_groups: List[list] = [[] for _ in rows]
    scripts: Dict[int, List[_Span]] = defaultdict(list)
    operators = [f for f in full if f.text.strip() in BIG_OPERATORS]
    for s in small:
        if full:
            center = (s.bbox[0] + s.bbox[2]) / 2
            limits_of = [
                f for f in operators
                if f.bbox[0] - 0.5 * size <= center <= f.bbox[2] + 0.5 * size
            ]
            base = min(limits_of or full, key=lambda f: (
                max(f.bbox[0] - s.bbox[0], s.bbox[0] - f.bbox[2], 0) + 1.5 * max(abs(f.y - s.y) - 0.4 * size, 0)
            ))
            scripts[id(base)].append(s)
        else:
            row_items[nearest_row(s.y)].append((s.bbox[0], s.bbox[2], s.text.strip()))

    def with_scripts(s: _Span) -> str:
        text = s.text.strip()
        attached = sorted(scripts.get(id(s), []), key=lambda t: t.bbox[0])
        is_operator = text in BIG_OPERATORS
        level = (s.bbox[1] + s.bbox[3]) / 2 if is_operator else s.y
        lower = [t for t in attached if t.y >= level]
        upper = [t for t in attached if t.y < level]
        below = "".join(t.text.strip() for t in lower)
        above = "".join(t.text.strip() for t in upper)
        # A stacked pair after an operator, as in "+ 1/2 x", is a small fraction.
        if lower and upper and not is_operator and not text[-1].isalnum() and text[-1] not in ")]}|":
            if abs(lower[0].bbox[0] + lower[-1].bbox[2] - upper[0].bbox[0] - upper[-1].bbox[2]) < 0.6 * size:
                return f"{text} ({above})/({below})"
        return text + (f"_{{{below}}}" if below else "") + (f"^{{{above}}}" if above else "")

    for s in full:
        row = nearest_row(s.y)
        item = (s.bbox[0], s.bbox[2], with_scripts(s))
        if abs(s.y - rows[row]) <= 0.3 * size or s.text.strip() in BIG_OPERATORS:
            row_items[row].append(item)
        else:
            offset_groups[row].append((s.y < rows[row],) + item)

    texts = []
    for items, offsets in zip(row_items, offset_groups):
        for side in _stack_fractions(offsets, size):
            items.append(side)
        items.sort(key=lambda item: item[0])
        texts.append(" ".join(text for _, _, text in items))

    # Unnumbered rows belong to the next numbered row (aligned, multi-line equations).
    by_row = {nearest_row(y): number for y, number in numbers}
    out, pending = [], []
    for i, text in enumerate(texts):
        pending.append(text)
        if i in by_row:
            out.append(f"[Equation {by_row[i]}] " + " ; ".join(t for t in pending if t))
            pending = []
    if any(pending):
        rest = " ; ".join(t for t in pending if t)
        if out:
            out[-1] += " ; " + rest
        else:
            out.append("[Equation] " + rest)
    return [re.sub(r"\s+", " ", t).strip() for t in out]


def _attach_radicals(spans: List[_Span]) -> None:
    """Move each root sign, drawn from its top edge, onto the baseline of its operand."""
    for root in spans:
        if root.text.strip() != "√":
            continue
        operands = [s for s in spans if s is not root and -1.5 <= s.bbox[0] - root.bbox[2] < 3]
        if operands:
            operand = min(operands, key=lambda s: abs(
                (s.bbox[1] + s.bbox[3]) - (root.bbox[1] + root.bbox[3])))
            root.y, root.size = operand.y, operand.size


def _stack_fractions(offsets: list, size: float) -> List[Tuple[float, float, str]]:
    """Pair runs above and below the baseline into ``(numerator)/(denominator)``."""
    def runs(above: bool):
        merged: List[list] = []
        for _, x0, x1, text in sorted((o for o in offsets if o[0] == above), key=lambda o: o[1]):
            if merged and x0 - merged[-1][1] < 0.8 * size:
                merged[-1][1] = max(merged[-1][1], x1)
                merged[-1][2] += " " + text
            else:
                merged.append([x0, x1, text])
        return merged

    tops, bottoms = runs(True), runs(False)
    result = []
    for top in tops:
        match = next((b for b in bottoms if min(top[1], b[1]) - max(top[0], b[0]) > 0), None)
        if match:
            bottoms.remove(match)
            result.append((min(top[0], match[0]), max(top[1], match[1]), f"({top[2]})/({match[2]})"))
        else:
            result.append(tuple(top))
    result.extend(tuple(b) for b in bottoms)
    return result


# ----------------------------------------------------------------------------
# Tables
# ----------------------------------------------------------------------------

def _extract_tables(page: pymupdf.Page, raw_lines: List[_RawLine]) -> List[Tuple[BBox, str]]:
    """Find ruled tables and return (bbox, markdown).

    Plots and framed examples also look like grids, and turning those into tables would
    garble body text. So a page needs a "Table N" caption, or else a densely filled grid
    and no curves. Text that misses out keeps its rows through ``_merge_rows``.

    ``find_tables`` is the slowest step of parsing, so cheap drawing checks come first.
    Tables with horizontal rules only (the usual LaTeX style) are rebuilt from text
    positions instead.
    """
    captioned = any(
        re.match(r"Table\s+[\dA-Z]", "".join(s.text for s in line.spans).strip(), re.I)
        for line in raw_lines
    )
    horizontal, vertical, curves = [], 0, 0
    for drawing in page.get_cdrawings():
        curves += sum(item[0] == "c" for item in drawing["items"])
        x0, y0, x1, y1 = drawing["rect"]
        width, height = x1 - x0, y1 - y0
        if height < 2.5 and width > 40:
            horizontal.append((x0, y0, x1))
        elif width < 2.5 and height > 8:
            vertical += 1
        elif width > 40 and height > 8 and any(item[0] == "re" for item in drawing["items"]):
            horizontal += [(x0, y0, x1), (x0, y1, x1)]
            vertical += 2

    if not captioned and curves > 8:
        return []
    min_rows, min_filled = (2, 0.4) if captioned else (3, 0.75)

    tables: List[Tuple[BBox, str]] = []
    if len(horizontal) >= 3 and vertical >= 3:
        for table in page.find_tables().tables:
            box = table.bbox
            rows = [[_clean_cell(c) for c in row] for row in table.extract()]
            markdown = _rows_to_markdown(rows, min_rows, min_filled)
            # A partly ruled table collapses unruled columns into one cell. Text
            # positions recover them, so prefer that view when it is clearly wider.
            by_position = _cells_to_markdown(_lines_inside(box, raw_lines), captioned)
            if markdown and _column_count(by_position) > 1.5 * _column_count(markdown):
                markdown = by_position
            if markdown:
                tables.append((tuple(table.bbox), markdown))

    if len(horizontal) >= 3 and not tables:
        tables = _booktabs_tables(horizontal, raw_lines, captioned)
    return tables


def _clean_cell(cell: Optional[str]) -> str:
    text = CONTROL_CHARS.sub("", (cell or "").replace("\n", " ")).translate(LIGATURES)
    return re.sub(r"\s+", " ", text).strip().replace("|", "\\|")


def _rows_to_markdown(rows: List[List[str]], min_rows: int, min_filled: float) -> str:
    """Markdown table, or '' when the grid is really a box, plot or empty frame."""
    rows = [row for row in rows if any(row)]
    if len(rows) < min_rows:
        return ""
    used = [i for i in range(len(rows[0])) if any(i < len(r) and r[i] for r in rows)]
    rows = [[row[i] if i < len(row) else "" for i in used] for row in rows]
    filled = sum(bool(cell) for row in rows for cell in row)
    if len(used) < 2 or filled < min_filled * len(rows) * len(used):
        return ""
    lines = ["| " + " | ".join(row) + " |" for row in rows]
    lines.insert(1, "|" + " --- |" * len(used))
    return "\n".join(lines)


def _column_count(markdown: str) -> int:
    return markdown.split("\n", 2)[1].count("---") if markdown else 0


def _lines_inside(box: BBox, raw_lines: List[_RawLine]) -> List[_RawLine]:
    return [
        line for line in raw_lines
        if box[0] - 2 <= line.bbox[0] and line.bbox[2] <= box[2] + 2
        and box[1] <= (line.bbox[1] + line.bbox[3]) / 2 <= box[3]
    ]


def _booktabs_tables(rules, raw_lines: List[_RawLine], captioned: bool) -> List[Tuple[BBox, str]]:
    groups: List[list] = []
    for x0, y, x1 in sorted(rules, key=lambda r: r[1]):
        for group in groups:
            if abs(group[0][0] - x0) < 3 and abs(group[0][2] - x1) < 3:
                group.append((x0, y, x1))
                break
        else:
            groups.append([(x0, y, x1)])

    tables = []
    for group in groups:
        if len(group) < 3 or group[-1][1] - group[0][1] < 15:
            continue
        box = (group[0][0], group[0][1], group[0][2], group[-1][1])
        markdown = _cells_to_markdown(_lines_inside(box, raw_lines), captioned)
        if markdown:
            tables.append((box, markdown))
    return tables


def _cells_to_markdown(cells: List[_RawLine], captioned: bool) -> str:
    rows: List[List[_RawLine]] = []
    for cell in sorted(cells, key=lambda c: (c.bbox[1] + c.bbox[3]) / 2):
        center = (cell.bbox[1] + cell.bbox[3]) / 2
        if rows and abs(center - (rows[-1][0].bbox[1] + rows[-1][0].bbox[3]) / 2) < 4:
            rows[-1].append(cell)
        else:
            rows.append([cell])
    # Algorithm floats use the same three rules but hold one run of text per row.
    if len(rows) < 2 or sum(len(row) >= 2 for row in rows) < 0.5 * len(rows):
        return ""

    template = sorted(max(rows, key=len), key=lambda c: c.bbox[0])
    columns = [(c.bbox[0], c.bbox[2]) for c in template]

    def column_of(cell):
        x0, x1 = cell.bbox[0], cell.bbox[2]
        return max(range(len(columns)), key=lambda i: (
            min(x1, columns[i][1]) - max(x0, columns[i][0])
        ))

    grid = []
    for row in rows:
        out = [""] * len(columns)
        for cell in sorted(row, key=lambda c: c.bbox[0]):
            size = _dominant_size(cell.spans)
            base = median(s.y for s in cell.spans if s.size == size)
            i = column_of(cell)
            text = _mark_scripts(cell.spans, size, base).replace("|", "\\|")
            out[i] = f"{out[i]} {text}".strip()
        grid.append(out)
    return _rows_to_markdown(grid, 2, 0.2) if captioned else _rows_to_markdown(grid, 3, 0.75)


# ----------------------------------------------------------------------------
# Running headers and footers
# ----------------------------------------------------------------------------

def _mark_furniture(pages: List[Page], body_size: float) -> None:
    """Flag page numbers, lines carrying one, and text repeated on nearby pages."""
    margin: List[Line] = []
    for page in pages:
        for line in page.lines:
            if line.bbox[1] < 0.14 * page.height or line.bbox[3] > 0.88 * page.height:
                margin.append(line)

    # "3 Paging" may be page 3 or chapter 3. Page numbers advance with the page, so the
    # distance between the physical and the printed number is the same on many pages.
    end_number = re.compile(r"^\d{1,4}(?=\s)|(?<=\s)\d{1,4}$|^\d{1,4}$")
    offsets = Counter(line.page - int(n) for line in margin for n in end_number.findall(line.plain))
    common = {o for o, count in offsets.items() if count >= max(5, 0.03 * len(pages))}

    seen: Dict[Tuple[str, int], List[Line]] = defaultdict(list)
    for line in margin:
        if re.fullmatch(r"[\divxlcIVXLC.\-– ]{1,9}", line.plain):
            line.furniture = True
            continue
        without_number = end_number.sub(
            lambda m: "" if line.page - int(m.group()) in common else m.group(), line.plain)
        # A running head such as "5.14 Exercises   49" appears once if its section is
        # short. Headings are larger than running heads, so a big "1 Basics" is safe.
        if without_number != line.plain and line.size < 1.3 * body_size:
            line.furniture = True
            continue
        key = re.sub(r"^[ivxlc]+\s+|\s+[ivxlc]+$", "", without_number.strip().lower())
        seen[(re.sub(r"\s+", " ", key), round(line.bbox[1] / 4))].append(line)

    for lines in seen.values():
        for i, line in enumerate(lines):
            neighbours = lines[max(0, i - 1):i] + lines[i + 1:i + 2]
            if any(0 < abs(line.page - other.page) <= 4 for other in neighbours):
                line.furniture = True

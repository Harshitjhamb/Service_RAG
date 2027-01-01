"""Shows a PDF page as an image, and finds the lines an answer is based on by comparing words. Neither needs an LLM."""
from collections import Counter
import ctypes
import math
import re
import sys

import pymupdf

MAX_WIDTH = 2400  # pixels
MAX_PIXELS = 12_000_000  # for pages with an unusual shape
MAX_SEARCHED_PAGES = 60
MAX_PASSAGES = 6

MIN_SHARED_WORDS = 3
MIN_SHARED_PART = 0.35  # of a sentence, with rare words counting more
MIN_OF_BEST = 0.4  # passages much weaker than the best one are left out
COMMON = set("""
    about above after again against also although among another because been before being below between both cannot could
    does doing down during each either from further have having here however into itself just like made make many more
    most much must only other ours over same should some such than that their them then there these they this those
    through thus under until very were what when where which while whom will with within without would your
""".split())


def release_memory() -> None:
    """Gives back what MuPDF and the C library keep for the next PDF. On a small server, other services need it."""
    pymupdf.TOOLS.store_shrink(100)
    if sys.platform == "linux":
        ctypes.CDLL("libc.so.6").malloc_trim(0)


def render_page(pdf: pymupdf.Document, number: int, width: int) -> bytes:
    page = pdf[number - 1]
    zoom = min(width, MAX_WIDTH) / page.rect.width
    zoom = min(zoom, math.sqrt(MAX_PIXELS / (page.rect.width * page.rect.height)))
    return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("jpeg", jpg_quality=88)


def find_passages(pdf: pymupdf.Document, text: str, start: int, end: int) -> list[dict]:
    """
    The sentences on these pages that share the most with a text, in page order. The marks are one box per line, as
    fractions of the page: x, y, width, height.
    """
    wanted = set(_stems(re.sub(r"\bpages? [\d, –-]+", " ", text)))  # an answer names its pages, which the document does not
    sentences = []
    for number in range(max(start, 1), min(end, len(pdf), start + MAX_SEARCHED_PAGES - 1) + 1):
        page = pdf[number - 1]
        sentences += [(number, page, words, set(_stems(" ".join(word[4] for word in words)))) for words in _sentences(page)]

    seen_in = Counter(stem for *_, stems in sentences for stem in stems)
    weight = {stem: math.log(1 + len(sentences) / count) for stem, count in seen_in.items()}
    scored = []
    for index, (*_, stems) in enumerate(sentences):
        shared = stems & wanted
        part = sum(weight[stem] for stem in shared) / (sum(weight[stem] for stem in stems) or 1)
        if len(shared) >= MIN_SHARED_WORDS and part >= MIN_SHARED_PART:
            # A longer sentence that fits is worth more than a short one, such as a heading
            scored.append((part * sum(weight[stem] for stem in shared), index))

    scored.sort(reverse=True)
    best = [index for score, index in scored[:MAX_PASSAGES] if score >= scored[0][0] * MIN_OF_BEST]
    top = best[0] if best else None
    return [
        {"page": number, "marks": _marks(page, words), "is_best": index == top}
        for index, (number, page, words, _) in enumerate(sentences) if index in best
    ]


def _stems(text: str) -> list[str]:
    """Words without their endings, roughly: "partitioned" and "partitions" both become "partit" """
    words = re.findall(r"[^\W_]+", text.lower())
    return [word[:6] for word in words if (len(word) > 3 and word not in COMMON) or word.isdigit()]


def _sentences(page: pymupdf.Page) -> list[list[tuple]]:
    """The words of every sentence, each as (x0, y0, x1, y1, text, block, line, number)"""
    sentences, current = [], []
    for word in page.get_text("words"):
        if current and (word[5] != current[-1][5] or re.search(r"[.?!:;][\"')\]”’]*$", current[-1][4])):
            sentences.append(current)
            current = []
        current.append(word)
    return sentences + [current] if current else sentences


def _marks(page: pymupdf.Page, words: list[tuple]) -> list[list[float]]:
    lines: dict[tuple, pymupdf.Rect] = {}
    for x0, y0, x1, y1, _, block, line, _ in words:
        lines[block, line] = lines.get((block, line), pymupdf.Rect()) | pymupdf.Rect(x0, y0, x1, y1)
    size = page.rect
    boxes = [box * page.rotation_matrix for box in lines.values()]  # text positions ignore how the page is turned
    return [[round(part, 4) for part in (box.x0 / size.width, box.y0 / size.height, box.width / size.width,
                                         box.height / size.height)] for box in boxes]

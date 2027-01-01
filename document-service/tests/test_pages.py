"""Run from document-service/:  python -m unittest discover -s tests"""

import os
import sys
import tempfile
import unittest
from unittest import mock

from fastapi.testclient import TestClient
import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
START = os.getcwd()
WORK = tempfile.TemporaryDirectory()
unittest.addModuleCleanup(WORK.cleanup)
unittest.addModuleCleanup(os.chdir, START)
os.chdir(WORK.name)  # the service makes its folder for uploads in the current one
sys.path.insert(0, os.path.join(HERE, ".."))

import main  # noqa: E402
import pages  # noqa: E402

BOOK = [
    "Lisbon\n\nThe yellow trams of Lisbon climb steep hills every morning.\nA ticket for one day costs seven euros.",
    "Porto\n\nPorto lies at the mouth of the river Douro.\nIts cellars store sweet wine in large wooden barrels.",
    "Madeira\n\nThe island has a mild climate during the whole year.\nWalkers follow old water channels called levadas.",
]


def make_book(path=None, turned=0):
    book = pymupdf.open()
    for text in BOOK:
        page = book.new_page(width=400, height=600)
        page.insert_text((40, 80), text, fontsize=11)
        page.set_rotation(turned)
    if path:
        book.save(path)
    return book


class PassageTests(unittest.TestCase):
    def setUp(self):
        self.book = make_book()
        self.addCleanup(self.book.close)

    def test_finds_the_line_an_answer_is_based_on(self):
        found = pages.find_passages(self.book, "In Porto, wine is stored in big wooden barrels in the cellars (page 2).", 1, 3)
        self.assertEqual([(passage["page"], passage["is_best"]) for passage in found], [(2, True)])
        x, y, width, height = found[0]["marks"][0]
        marked = self.book[1].get_textbox(pymupdf.Rect(x * 400, y * 600 + 2, (x + width) * 400, (y + height) * 600 - 2))
        self.assertIn("wooden barrels", marked)

    def test_several_passages_come_in_page_order_with_one_best(self):
        answer = "A day ticket for the trams costs seven euros. Walkers on the island follow water channels, the levadas."
        found = pages.find_passages(self.book, answer, 1, 3)
        self.assertEqual([passage["page"] for passage in found], [1, 3])
        self.assertEqual(sum(passage["is_best"] for passage in found), 1)

    def test_marks_nothing_for_an_unrelated_answer(self):
        answer = "The document does not say who won the football World Cup in 2022."
        self.assertEqual(pages.find_passages(self.book, answer, 1, 3), [])
        self.assertEqual(pages.find_passages(self.book, "", 1, 3), [])

    def test_searches_only_the_given_pages(self):
        answer = "Cellars store sweet wine in large wooden barrels."
        self.assertEqual(pages.find_passages(self.book, answer, 3, 3), [])
        self.assertEqual(len(pages.find_passages(self.book, answer, -5, 999)), 1)

    def test_marks_stay_on_the_text_of_a_turned_page(self):
        turned = make_book(turned=90)
        self.addCleanup(turned.close)
        answer = "Cellars store sweet wine in large wooden barrels."
        x, y, width, height = pages.find_passages(turned, answer, 1, 3)[0]["marks"][0]
        self.assertGreater(height, width)  # the line runs from top to bottom
        for part in (x, y, x + width, y + height):
            self.assertTrue(0 <= part <= 1)

        # There is text inside the mark
        image = turned[1].get_pixmap()
        box = pymupdf.IRect(x * image.width, y * image.height, (x + width) * image.width, (y + height) * image.height)
        dark = [(px, py) for px in range(box.x0, box.x1) for py in range(box.y0, box.y1) if max(image.pixel(px, py)) < 128]
        self.assertGreater(len(dark), 50)


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(WORK.name, "book.pdf")
        make_book(self.path).close()
        patcher = mock.patch.object(main, "find_pdf", mock.AsyncMock(side_effect=lambda _: {"file_path": self.path}))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(main.app)

    def size(self, reply):
        self.assertEqual((reply.status_code, reply.headers["content-type"]), (200, "image/jpeg"))
        image = pymupdf.Pixmap(reply.content)
        return image.width, image.height

    def test_shows_a_page_in_the_wanted_width(self):
        self.assertEqual(self.size(self.client.get("/documents/1/pages/2/image?width=800")), (800, 1200))

    def test_limits_the_size_of_an_image(self):
        self.assertEqual(self.size(self.client.get("/documents/1/pages/1/image?width=90000")), (2400, 3600))
        with pymupdf.open() as poster:
            poster.new_page(width=100, height=9000)
            poster.save(self.path)
        width, height = self.size(self.client.get("/documents/1/pages/1/image?width=2400"))
        self.assertLessEqual(width * height, pages.MAX_PIXELS * 1.01)

    def test_refuses_pages_that_do_not_exist(self):
        for number in (0, -1, 4):
            self.assertEqual(self.client.get(f"/documents/1/pages/{number}/image").status_code, 404, number)

    def test_a_damaged_file_is_not_an_outage(self):
        with open(self.path, "wb") as file:
            file.write(b"not a PDF")
        self.assertEqual(self.client.get("/documents/1/pages/1/image").status_code, 422)
        self.assertEqual(self.client.post("/documents/1/passages", json={"text": "a", "start": 1, "end": 1}).status_code, 422)

    def test_finds_passages(self):
        search = {"text": "Cellars store sweet wine in large wooden barrels.", "start": 1, "end": 3}
        found = self.client.post("/documents/1/passages", json=search).json()["passages"]
        self.assertEqual([passage["page"] for passage in found], [2])


if __name__ == "__main__":
    unittest.main()

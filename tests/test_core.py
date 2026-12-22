import unittest
from pathlib import Path
from core import pages, lexical, validate


class CoreTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).parents[1] / "examples/gateway.txt"
        self.rows = [dict(document_id="g", name=path.name, page=i, text=s)
                     for i, s in pages(path.name, path.read_bytes())]

    def test_page_numbers(self):
        self.assertEqual(pages("a.md", b"one\f\fthree"), [(1, "one"), (3, "three")])

    def test_examples(self):
        self.assertEqual(len(self.rows), 3)
        self.assertEqual(lexical("Retry-After", self.rows)[0]["page"], 2)

    def test_empty(self):
        with self.assertRaises(ValueError):
            pages("x.txt", b"\n\f")

    def test_unsupported(self):
        with self.assertRaises(ValueError):
            pages("x.exe", b"bad")

    def test_no_match(self):
        self.assertEqual(lexical("banana", self.rows), [])

    def test_reference(self):
        claim = dict(statement="Three attempts", evidence=[
            dict(source=2, quote="at most three times", page=999)])
        self.assertEqual(validate([claim], self.rows)[0]["citations"][0]["page"], 2)

    def test_bad_quote(self):
        self.assertFalse(validate([dict(statement="x", evidence=[
            dict(source=1, quote="fabricated quote")])], self.rows))

    def test_invalid_index(self):
        for n in [0, -1, 4]:
            self.assertFalse(validate([dict(statement="x", evidence=[
                dict(source=n, quote="Orion Gateway")])], self.rows))

    def test_missing_support(self):
        self.assertFalse(validate([dict(statement="x", evidence=[])], self.rows))

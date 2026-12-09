"""Deleting and restoring books, and editing a book's own pictures."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from kitab import book as bookmod
from kitab import paths
from kitab.book import Sourced, add_book, delete_book, load_book, restore_book, update_book


def picture(folder: Path, name: str, colour: str) -> Path:
    path = folder / name
    Image.new("RGB", (60, 90), colour).save(path)
    return path


class Manage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        for name, value in (("DATA", self.tmp), ("BOOKS", self.tmp / "books"), ("RENDERS", self.tmp / "renders")):
            p = mock.patch.object(paths, name, value)
            p.start()
            self.addCleanup(p.stop)
        (self.tmp / "books").mkdir()
        self.src = self.tmp / "src"
        self.src.mkdir()
        self.book = add_book(
            Sourced("A Book"), Sourced("An Author"), Sourced(""), Sourced("A blurb."),
            picture(self.src, "cover.png", "navy"),
            pictures=[(picture(self.src, "back.png", "red"), "https://example/back")],
        )

    def test_pictures_copied_byte_for_byte(self):
        b = load_book(self.book.book_id)
        [path] = b.picture_paths(verify=True)
        self.assertEqual(path.read_bytes(), (self.src / "back.png").read_bytes())

    def test_changed_picture_is_skipped(self):
        path = load_book(self.book.book_id).picture_paths()[0]
        Image.new("RGB", (60, 90), "green").save(path)
        self.assertEqual(load_book(self.book.book_id).picture_paths(verify=True), [])

    def test_edit_pictures(self):
        b = load_book(self.book.book_id)
        kept = b.picture_paths()[0]
        new = picture(self.src, "inside.png", "white")
        b = update_book(b.book_id, {}, pictures=[{"path": str(new)}, {"path": str(kept)}])
        self.assertEqual([p.name for p in b.picture_paths()], ["2.png", "1.png"])  # order as left in the form
        b = update_book(b.book_id, {}, pictures=[{"path": str(b.picture_paths()[0])}])
        self.assertEqual(len(b.pictures), 1)
        self.assertFalse(kept.exists())  # the library's copy goes...
        self.assertTrue((self.src / "back.png").exists())  # ...the original never does
        self.assertEqual(b.history[-1]["change"], "pictures changed")

    def test_delete_and_undo(self):
        (paths.RENDERS / self.book.book_id).mkdir(parents=True)
        name = delete_book(self.book.book_id)
        self.assertFalse((paths.BOOKS / self.book.book_id).exists())
        self.assertEqual(restore_book(name), self.book.book_id)
        self.assertEqual(load_book(self.book.book_id).title.value, "A Book")
        self.assertTrue((paths.RENDERS / self.book.book_id).exists())

    def test_restore_refuses_odd_names(self):
        for bad in ("..", "../books", "a\\b"):
            with self.assertRaises(ValueError):
                restore_book(bad)


if __name__ == "__main__":
    unittest.main()

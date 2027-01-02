"""Deleting and restoring books, and editing a book's own pictures."""

import shutil
import tempfile
import unittest
from dataclasses import replace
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

    def test_posted_ticks_go_and_come_back_with_the_book(self):
        from kitab import posting

        other = add_book(Sourced("Other"), Sourced(""), Sourced(""), Sourced("A blurb."), self.src / "cover.png")
        posting.mark(other.book_id, 30, "youtube", True)
        posting.mark(self.book.book_id, 30, "tiktok", True)
        name = delete_book(self.book.book_id)
        again = add_book(Sourced("A Book"), Sourced(""), Sourced(""), Sourced("A blurb."), self.src / "cover.png")
        self.assertEqual(again.book_id, self.book.book_id)
        self.assertEqual(posting.for_book(again.book_id), [])
        shutil.rmtree(again.folder)
        restore_book(name)
        self.assertEqual([e["site"] for e in posting.for_book(self.book.book_id)], ["tiktok"])
        self.assertEqual(len(posting.for_book(other.book_id)), 1)

    def test_undo_for_a_long_title(self):
        title = "Aaaa bbbb cccc dddd eeee ffff gggg hhhh iiii jjjj kkkk llll mmmm"  # letter 60 is a space
        for old_style in (False, True):  # ids made earlier could end in a dash
            b = add_book(Sourced(title), Sourced(""), Sourced(""), Sourced("A blurb."), self.src / "cover.png")
            self.assertFalse(b.book_id.endswith("-"))
            if old_style:
                folder = b.folder.rename(b.folder.with_name(b.book_id + "-"))
                b = replace(b, book_id=folder.name)
                bookmod.save_book(b)
            self.assertEqual(restore_book(delete_book(b.book_id)), b.book_id)
            self.assertEqual(load_book(b.book_id).title.value, title)
            delete_book(b.book_id)

    def test_refused_edit_leaves_the_cover_alone(self):
        new = picture(self.src, "new.png", "red")
        for changes in ({"store_url": "amibookstore.us/x"}, {"price": "free"}, {"price": "7", "was_price": "5"}):
            with self.assertRaises(ValueError):
                update_book(self.book.book_id, changes, new_cover=new, pictures=[{"path": str(new)}])
        b = load_book(self.book.book_id)  # refuses a changed cover
        self.assertEqual(b.cover_sha256, self.book.cover_sha256)
        self.assertEqual(len(b.picture_paths(verify=True)), 1)
        self.assertEqual(sorted(p.name for p in b.folder.rglob("*.png")), ["1.png", "cover.png"])

    def test_failed_save_leaves_the_old_book(self):
        new = picture(self.src, "new.png", "red")
        with mock.patch.object(bookmod, "save_book", side_effect=OSError("disk full")), self.assertRaises(OSError):
            update_book(self.book.book_id, {}, new_cover=new, pictures=[])
        b = load_book(self.book.book_id)
        self.assertEqual(len(b.picture_paths(verify=True)), 1)

    def test_save_cut_short_keeps_the_old_record(self):
        real = Path.write_text

        def cut(path, text, *a, **k):
            real(path, text[:200], *a, **k)
            raise OSError("No space left on device")

        with mock.patch.object(Path, "write_text", cut), self.assertRaises(OSError):
            update_book(self.book.book_id, {"author": "Somebody Else"})
        self.assertEqual(load_book(self.book.book_id).author.value, "An Author")
        self.assertEqual([p.name for p in self.book.folder.glob("*.tmp")], [])

    def test_replaced_cover_leaves_one_cover_file(self):
        b = update_book(self.book.book_id, {}, new_cover=picture(self.src, "new.png", "red"))
        self.assertEqual(load_book(b.book_id).cover_path.read_bytes(), (self.src / "new.png").read_bytes())
        self.assertEqual(len(list(b.folder.glob("cover*"))), 1)

    def test_refused_add_leaves_no_folder(self):
        with self.assertRaises(ValueError):
            add_book(Sourced("Priced"), Sourced(""), Sourced(""), Sourced("A blurb."), self.src / "cover.png", price="free")
        self.assertFalse((paths.BOOKS / "priced").exists())

    def test_restore_refuses_odd_names(self):
        for bad in ("..", "../books", "a\\b"):
            with self.assertRaises(ValueError):
                restore_book(bad)


if __name__ == "__main__":
    unittest.main()

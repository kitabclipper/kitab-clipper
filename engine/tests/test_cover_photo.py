"""A photo of a book is trimmed to the book; a flat cover is left alone."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from kitab import cover_photo
from kitab.bookcase import _paste_quad

BROWN, GOLD = (62, 38, 34), (205, 165, 80)
CORNERS = [(56, 72), (660, 62), (648, 982), (78, 975)]


def cover(size=(600, 920)) -> Image.Image:
    """A dark cover with a gold frame and lines of text."""
    im = Image.new("RGB", size, BROWN)
    d = ImageDraw.Draw(im)
    w, h = size
    d.rectangle((w * 0.12, h * 0.1, w * 0.88, h * 0.9), outline=GOLD, width=16)
    for k in range(14):
        d.line((w * 0.2, h * (0.2 + k * 0.045), w * 0.8, h * (0.2 + k * 0.045)), fill=GOLD, width=5)
    return im


def windowsill() -> Image.Image:
    """Sky and a dark tree on the left, a pale wall on the right, a white sill."""
    im = Image.new("RGB", (713, 1062), (205, 203, 198))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 330, 420), fill=(105, 160, 225))
    d.rectangle((0, 420, 330, 800), fill=(120, 135, 105))
    d.rectangle((180, 0, 260, 75), fill=(90, 60, 50))
    d.rectangle((0, 800, 713, 1062), fill=(228, 226, 222))
    return im


class CoverPhotoTests(unittest.TestCase):
    def near(self, found, wanted, off=8):
        self.assertIsNotNone(found)
        self.assertLess(float(np.abs(np.array(found) - np.array(wanted)).max()), off)

    def test_book_on_a_windowsill(self):
        photo = windowsill()
        _paste_quad(photo, cover(), CORNERS)
        self.near(cover_photo.find_book(photo), CORNERS)

    def test_tilted_book_on_white(self):
        corners = [(150, 160), (560, 110), (560, 930), (150, 850)]
        photo = Image.new("RGB", (713, 1062), "white")
        _paste_quad(photo, cover(), corners)
        self.near(cover_photo.find_book(photo), corners)

    def test_straightened_cover_has_no_backdrop_and_is_not_mirrored(self):
        photo, book = windowsill(), cover()
        ImageDraw.Draw(book).rectangle((0, 0, 60, 60), fill=(200, 20, 20))  # marks the top left
        _paste_quad(photo, book, CORNERS)
        flat = np.asarray(cover_photo.straighten(photo, cover_photo.find_book(photo)), int)
        self.assertGreater(flat[20, 20, 0], 150)
        for edge in (flat[2, 80:-5], flat[-3, 5:-5], flat[80:-5, 2], flat[5:-5, -3]):
            self.assertLess(np.abs(edge - BROWN).max(), 40)

    def test_flat_covers_are_left_alone(self):
        framed_page = Image.new("RGB", (600, 920), "white")
        ImageDraw.Draw(framed_page).rectangle((60, 70, 540, 850), outline="black", width=8)
        panel = Image.new("RGB", (600, 920), (40, 110, 80))
        ImageDraw.Draw(panel).rectangle((90, 150, 510, 780), fill=(240, 232, 205))
        for name, im in {"cover": cover(), "framed page": framed_page, "panel": panel}.items():
            with self.subTest(name):
                self.assertIsNone(cover_photo.find_book(im))

    def test_saved_picture_is_never_changed(self):
        with tempfile.TemporaryDirectory() as tmp:
            pic, scan, out = Path(tmp, "1.png"), Path(tmp, "2.png"), Path(tmp, "work", "back.jpg")
            photo = windowsill()
            _paste_quad(photo, cover(), CORNERS)
            photo.save(pic)
            cover().save(scan)
            before = pic.read_bytes()
            self.assertEqual(cover_photo.flat_cover(pic, out), out)
            self.assertEqual(pic.read_bytes(), before)
            self.assertEqual(cover_photo.flat_cover(scan, Path(tmp, "no.jpg")), scan)
            self.assertFalse(Path(tmp, "no.jpg").exists())


if __name__ == "__main__":
    unittest.main()

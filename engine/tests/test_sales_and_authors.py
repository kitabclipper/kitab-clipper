"""Sale prices, the store price check, and finding the author."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitab import api, authors, google, outro
from kitab.book import load_book, sale_price_before, set_store_prices, update_book

from test_edit_and_honorifics import LibraryTest


class SalePrices(LibraryTest):
    def test_only_a_higher_price_is_a_sale(self):
        self.assertEqual(sale_price_before("$7", "10"), "$10.00")
        with self.assertRaises(ValueError):
            sale_price_before("$7", "$7.00")
        self.assertEqual(sale_price_before("$7", "$5", strict=False), "")
        self.assertEqual(sale_price_before("$7", ""), "")

    def test_edit_sets_and_clears_the_sale(self):
        b = self.add(price="7")
        b = update_book(b.book_id, {"price": "$7.00", "was_price": "10"})
        self.assertEqual((b.price, b.was_price), ("$7.00", "$10.00"))
        # Raising the price above the old one ends the sale without an error.
        b = update_book(b.book_id, {"price": "12"})
        self.assertEqual((b.price, b.was_price), ("$12.00", ""))

    def test_store_check_changes_only_prices(self):
        b = self.add(price="7", origin={"from": "store", "url": "https://amibookstore.us/products/a-book"})
        new, did = set_store_prices(b.book_id, "5.00", "7.00")
        self.assertTrue(did)
        self.assertEqual((new.price, new.was_price, new.title.value), ("$5.00", "$7.00", "A Book"))
        self.assertEqual(new.history[-1]["change"], "price from the store")
        _, again = set_store_prices(b.book_id, "5.00", "7.00")
        self.assertFalse(again)

    def test_store_prices_command(self):
        self.add(price="7", origin={"from": "store", "url": "https://amibookstore.us/products/a-book"})
        self.add(title=__import__("kitab.book", fromlist=["Sourced"]).Sourced("Gone"),
                 origin={"from": "store", "url": "https://amibookstore.us/products/gone"})
        with mock.patch.object(google, "save_settings") as saved:
            out = api.cmd_store_prices({"products": [{"handle": "a-book", "price": "5.00", "was": "7.00"}]})
        self.assertEqual([b["title"] for b in out["on_sale"]], ["A Book"])
        self.assertEqual(out["missing"], ["Gone"])
        self.assertIn("price_checked_at", saved.call_args[0][0])
        book = load_book(out["on_sale"][0]["book_id"], check_cover=False)
        self.assertEqual(book.was_price, "$7.00")

    def test_video_with_an_old_price_is_marked(self):
        import os
        import time

        from kitab import made, paths

        b = self.add(price="7", origin={"from": "store", "url": "https://amibookstore.us/products/a-book"})
        renders = mock.patch.object(paths, "RENDERS", Path(tempfile.mkdtemp()))
        renders.start()
        self.addCleanup(renders.stop)
        video = paths.RENDERS / b.book_id / "30s" / f"{b.book_id}-30s.mp4"
        video.parent.mkdir(parents=True)
        video.write_bytes(b"x")
        os.utime(video, (time.time() - 60,) * 2)
        mark = lambda: [r["old_price"] for r in api._book_json(load_book(b.book_id))["renders"]]
        self.assertEqual(mark(), [""])
        set_store_prices(b.book_id, "5.00", "7.00")
        self.assertEqual(mark(), ["$7.00"])
        set_store_prices(b.book_id, "7.00", "")  # back to what the video says
        self.assertEqual(mark(), [""])
        set_store_prices(b.book_id, "9.00", "")
        made.save(video, "", {"outro": "off"})  # no outro, so no price in it
        self.assertEqual(mark(), [""])
        made.save(video, "", {"outro": "on"})
        self.assertEqual(mark(), ["$7.00"])
        os.utime(video, (time.time() + 60,) * 2)  # made again
        self.assertEqual(mark(), [""])

    def test_outro_shows_and_says_the_sale(self):
        self.assertEqual(outro.spoken_lines("https://amibookstore.us/x", "", False, "$7.00", "$10.00"),
                         ["On sale for 7 dollars, down from 10 dollars, at amibookstore dot u s."])
        events = outro.events(10, 14, "https://amibookstore.us/x", "", "$7.00", "$10.00")
        label = next(e.text for e in events if "GET IT FOR" in e.text)
        self.assertIn("\\s1", label)  # struck through
        self.assertLess(label.index("$10.00"), label.index("$7.00"))
        plain = next(e.text for e in outro.events(10, 14, "https://amibookstore.us/x", "", "$7.00") if "GET IT FOR" in e.text)
        self.assertNotIn("\\s1", plain)


class FindingTheAuthor(unittest.TestCase):
    def test_by_line_in_the_description(self):
        self.assertEqual(authors.from_description("Text.\nBy Sir Zafrulla Khan, former President of the Court."), "Sir Zafrulla Khan")
        self.assertEqual(authors.from_description("<p>Author: Hazrat Mirza Bashir-ud-Din Mahmud Ahmad<sup>ra</sup></p>"),
                         "Hazrat Mirza Bashir-ud-Din Mahmud Ahmad(ra)")

    def test_a_sentence_is_not_a_name(self):
        self.assertEqual(authors.from_description("<p>by Muhammad Zafrulla Khan (1893–1985) dispels the myths surrounding the treatment of women today</p>"), "")
        self.assertEqual(authors.from_description("<p>by turns stark and moving</p>"), "")

    def test_his_books_name_him_the_promised_messiah(self):
        for name in ("Hazrat Mirza Ghulam Ahmad", "Hadrat Mirza Ghulam Ahmad of Qadian", "Hazrat Mirza Ghulam Ahmad(as)",
                     "Hazrat Mirza Ghulam Ahmad, the Promised Messiah", "the Promised Messiah and Mahdi", "Masih-e-Mau'ud"):
            self.assertEqual(authors.as_known(name), authors.PROMISED_MESSIAH, name)
        for name in ("Hazrat Mirza Tahir Ahmad", "Hazrat Musleh Ma'ud(ra)", "Khalifatul Masih V", "Muhammad Zafrulla Khan", ""):
            self.assertEqual(authors.as_known(name), name)
        self.assertEqual(authors.find({"description": "Author: Hadrat Mirza Ghulam Ahmad of Qadian, the Promised Messiah"})[0],
                         authors.PROMISED_MESSIAH)
        self.assertEqual(api._author_rule({"author": "Hazrat Mirza Ghulam Ahmad"})["author"], authors.PROMISED_MESSIAH)

    def test_shelf_tags(self):
        self.assertEqual(authors.from_tags(["English", "Books by Khalifatul Masih IV"]), "Hazrat Mirza Tahir Ahmad")
        self.assertEqual(authors.from_tags(["Books by Someone New"]), "Someone New")
        self.assertEqual(authors.from_tags(["English"]), "")

    def test_cover_text_matches_a_known_author(self):
        lines = ["ISLAM &", "HUMAN", "RIGHTS", "MUHAMMADOÄFRULLA KHAN"]
        self.assertEqual(authors.from_cover_lines(lines, authors.KNOWN), "Muhammad Zafrulla Khan")
        self.assertEqual(authors.from_cover_lines(["Tahir Academy", "Workbook Level 1"], authors.KNOWN), "")
        self.assertEqual(authors.from_cover_lines(["A TITLE", "BY JOHN SMITH"], authors.KNOWN), "John Smith")

    def test_order_of_places(self):
        self.assertEqual(authors.find({"author": "Store Name", "description": "By Other"}), ("Store Name", ""))
        name, note = authors.find({"description": "By Sir Zafrulla Khan.", "tags": ["Books by the Promised Messiah"]})
        self.assertEqual(name, "Sir Zafrulla Khan")
        self.assertIn("description", note)
        name, note = authors.find({"tags": ["Books by the Promised Messiah"]})
        self.assertEqual(name, authors.PROMISED_MESSIAH)
        self.assertIn("Books by the Promised Messiah", note)
        with mock.patch.object(authors, "from_pictures", return_value=""):
            self.assertEqual(authors.find({}), ("", ""))


if __name__ == "__main__":
    unittest.main()


class BlankAuthor(LibraryTest):
    def test_book_without_author_reads_the_title_alone(self):
        from kitab.book import Sourced
        from kitab.script import build_intro

        b = self.add(author=Sourced(""))
        self.assertEqual(b.author.value, "")
        self.assertEqual(build_intro(b)[0], "A Book.")
        b = update_book(self.add().book_id, {"author": ""})
        self.assertEqual(b.author.value, "")


class SpokenTitle(unittest.TestCase):
    def test_his_title_is_read_with_him(self):
        from kitab.voice import for_voice

        said = for_voice(f"Islam and Human Rights, by {authors.PROMISED_MESSIAH}.")
        self.assertIn("The Promised Messiah, peace be upon him", said)
        self.assertIn("pleased with them", for_voice("Abu Bakr and Umar (ra) were close."))

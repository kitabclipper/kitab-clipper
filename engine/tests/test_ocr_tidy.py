"""Turning recognised lines back into a blurb."""

import unittest

from kitab.ocr import tidy, unstick_honorifics


def line(text, top, height=20):
    return {"text": text, "top": top, "height": height}


class Tidy(unittest.TestCase):
    def test_title_and_web_address_left_out(self):
        lines = [line("Signs of the", 10, 60), line("Living God", 80, 60),
                 line("This book is about", 200), line("two essays.", 225),
                 line("www.FazleUmarFoundation.org", 900)]
        self.assertEqual(tidy(lines), "This book is about two essays.")

    def test_paragraphs_and_broken_words(self):
        lines = [line("The first para-", 0), line("graph ends.", 25), line("A second one.", 100)]
        self.assertEqual(tidy(lines), "The first paragraph ends.\n\nA second one.")

    def test_honorifics(self):
        self.assertEqual(unstick_honorifics("the Promised Messiah'sas claim"), "the Promised Messiah's(as) claim")
        self.assertEqual(unstick_honorifics("Alias, Adamant, Davidson"), "Alias, Adamant, Davidson")


if __name__ == "__main__":
    unittest.main()

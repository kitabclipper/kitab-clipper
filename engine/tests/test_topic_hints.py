"""Topic words in a scene steer the picture choice (war -> tanks, not mosques)."""

import unittest

from kitab.stock import HINT_BONUS, Picture, _hint_bonus


def pic(topic: str) -> Picture:
    return Picture(id=f"pack/{topic}.jpg", origin="pack", file=f"{topic}.jpg", tags=(), topic=topic)


class Hints(unittest.TestCase):
    def setUp(self):
        self.pictures = [pic("army tank"), pic("mosque"), pic("nuclear explosion"), pic("hourglass")]

    def test_war_words_favour_war_topics(self):
        row = _hint_bonus(["prophecies relating to the First World War"], self.pictures)[0]
        self.assertEqual(row[0], HINT_BONUS)
        self.assertEqual(row[1], 0.0)

    def test_mushroom_cloud_only_when_named(self):
        war = _hint_bonus(["the armies fought"], self.pictures)[0]
        bomb = _hint_bonus(["the atomic bomb fell"], self.pictures)[0]
        self.assertLess(war[2], 0)       # war in general is not the atom bomb
        self.assertEqual(bomb[2], HINT_BONUS)

    def test_common_words_do_not_trigger(self):
        # "years" and "time" are everywhere; they must not mean "show a clock".
        row = _hint_bonus(["for many years and a long time"], self.pictures)[0]
        self.assertEqual(row[3], 0.0)

    def test_whole_words_only(self):
        # "software" and "Warsaw" contain "war" but are not about war.
        row = _hint_bonus(["software from Warsaw"], self.pictures)[0]
        self.assertEqual(row[0], 0.0)


if __name__ == "__main__":
    unittest.main()

"""Dukungan YouTube mobile persona Android (Ron 2026-12-09).

Transform runtime apply_mobile_yt_fix: selector ganda
desktop+mobile untuk 1.agre/2.yt/3.click. Pusaka tidak diubah.
"""
import unittest
from pathlib import Path

import uiv_runner as ur

PUSAKA = Path(__file__).resolve().parent.parent / "runs" / \
    "pusaka-2026-11-25-1"
if not PUSAKA.is_dir():  # paket: pusaka/ di folder bot
    PUSAKA = Path(__file__).resolve().parent.parent / "pusaka"


def load(name):
    return ur.load_script(PUSAKA, name)


class TestMobileYtFix(unittest.TestCase):
    def test_2yt_mobile_selectors(self):
        s = load("2.yt.js.json")
        self.assertIn(ur.MOBILE_YT_MARKER, s)
        for needle in ("Search YouTube", "search-bar-text",
                       "ytm-search", "ytm-video-with-context-renderer",
                       "media-item-headline", "Skip ad", "adWait",
                       "/shorts/"):
            self.assertIn(needle, s, needle)

    def test_3click_mobile_selectors(self):
        s = load("3.click.js.json")
        for needle in ("search-bar-text", "ytm-media-item",
                       "/results?')", "ytm-ad-avatar-lockup",
                       "Skip ad", "Play video"):
            self.assertIn(needle, s, needle)

    def test_1agre_mobile_ready(self):
        s = load("1.agre.js.json")
        self.assertIn("ytm-app", s)
        self.assertIn("Search YouTube", s)

    def test_idempotent(self):
        s = load("2.yt.js.json")
        self.assertEqual(ur.apply_mobile_yt_fix(s), s)

    def test_desktop_anchors_kept(self):
        s = load("2.yt.js.json")
        self.assertIn("ytd-video-renderer", s)
        self.assertIn("button#search-icon-legacy", s)


if __name__ == "__main__":
    unittest.main()

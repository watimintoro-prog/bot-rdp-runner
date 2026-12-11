"""Tes accept cookies Script 4 + prefs anti-throttle latar.

Ron 8 Des 12:35:
- Banner consent cookies di halaman hop/landing Script 4
  harus di-klik tombol accept-nya (klik asli), bukan
  "Manage preferences"/reject. Log "[s4] accept cookies
  diklik di <host>".
- Bot harus tetap jalan saat jendela Camoufox diminimize:
  prefs Firefox anti-throttle latar terpasang di semua
  jalur launch (prefs_browser_dasar).
"""
import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uiv_runner  # noqa: E402
import uiv_script4  # noqa: E402


class TestClassifyAccept(unittest.TestCase):
    def test_varian_accept(self):
        # v8 penjaga wadah: frasa cookie sah tanpa wadah; label
        # generik hanya di dalam wadah consent.
        for t in ("Accept all cookies", "Allow cookies"):
            self.assertTrue(
                uiv_script4.classify_accept_button(t), t)
        for t in ("Accept All", "Accept", "I agree", "Agree",
                  "OK", "Allow all", "Got it", "Terima semua",
                  "Setuju", "Izinkan semua", "Accept & Close",
                  "  accept   all  "):
            self.assertTrue(
                uiv_script4.classify_accept_button(
                    t, in_consent=True), t)
            self.assertFalse(
                uiv_script4.classify_accept_button(t), t)

    def test_bukan_accept(self):
        for t in ("Manage preferences", "Reject all",
                  "Decline", "Cookie settings",
                  "Necessary only", "Customize",
                  "Privacy choices", "Tolak", "Pengaturan",
                  "Learn more", "Subscribe", "",
                  "Location settings", "Allow location",
                  "Site settings", "Izin lokasi"):
            self.assertFalse(
                uiv_script4.classify_accept_button(
                    t, in_consent=True), t)

    def test_teks_panjang_bukan_tombol(self):
        self.assertFalse(uiv_script4.classify_accept_button(
            "Accept all cookies and continue to the article "
            "you were reading before this banner appeared"))

    def test_finder_js_memuat_daftar_yang_sama(self):
        js = uiv_script4.ACCEPT_FIND_JS
        for w in ("accept all", "manage", "terima semua"):
            self.assertIn(w, js)
        # Finder TIDAK mengklik (klik asli dari Python).
        self.assertNotIn(".click()", js)


class _FakeMouse:
    def __init__(self, page=None):
        self.clicks = []
        self.moves = []
        self.page = page

    def click(self, x, y):
        self.clicks.append((x, y))
        # Banner hilang sesudah accept diklik (perilaku asli).
        if self.page is not None:
            for fr in self.page.frames:
                fr.target = None

    def move(self, x, y):
        self.moves.append((x, y))

    def wheel(self, dx, dy):
        pass


class _FakeFrame:
    def __init__(self, page, target=None, box=None):
        self.page = page
        self.target = target
        self.box = box

    def evaluate(self, js):
        if self.target is None:
            return ""
        return json.dumps(self.target)

    def frame_element(self):
        outer = self

        class El:
            def bounding_box(self_inner):
                return outer.box
        return El()


class _FakePage:
    def __init__(self, main_target=None, frame_target=None):
        self.url = "https://www.forbes.com/technology/"
        self.mouse = _FakeMouse(self)
        self.main_frame = _FakeFrame(self, main_target)
        self.frames = [self.main_frame]
        if frame_target is not None:
            self.frames.append(_FakeFrame(
                self, frame_target,
                box={"x": 100, "y": 50, "width": 400,
                     "height": 200}))


class TestAcceptCookiesFlow(unittest.TestCase):
    def test_klik_asli_dan_log(self):
        page = _FakePage(main_target={
            "text": "accept all", "x": 500, "y": 700})
        logs = []
        moved = []
        out = uiv_script4.accept_cookies(
            page, log=logs.append, rng=random.Random(1),
            mouse_to=lambda x, y: moved.append((x, y)))
        self.assertEqual(out, "accept all")
        self.assertEqual(page.mouse.clicks, [(500, 700)])
        self.assertEqual(moved, [(500, 700)])
        self.assertTrue(any(
            "[s4] accept cookies diklik di www.forbes.com"
            in m for m in logs))

    def test_tombol_di_iframe_offset_diterapkan(self):
        page = _FakePage(frame_target={
            "text": "i agree", "x": 10, "y": 20})
        out = uiv_script4.accept_cookies(
            page, rng=random.Random(1))
        self.assertEqual(out, "i agree")
        self.assertEqual(page.mouse.clicks, [(110, 70)])

    def test_tanpa_banner_tidak_klik(self):
        page = _FakePage()
        out = uiv_script4.accept_cookies(
            page, rng=random.Random(1))
        self.assertEqual(out, "")
        self.assertEqual(page.mouse.clicks, [])

    def test_controller_accept_sekali_per_url(self):
        from tests.test_s4_tab import FakePage, LINKS, SITES
        logs = []
        page = FakePage()
        ctrl = uiv_runner.S4TabController(
            page, logs.append, rng=random.Random(3),
            links=LINKS, chain_sites=SITES, registry={})
        calls = []
        orig = uiv_script4.accept_cookies

        def fake_accept(pg, log=None, rng=None, mouse_to=None):
            calls.append(pg)
            if log:
                log("[s4] accept cookies diklik di x ('ok').")
            return "ok"
        uiv_script4.accept_cookies = fake_accept
        try:
            page.url = "https://www.forbes.com/technology/"
            self.assertEqual(ctrl._accept_cookies(), "ok")
            # URL sama: tidak klik ulang.
            self.assertEqual(ctrl._accept_cookies(), "")
            self.assertEqual(len(calls), 1)
        finally:
            uiv_script4.accept_cookies = orig
        self.assertTrue(any(
            "Script 4: accept cookies diklik" in m
            for m in logs))


class TestPrefsAntiThrottle(unittest.TestCase):
    def test_prefs_latar_terpasang(self):
        p = uiv_runner.prefs_browser_dasar()
        self.assertFalse(
            p["dom.timeout.enable_budget_timer_throttling"])
        self.assertEqual(p["dom.timeout.throttling_delay"], 0)
        self.assertEqual(
            p["dom.timeout.budget_throttling_max_delay"], 0)
        self.assertLessEqual(
            p["dom.min_background_timeout_value"], 4)
        self.assertFalse(p["media.suspend-bkgnd-video.enabled"])
        self.assertFalse(
            p["widget.windows.window_occlusion_tracking.enabled"])


if __name__ == "__main__":
    unittest.main()

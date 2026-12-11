"""Tes v8 (9 Des 2026): batas Pixelscan, persona repair, filter
tab, penjaga wadah consent, human behavior, geo fallback,
tenggat gabung worker."""
import random
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uiv_runner  # noqa: E402
import uiv_script4  # noqa: E402


class _FakePageSlow:
    """Halaman Pixelscan yang tidak pernah memberi verdict."""

    def __init__(self):
        self.url = "https://pixelscan.net/fingerprint-check"

    def goto(self, url, **kw):
        self.url = url

    def reload(self, **kw):
        pass

    def evaluate(self, code, *a):
        return "collecting data ..." if "innerText" in str(code) else ""


class TestPixelscanBounds(unittest.TestCase):
    def test_cek_lambat_berhenti_di_batas(self):
        logs = []
        t0 = time.time()
        verdict, _ = uiv_runner.pixelscan_check(
            _FakePageSlow(), logs.append, timeout_s=3)
        elapsed = time.time() - t0
        self.assertEqual(verdict, "tidak-diketahui")
        self.assertLess(elapsed, 10)
        self.assertTrue(any("progres" in m or "memeriksa" in m
                            for m in logs))

    def test_stop_event_responsif(self):
        stop = threading.Event()
        stop.set()
        t0 = time.time()
        verdict, _ = uiv_runner.pixelscan_check(
            _FakePageSlow(), lambda m: None, timeout_s=60,
            stop_event=stop)
        self.assertEqual(verdict, "dibatalkan")
        self.assertLess(time.time() - t0, 5)

    def test_budget_deadline_menutup_cek(self):
        t0 = time.time()
        verdict, _ = uiv_runner.pixelscan_check(
            _FakePageSlow(), lambda m: None, timeout_s=60,
            budget_deadline=t0 + 2)
        self.assertEqual(verdict, "tidak-diketahui")
        self.assertLess(time.time() - t0, 8)

    def test_verdict_kartu_tahan_redaksi(self):
        self.assertEqual(uiv_runner.pixelscan_verdict(
            "fingerprint results: no inconsistencies found"),
            "hijau")
        self.assertEqual(uiv_runner.pixelscan_verdict(
            "fingerprint mismatch, leak detected"), "merah")
        self.assertEqual(uiv_runner.pixelscan_verdict(
            "halaman lain"), "belum")


class TestPersonaRepair(unittest.TestCase):
    def test_repair_tidak_ditimpa_beku(self):
        with tempfile.TemporaryDirectory() as td:
            beku = {"os": "windows", "mobile": "android",
                    "device": "mobile", "screen": (412, 915),
                    "res_label": "412x915", "dpr": 2.625,
                    "acak": True}
            uiv_runner.bekukan_persona_lolos(td, beku)
            repaired, changes, _ = uiv_runner.apply_pixelscan_repair(
                dict(beku), 4, "screen mismatch", "1.2.3.4")
            self.assertIsNone(repaired["mobile"])
            out, reused = uiv_runner.persona_beku(td, repaired)
            self.assertFalse(reused)
            self.assertIsNone(out["mobile"])
            self.assertEqual(out["os"], "windows")

    def test_beku_hanya_sesudah_lolos(self):
        with tempfile.TemporaryDirectory() as td:
            p = {"os": "macos", "mobile": None,
                 "device": "desktop", "screen": (1512, 982),
                 "res_label": "1512x982", "dpr": None,
                 "acak": True}
            out, reused = uiv_runner.persona_beku(td, p)
            self.assertFalse(reused)
            # Belum lolos gerbang: persona.json belum ditulis.
            self.assertFalse(
                (Path(td) / "persona.json").exists())
            uiv_runner.bekukan_persona_lolos(td, out)
            self.assertTrue((Path(td) / "persona.json").exists())


class _FakeTab:
    def __init__(self, url):
        self.url = url
        self.closed = False

    def opener(self):
        return None

    def bring_to_front(self):
        pass

    def close(self):
        self.closed = True


class _FakeContext:
    def __init__(self, pages):
        self.pages = pages


class TestTabFilter(unittest.TestCase):
    def test_url_terblokir(self):
        for u in ("about:preferences", "chrome://settings",
                  "moz-extension://x/page.html",
                  "https://myaccount.google.com/x",
                  "https://consent.google.com/x",
                  "https://maps.google.com/x",
                  "https://www.google.com/settings"):
            self.assertIsNotNone(uiv_runner._tab_url_blocked(u), u)
        for u in ("https://www.youtube.com/watch?v=1",
                  "https://example.com/artikel", ""):
            self.assertIsNone(uiv_runner._tab_url_blocked(u), u)

    def test_adopsi_menutup_tab_setting(self):
        main = _FakeTab("https://www.youtube.com/")
        asing = _FakeTab("about:preferences")
        drv = object.__new__(uiv_runner.UivDriver)
        drv.context = _FakeContext([main, asing])
        drv.page = main
        drv.tab_activity = {id(main): time.time()}
        drv._tab_owned = set()
        logs = []
        drv.log = logs.append
        drv._adopt_new_tab()
        self.assertTrue(asing.closed)
        self.assertIs(drv.page, main)
        self.assertTrue(any("tab asing ditutup" in m
                            for m in logs))

    def test_adopsi_tab_http_biasa(self):
        main = _FakeTab("https://www.youtube.com/")
        baru = _FakeTab("https://example.com/promo")
        drv = object.__new__(uiv_runner.UivDriver)
        drv.context = _FakeContext([main, baru])
        drv.page = main
        drv.tab_activity = {id(main): time.time()}
        drv._tab_owned = set()
        drv.log = lambda m: None
        drv._adopt_new_tab()
        self.assertIs(drv.page, baru)

    def test_macro_pages_sembunyikan_s4(self):
        main = _FakeTab("https://www.youtube.com/")
        s4 = _FakeTab("https://example.com/hop")
        drv = object.__new__(uiv_runner.UivDriver)
        drv.context = _FakeContext([main, s4])
        drv._tab_owned = {id(s4)}
        self.assertEqual(drv._macro_pages(), [main])


class TestConsentGuard(unittest.TestCase):
    def test_s4_guard(self):
        self.assertFalse(
            uiv_script4.classify_accept_button("Allow"))
        self.assertTrue(uiv_script4.classify_accept_button(
            "Allow", in_consent=True))
        self.assertTrue(uiv_script4.classify_accept_button(
            "Accept all cookies"))
        self.assertFalse(uiv_script4.classify_accept_button(
            "Location settings", in_consent=True))
        self.assertIn("inConsent", uiv_script4.ACCEPT_FIND_JS)

    def test_runner_strong_perlu_wadah(self):
        self.assertIn("inConsent(el) || low.includes('cookie')",
                      uiv_runner._JS_CONSENT)
        for bad in ("location", "izin lokasi", "site settings"):
            self.assertIn(bad, uiv_runner._CONSENT_BAD)

    def test_prefs_izin_ditolak(self):
        prefs = uiv_runner.prefs_browser_dasar()
        for k in ("permissions.default.geo",
                  "permissions.default.desktop-notification",
                  "permissions.default.camera",
                  "permissions.default.microphone"):
            self.assertEqual(prefs[k], 2, k)
        self.assertNotIn("geo.enabled", prefs)
        self.assertNotIn("media.navigator.permission.disabled",
                         prefs)


class TestHumanBehavior(unittest.TestCase):
    def test_titik_klik_dalam_elemen_berpadding(self):
        box = {"x": 100, "y": 50, "width": 200, "height": 60}
        for seed in range(30):
            x, y = uiv_runner.human_click_point(
                box, random.Random(seed))
            pad = uiv_runner.HUMAN_CLICK_PADDING_FRAC
            self.assertGreaterEqual(x, 100 + 200 * pad - 1)
            self.assertLessEqual(x, 100 + 200 * (1 - pad) + 1)
            self.assertGreaterEqual(y, 50 + 60 * pad - 1)
            self.assertLessEqual(y, 50 + 60 * (1 - pad) + 1)

    def test_overshoot_hanya_jarak_jauh(self):
        # Jarak pendek: titik akhir persis target, tanpa overshoot.
        path = uiv_runner.human_mouse_path(
            0, 0, 100, 0, random.Random(3))
        self.assertEqual(path[-1][:2], (100, 0))
        self.assertTrue(all(x <= 103 for x, _, _ in path))
        # Jarak jauh: overshoot boleh muncul melewati target.
        found = False
        for seed in range(20):
            path = uiv_runner.human_mouse_path(
                0, 0, 900, 0, random.Random(seed))
            if any(x > 900 for x, _, _ in path):
                found = True
            self.assertEqual(path[-1][:2], (900, 0))
        self.assertTrue(found)

    def test_tremor_mereda_dekat_target(self):
        # Titik-titik akhir jalur lurus y=0 harus dekat garis.
        path = uiv_runner.human_mouse_path(
            0, 0, 400, 0, random.Random(5))
        tail = path[-3:]
        self.assertTrue(all(abs(y) <= 2 for _, y, _ in tail))

    def test_fitts_jarak_jauh_lebih_lama(self):
        self.assertGreater(
            uiv_runner.human_fitts_duration_s(900, 40),
            uiv_runner.human_fitts_duration_s(100, 40))


class TestGeoFallback(unittest.TestCase):
    def test_mapping_negara(self):
        self.assertEqual(uiv_runner.geo_fallback_for("US")[1],
                         "en-US")
        self.assertEqual(uiv_runner.geo_fallback_for("CA")[0],
                         "America/Toronto")
        self.assertEqual(
            uiv_runner.geo_fallback_for(None, "de-DE")[1], "de-DE")
        self.assertEqual(uiv_runner.geo_fallback_for("XX"),
                         uiv_runner.GEO_FALLBACK_DEFAULT)


class TestGabungWorkers(unittest.TestCase):
    def test_tenggat_menghentikan_worker_menggantung(self):
        import layar_awal
        app = object.__new__(layar_awal.LayarAwal)
        logs = []
        app._log_threadsafe = logs.append
        w = threading.Thread(target=time.sleep, args=(30,),
                             daemon=True)
        w.start()
        t0 = time.time()
        ok = app._gabung_workers(
            [w], {"browser_pids": set()}, label="tes",
            deadline_s=1.0)
        # Tenggang stop 120 dtk tidak dijalani penuh di tes ini:
        # _gabung_workers sesudah tenggat masuk jalur tenggang;
        # yang diuji: log tenggat muncul dan fungsi tidak
        # menunggu tanpa batas (join 30 dtk worker daemon).
        self.assertTrue(any("tenggat" in m for m in logs))
        self.assertLess(time.time() - t0, 200)


if __name__ == "__main__":
    unittest.main()

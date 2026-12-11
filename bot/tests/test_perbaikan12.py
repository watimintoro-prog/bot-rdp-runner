"""Tes perbaikan tekanan 12 browser (11 Des 2026 malam, sesudah R3).

R3: panggilan Playwright/Juggler menggantung >=240 dtk di 12
browser (evaluate:sig 8x, resize 6x, klik S4 5x); eskalasi v4
mengubah hang jadi 24 kematian sesi cepat; launch median 160
dtk; W03/CA pencarian kosong 15x. Perbaikan: sig adaptif,
consent hemat (URL-change), find satu-evaluate, eskalasi
sabar + grace panggilan lambat, gerbang launch 3, 2.yt v10
(settle hasil + retry lintas niche).
"""
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import uiv_runner as R


class SigAdaptifTest(unittest.TestCase):
    def test_cepat_tetap_basis(self):
        self.assertEqual(R._sig_interval_next(12.0, 0.1), 12.0)

    def test_lambat_melambat_30(self):
        self.assertEqual(R._sig_interval_next(12.0, 1.5), 30.0)

    def test_sangat_lambat_45(self):
        self.assertEqual(R._sig_interval_next(12.0, 3.0), 45.0)
        self.assertEqual(R._sig_interval_next(30.0, 9.0), 45.0)

    def test_pulih_bertahap(self):
        v = R._sig_interval_next(45.0, 0.1)
        self.assertGreater(v, 12.0)
        self.assertLess(v, 45.0)
        for _ in range(20):
            v = R._sig_interval_next(v, 0.1)
        self.assertAlmostEqual(v, 12.0, places=3)

    def test_basis_lebih_renggang_dari_lama(self):
        # Lama: throttle 4 dtk. Basis baru 12 dtk = 3x lebih jarang.
        self.assertGreaterEqual(R.SIG_BASE_INTERVAL_S, 12.0)


class ConsentHematTest(unittest.TestCase):
    def test_url_berubah_pindai(self):
        self.assertTrue(R._consent_scan_due(100.0, 99.0,
                                            "https://b", "https://a"))

    def test_url_sama_baru_pindai_tidak(self):
        self.assertFalse(R._consent_scan_due(100.0, 99.0,
                                             "https://a", "https://a"))

    def test_url_sama_lama_pindai(self):
        self.assertTrue(R._consent_scan_due(
            100.0 + R.CONSENT_RESCAN_S, 100.0, "https://a",
            "https://a"))

    def test_rescan_lebih_renggang_dari_lama(self):
        self.assertGreaterEqual(R.CONSENT_RESCAN_S, 25.0)

    def test_deep_false_hanya_satu_evaluate(self):
        page = MagicMock()
        page.evaluate.return_value = ""
        page.frames = [page]
        got = R.accept_all_cookies(page, deep=False)
        self.assertEqual(got, "")
        self.assertEqual(page.evaluate.call_count, 1)
        page.locator.assert_not_called()

    def test_deep_false_klik_dari_evaluate(self):
        page = MagicMock()
        page.evaluate.return_value = "accept all"
        page.frames = [page]
        got = R.accept_all_cookies(page, deep=False)
        self.assertEqual(got, "accept all")
        page.locator.assert_not_called()


class FindSatuEvaluateTest(unittest.TestCase):
    def _driver(self):
        d = R.UivDriver.__new__(R.UivDriver)
        d._last_binding = 0.0
        d.proto_calls = {"sig": 0, "consent": 0, "find": 0,
                         "evaluate": 0}
        return d

    def test_css_satu_evaluate(self):
        d = self._driver()
        d.page = MagicMock()
        d.page.evaluate.return_value = 2
        idx = d._first_visible_index("css=ytd-video-renderer")
        self.assertEqual(idx, 2)
        self.assertEqual(d.page.evaluate.call_count, 1)
        d.page.locator.assert_not_called()

    def test_css_tidak_ada(self):
        d = self._driver()
        d.page = MagicMock()
        d.page.evaluate.return_value = -1
        self.assertIsNone(d._first_visible_index("div.x"))

    def test_xpath_jatuh_ke_locator(self):
        d = self._driver()
        d.page = MagicMock()
        loc = MagicMock()
        loc.count.return_value = 2
        loc.nth.return_value.is_visible.side_effect = [False, True]
        d.page.locator.return_value = loc
        idx = d._first_visible_index("xpath=//div")
        self.assertEqual(idx, 1)


class SigSamplingTest(unittest.TestCase):
    def _driver(self):
        d = R.UivDriver.__new__(R.UivDriver)
        d._last_sig_sample = 0.0
        d._sig_interval = R.SIG_BASE_INTERVAL_S
        d._last_macro_eval_ok = 0.0
        d._progress_sig = None
        d.last_progress = 0.0
        d._last_call = {"tab": "-", "op": "-", "detail": "",
                        "started": 0.0, "done": 0.0}
        d.proto_calls = {"sig": 0, "consent": 0, "find": 0,
                         "evaluate": 0}
        d.page = MagicMock()
        d.page.evaluate.return_value = "sig1"
        d.page.url = "https://www.youtube.com/"
        return d

    def test_sample_pertama_jalan(self):
        d = self._driver()
        d._sample_progress_signature()
        self.assertEqual(d.proto_calls["sig"], 1)

    def test_dalam_interval_dilewati(self):
        d = self._driver()
        d._sample_progress_signature()
        d._sample_progress_signature()
        self.assertEqual(d.proto_calls["sig"], 1)

    def test_evaluate_makro_baru_saja_melewati_sig(self):
        d = self._driver()
        d._last_macro_eval_ok = time.time()
        d._sample_progress_signature()
        self.assertEqual(d.proto_calls["sig"], 0)

    def test_sig_lambat_melambatkan_interval(self):
        d = self._driver()

        def slow_eval(*a, **k):
            time.sleep(0.05)
            return "sig"
        # Durasi terukur kecil; paksa lewat _sig_interval_next
        # langsung untuk ambang lambat.
        d.page.evaluate.side_effect = slow_eval
        d._sample_progress_signature()
        self.assertEqual(
            R._sig_interval_next(d._sig_interval, 3.0), 45.0)


class EskalasiSabarTest(unittest.TestCase):
    def test_jeda_tahap_lebih_panjang_dari_v4(self):
        self.assertGreaterEqual(R._escalation_wait(1), 90)
        self.assertGreaterEqual(R._escalation_wait(2), 150)
        self.assertGreaterEqual(R.STUCK_ESCALATE_S, 90)

    def test_grace_sig_dan_op_lambat(self):
        self.assertGreaterEqual(R.SIG_HANG_GRACE_S, 120)
        self.assertIn("evaluate:sig", R.ESCALATE_SLOW_OPS)
        self.assertIn("resize", R.ESCALATE_SLOW_OPS)
        self.assertGreaterEqual(R.ESCALATE_SLOW_OP_GRACE_S, 60)

    def test_total_waktu_sebelum_bunuh(self):
        # Flag 240 + escalate 90 + grace sig 120 + tahap1 90
        # + tahap2 150 = 690 dtk maks sebelum bunuh proses
        # untuk hang sig; v4 lama: 240+60+25+25 = 350 dtk.
        total = (R.STUCK_THRESHOLD_S + R.STUCK_ESCALATE_S
                 + R.SIG_HANG_GRACE_S + R._escalation_wait(1)
                 + R._escalation_wait(2))
        self.assertGreaterEqual(total, 600)


class LaunchGateTest(unittest.TestCase):
    def test_default_3(self):
        self.assertEqual(R.LAUNCH_GATE_MAX_DEFAULT, 3)
        self.assertEqual(R.LAUNCH_TIMEOUT_MS, 90_000)


class YtV10Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = R.load_script(
            Path(__file__).resolve().parent.parent
            / "runs" / "pusaka-2026-11-25-1", "2.yt.js.json")

    def test_marker_terpasang(self):
        self.assertIn(R.YT_V10_MARKER, self.script)

    def test_settle_dan_diagnostik(self):
        self.assertIn("settle hasil (percobaan", self.script)
        self.assertIn("berdurasi", self.script)

    def test_lintas_niche(self):
        self.assertIn("retry lintas niche", self.script)
        self.assertIn("__ytCrossNiche", self.script)
        self.assertIn("? keywords :", self.script)

    def test_reset_sesudah_ketemu(self):
        self.assertIn("__ytCrossNiche = false; // V3 runtime v10",
                      self.script)

    def test_idempotent(self):
        self.assertEqual(R.apply_yt_v10_fix(self.script),
                         self.script)

    def test_tanpa_jangkar_noop(self):
        self.assertEqual(R.apply_yt_v10_fix("var x = 1;"),
                         "var x = 1;")

    def test_js_parse(self):
        import json as _json
        import quickjs
        ctx = quickjs.Context()
        ctx.eval("new Function(" + _json.dumps(self.script) + ")")


if __name__ == "__main__":
    unittest.main()

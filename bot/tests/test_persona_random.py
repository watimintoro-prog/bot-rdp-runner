"""Tes randomisasi persona (build .36, perintah Ron 8 Des 2026).

Membuktikan: undian mencakup device desktop+mobile dan semua OS,
pilihan spesifik dihormati, persona beku per profile, dan
fingerprint mobile selaras (UA/platform/touch/layar).
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import layar_awal
import uiv_runner


class TestUndianPersona(unittest.TestCase):
    def test_acak_mencakup_semua(self):
        cfg = {"persona_os": "acak", "persona_device": "acak",
               "persona_res": "acak", "persona_lang": "ikut"}
        devices, oss, mobiles = set(), set(), set()
        for i in range(600):
            p = layar_awal.persona_for_slot(cfg, i, "US")
            devices.add(p["device"])
            oss.add(p["os"])
            mobiles.add(p["mobile"])
            self.assertTrue(p["acak"])
            self.assertEqual(p["locale"], "en-US")
            self.assertIsNotNone(p["screen"])
            if p["mobile"]:
                self.assertEqual(p["device"], "mobile")
                self.assertLess(p["screen"][0], p["screen"][1])
                self.assertIn(p["dpr"], (2.625, 3.0))
            else:
                self.assertEqual(p["device"], "desktop")
                self.assertGreater(p["screen"][0], p["screen"][1])
        self.assertEqual(devices, {"desktop", "mobile"})
        self.assertTrue({"windows", "macos", "linux"} <= oss)
        self.assertTrue({"android", "ios"} <= mobiles)

    def test_os_spesifik_dihormati(self):
        for os_key, device, mobile in (
                ("windows", "desktop", None),
                ("macos", "desktop", None),
                ("linux", "desktop", None),
                ("android", "mobile", "android"),
                ("ios", "mobile", "ios")):
            cfg = {"persona_os": os_key, "persona_device": "acak",
                   "persona_res": "acak", "persona_lang": "ikut"}
            for _ in range(20):
                p = layar_awal.persona_for_slot(cfg, 0, "US")
                self.assertEqual(p["device"], device)
                self.assertEqual(p["mobile"], mobile)
                if not mobile:
                    self.assertEqual(p["os"], os_key)

    def test_device_spesifik_dihormati(self):
        cfg = {"persona_os": "acak", "persona_device": "mobile",
               "persona_res": "acak", "persona_lang": "ikut"}
        seen = set()
        for _ in range(200):
            p = layar_awal.persona_for_slot(cfg, 0, "US")
            self.assertEqual(p["device"], "mobile")
            seen.add(p["mobile"])
        self.assertEqual(seen, {"android", "ios"})
        cfg["persona_device"] = "desktop"
        seen = set()
        for _ in range(200):
            p = layar_awal.persona_for_slot(cfg, 0, "US")
            self.assertEqual(p["device"], "desktop")
            self.assertIsNone(p["mobile"])
            seen.add(p["os"])
        self.assertEqual(seen, {"windows", "macos", "linux"})

    def test_default_acak(self):
        d = layar_awal.fresh_default_config()
        self.assertEqual(d["persona_os"], "acak")
        self.assertEqual(d["persona_device"], "acak")
        self.assertEqual(d["persona_os2"], "acak")
        self.assertEqual(d["persona_device2"], "acak")


class TestPersonaBeku(unittest.TestCase):
    def test_beku_per_profile(self):
        with tempfile.TemporaryDirectory() as td:
            p1 = {"os": "macos", "mobile": None, "device": "desktop",
                  "screen": (1512, 982), "res_label": "1512x982",
                  "dpr": None, "acak": True, "locale": "en-US"}
            out1, reused1 = uiv_runner.persona_beku(td, p1)
            self.assertFalse(reused1)
            # v8: pembekuan hanya sesudah lolos gerbang.
            uiv_runner.bekukan_persona_lolos(td, out1)
            p2 = {"os": "windows", "mobile": "android",
                  "device": "mobile", "screen": (412, 915),
                  "res_label": "412x915", "dpr": 2.625,
                  "acak": True, "locale": "en-US"}
            out2, reused2 = uiv_runner.persona_beku(td, p2)
            self.assertTrue(reused2)
            self.assertEqual(out2["os"], "macos")
            self.assertIsNone(out2["mobile"])
            self.assertEqual(out2["screen"], (1512, 982))

    def test_spesifik_menang_dan_memperbarui(self):
        with tempfile.TemporaryDirectory() as td:
            p1 = {"os": "macos", "mobile": None, "device": "desktop",
                  "screen": (1440, 900), "res_label": "1440x900",
                  "dpr": None, "acak": True, "locale": "en-US"}
            uiv_runner.bekukan_persona_lolos(td, p1)
            p2 = dict(p1, os="windows", screen=(1920, 1080),
                      res_label="1920x1080", acak=False)
            out2, reused2 = uiv_runner.persona_beku(td, p2)
            self.assertFalse(reused2)
            self.assertEqual(out2["os"], "windows")
            uiv_runner.bekukan_persona_lolos(td, out2)
            p3 = dict(p1, acak=True)
            out3, reused3 = uiv_runner.persona_beku(td, p3)
            self.assertTrue(reused3)
            self.assertEqual(out3["os"], "windows")


class TestFingerprintMobile(unittest.TestCase):
    def test_android_selaras(self):
        fp = uiv_runner.build_mobile_fingerprint("android",
                                                 (412, 915), 2.625)
        self.assertIsInstance(fp, dict)
        nav = fp["navigator"]
        self.assertIn("Android", nav["userAgent"])
        self.assertIn("Firefox", nav["userAgent"])
        self.assertNotIn("Chrome", nav["userAgent"])
        self.assertEqual(nav["platform"], "Linux armv8l")
        self.assertGreaterEqual(nav["maxTouchPoints"], 5)
        self.assertEqual(fp["screen"]["width"], 412)
        self.assertEqual(fp["screen"]["height"], 915)
        self.assertEqual(fp["window"]["devicePixelRatio"], 2.625)
        css = fp["matchMedia"]["mediaCss"]
        self.assertEqual(css["pointer"], "coarse")
        self.assertEqual(css["hover"], "none")
        self.assertEqual(css["orientation"], "portrait")

    def test_ios_selaras(self):
        fp = uiv_runner.build_mobile_fingerprint("ios",
                                                 (390, 844), 3.0)
        self.assertIsInstance(fp, dict)
        nav = fp["navigator"]
        self.assertIn("iPhone", nav["userAgent"])
        self.assertIn("FxiOS", nav["userAgent"])
        self.assertEqual(nav["platform"], "iPhone")
        self.assertGreaterEqual(nav["maxTouchPoints"], 5)
        self.assertEqual(fp["screen"]["width"], 390)
        self.assertEqual(fp["window"]["devicePixelRatio"], 3.0)

    def test_pin_mobile_memakai_fingerprint_mobile(self):
        with tempfile.TemporaryDirectory() as td:
            fp, status = uiv_runner.muat_atau_buat_fingerprint(
                td, "linux", (412, 915), "android")
            self.assertEqual(status, "dibuat")
            self.assertIn("Android", fp["navigator"]["userAgent"])
            fp2, status2 = uiv_runner.muat_atau_buat_fingerprint(
                td, "linux", (412, 915), "android")
            self.assertEqual(status2, "dimuat")
            self.assertEqual(fp, fp2)

    def test_browser_label(self):
        self.assertEqual(uiv_runner.browser_label(
            {"mobile": "android"}), "Firefox Android")
        self.assertEqual(uiv_runner.browser_label(
            {"mobile": "ios"}), "Firefox iOS (FxiOS)")
        self.assertEqual(uiv_runner.browser_label(
            {"os": "macos"}), "Firefox macos")


if __name__ == "__main__":
    unittest.main()

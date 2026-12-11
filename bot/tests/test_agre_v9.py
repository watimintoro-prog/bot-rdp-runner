"""9 perbaikan 1.agre v9 (Ron 2026-12-09).

Transform runtime apply_agre_v9_fix sesudah jitter + mobile +
consent v8: resize layar persona, variasi pintu masuk, bahasa
consent per geo, polling consent gabungan, gerak mouse manusia,
cek siap kuat + muat ulang + throw, deteksi blokir cepat,
pemanasan feed, variasi Accept/Reject 85/15. Pusaka tidak
diubah (MD5 tetap).
"""
import hashlib
import unittest
from pathlib import Path

import uiv_runner as ur

PUSAKA = Path(__file__).resolve().parent.parent / "runs" / \
    "pusaka-2026-11-25-1"
if not PUSAKA.is_dir():  # paket: pusaka/ di folder bot
    PUSAKA = Path(__file__).resolve().parent.parent / "pusaka"

MD5_AGRE = "0656f31bb1dbd48192ccf99e613ed257"


def load(name):
    return ur.load_script(PUSAKA, name)


class TestAgreV9(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = load("1.agre.js.json")

    def test_marker_terpasang(self):
        self.assertIn(ur.AGRE_V9_MARKER, self.s)

    def test_1_resize_layar_persona(self):
        self.assertNotIn("uiv.window.resize(1000, 500)", self.s)
        self.assertIn("screen.width", self.s)
        self.assertIn("0.75 + Math.random() * 0.23", self.s)
        self.assertIn("uiv.window.resize(__winW, __winH)", self.s)

    def test_2_variasi_pintu_masuk(self):
        for needle in ("langsung-www", "tanpa-www", "blank-dulu",
                       "https://youtube.com", "about:blank",
                       "jalur: "):
            self.assertIn(needle, self.s, needle)
        self.assertIn("__rMasuk >= 0.8", self.s)
        self.assertIn("__rMasuk >= 0.6", self.s)

    def test_3_bahasa_consent_per_geo(self):
        for needle in ("Tout accepter", "Alle akzeptieren",
                       "Aceptar todo", "Alles accepteren",
                       "Accetta tutto", "Aceitar tudo"):
            self.assertIn(needle, self.s, needle)
        # tetap di dalam wadah consent (v8)
        self.assertIn("ytd-consent-bump-v2-lightbox//button", self.s)
        self.assertIn('form[contains(@action, "consent")]', self.s)

    def test_4_polling_consent_gabungan(self):
        self.assertIn("__pollConsent", self.s)
        self.assertIn("timeout: 1", self.s)
        self.assertIn("__pollConsent(consentSelectors, 20000)", self.s)
        self.assertNotIn("timeout: 5 });\n    if (el && el.visible)",
                         self.s)

    def test_5_gerak_mouse_manusia(self):
        self.assertIn("uiv.browser.move(", self.s)
        self.assertIn("__ri(8, 14)", self.s)
        self.assertIn("Math.sin(Math.PI * __t) * __bend", self.s)
        # gerak mouse SEBELUM hover+klik consent
        self.assertLess(self.s.index("uiv.browser.move("),
                        self.s.index("uiv.browser.hover(targetPoint)"))

    def test_6_cek_siap_kuat(self):
        for needle in ("__searchVisible", "__overlayVisible",
                       "__tungguSiap(30000)",
                       "muat ulang sekali",
                       "throw new Error('1.agre: YouTube tidak siap"):
            self.assertIn(needle, self.s, needle)
        # penanda siap mobile tetap bekerja
        self.assertIn("ytm-app", self.s)
        self.assertIn('button[aria-label="Search YouTube"]', self.s)
        # tidak lagi lanjut diam-diam saat tidak siap
        self.assertNotIn("telah selesai menunggu batas waktu", self.s)

    def test_7_deteksi_blokir(self):
        for needle in ("AGRE-BLOKIR-TERDETEKSI", "captchaFound=true",
                       "unusual traffic", "not a robot",
                       "verify you are human", "widget-captcha",
                       "__cekBlokir();"):
            self.assertIn(needle, self.s, needle)
        # kontrak runner: makro tidak mencetak vonis rotasi
        self.assertNotIn("CAPTCHA TERDETEKSI", self.s)

    def test_8_pemanasan_feed(self):
        self.assertIn("Math.random() < 0.6", self.s)
        self.assertIn("__ri(1, 3)", self.s)
        self.assertIn("uiv.browser.mouse.wheel(0, amount)", self.s)
        self.assertIn("__ri(2000, 6000)", self.s)
        self.assertIn("pemanasan feed", self.s)

    def test_9_variasi_accept_reject(self):
        self.assertIn("Math.random() < 0.15", self.s)
        for needle in ("Reject all", "Tout refuser",
                       "Alle ablehnen", "Rechazar todo",
                       "Alles afwijzen", "Rifiuta tutto",
                       "Rejeitar tudo", "rejectSelectors",
                       "fallback dari reject"):
            self.assertIn(needle, self.s, needle)

    def test_idempoten(self):
        lagi = ur.apply_agre_v9_fix(self.s)
        self.assertEqual(lagi, self.s)

    def test_noop_tanpa_jangkar(self):
        polos = "(function () { uiv.goto('https://example.com'); })();"
        self.assertEqual(ur.apply_agre_v9_fix(polos), polos)

    def test_noop_script_lain(self):
        for name in ("2.yt.js.json", "3.click.js.json"):
            s = load(name)
            self.assertNotIn(ur.AGRE_V9_MARKER, s, name)

    def test_master_memuat_v9(self):
        s = load("flow_master_full.js.json")
        self.assertIn(ur.AGRE_V9_MARKER, s)

    def test_pusaka_md5_tetap(self):
        data = (PUSAKA / "1.agre.js.json").read_bytes()
        self.assertEqual(hashlib.md5(data).hexdigest(), MD5_AGRE)


if __name__ == "__main__":
    unittest.main()

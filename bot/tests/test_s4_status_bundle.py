import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import log_bundle
import uiv_script4


class TestLinksStatus(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_file_hilang(self):
        st = uiv_script4.links_file_status(self.base)
        self.assertFalse(st["exists"])
        self.assertEqual(st["n_links"], 0)
        self.assertIn("tidak ditemukan", st["error"])

    def test_file_kosong(self):
        (self.base / "links-script4.txt").write_text("")
        st = uiv_script4.links_file_status(self.base)
        self.assertTrue(st["exists"])
        self.assertEqual(st["n_links"], 0)
        self.assertIn("kosong", st["error"])

    def test_utf16_notepad(self):
        (self.base / "links-script4.txt").write_bytes(
            "https://contoh.com/a\nhttps://contoh.com/b\n"
            .encode("utf-16"))
        st = uiv_script4.links_file_status(self.base)
        self.assertEqual(st["n_links"], 2)

    def test_utf8_bom(self):
        (self.base / "links-script4.txt").write_bytes(
            b"\xef\xbb\xbfhttps://contoh.com/a\n")
        st = uiv_script4.links_file_status(self.base)
        self.assertEqual(st["n_links"], 1)

    def test_pool_status(self):
        st = uiv_script4.chain_sites_status(
            self.base / "tidak-ada.json")
        self.assertEqual(st["source"], "cadangan")
        self.assertGreater(st["n_sites"], 0)


class TestBundle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bot = Path(self.tmp.name) / "bot"
        (self.bot / "logs").mkdir(parents=True)
        (self.bot / "runs").mkdir()
        (self.bot / "logs" / "run-20261208-130000.txt").write_text(
            "[P1]   [s4-tab] Script 4 tab AKTIF di samping tab "
            "utama: 2 link\n"
            "[P1]   [uiv] Script 4: hop 1/3: Bankrate — "
            "https://www.bankrate.com/x\n"
            "[P1]   [uiv] Script 4: mendarat di target via "
            "Bankrate — https://target.contoh/\n"
            "[P1] ===== LOOP 1/1 =====\n")
        (self.bot / "runs" / "script4-volume-count.json").write_text(
            json.dumps({"date": "2026-12-08",
                        "total_impressions": 3,
                        "total_clicks": 1}))
        (self.bot / "runner_config.json").write_text(json.dumps({
            "macro_files": ["pusaka/1.agre.js.json"],
            "country": "US", "persona_os": "acak",
            "persona_device": "acak",
            "shopsocks_user_name": "user-rahasia-123",
            "shopsocks_api_token": "TOKEN-RAHASIA-XYZ"}))
        (self.bot / "links-script4.txt").write_text(
            "https://contoh.com/a\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_zip_lengkap_tanpa_kredensial(self):
        zpath = log_bundle.buat_zip_log(bot_dir=self.bot)
        self.assertTrue(zpath.exists())
        self.assertIn("Log-Unduhan", str(zpath))
        with zipfile.ZipFile(zpath) as z:
            nama = z.namelist()
            self.assertIn("RINGKASAN.txt", nama)
            self.assertIn("info-sistem.txt", nama)
            self.assertIn("script4-volume-count.json", nama)
            self.assertIn("config-ringkas.json", nama)
            self.assertIn("script4-status.json", nama)
            ringkas = z.read("RINGKASAN.txt").decode()
            self.assertIn("Script 4: AKTIF", ringkas)
            self.assertIn("Impresi Script 4 hari ini: 3", ringkas)
            self.assertIn("Klik CTA hari ini: 1", ringkas)
            semua = "\n".join(
                z.read(n).decode("utf-8", errors="ignore")
                for n in nama)
            self.assertNotIn("TOKEN-RAHASIA-XYZ", semua)
            self.assertNotIn("user-rahasia-123", semua)

    def test_ringkasan_tidak_aktif(self):
        (self.bot / "links-script4.txt").write_text("")
        (self.bot / "logs" / "run-20261208-130000.txt").write_text(
            "[P1]   [s4-tab] TIDAK AKTIF: links-script4.txt "
            "file kosong / tidak ada link valid di X\n")
        zpath = log_bundle.buat_zip_log(bot_dir=self.bot)
        with zipfile.ZipFile(zpath) as z:
            ringkas = z.read("RINGKASAN.txt").decode()
        self.assertIn("TIDAK AKTIF", ringkas)
        self.assertIn("kosong", ringkas)


if __name__ == "__main__":
    unittest.main()

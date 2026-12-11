"""Tes arsitektur Script 4 (Ron 7 Des 16:12 + 23:40 + 8 Des
00:08): Script 4 tab paralel di browser worker selama bot run
makro 1/2/3 — input hanya links-script4.txt di panel File Data
Makro, TANPA pengaturan khusus di UI (tanpa spinbox kunjungan,
tanpa saklar H8, tanpa tombol Tes, tanpa blok status, tanpa
4.refer di daftar makro default).

Yang dijaga file ini:
- parse_session_log atas log alur penuh yang realistis (prefix
  [P1], baris hop, baris "pool habis" yang BUKAN attempt, rantai
  gagal tanpa impresi, atribusi klik ke kunjungan berjalan).
- update_volume_count idempotent atas buffer yang tumbuh (pola
  flush tengah jalan di _run_worker UI).
- Desain tab: layar_awal tanpa kontrol khusus Script 4 dan
  meneruskan s4_tab=True ke run_flow; fresh_default_config
  tanpa script4_visits; paket runner_config macro_files
  [1.agre, 2.yt, 3.click]; click_through bawaan (tarif 1-5% +
  penjaga CTR harian) yang dipakai tab per kunjungan.
- links_path: salinan pusaka/ menang bila berisi link; root
  jadi fallback (perilaku VM tidak berubah).
"""
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uiv_runner  # noqa: E402
import uiv_script4  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent.parent / \
    "runs" / "pusaka-2026-11-25-1"

LOG_ALUR_PENUH = """\
[P1] Menjalankan bot: makro [1.agre + 2.yt + 3.click + 4.refer]
[P1] [uiv] Script 4: rantai: 5 hop untuk https://asiafilm.org/4/aaa
[P1] [uiv] Script 4: hop 1/5: Google — https://www.google.com/search?q=x
[P1] [uiv] Script 4: rantai: pool link Google habis dipakai kunjungan ini — pakai ulang link dalam kunjungan yang sama.
[P1] [uiv] Script 4: hop 2/5: Wikipedia — https://en.wikipedia.org/wiki/Science
[P1] [uiv] Script 4: klik Wikipedia di (812, 340), scrollY=120, elemen-atas=A
[P1] [uiv] Script 4: mendarat di target via Google -> Wikipedia — https://financebuzz.com/landing
[P1] [uiv] Script 4: rantai kunjungan: Google(https://www.google.com/search?q=x) -> Wikipedia(https://en.wikipedia.org/wiki/Science) -> target
[P1] [uiv] Script 4: CTA di destinasi: 15 elemen klik (contoh: Next | 3). Klik-through: ya.
[P1] [uiv] Script 4: klik CTA di destinasi: '3' (BUTTON) di (640, 512).
[P1] [uiv] Script 4: browsing di halaman target selama 42 detik...
[P1] [uiv] Script 4: rantai: 3 hop untuk https://asiafilm.org/4/bbb
[P1] [uiv] Script 4: rantai GAGAL — tidak ada hop yang mendarat. Link dilewati, TANPA fallback ke sumber lain.
[P1] [uiv] Script 4: rantai: 4 hop untuk https://asiafilm.org/4/aaa
[P1] [uiv] Script 4: mendarat terdeteksi sesudah poll ~9 dtk.
[P1] [uiv] Script 4: mendarat di target via Bing — https://asiafilm.org/4/aaa
[P1] [uiv] Script 4: selesai browsing (38s).
"""


class TestParseChainAlurPenuh(unittest.TestCase):
    def test_attempt_impresi_klik_dan_atribusi(self):
        m = uiv_script4.parse_session_log(LOG_ALUR_PENUH)
        # 3 attempt (aaa, bbb, aaa lagi); baris "pool habis" dan
        # "rantai kunjungan" BUKAN attempt.
        self.assertEqual(m["attempts"], 3)
        # 2 mendarat (aaa x2); rantai bbb gagal -> tanpa impresi;
        # "mendarat terdeteksi sesudah poll" bukan impresi.
        self.assertEqual(m["impressions"], 2)
        self.assertEqual(m["clicks"], 1)
        self.assertEqual(
            m["per_link"], {"https://asiafilm.org/4/aaa": 2})
        self.assertEqual(
            m["per_link_clicks"], {"https://asiafilm.org/4/aaa": 1})

    def test_klik_diatribusikan_ke_kunjungan_berjalan(self):
        log = (
            "Script 4: rantai: 2 hop untuk https://x.test/1\n"
            "Script 4: mendarat di target via Bing — https://x.test/1\n"
            "Script 4: rantai: 2 hop untuk https://x.test/2\n"
            "Script 4: mendarat di target via Bing — https://x.test/2\n"
            "Script 4: klik CTA di destinasi: 'Play Now' (A) di (1, 2).\n")
        m = uiv_script4.parse_session_log(log)
        self.assertEqual(m["per_link_clicks"], {"https://x.test/2": 1})
        self.assertEqual(m["per_link"],
                         {"https://x.test/1": 1, "https://x.test/2": 1})

    def test_campuran_chain_dan_direct(self):
        log = LOG_ALUR_PENUH + (
            "[S4-DIRECT] target: https://asiafilm.org/4/ccc\n"
            "[S4-DIRECT] SESI OK: https://asiafilm.org/4/ccc <- "
            "https://github.com/trending (status 200)\n"
            "[S4-DIRECT] klik CTA: '3' (tier langkah-kuis)\n")
        m = uiv_script4.parse_session_log(log)
        self.assertEqual(m["attempts"], 4)
        self.assertEqual(m["impressions"], 3)
        self.assertEqual(m["clicks"], 2)
        self.assertEqual(m["per_link"]["https://asiafilm.org/4/ccc"], 1)
        self.assertEqual(
            m["per_link_clicks"]["https://asiafilm.org/4/ccc"], 1)

    def test_buffer_tumbuh_idempotent(self):
        """Pola UI: buffer yang sama dihitung berulang saat
        tumbuh — total hanya bertambah sebesar delta."""
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "count.json"
            lines = LOG_ALUR_PENUH.splitlines()
            buf1 = "\n".join(lines[:8])  # sampai mendarat pertama
            r1 = uiv_script4.update_volume_count(
                buf1, count_path=cp, log_id="ui-run-p1-a1")
            self.assertEqual(r1["_delta"]["impressions"], 1)
            self.assertEqual(r1["total_impressions"], 1)
            r2 = uiv_script4.update_volume_count(
                LOG_ALUR_PENUH, count_path=cp, log_id="ui-run-p1-a1")
            self.assertEqual(r2["_delta"]["impressions"], 1)
            self.assertEqual(r2["_delta"]["clicks"], 1)
            self.assertEqual(r2["total_impressions"], 2)
            self.assertEqual(r2["total_clicks"], 1)
            self.assertEqual(r2["total_sessions"], 1)
            # Hitung ulang buffer sama -> delta nol.
            r3 = uiv_script4.update_volume_count(
                LOG_ALUR_PENUH, count_path=cp, log_id="ui-run-p1-a1")
            self.assertEqual(r3["_delta"]["impressions"], 0)
            self.assertEqual(r3["total_impressions"], 2)


def _links(n=6):
    return [{"url": f"https://asiafilm.org/4/l{i}", "host": "asiafilm.org"}
            for i in range(n)]


class TestDesainTabParalel(unittest.TestCase):
    """Ron 8 Des 00:08: Script 4 tab paralel; UI tanpa
    pengaturan khusus; makro default hanya 1/2/3."""

    def test_ui_tanpa_kontrol_khusus_dan_s4_tab_aktif(self):
        layar = (Path(__file__).resolve().parent.parent
                 / "layar_awal.py").read_text(encoding="utf-8")
        # s4_status_var adalah penampil status (bukan kontrol
        # pengaturan) dan sudah ada sejak paket v6/v7 — bukan
        # termasuk larangan "tanpa pengaturan S4 di UI".
        for terlarang in ("script4_visits", "Kunjungan Script 4",
                          "Tes Script 4", "_s4_start_test",
                          "_s4_test_worker", "btn_s4",
                          "_refresh_script4",
                          "s4-click-through.on", "volume=1"):
            self.assertNotIn(terlarang, layar, terlarang)
        self.assertIn("s4_tab=True", layar)

    def test_default_config_tanpa_script4_visits(self):
        import layar_awal
        cfg = layar_awal.fresh_default_config()
        self.assertNotIn("script4_visits", cfg)

    def test_paket_makro_default_hanya_123(self):
        cfg = json.loads(
            (Path(__file__).resolve().parent.parent
             / "paket-lengkap" / "bot" / "runner_config.json")
            .read_text(encoding="utf-8"))
        names = [Path(p).name for p in cfg["macro_files"]]
        self.assertEqual(names, ["1.agre.js.json", "2.yt.js.json",
                                 "3.click.js.json"])
        data = [Path(p).name for p in cfg["data_files"]]
        self.assertIn("links-script4.txt", data)
        self.assertNotIn("script4_visits", cfg)

    def test_click_through_bawaan_tarif_dan_cap(self):
        # Tab memilih 1 kunjungan per undian (visits=1): klik
        # muncul pada tarif bawaan 1-5% sesi, cap <=1.
        total_klik = 0
        for seed in range(60):
            picked = uiv_script4.pick_links_volume(
                _links(), rng=random.Random(seed), visits=1)
            self.assertEqual(len(picked), 1)
            if picked[0]["click_through"]:
                total_klik += 1
                self.assertNotEqual(picked[0]["dwell_kind"],
                                    "bounce")
        self.assertGreater(total_klik, 0)
        self.assertLess(total_klik, 15)

    def test_penjaga_ctr_harian_mematikan_klik(self):
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "count.json"
            hari = "2026-12-07"
            cp.write_text(json.dumps({
                "date": hari, "total_impressions": 100,
                "total_clicks": 6}), encoding="utf-8")
            self.assertFalse(uiv_script4.click_allowed_today(
                count_path=cp, today=hari))
            picked = uiv_script4.pick_links_volume(
                _links(), rng=random.Random(7), visits=1,
                count_path=cp, today=hari)
            self.assertFalse(picked[0]["click_through"])


class TestLinksPathPusaka(unittest.TestCase):
    def test_pusaka_menang_bila_berisi_link(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "pusaka").mkdir()
            (base / "pusaka" / "links-script4.txt").write_text(
                "https://asiafilm.org/4/dari-pusaka\n",
                encoding="utf-8")
            (base / "links-script4.txt").write_text(
                "https://asiafilm.org/4/dari-root\n",
                encoding="utf-8")
            self.assertEqual(
                uiv_script4.links_path(base),
                base / "pusaka" / "links-script4.txt")
            links, _ = uiv_script4.load_links_file(
                uiv_script4.links_path(base))
            self.assertEqual(
                [l["url"] for l in links],
                ["https://asiafilm.org/4/dari-pusaka"])

    def test_fallback_root_hanya_bila_pusaka_tidak_ada(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "links-script4.txt").write_text(
                "https://asiafilm.org/4/dari-root\n",
                encoding="utf-8")
            # pusaka/ tidak ada sama sekali -> root (perilaku VM).
            self.assertEqual(uiv_script4.links_path(base),
                             base / "links-script4.txt")
            # pusaka ADA (walau kosong) -> otoritatif pusaka:
            # Ron mengosongkan txt panel = Script 4 diam
            # (audit 10 Des; dulu fallback root membuat S4
            # tetap jalan dari salinan root).
            (base / "pusaka").mkdir()
            (base / "pusaka" / "links-script4.txt").write_text(
                "# kosong\n", encoding="utf-8")
            self.assertEqual(
                uiv_script4.links_path(base),
                base / "pusaka" / "links-script4.txt")


if __name__ == "__main__":
    unittest.main()

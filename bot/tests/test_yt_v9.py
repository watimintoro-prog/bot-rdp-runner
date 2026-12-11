"""Perbaikan 2.yt v9 (Ron 2026-12-09 23:47).

Transform runtime apply_yt_v9_fix sesudah mobile fix: batas
durasi layak 30 dtk-60 mnt + koordinat thumbnail, klik saran
pencarian 35%, variasi jelajah hasil, pilihan video berbobot
posisi + hover preview + klik thumbnail/judul, retry keyword
lain maks 2x, verifikasi video bisa diputar, tonton berbasis
currentTime + interaksi player manusiawi + pemulihan macet.
Aturan Ron tetap: tonton 50-80%, pusaka tidak diubah (MD5 tetap).
"""
import hashlib
import unittest
from pathlib import Path

import uiv_runner as ur

PUSAKA = Path(__file__).resolve().parent.parent / "runs" / \
    "pusaka-2026-11-25-1"
if not PUSAKA.is_dir():  # paket: pusaka/ di folder bot
    PUSAKA = Path(__file__).resolve().parent.parent / "pusaka"

MD5_YT = "277592b6b4ca6c42dd1a13471005060c"


def load(name):
    return ur.load_script(PUSAKA, name)


class TestYtV9(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = load("2.yt.js.json")

    def test_marker_terpasang(self):
        self.assertIn(ur.YT_V9_MARKER, self.s)

    def test_1_batas_durasi_dan_thumbnail(self):
        self.assertIn("seconds<30||seconds>3600", self.s)
        self.assertNotIn("seconds<=10||!t", self.s)
        self.assertIn("thumbX:tx", self.s)
        self.assertIn("thumbY:ty", self.s)
        # Shorts tetap disingkirkan (perbaikan mobile lama utuh)
        self.assertIn("href0.includes('/shorts/')", self.s)

    def test_2_klik_saran_pencarian(self):
        self.assertIn("__saranDiklik", self.s)
        self.assertIn("Math.random() < 0.35", self.s)
        self.assertIn("klik saran pencarian: ", self.s)
        self.assertIn("ytSearchboxComponentSuggestionsContainer",
                      self.s)
        # Enter tetap jalur cadangan bila saran tidak diklik
        self.assertIn("if (!__saranDiklik) b.type('${KEY_ENTER}'",
                      self.s)

    def test_3_variasi_jelajah_hasil(self):
        self.assertIn("Math.random() < 0.7", self.s)
        self.assertIn("langsung memilih dari hasil layar pertama",
                      self.s)
        self.assertIn("scroll kembali ke atas sebagian", self.s)

    def test_4_pilihan_berbobot_posisi(self):
        self.assertIn("__pickWeighted", self.s)
        self.assertIn("1 / (1 + i * 0.8)", self.s)
        self.assertIn("__rank = i + 1", self.s)
        self.assertIn("pilihan peringkat ", self.s)
        self.assertNotIn(
            "focused[Math.floor(Math.random() * focused.length)]",
            self.s)

    def test_5_hover_dan_klik_thumbnail(self):
        self.assertIn("hover kandidat lain sebentar", self.s)
        self.assertIn("pause(900, 2200)", self.s)
        self.assertIn("Math.random() < 0.6", self.s)
        self.assertIn("'thumbnail'", self.s)
        self.assertIn("klik ' + __klikTarget", self.s)

    def test_6_retry_keyword_lain(self):
        self.assertIn("__ytRetries = 0", self.s)
        self.assertIn("__ytRetries < 2", self.s)
        self.assertIn("videoIndex--; continue;", self.s)
        # pesan throw akhir tetap sama (kontrak histori keyword)
        self.assertIn("Tidak menemukan video pada hasil pencarian",
                      self.s)
        self.assertIn("Hasil pencarian YouTube tidak muncul.",
                      self.s)
        self.assertIn("Video tidak terbuka; URL: ", self.s)

    def test_7_verifikasi_bisa_diputar(self):
        self.assertIn("__unavail", self.s)
        self.assertIn("video tidak bisa diputar (", self.s)
        self.assertIn("sign in to confirm your age", self.s)
        self.assertIn("tanpa-elemen-video", self.s)
        self.assertIn("__ytRetries = 0;", self.s)

    def test_8_tonton_currenttime(self):
        self.assertIn("__stateVideo", self.s)
        self.assertIn("v.currentTime||0", self.s)
        self.assertIn("__maxT >= watchSeconds", self.s)
        self.assertIn("__wallCapMs = watchMs * 2 + 180000", self.s)
        self.assertIn("tonton selesai posisi ", self.s)
        # jam dinding lama + JS v.play sebagai jalur utama hilang
        self.assertNotIn("while (Date.now() - started < watchMs)",
                         self.s)
        self.assertNotIn("if(v&&v.paused)v.play()", self.s)
        # aturan Ron 50-80% tetap
        self.assertIn("tonton 50-80% durasi", self.s)
        self.assertIn("(0.5 + Math.random() * 0.3)", self.s)

    def test_9_interaksi_player(self):
        for needle in ("__klikPlayer", "mulai putar dengan klik "
                       "player asli", "__planPause", "__planSeek",
                       "__planMute", "__planKomen", "__planDesc",
                       "jeda pause manusiawi", "seek mundur",
                       "mute sementara (tombol m)",
                       "scroll ke komentar sebentar",
                       "membuka deskripsi video",
                       "mouse diparkir ke tepi layar",
                       "video berhenti tanpa sebab",
                       "akhiri video lebih awal"):
            self.assertIn(needle, self.s, needle)
        self.assertIn("b.type('j')", self.s)
        self.assertIn("b.type('m')", self.s)
        # klik player sadar-intent (anti race pause video yang
        # baru mulai sendiri) + fallback tombol play
        self.assertIn("__klikPlayer('play')", self.s)
        self.assertIn("__klikPlayer('pause')", self.s)
        self.assertIn("__klikTombolPlay", self.s)
        self.assertIn("klik tombol play player", self.s)

    def test_perbaikan_lama_utuh(self):
        # mobile, keyword rotation, mouse v2, badge-shape tetap
        for needle in (ur.MOBILE_YT_MARKER, ur.KW_ROTATION_MARKER,
                       ur.MOUSE_V2_MARKER, ur.YT_SEARCH_FIX_MARKER,
                       ur.YT_RANDOM_MARKER, ur.YT_NO_VOICE_MARKER,
                       ur.WATCH_FRACTION_MARKER):
            self.assertIn(needle, self.s, needle)
        self.assertIn("ytm-video-with-context-renderer", self.s)
        self.assertIn("__V3_KEYWORD_POOL", self.s)

    def test_idempoten(self):
        lagi = ur.apply_yt_v9_fix(self.s)
        self.assertEqual(lagi, self.s)

    def test_noop_tanpa_jangkar(self):
        polos = "(function () { uiv.goto('https://example.com'); })();"
        self.assertEqual(ur.apply_yt_v9_fix(polos), polos)

    def test_noop_script_lain(self):
        for name in ("1.agre.js.json", "3.click.js.json"):
            s = load(name)
            self.assertNotIn(ur.YT_V9_MARKER, s, name)

    def test_master_memuat_v9(self):
        s = load("flow_master_full.js.json")
        self.assertIn(ur.YT_V9_MARKER, s)
        self.assertIn(ur.AGRE_V9_MARKER, s)

    def test_pusaka_md5_tetap(self):
        data = (PUSAKA / "2.yt.js.json").read_bytes()
        self.assertEqual(hashlib.md5(data).hexdigest(), MD5_YT)


if __name__ == "__main__":
    unittest.main()

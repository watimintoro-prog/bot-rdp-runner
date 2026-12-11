"""Perbaikan 3.click v9 (Ron 2026-12-10).

Transform runtime apply_click_v9_fix sesudah click_tab_fix:
klik sponsor asli (koordinat + gerak melengkung + hover + klik
mouse, retry 1x), reaksi skip manusiawi + tunggu iklan 150 dtk
sadar-pod, jelajah pengiklan maks 2 klik tautan internal aman,
bersih popunder, klik saran pencarian 30% + typo 8%, Tahap 3
cari nama artis saja, retry target lain maks 2x bila metadata
gagal, klik kartu acak thumbnail/judul + hover, eskalasi reload
sekali bila posisi macet melewati nudge resume v5.
Aturan Ron tetap: klik sponsor SUNGGUHAN (27 Nov), engagement
pengiklan berhenti di depan form (tanpa submit/install/deposit/
beli), pusaka tidak diubah (MD5 tetap).
"""
import hashlib
import unittest
from pathlib import Path

import uiv_runner as ur

PUSAKA = Path(__file__).resolve().parent.parent / "runs" / \
    "pusaka-2026-11-25-1"
if not PUSAKA.is_dir():  # paket: pusaka/ di folder bot
    PUSAKA = Path(__file__).resolve().parent.parent / "pusaka"

MD5_CLICK = "83794b216ff6c7d52e454c2cdef77ce5"


def load(name):
    return ur.load_script(PUSAKA, name)


class TestClickV9(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = load("3.click.js.json")

    def test_marker_terpasang(self):
        self.assertIn(ur.CLICK_V9_MARKER, self.s)

    def test_1_klik_sponsor_asli(self):
        # klik mouse sungguhan di koordinat target sponsor
        self.assertIn("b.click(__sp.x, __sp.y)", self.s)
        self.assertIn("humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, "
                      "__sp.x, __sp.y)", self.s)
        # hover membaca iklan sebelum klik
        self.assertIn("pause(300, 800)", self.s)
        # klik JS lama hilang
        self.assertNotIn("clickable.click()", self.s)
        self.assertNotIn("els[0].click()", self.s)
        # retry 1x bila CTA telat render
        self.assertIn("__spTry < 2", self.s)
        # selector sponsor lama dipertahankan
        self.assertIn("[id^=\"ad-avatar-lockup-card\"]", self.s)
        self.assertIn(".ytp-ad-visit-advertiser-button", self.s)

    def test_2_skip_reaksi_manusiawi(self):
        self.assertIn("reaksi manusia sebelum skip", self.s)
        self.assertIn("pause(400, 1600)", self.s)
        self.assertIn("pause(3000, 8000)", self.s)
        # gerak dari posisi kursor terakhir, bukan titik acak
        self.assertIn("humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, "
                      "__sx, __sy)", self.s)
        self.assertNotIn(
            "humanMouseMove(randomInt(200, 500), randomInt(200, 400), "
            "currentAd.skipBtnCoord.x", self.s)

    def test_3_tunggu_iklan_sadar_pod(self):
        self.assertIn("Date.now() + 150000", self.s)
        self.assertNotIn("Date.now() + 30000", self.s)
        self.assertIn("Masih ada iklan berikutnya (pod)", self.s)

    def test_4_jelajah_pengiklan_dalam(self):
        self.assertIn("pageClicks < 2", self.s)
        self.assertIn("Membuka halaman pengiklan berikutnya", self.s)
        # daftar larangan tautan: tanpa submit/install/deposit/beli
        self.assertIn("checkout|cart|login", self.s)
        self.assertIn("deposit|download|install|buy", self.s)
        self.assertIn("u.origin !== location.origin", self.s)
        self.assertIn("a.closest('form')", self.s)
        # lama tinggal menyebar
        self.assertIn("Math.random() < 0.7 ? randomInt(40, 120)",
                      self.s)
        self.assertNotIn("const staySeconds = randomInt(65, 180)",
                         self.s)

    def test_5_bersih_popunder(self):
        self.assertIn("Menutup tab popunder", self.s)
        self.assertIn("!preClickTabIds.has(t.index) && "
                      "t.index !== openedTab.index", self.s)

    def test_6_saran_dan_typo(self):
        self.assertIn("klik saran pencarian", self.s)
        self.assertIn("Math.random() < 0.3", self.s)
        self.assertIn("if (!__saranDiklik) b.type('${KEY_ENTER}'",
                      self.s)
        self.assertIn("__typoCount < 2 && Math.random() < 0.08",
                      self.s)
        self.assertIn("b.type('${KEY_BACKSPACE}')", self.s)

    def test_7_tahap3_dan_retry_target(self):
        self.assertIn("Tahap 3: mencari dengan nama artis saja",
                      self.s)
        self.assertIn("performSearch(metadata.author)", self.s)
        self.assertIn("Metadata target gagal — mencoba target "
                      "lain", self.s)
        self.assertIn("let randomTargetUrl = __V3_POOL", self.s)
        self.assertIn("let targetVideoId = extractVideoId", self.s)
        self.assertIn("let metadata = rawMeta", self.s)

    def test_8_klik_kartu_acak(self):
        self.assertIn("Klik kartu target via", self.s)
        self.assertIn("b.click(__clickX, __clickY)", self.s)
        self.assertIn("pause(300, 900)", self.s)
        # focus() JS sintetis dibuang
        self.assertNotIn("clickTarget.focus()", self.s)

    def test_9_eskalasi_reload_macet(self):
        self.assertIn("memuat ulang halaman video sekali", self.s)
        self.assertIn("__v9Stall.total >= 6", self.s)
        self.assertIn("uiv.goto('https://www.youtube.com/watch?v=' "
                      "+ targetVideoId)", self.s)
        # nudge resume v5 tetap ada
        self.assertIn("resumePlaybackReal(true)", self.s)

    def test_perbaikan_lama_utuh(self):
        # jendela iklan 15 dtk + mancing + resume v5 + consent v8
        self.assertIn("jendela cek iklan 15 detik", self.s)
        self.assertIn("mancing iklan", self.s)
        self.assertIn("resumePlaybackReal (fix pause 7 Des)", self.s)
        self.assertIn("penjaga wadah consent 3.click (v8)", self.s)
        # semantik tab v8 tetap: hanya tab baru http(s) non-YouTube
        self.assertIn("!preClickTabIds.has(t.index)", self.s)
        self.assertIn("127.0.0.1", self.s)
        self.assertIn("pilih channel dulu baru video", self.s)
        self.assertIn("gerak kursor v13-fix2b", self.s)


    def test_10_poll_tab_pengiklan(self):
        # Tab pengiklan telat muncul (redirect proxy lambat)
        # tetap ditangkap: poll ~12 dtk + log bila tidak ada.
        self.assertIn("Tab pengiklan muncul sesudah menunggu",
                      self.s)
        self.assertIn("sudah ditunggu ~12 dtk", self.s)
        self.assertIn("let openedTab = null", self.s)

    def test_idempoten(self):
        self.assertEqual(ur.apply_click_v9_fix(self.s), self.s)

    def test_noop_tanpa_jangkar(self):
        self.assertEqual(ur.apply_click_v9_fix("var x = 1;"),
                         "var x = 1;")

    def test_semua_atau_tidak(self):
        # bangun naskah pra-v9 dengan membalik pasangan NEW->OLD
        pairs = (
            (ur._CLICK_V9_OLD_SPONSOR, ur._CLICK_V9_NEW_SPONSOR),
            (ur._CLICK_V9_OLD_SKIPFN, ur._CLICK_V9_NEW_SKIPFN),
            (ur._CLICK_V9_OLD_SKIPLOOP, ur._CLICK_V9_NEW_SKIPLOOP),
            (ur._CLICK_V9_OLD_EXPLORE, ur._CLICK_V9_NEW_EXPLORE),
            (ur._CLICK_V9_OLD_CARDCARD, ur._CLICK_V9_NEW_CARDCARD),
            (ur._CLICK_V9_OLD_TYPING, ur._CLICK_V9_NEW_TYPING),
            (ur._CLICK_V9_OLD_SUGGEST, ur._CLICK_V9_NEW_SUGGEST),
            (ur._CLICK_V9_OLD_TAHAP3, ur._CLICK_V9_NEW_TAHAP3),
            (ur._CLICK_V9_OLD_PICK, ur._CLICK_V9_NEW_PICK),
            (ur._CLICK_V9_OLD_VID, ur._CLICK_V9_NEW_VID),
            (ur._CLICK_V9_OLD_META, ur._CLICK_V9_NEW_META),
            (ur._CLICK_V9_OLD_METATHROW, ur._CLICK_V9_NEW_METATHROW),
            (ur._CLICK_V9_OLD_POPUNDER, ur._CLICK_V9_NEW_POPUNDER),
            (ur._CLICK_V9_OLD_TABPOLL, ur._CLICK_V9_NEW_TABPOLL),
            (ur._CLICK_V9_OLD_ESCALATE, ur._CLICK_V9_NEW_ESCALATE),
        )
        pre = self.s
        for old, new in pairs:
            self.assertEqual(pre.count(new), 1)
            pre = pre.replace(new, old, 1)
        self.assertNotIn(ur.CLICK_V9_MARKER, pre)
        # round-trip: apply(pre) menghasilkan naskah gabungan lagi
        self.assertEqual(ur.apply_click_v9_fix(pre), self.s)
        # satu jangkar dirusak -> naskah utuh dikembalikan
        broken = pre.replace(ur._CLICK_V9_OLD_POPUNDER,
                             "/* jangkar dirusak */")
        self.assertEqual(ur.apply_click_v9_fix(broken), broken)

    def test_tidak_bocor_ke_script_lain(self):
        for name in ("1.agre.js.json", "2.yt.js.json"):
            self.assertNotIn(ur.CLICK_V9_MARKER, load(name))

    def test_pusaka_md5_tetap(self):
        data = (PUSAKA / "3.click.js.json").read_bytes()
        self.assertEqual(hashlib.md5(data).hexdigest(), MD5_CLICK)


if __name__ == "__main__":
    unittest.main()

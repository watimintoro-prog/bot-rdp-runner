"""Tes ronde penyempurnaan §19 (4 Des 2026, mandat Ron 07:40 WIB).

Semua transform runtime di load_script(); file pusaka di disk TIDAK
boleh berubah. Pola mengikuti tests/test_yt_search_fix.py.
"""
import hashlib
import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uiv_runner  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent.parent / \
    "runs" / "pusaka-2026-11-25-1"

PUSAKA_MD5 = {
    "1.agre.js.json": "0656f31bb1dbd48192ccf99e613ed257",
    "2.yt.js.json": "277592b6b4ca6c42dd1a13471005060c",
    "3.click.js.json": "83794b216ff6c7d52e454c2cdef77ce5",
}


def _combined():
    return uiv_runner.load_script(DATA_DIR, "flow_master_full.js.json")


def _pusaka_md5():
    return {p.name: hashlib.md5(p.read_bytes()).hexdigest()
            for p in DATA_DIR.iterdir() if p.name in PUSAKA_MD5}


class TestPusakaTidakBerubah(unittest.TestCase):
    def test_md5_ketiga_pusaka(self):
        _combined()
        self.assertEqual(_pusaka_md5(), PUSAKA_MD5)

    def test_naskah_gabungan_valid_quickjs(self):
        import quickjs
        ctx = quickjs.Context()
        ctx.eval("new Function(%s)" % json.dumps(_combined()))


class TestMouseV2(unittest.TestCase):
    def test_marker_dua_kali_satu_per_script(self):
        combined = _combined()
        self.assertEqual(
            combined.count(uiv_runner.MOUSE_V2_MARKER), 2)

    def test_fungsi_lama_hilang(self):
        combined = _combined()
        self.assertNotIn(uiv_runner._MOUSE_OLD_2YT, combined)
        self.assertNotIn(uiv_runner._MOUSE_OLD_3CLICK, combined)

    def test_idempotent(self):
        once = uiv_runner.apply_mouse_human_v2(_combined())
        twice = uiv_runner.apply_mouse_human_v2(once)
        self.assertEqual(once, twice)

    def test_noop_tanpa_jangkar(self):
        script = "(function () { uiv.log('bukan 2.yt'); })();"
        self.assertEqual(
            uiv_runner.apply_mouse_human_v2(script), script)

    def _run_mouse(self, trials=300):
        """Jalankan humanMouseMove v2 berkali-kali di QuickJS.

        Mock b.move mencatat titik, uiv.sleep mencatat jeda,
        randomInt pakai Math.random QuickJS."""
        import quickjs
        ctx = quickjs.Context()
        ctx.eval("""
            const __pts = [];
            const __sleeps = [];
            const b = {move: (x, y) => { __pts.push([x, y]); }};
            const uiv = {sleep: (ms) => { __sleeps.push(ms); }};
            const randomInt = (min, max) =>
              Math.floor(Math.random() * (max - min + 1)) + min;
        """ + uiv_runner._mouse_v2_new("x1", "y1", "x2", "y2"))
        stats = {"overshoot": 0, "hesitation": 0, "bad_end": 0,
                 "max_step": 0}
        for _ in range(trials):
            ctx.eval("__pts.length = 0; __sleeps.length = 0;")
            # v8: overshoot hanya jarak >500px — target jauh.
            ctx.eval("humanMouseMove(100, 100, 900, 500);")
            pts = json.loads(ctx.eval("JSON.stringify(__pts)"))
            sleeps = json.loads(ctx.eval("JSON.stringify(__sleeps)"))
            # Akhir di target (±1, tremor).
            if pts and max(abs(pts[-1][0] - 900),
                           abs(pts[-1][1] - 500)) > 1:
                stats["bad_end"] += 1
            # Overshoot: pola "mampir lalu keluar lalu kembali" —
            # path sempat dalam 2px dari target, lalu keluar ke
            # 3-9px, lalu kembali dalam 2px. Luncuran biasa hanya
            # mendekati target sekali (tanpa keluar lagi).
            _d = [max(abs(x - 900), abs(y - 500)) for x, y in pts]
            _home = [i for i, v in enumerate(_d) if v <= 2]
            if len(_home) >= 2 and any(
                    3 <= _d[k] <= 9
                    for k in range(_home[0], _home[-1] + 1)):
                stats["overshoot"] += 1
            # Jeda ragu: ada sleep 80-250ms antar segmen.
            if any(80 <= s <= 250 for s in sleeps):
                stats["hesitation"] += 1
            # Langkah terbesar antar titik berurutan (tanpa teleport).
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                d = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
                stats["max_step"] = max(stats["max_step"], d)
            # Pelacak posisi terakhir ikut ke target.
            self.assertEqual(ctx.eval("__V3_MOUSE_X"), 900)
            self.assertEqual(ctx.eval("__V3_MOUSE_Y"), 500)
        return stats

    def test_perilaku_manusiawi(self):
        stats = self._run_mouse()
        self.assertEqual(stats["bad_end"], 0)
        # v8: overshoot hanya jarak >500px dengan peluang 50%
        # -> di 300 run jarak jauh, kira-kira 90-210 kali.
        self.assertGreater(stats["overshoot"], 60)
        self.assertLess(stats["overshoot"], 240)
        # Jeda ragu akhir/koreksi 30-120ms -> sebagian run ada
        # sleep >=80ms.
        self.assertGreater(stats["hesitation"], 30)
        # Tanpa lompatan: langkah antar titik < 60px.
        self.assertLess(stats["max_step"], 60)


class TestNoTeleport(unittest.TestCase):
    def test_marker_lima_situs(self):
        combined = _combined()
        self.assertEqual(
            combined.count(uiv_runner.NO_TELEPORT_MARKER), 5)

    def test_tidak_ada_lompatan_lagi(self):
        combined = _combined()
        self.assertNotIn("b.mouse.move(randomInt", combined)
        self.assertNotIn(
            "humanMouseMove(randomInt(200, 500), randomInt(200, 400), "
            "res.x, res.y);", combined)
        self.assertNotIn(
            "humanMouseMove(randomInt(200, 600), randomInt(150, 400), "
            "sTargetX, sTargetY);", combined)

    def test_idempotent(self):
        once = uiv_runner.apply_click_no_teleport(_combined())
        twice = uiv_runner.apply_click_no_teleport(once)
        self.assertEqual(once, twice)


class TestStage2Fix(unittest.TestCase):
    def test_marker_satu_kali_dan_bug_hilang(self):
        combined = _combined()
        self.assertEqual(
            combined.count(uiv_runner.CLICK_STAGE2_MARKER), 1)
        self.assertNotIn(uiv_runner._CLICK_STAGE2_OLD, combined)
        self.assertIn("matchedVideo = check;", combined)

    def test_idempotent(self):
        once = uiv_runner.apply_click_stage2_fix(_combined())
        twice = uiv_runner.apply_click_stage2_fix(once)
        self.assertEqual(once, twice)

    def test_noop_tanpa_jangkar(self):
        script = "(function () { uiv.log('bukan 3.click'); })();"
        self.assertEqual(
            uiv_runner.apply_click_stage2_fix(script), script)


class TestKeywordRotation(unittest.TestCase):
    def test_marker_dan_pool_150_satu_niche(self):
        combined = _combined()
        self.assertEqual(
            combined.count(uiv_runner.KW_ROTATION_MARKER), 1)
        self.assertNotIn(uiv_runner._KW_PICK_OLD, combined)
        m = re.search(r"const __V3_KEYWORD_POOL = (\[.*?\]);",
                      combined, re.DOTALL)
        self.assertIsNotNone(m)
        pool = json.loads(m.group(1))
        self.assertEqual(len(pool), 150)
        self.assertEqual(len(set(pool)), 150)
        # Semua kata pool dari niche yang dilaporkan.
        import csv
        niche_of = {}
        csv_path = next(p for p in uiv_runner.KEYWORD_CSV_CANDIDATES
                        if p.exists())
        with csv_path.open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                niche_of[row["keyword"]] = row["niche"]
        niches = {niche_of[k] for k in pool if k in niche_of}
        self.assertEqual(
            niches, {uiv_runner.LAST_KEYWORD_ROTATION["niche"]})

    def test_idempotent(self):
        once = uiv_runner.apply_keyword_rotation(_combined())
        twice = uiv_runner.apply_keyword_rotation(once)
        self.assertEqual(once, twice)

    def test_noop_tanpa_csv(self):
        saved = uiv_runner.KEYWORD_CSV_CANDIDATES
        try:
            uiv_runner.KEYWORD_CSV_CANDIDATES = ()
            script = (uiv_runner._KW_PREPEND_ANCHOR + "\n"
                      + uiv_runner._KW_PICK_OLD)
            self.assertEqual(
                uiv_runner.apply_keyword_rotation(script), script)
        finally:
            uiv_runner.KEYWORD_CSV_CANDIDATES = saved

    def test_pick_berbeda_tiap_video_dan_fallback(self):
        import quickjs
        combined = _combined()
        m = re.search(
            r"const keyword = (\(\(\) => \{.*?\n  \}\)\(\);)",
            combined, re.DOTALL)
        self.assertIsNotNone(m)
        iife = m.group(1)
        ctx = quickjs.Context()
        ctx.eval("""
            const __V3_KEYWORD_POOL = ["kw-a", "kw-b", "kw-c"];
            const __V3_KW_USED = new Set();
            const keywords = ["penuh-1", "penuh-2", "penuh-3"];
        """)
        picks = [ctx.eval("const k%d = %s; k%d" % (i, iife, i))
                 for i in range(1, 4)]
        self.assertEqual(len(set(picks)), 3)
        self.assertTrue(all(p in ("kw-a", "kw-b", "kw-c")
                            for p in picks))
        # Pool kosong -> jatuh ke daftar penuh.
        ctx2 = quickjs.Context()
        ctx2.eval("""
            const __V3_KEYWORD_POOL = [];
            const __V3_KW_USED = new Set();
            const keywords = ["penuh-1", "penuh-2", "penuh-3"];
        """)
        pick = ctx2.eval("const k = %s; k" % iife)
        self.assertIn(pick, ("penuh-1", "penuh-2", "penuh-3"))


class TestTargetRecency(unittest.TestCase):
    def test_marker_dan_filter_di_injeksi(self):
        combined = _combined()
        self.assertEqual(
            combined.count(uiv_runner.TARGET_RECENCY_MARKER), 1)
        self.assertIn("__V3_RECENT_TARGETS", combined)
        self.assertIn(
            "__V3_RECENT_TARGETS.indexOf(id) >= 0", combined)

    def test_histori_masuk_literal(self):
        import tempfile
        saved = uiv_runner.TARGET_HISTORY_FILE
        try:
            with tempfile.TemporaryDirectory() as td:
                hist = Path(td) / "target_history.json"
                hist.write_text(json.dumps(
                    {"ids": ["aObEXsdqMXY", "SozCa7Bsh3U"]}),
                    encoding="utf-8")
                uiv_runner.TARGET_HISTORY_FILE = hist
                out = uiv_runner.apply_click_channel_balance(
                    _combined())
                self.assertIn("aObEXsdqMXY", out)
                self.assertIn("SozCa7Bsh3U", out)
        finally:
            uiv_runner.TARGET_HISTORY_FILE = saved


class TestAdMarker(unittest.TestCase):
    def test_marker_satu_kali(self):
        combined = _combined()
        self.assertEqual(
            combined.count(uiv_runner.AD_MARKER_MARKER), 1)
        self.assertIn("let watchTick = 1;", combined)

    def test_idempotent(self):
        once = uiv_runner.apply_ad_marker_seek(_combined())
        twice = uiv_runner.apply_ad_marker_seek(once)
        self.assertEqual(once, twice)

    def test_pakai_uiv_evaluate_iife(self):
        # §20: blok patch19c (baca DOM langsung) TIDAK PERNAH jalan
        # — makro dieksekusi di QuickJS runner, 'document' tidak
        # ada di sana (ReferenceError, ditelan catch); buktinya
        # baris log "N ditemukan" tidak pernah muncul di log
        # iterasi mana pun. Blok kini HARUS memakai uiv.evaluate
        # (IIFE, jalan di halaman) — yang mengembalikan nilai
        # berkat perbaikan _evaluate §20.1.
        self.assertIn("uiv.evaluate(`(() => {",
                      uiv_runner._AD_MARKER_CODE)
        self.assertIn("return JSON.stringify({dur:",
                      uiv_runner._AD_MARKER_CODE)

    def _ctx(self, marker_lefts, duration=600, current=5):
        import quickjs
        ctx = quickjs.Context()
        ctx.eval("""
            const __logs = [];
            const __video = {
              duration: %d, currentTime: %d, play: () => {}
            };
            const document = {
              querySelector: (sel) =>
                (sel === 'video' ? __video : null),
              querySelectorAll: (sel) => __markers
            };
            const uiv = {
              log: (m, c) => { __logs.push(m); },
              // §20: evaluate mock menjalankan IIFE di halaman
              // (mock document di scope) dan mengembalikan nilainya
              // — meniru perilaku _evaluate yang sudah diperbaiki.
              evaluate: (code) => eval(code)
            };
        """ % (duration, current))
        ctx.eval("__markers = %s;" % json.dumps(
            [{"style": {"left": l}} for l in marker_lefts]))
        ctx.eval(uiv_runner._AD_MARKER_CODE)
        return ctx

    def test_lompat_ke_penanda_pertama(self):
        # Penanda 150 dtk (25%) dan 360 dtk (60%) dari 600 dtk.
        ctx = self._ctx(["25%", "60%"])
        self.assertEqual(ctx.eval("__video.currentTime"), 147)
        logs = json.loads(ctx.eval("JSON.stringify(__logs)"))
        self.assertTrue(any("2 ditemukan" in m for m in logs))
        self.assertTrue(any("durasi 600s, posisi 5s" in m
                            for m in logs))
        self.assertTrue(any("Lompat ke 147s" in m for m in logs))

    def test_tanpa_penanda_tidak_lompat(self):
        ctx = self._ctx([])
        self.assertEqual(ctx.eval("__video.currentTime"), 5)
        logs = json.loads(ctx.eval("JSON.stringify(__logs)"))
        self.assertTrue(any("0 ditemukan" in m for m in logs))
        self.assertFalse(any("Lompat ke" in m for m in logs))

    def test_evaluate_undefined_jadi_nol_ditemukan(self):
        # §20: bila evaluate tetap mengembalikan undefined
        # (fallback), blok mencatat "0 ditemukan" dan no-op —
        # tidak throw, tidak lompat.
        import quickjs
        ctx = quickjs.Context()
        ctx.eval("""
            const __logs = [];
            const __video = { duration: 600, currentTime: 5,
              play: () => {} };
            const uiv = {
              log: (m, c) => { __logs.push(m); },
              evaluate: (code) => undefined
            };
        """)
        ctx.eval(uiv_runner._AD_MARKER_CODE)
        logs = json.loads(ctx.eval("JSON.stringify(__logs)"))
        self.assertTrue(any("0 ditemukan" in m for m in logs))
        self.assertFalse(any("Lompat ke" in m for m in logs))
        self.assertEqual(ctx.eval("__video.currentTime"), 5)


class TestAgreJitter(unittest.TestCase):
    def test_marker_dan_jeda_tetap_hilang(self):
        combined = _combined()
        self.assertEqual(
            combined.count(uiv_runner.AGRE_JITTER_MARKER), 1)
        self.assertNotIn("uiv.sleep(5000);", combined)
        self.assertNotIn("uiv.sleep(4000);", combined)
        self.assertNotIn("uiv.sleep(3000);", combined)
        self.assertIn("4000 + Math.floor(Math.random() * 2500)",
                      combined)

    def test_idempotent(self):
        once = uiv_runner.apply_agre_jitter(_combined())
        twice = uiv_runner.apply_agre_jitter(once)
        self.assertEqual(once, twice)


class TestRecordHistories(unittest.TestCase):
    def test_rekam_keyword_dan_target(self):
        import tempfile
        saved_kw = uiv_runner.KEYWORD_HISTORY_FILE
        saved_tg = uiv_runner.TARGET_HISTORY_FILE
        try:
            with tempfile.TemporaryDirectory() as td:
                uiv_runner.KEYWORD_HISTORY_FILE = (
                    Path(td) / "keyword_history.json")
                uiv_runner.TARGET_HISTORY_FILE = (
                    Path(td) / "target_history.json")
                log = ("[01:09:57] [CLI]   [uiv] Keyword: roth ira "
                       "taxes apps tips\n"
                       "[01:11:25] [CLI]   [uiv] Keyword: mortgage "
                       "rates careers guide\n"
                       "[01:20:06] [CLI]   [uiv] Target terpilih: "
                       "https://www.youtube.com/watch?v=bEefsTXIDtk "
                       "(ID: bEefsTXIDtk, channel: DeDax - Topic)\n")
                uiv_runner._record_run_histories(log, "selesai")
                kw = json.loads(
                    uiv_runner.KEYWORD_HISTORY_FILE.read_text(
                        encoding="utf-8"))
                self.assertEqual(
                    kw["roth ira taxes apps tips"]["fails"], 0)
                self.assertEqual(
                    kw["mortgage rates careers guide"]["fails"], 0)
                tg = json.loads(
                    uiv_runner.TARGET_HISTORY_FILE.read_text(
                        encoding="utf-8"))
                self.assertEqual(tg["ids"], ["bEefsTXIDtk"])
                # Run gagal di PENCARIAN -> hanya keyword TERAKHIR
                # yang dihitung gagal (keyword pertama sukses).
                log_fail = (log + "[08:18:15] [CLI] ===== LOOP 1 "
                            "GAGAL: Error: Tidak menemukan video pada "
                            "hasil pencarian.\n")
                uiv_runner._record_run_histories(log_fail, "selesai")
                kw = json.loads(
                    uiv_runner.KEYWORD_HISTORY_FILE.read_text(
                        encoding="utf-8"))
                self.assertEqual(
                    kw["roth ira taxes apps tips"]["fails"], 0)
                self.assertEqual(
                    kw["mortgage rates careers guide"]["fails"], 1)
                uiv_runner._record_run_histories(log_fail, "selesai")
                kw = json.loads(
                    uiv_runner.KEYWORD_HISTORY_FILE.read_text(
                        encoding="utf-8"))
                self.assertEqual(
                    kw["mortgage rates careers guide"]["fails"], 2)
                # Run gagal TANPA pesan cari-video (mis. proxy mati)
                # -> tidak ada fails baru.
                uiv_runner._record_run_histories(log, "gagal")
                kw = json.loads(
                    uiv_runner.KEYWORD_HISTORY_FILE.read_text(
                        encoding="utf-8"))
                self.assertEqual(
                    kw["mortgage rates careers guide"]["fails"], 2)
                # Target terbaru di depan, tanpa duplikat.
                tg = json.loads(
                    uiv_runner.TARGET_HISTORY_FILE.read_text(
                        encoding="utf-8"))
                self.assertEqual(tg["ids"], ["bEefsTXIDtk"])
        finally:
            uiv_runner.KEYWORD_HISTORY_FILE = saved_kw
            uiv_runner.TARGET_HISTORY_FILE = saved_tg


if __name__ == "__main__":
    unittest.main()

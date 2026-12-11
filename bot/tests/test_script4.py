"""Tes Script 4 — kunjungan link dengan referrer acak
(4 Des 2026, perintah Ron 23:01 + koreksi 23:07 + koreksi ke-2 23:13
+ koreksi ke-3 5 Des 01:41: STANDALONE + naturalness).

Pola mengikuti tests/test_round19.py. File pusaka 1/2/3 di disk
TIDAK boleh berubah; macro 4.refer.js.json dibangun dari
script4/4.refer.src.js (lihat script4/build_macro.py).

Struktur macro (STANDALONE): macro AUTO-RUN saat dimuat — sekali
jalan kunjungi SEMUA link antrean (1-3 link acak), lalu selesai.
Dijalankan sebagai run runner TERPISAH (master flow_script4.js.json
yang hanya meng-include 4.refer.js.json). Desain interleave lama
(globalThis.__V3_SCRIPT4_RUN__ dipanggil 2.yt) DIBATALKAN Ron
5 Des 01:41 dan DIHAPUS — test di sini menjaganya tidak kembali.
"""
import hashlib
import json
import os
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uiv_runner  # noqa: E402
import uiv_script4  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent.parent / \
    "runs" / "pusaka-2026-11-25-1"
MACRO_PATH = DATA_DIR / "4.refer.js.json"
EVIDENCE_PATH = (Path(__file__).resolve().parent.parent / "script4-proof"
                 / "referer-evidence.json")

PUSAKA_MD5 = {
    "1.agre.js.json": "0656f31bb1dbd48192ccf99e613ed257",
    "2.yt.js.json": "277592b6b4ca6c42dd1a13471005060c",
    "3.click.js.json": "83794b216ff6c7d52e454c2cdef77ce5",
}

PROOF_LINKS = [
    {"url": "https://httpbin.org/headers",
     "keyword": "httpbin headers", "dwell": 1, "source": "Google",
     "host": "httpbin.org"},
]

WIKI_SOURCES = [
    {"name": "Wikipedia", "host": "en.wikipedia.org",
     "kind": "website",
     "landingUrl": "https://en.wikipedia.org/wiki/Main_Page",
     "check": "en.wikipedia.org"},
]


def _macro_script():
    return json.loads(MACRO_PATH.read_text(
        encoding="utf-8"))["Script"]


def _2yt_script():
    return json.loads((DATA_DIR / "2.yt.js.json").read_text(
        encoding="utf-8"))["Script"]


def _standalone_script4():
    """Naskah gabungan master STANDALONE (hanya 4.refer.js.json),
    dimuat lewat uiv_runner.load_script seperti runner asli."""
    return uiv_runner.load_script(DATA_DIR, "flow_script4.js.json")


def _combined_main_flow():
    """Naskah gabungan flow UTAMA (1.agre+2.yt+3.click) — Script 4
    TIDAK ada di dalamnya (standalone, koreksi ke-3 Ron)."""
    return uiv_runner.load_script(DATA_DIR, "flow_master_full.js.json")


class TestPusakaTidakBerubah(unittest.TestCase):
    def test_md5_ketiga_pusaka(self):
        got = {p.name: hashlib.md5(p.read_bytes()).hexdigest()
               for p in DATA_DIR.iterdir() if p.name in PUSAKA_MD5}
        self.assertEqual(got, PUSAKA_MD5)

    def test_macro_valid_json_dan_quickjs(self):
        import quickjs
        payload = json.loads(MACRO_PATH.read_text(encoding="utf-8"))
        self.assertEqual(payload["Name"], "4.refer")
        self.assertEqual(payload["Commands"], [])
        ctx = quickjs.Context()
        ctx.eval("new Function(%s)" % json.dumps(payload["Script"]))


class TestParseLinkList(unittest.TestCase):
    def test_komentar_dan_blank_diabaikan(self):
        links, skipped = uiv_script4.parse_link_list(
            "# komentar\n\nhttps://contoh.com/a\n"
            "   # komentar menjorok\nhttps://contoh.com/b\n")
        self.assertEqual([l["url"] for l in links],
                         ["https://contoh.com/a", "https://contoh.com/b"])
        self.assertEqual(skipped, 0)

    def test_url_tidak_valid_dilewati(self):
        links, skipped = uiv_script4.parse_link_list(
            "bukan-url\n"
            "ftp://contoh.com/x\n"
            "https://\n"
            "https://contoh.com/ok\n")
        self.assertEqual([l["url"] for l in links],
                         ["https://contoh.com/ok"])
        self.assertEqual(skipped, 3)

    def test_duplikat_dilewati(self):
        links, skipped = uiv_script4.parse_link_list(
            "https://contoh.com/a\nhttps://contoh.com/a\n")
        self.assertEqual(len(links), 1)
        self.assertEqual(skipped, 1)

    def test_format_lengkap_dan_keyword_tier1(self):
        links, skipped = uiv_script4.parse_link_list(
            "https://www.contoh-asuransi.com/artikel"
            "|asuransi rumah|120|Bing\n"
            "https://httpbin.org/headers\n")
        self.assertEqual(skipped, 0)
        self.assertEqual(links[0]["keyword"], "asuransi rumah")
        self.assertEqual(links[0]["dwell"], 120)
        self.assertEqual(links[0]["source"], "Bing")
        self.assertEqual(links[0]["host"], "contoh-asuransi.com")
        # Tanpa keyword eksplisit -> undian Tier-1 (BUKAN hostname
        # 'httpbin' — nama host terbukti memicu captcha q=asiafilm).
        tier1 = {e["keyword"]
                 for e in uiv_script4.load_tier1_keywords()}
        self.assertIn(links[1]["keyword"], tier1)
        self.assertNotEqual(links[1]["keyword"], "httpbin")
        self.assertIsNone(links[1]["dwell"])
        self.assertIsNone(links[1]["source"])

    def test_link_asiafilm_ron(self):
        links, skipped = uiv_script4.parse_link_list(
            "https://asiafilm.org/4/222d79dab6178da0d516ab60814b01a6\n")
        self.assertEqual(skipped, 0)
        self.assertEqual(links[0]["host"], "asiafilm.org")
        # Keyword link asiafilm BUKAN 'asiafilm' lagi (itu query yang
        # memicu captcha sesi-1) — undian Tier-1.
        self.assertNotEqual(links[0]["keyword"], "asiafilm")
        tier1 = {e["keyword"]
                 for e in uiv_script4.load_tier1_keywords()}
        self.assertIn(links[0]["keyword"], tier1)

    def test_dwell_tidak_valid_jadi_default(self):
        links, _ = uiv_script4.parse_link_list(
            "https://contoh.com/a|x|abc\n"
            "https://contoh.com/b|x|9999\n"
            "https://contoh.com/c|x|30\n")
        self.assertIsNone(links[0]["dwell"])
        self.assertIsNone(links[1]["dwell"])
        self.assertEqual(links[2]["dwell"], 30)

    def test_url_berbahaya_dilewati(self):
        links, skipped = uiv_script4.parse_link_list(
            "https://contoh.com/a`b\n"
            "https://contoh.com/${x}\n"
            "https://contoh.com/ok\n")
        self.assertEqual([l["url"] for l in links],
                         ["https://contoh.com/ok"])
        self.assertEqual(skipped, 2)

    def test_file_link_ron_saat_ini(self):
        links, skipped = uiv_script4.load_links_file()
        self.assertEqual(
            [l["url"] for l in links],
            ["https://asiafilm.org/4/222d79dab6178da0d516ab60814b01a6",
             "https://asiafilm.org/4/ad9ad5fdc51290a78d3bfe05c201ce8b",
             "https://asiafilm.org/4/ea0046a5b9511f90dbf1fe30f6e50838",
             "https://asiafilm.org/4/e2a0abf3bae1a13e21c0bef28e983dfe",
             "https://asiafilm.org/4/76fb2a654ba0d06ca1aeaf4d7efa38f5",
             "https://asiafilm.org/4/22745a291c54cc84ea5d077d15e6dd43",
             "https://asiafilm.org/4/8ceeb4e8630d47ff2531741caa32ab3f",
             "https://asiafilm.org/4/fa7360c62bf953f4beab992ed43cfc56",
             "https://asiafilm.org/4/033351acc3d561b7cb5b5aaa4fa5a1b5",
             "https://asiafilm.org/4/3d4ecf18a8776cdbe0baf0e4791f2945",
             "https://asiafilm.org/4/688ff48548c148ad896c46b5ea4760c9",
             "https://asiafilm.org/4/35872edf9278708863df1369ffaa5941",
             "https://asiafilm.org/4/2c67bb015c6d595807947a3f6a8e0d9e",
             "https://asiafilm.org/4/48d13b4b5dbb3313befc278acfe48ae1",
             "https://asiafilm.org/4/8f5225151d0df277f941bff956447865",
             "https://asiafilm.org/4/f66983361d8a99c6dfada9302ddb2ab9",
             "https://asiafilm.org/4/d15151598c144163f3b8621b3638abdc",
             "https://asiafilm.org/4/431b7746a72c47e952ceb10d149b78f1",
             "https://asiafilm.org/4/2b2cc4c24f7962120c98701c59d7d752",
             "https://asiafilm.org/4/a9679ae56fc38c3ed25e740ed3ddc68e"])
        self.assertEqual(skipped, 0)
        self.assertTrue(all(l["host"] == "asiafilm.org"
                            for l in links))


class TestLoadSources(unittest.TestCase):
    def test_pool_default_sepuluh_terbukti(self):
        srcs = uiv_script4.load_sources()
        self.assertEqual([s["name"] for s in srcs],
                         ["Google", "Bing", "DuckDuckGo", "Yahoo",
                          "YouTube", "Wikipedia", "GitHub",
                          "Stack Overflow", "Medium", "The Guardian"])
        self.assertEqual([s["kind"] for s in srcs],
                         ["search", "search", "search", "website",
                          "search", "website", "website", "website",
                          "website", "website"])
        self.assertTrue(all("{q}" in s["searchUrl"]
                            for s in srcs if s["kind"] == "search"))
        self.assertTrue(all(s.get("landingUrl")
                            for s in srcs if s["kind"] == "website"))
        self.assertTrue(all(s["check"] for s in srcs))
        # Yang dicoret TIDAK ada di pool (Ecosia: tidak kirim
        # Referer; BBC: connection refused 2x). Yahoo ADA — sebagai
        # website (halaman depan terbukti); halaman search-nya yang
        # dicoret (membunuh browser 2x).
        self.assertNotIn("Ecosia", [s["name"] for s in srcs])
        self.assertNotIn("BBC", [s["name"] for s in srcs])
        yahoo = [s for s in srcs if s["name"] == "Yahoo"][0]
        self.assertEqual(yahoo["kind"], "website")

    def test_website_enabled_masuk_pool(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "s.json"
            p.write_text(json.dumps({"sources": [
                {"name": "Wikipedia", "host": "en.wikipedia.org",
                 "kind": "website",
                 "landingUrl": "https://en.wikipedia.org/wiki/Main_Page",
                 "check": "en.wikipedia.org", "enabled": True},
                {"name": "Mati", "kind": "website",
                 "landingUrl": "https://example.com/",
                 "check": "example.com", "enabled": False},
                {"name": "TanpaLanding", "kind": "website",
                 "check": "x", "enabled": True},
            ]}), encoding="utf-8")
            srcs = uiv_script4.load_sources(p)
        self.assertEqual([s["name"] for s in srcs], ["Wikipedia"])
        self.assertEqual(srcs[0]["kind"], "website")

    def test_file_hilang_jadi_default(self):
        with tempfile.TemporaryDirectory() as td:
            srcs = uiv_script4.load_sources(Path(td) / "tidak-ada.json")
        self.assertEqual(len(srcs), 10)

    def test_entri_rusak_dilewati(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "s.json"
            p.write_text(json.dumps({"sources": [
                {"name": "Bagus", "searchUrl": "https://x/?q={q}",
                 "check": "x", "enabled": True},
                {"name": "TanpaQ", "searchUrl": "https://x/?q=",
                 "check": "x", "enabled": True},
                {"name": "Mati", "searchUrl": "https://x/?q={q}",
                 "check": "x", "enabled": False},
            ]}), encoding="utf-8")
            srcs = uiv_script4.load_sources(p)
        self.assertEqual([s["name"] for s in srcs], ["Bagus"])


class TestPickLinks(unittest.TestCase):
    def test_acak_satu_sampai_tiga(self):
        links = [{"url": f"https://contoh.com/{i}"} for i in range(10)]
        for seed in range(20):
            picked = uiv_script4.pick_links(links,
                                            rng=random.Random(seed))
            self.assertGreaterEqual(len(picked), 1)
            self.assertLessEqual(len(picked), 3)
            self.assertEqual(len({p["url"] for p in picked}),
                             len(picked))

    def test_kosong_tetap_kosong(self):
        self.assertEqual(uiv_script4.pick_links([]), [])


class TestApplyReferLinks(unittest.TestCase):
    def test_injeksi_link_dan_sumber(self):
        out = uiv_script4.apply_refer_links(
            _macro_script(), links=PROOF_LINKS,
            sources=uiv_script4.DEFAULT_SOURCES,
            rng=random.Random(7))
        self.assertIn(uiv_script4.REFER_MARKER, out)
        m = re.search(r"const __V3_REFER_LINKS = (\[.*?\]);", out,
                      re.DOTALL)
        self.assertIsNotNone(m)
        injected = json.loads(m.group(1))
        self.assertEqual(len(injected), 1)
        self.assertEqual(injected[0]["url"],
                         "https://httpbin.org/headers")
        self.assertEqual(injected[0]["source"], "Google")
        m2 = re.search(r"const __V3_REFER_SOURCES = (\[.*?\]);", out,
                       re.DOTALL)
        self.assertIsNotNone(m2)
        injected_srcs = json.loads(m2.group(1))
        self.assertEqual(len(injected_srcs), 10)
        self.assertEqual([s["name"] for s in injected_srcs],
                         ["Google", "Bing", "DuckDuckGo", "Yahoo",
                          "YouTube", "Wikipedia", "GitHub",
                          "Stack Overflow", "Medium", "The Guardian"])

    def test_idempotent(self):
        once = uiv_script4.apply_refer_links(
            _macro_script(), links=PROOF_LINKS,
            sources=uiv_script4.DEFAULT_SOURCES,
            rng=random.Random(7))
        twice = uiv_script4.apply_refer_links(
            once, links=PROOF_LINKS,
            sources=uiv_script4.DEFAULT_SOURCES,
            rng=random.Random(7))
        self.assertEqual(once, twice)

    def test_noop_tanpa_jangkar(self):
        script = "(function () { uiv.log('bukan 4.refer'); })();"
        self.assertEqual(
            uiv_script4.apply_refer_links(script, links=PROOF_LINKS),
            script)

    def test_link_kosong_jadi_array_kosong(self):
        out = uiv_script4.apply_refer_links(
            _macro_script(), links=[],
            sources=uiv_script4.DEFAULT_SOURCES)
        self.assertIn("const __V3_REFER_LINKS = [];", out)


class TestInterleaveDibatalkan(unittest.TestCase):
    """GUARD koreksi ke-3 Ron (5 Des 01:41): desain interleave
    DIBATALKAN — transform + pemanggilan globalThis tidak boleh
    ada lagi di mana pun (modul, macro, 2.yt, flow master)."""

    def test_tidak_ada_apply_refer_interleave(self):
        self.assertFalse(hasattr(uiv_script4,
                                 "apply_refer_interleave"))
        self.assertFalse(hasattr(uiv_script4,
                                 "REFER_INTERLEAVE_MARKER"))

    def test_macro_tanpa_globalthis_run(self):
        script = _macro_script()
        self.assertNotIn("globalThis.__V3_SCRIPT4_RUN__", script)
        self.assertNotIn("apply_refer_interleave", script)
        self.assertNotIn("Script 4 di sela 2.yt", script)

    def test_2yt_tidak_mengandung_script4(self):
        script = _2yt_script()
        self.assertNotIn("__V3_SCRIPT4", script)
        self.assertNotIn("Script 4", script)

    def test_flow_master_gabungan_tanpa_script4(self):
        master = json.loads(
            (DATA_DIR / "flow_master_full.js.json").read_text(
                encoding="utf-8"))
        self.assertNotIn("4.refer", master["Script"])
        self.assertIn("1.agre.js.json", master["Script"])
        self.assertIn("2.yt.js.json", master["Script"])
        self.assertIn("3.click.js.json", master["Script"])


class TestStandaloneMaster(unittest.TestCase):
    def test_master_hanya_4refer(self):
        master = json.loads(
            (DATA_DIR / "flow_script4.js.json").read_text(
                encoding="utf-8"))
        self.assertEqual(master["Name"], "flow_script4")
        self.assertEqual(master["Commands"], [])
        self.assertEqual(master["Script"],
                         "// @include 4.refer.js.json\n")
        self.assertEqual(master["Script"].count("@include"), 1)

    def test_master_standalone_valid_quickjs(self):
        import quickjs
        combined = _standalone_script4()
        self.assertIn("Script 4: mulai (standalone)", combined)
        self.assertNotIn("globalThis.__V3_SCRIPT4_RUN__", combined)
        ctx = quickjs.Context()
        ctx.eval("new Function(%s)" % json.dumps(combined))

    def test_konstanta_master_di_modul(self):
        self.assertEqual(uiv_script4.SCRIPT4_MASTER,
                         "flow_script4.js.json")


def _siang():
    """Siang hari Toronto (12:00) — faktor diurnal 1.0, supaya
    test gate deterministik terhadap jam."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime(2026, 12, 5, 12, 0, tzinfo=ZoneInfo("America/Toronto"))


class TestGateNaturalness(unittest.TestCase):
    def test_gate_deterministik_dengan_seed(self):
        a = uiv_script4.script4_gate(rng=random.Random(42),
                                     now=_siang())
        b = uiv_script4.script4_gate(rng=random.Random(42),
                                     now=_siang())
        self.assertEqual(a, b)

    def test_gate_peluang_sekitar_enam_puluh_persen(self):
        rng = random.Random(1)
        runs = sum(uiv_script4.script4_gate(rng=rng, now=_siang())[0]
                   for _ in range(1000))
        self.assertGreater(runs, 500)
        self.assertLess(runs, 700)

    def test_gate_wait_dalam_rentang(self):
        lo, hi = uiv_script4.WAIT_BEFORE_RUN_S
        self.assertEqual((lo, hi), (15, 90))
        rng = random.Random(2)
        for _ in range(200):
            run, wait = uiv_script4.script4_gate(rng=rng, now=_siang())
            if run:
                self.assertGreaterEqual(wait, lo)
                self.assertLessEqual(wait, hi)
            else:
                self.assertEqual(wait, 0)

    def test_cli_gate_format(self):
        import subprocess
        out = subprocess.run(
            [sys.executable,
             str(Path(uiv_script4.__file__)) , "--gate"],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0)
        self.assertRegex(out.stdout.strip(), r"^(RUN \d+|SKIP)$")


class TestMacroTidakBentrokTransform(unittest.TestCase):
    def test_tanpa_penanda_terlarang(self):
        script = _macro_script()
        for marker in uiv_script4.FORBIDDEN_MARKERS:
            self.assertNotIn(marker, script)

    def test_tanpa_sleep_tetap_agre(self):
        script = _macro_script()
        self.assertNotIn("uiv.sleep(5000);", script)
        self.assertNotIn("uiv.sleep(4000);", script)
        self.assertNotIn("uiv.sleep(3000);", script)

    def test_transform_lain_tidak_mengubah_macro(self):
        script = _macro_script()
        transforms = [
            uiv_runner.apply_watch_fraction,
            uiv_runner.apply_adclick_boost,
            uiv_runner.apply_ad_lure,
            uiv_runner.apply_yt_random_count,
            uiv_runner.apply_yt_no_voice,
            uiv_runner.apply_click_channel_balance,
            uiv_runner.apply_yt_search_fix,
            uiv_runner.apply_mouse_human_v2,
            uiv_runner.apply_click_no_teleport,
            uiv_runner.apply_click_stage2_fix,
            uiv_runner.apply_keyword_rotation,
            uiv_runner.apply_ad_marker_seek,
            uiv_runner.apply_agre_jitter,
        ]
        for fn in transforms:
            with self.subTest(transform=fn.__name__):
                self.assertEqual(fn(script), script)

    def test_mouse_v2_identik_dengan_template(self):
        """humanMouseMove macro 4.refer adalah keluarga v13-fix2b
        yang sama dengan template runner. Sejak v8 template
        runner diperbarui (satu sisi/Fitts/overshoot berambang)
        sedangkan makro pusaka 4.refer tidak diubah — yang
        diuji: keduanya memuat penanda v13-fix2b + pelacak
        __V3_MOUSE_X/Y, dan template runner memuat prinsip v8."""
        script = _macro_script()
        m = re.search(
            r"(let __V3_MOUSE_X = 500, __V3_MOUSE_Y = 300;\n"
            r"const humanMouseMove = \(fromX, fromY, toX, toY\) => \{.*?\n\};)\n",
            script, re.DOTALL)
        self.assertIsNotNone(m, "humanMouseMove v2 tidak ditemukan")
        self.assertIn("v13-fix2b", m.group(1))
        self.assertIn("__V3_MOUSE_X = toX", m.group(1))
        template = uiv_runner._mouse_v2_new("fromX", "fromY",
                                            "toX", "toY")
        self.assertIn("gerak kursor v13-fix2b", template)
        self.assertIn("__dist > 500", template)
        self.assertIn("Math.log2", template)

    def test_marker_section19_pada_flow_utama(self):
        """REGRESI KRITIS (koreksi ke-3: Script 4 standalone, jadi
        TIDAK PERNAH satu naskah gabungan dengan 2.yt/3.click):
        transform §19 jalan penuh buat flow utama (marker tepat
        2/5/1/1/1/1) DAN tidak ada jejak Script 4 di naskah itu.
        Macro 4.refer sendiri tetap dicek tanpa penanda terlarang
        (test_tanpa_penanda_terlarang) supaya transform §19 tidak
        jadi no-op bila suatu saat digabung lagi."""
        combined = _combined_main_flow()
        self.assertEqual(
            combined.count(uiv_runner.MOUSE_V2_MARKER), 2)
        self.assertEqual(
            combined.count(uiv_runner.NO_TELEPORT_MARKER), 5)
        self.assertEqual(
            combined.count(uiv_runner.CLICK_STAGE2_MARKER), 1)
        self.assertEqual(
            combined.count(uiv_runner.KW_ROTATION_MARKER), 1)
        self.assertEqual(
            combined.count(uiv_runner.AD_MARKER_MARKER), 1)
        self.assertEqual(
            combined.count(uiv_runner.AGRE_JITTER_MARKER), 1)
        self.assertNotIn("__V3_SCRIPT4", combined)
        self.assertNotIn("4.refer", combined)
        import quickjs
        ctx = quickjs.Context()
        ctx.eval("new Function(%s)" % json.dumps(combined))


def _quickjs_ctx_with_mocks():
    """Context QuickJS dengan mock uiv/b yang mencatat panggilan dan
    mensimulasikan navigasi: setelah klik dari halaman sumber,
    location.href menjadi URL target; body httpbin meng-echo Referer
    dari sumber yang sedang dipakai (__src). __calls.seq mencatat
    URUTAN aksi (move/wheel/eval:inj/goto/click/resize) untuk
    membuktikan fase baca terjadi SEBELUM injeksi."""
    import quickjs
    ctx = quickjs.Context()
    ctx.eval("""
        const __calls = {goto: [], evals: [], clicks: [], moves: [],
                         wheels: [], resizes: [], logs: [], seq: []};
        let __href = '';
        let __src = '';
        let __targetAfterClick = 'https://httpbin.org/headers';
        const b = {
          click: (x, y) => {
            __calls.clicks.push([x, y]);
            __calls.seq.push('click');
            if (__href.indexOf('httpbin.org') < 0) {
              __href = __targetAfterClick;
            }
          },
          move: (x, y) => {
            __calls.moves.push([x, y]);
            __calls.seq.push('move');
          },
          mouse: { wheel: (dx, dy) => {
            __calls.wheels.push([dx, dy]);
            __calls.seq.push('wheel');
          } }
        };
        const uiv = {
          log: (m, c) => { __calls.logs.push(String(m)); },
          sleep: (ms) => {},
          goto: (url) => {
            __calls.goto.push(url);
            __calls.seq.push('goto');
            __href = url;
          },
          evaluate: (code) => {
            __calls.evals.push(code);
            __calls.seq.push(code.indexOf('v3-refer-link') >= 0
              ? 'eval:inj' : 'eval');
            if (code === 'return location.href;') return __href;
            if (code.indexOf('innerText.slice') >= 0)
              return JSON.stringify({headers: {Referer: __src}});
            return undefined;
          },
          $: (sel, opts) => ({visible: true,
            rect: {left: 300, top: 180, width: 200, height: 50},
            x: 400, y: 205, selector: sel}),
          offset: (el, dx, dy) => ({x: Math.round(el.x + dx),
                                    y: Math.round(el.y + dy)}),
          window: { resize: (w, h) => {
            __calls.resizes.push([w, h]);
            __calls.seq.push('resize');
          } },
          browser: b
        };
    """)
    return ctx


def _run_script4(ctx, links, sources, rng_seed=7, volume=False,
                 chain_sites=None):
    """Eval macro terinjeksi — macro AUTO-RUN saat dimuat (standalone).
    Kembalikan (logs, gotos, clicks, moves, evals, seq, resizes)."""
    script = uiv_script4.apply_refer_links(
        _macro_script(), links=links, sources=sources,
        rng=random.Random(rng_seed), volume=volume,
        chain_sites=chain_sites)
    ctx.eval(script)
    def _arr(name):
        return json.loads(ctx.eval(f"JSON.stringify(__calls.{name})"))
    return (_arr("logs"), _arr("goto"), _arr("clicks"), _arr("moves"),
            _arr("evals"), _arr("seq"), _arr("resizes"))


class TestMacroBehaviorQuickJS(unittest.TestCase):
    def test_auto_run_saat_dimuat(self):
        """STANDALONE (koreksi ke-3): sekali eval, macro langsung
        jalan (resize + kunjungan) — tanpa pemanggilan dari luar,
        tanpa globalThis."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__src = 'https://www.google.com/';")
        logs, gotos, clicks, moves, _evals, seq, resizes = _run_script4(
            ctx, PROOF_LINKS, uiv_script4.DEFAULT_SOURCES)
        self.assertEqual(resizes, [[1000, 500]])
        self.assertEqual(seq[0], "resize")
        self.assertTrue(any("mulai (standalone)" in m for m in logs))
        self.assertTrue(any("selesai." in m for m in logs))
        # Rantai (5 Des 15:26): tiap kunjungan WAJIB 3-7 hop dari pool
        # rantai (bukan 1 sumber) -> goto >= 3, tapi TEPAT 1 klik final
        # (hop menambah goto, bukan klik). Google DIHAPUS TOTAL dari
        # hop rantai (Ron 8 Des 00:09) -> tidak ada goto google.
        self.assertGreaterEqual(len(gotos), 3)
        self.assertFalse(any("google." in g and "/search" in g
                             for g in gotos))
        self.assertEqual(len(clicks), 1)
        self.assertEqual(
            ctx.eval("typeof globalThis.__V3_SCRIPT4_RUN__"),
            "undefined")

    def test_daftar_kosong_skip_sopan(self):
        ctx = _quickjs_ctx_with_mocks()
        logs, gotos, clicks, _moves, _e, _s, _r = _run_script4(
            ctx, [], uiv_script4.DEFAULT_SOURCES)
        self.assertTrue(any("daftar link kosong, dilewati" in m
                            for m in logs))
        self.assertEqual(gotos, [])
        self.assertEqual(clicks, [])

    def test_kunjungan_rantai_tanpa_google_sampai_referer(self):
        """Ron 8 Des 00:09: Google dihapus total dari hop rantai —
        kunjungan tetap mendarat via situs hop terakhir (bukan
        Google) dan Referer yang diterima target = origin hop
        terakhir."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__src = 'https://www.google.com/';")
        logs, gotos, clicks, moves, _e, _s, _r = _run_script4(
            ctx, PROOF_LINKS, uiv_script4.DEFAULT_SOURCES)
        self.assertGreaterEqual(len(gotos), 3)
        self.assertFalse(any("google." in g and "/search" in g
                             for g in gotos))
        self.assertTrue(any("hop 1/" in m for m in logs))
        self.assertFalse(any("hop" in m and "Google" in m
                             for m in logs))
        land = [m for m in logs if "mendarat di target via" in m]
        self.assertTrue(land)
        self.assertNotIn("via Google", land[0])
        self.assertTrue(any(
            "Referer yang diterima target:" in m for m in logs))
        self.assertEqual(len(clicks), 1)
        # Klik mendarat di dalam link sisipan (300-500 x 180-230).
        self.assertTrue(290 <= clicks[0][0] <= 510)
        self.assertTrue(175 <= clicks[0][1] <= 235)
        # Kursor bergerak manusiawi sebelum klik (banyak langkah).
        self.assertGreater(len(moves), 20)

    def test_satu_load_konsumsi_semua_antrean(self):
        """STANDALONE: satu eval = kunjungi SEMUA link antrean
        (1-3), bukan satu link per panggilan seperti interleave."""
        links = [
            {"url": "https://httpbin.org/headers", "keyword": "httpbin",
             "dwell": 1, "source": "Google", "host": "httpbin.org"},
            {"url": "https://httpbin.org/headers", "keyword": "httpbin",
             "dwell": 1, "source": "Bing", "host": "httpbin.org"},
            {"url": "https://httpbin.org/headers", "keyword": "httpbin",
             "dwell": 1, "source": "DuckDuckGo", "host": "httpbin.org"},
        ]
        ctx = _quickjs_ctx_with_mocks()
        logs, gotos, clicks, _m, _e, _s, _r = _run_script4(
            ctx, links, uiv_script4.DEFAULT_SOURCES,
            rng_seed=11)
        # pick_links (seed 11) memilih 1-3 link; semuanya dikunjungi
        # dalam SATU load (tanpa pemanggilan tambahan). Rantai (5 Des
        # 15:26): tiap kunjungan 3-7 hop -> goto >= 3 per kunjungan
        # dan TEPAT 1 klik final — hop bertambah, klik tidak.
        self.assertGreaterEqual(len(clicks), 1)
        self.assertLessEqual(len(clicks), 3)
        self.assertGreaterEqual(len(gotos), 3 * len(clicks))
        hop1 = [m for m in logs if "hop 1/" in m]
        self.assertEqual(len(hop1), len(clicks))

    def test_fase_baca_sebelum_injeksi(self):
        """Naturalness: gerak mouse + scroll terjadi SEBELUM link
        disisipkan (eval injeksi) — bukan navigasi instan."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__src = 'https://www.google.com/';")
        _logs, _g, _c, moves, _e, seq, _r = _run_script4(
            ctx, PROOF_LINKS, uiv_script4.DEFAULT_SOURCES)
        self.assertIn("eval:inj", seq)
        idx_inj = seq.index("eval:inj")
        self.assertLess(seq.index("move"), idx_inj)
        self.assertLess(seq.index("wheel"), idx_inj)
        self.assertGreater(len(moves), 20)

    def test_link_sisipan_native_tanpa_posisi_mencolok(self):
        """Ron 8 Des 00:10: link sisipan bergaya native — warisi
        tipografi halaman (font:inherit), disisipkan ke alur
        konten utama (article/main), teks bahasa proxy (Inggris
        untuk locale default), BUKAN tombol fixed mencolok dan
        BUKAN teks Indonesia."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__src = 'https://www.google.com/';")
        _l, _g, _c, _m, evals, _s, _r = _run_script4(
            ctx, PROOF_LINKS, uiv_script4.DEFAULT_SOURCES)
        inj = next(e for e in evals
                   if "v3-refer-link" in e and "createElement" in e)
        self.assertIn("font:inherit", inj)
        self.assertIn("article p, main p", inj)
        self.assertNotIn("position:fixed", inj)
        self.assertNotIn("Kunjungi", inj)
        self.assertTrue(any(t in inj for t in
                            uiv_script4.LINK_TEXTS_EN))

    def test_resize_1000x500_saat_mulai(self):
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__src = 'https://www.google.com/';")
        _l, _g, _c, _m, _e, seq, resizes = _run_script4(
            ctx, PROOF_LINKS, uiv_script4.DEFAULT_SOURCES)
        self.assertEqual(resizes, [[1000, 500]])
        self.assertLess(seq.index("resize"), seq.index("goto"))

    def test_situs_website_rantai_pakai_deep_link(self):
        """Ronde rantai 5 Des 15:26: hop website memakai DEEP LINK
        dari pool rantai (bukan home page / Main_Page). Pool 1 situs
        -> rantai berhenti sesudah hop pertama (tidak ada host lain),
        kunjungan tetap selesai dengan 1 klik."""
        wiki_chain = [{"name": "Wikipedia", "host": "en.wikipedia.org",
                       "kind": "website", "check": "en.wikipedia.org",
                       "weight": 1,
                       "links": ["https://en.wikipedia.org/wiki/Internet",
                                 "https://en.wikipedia.org/wiki/Science",
                                 "https://en.wikipedia.org/wiki/History",
                                 "https://en.wikipedia.org/wiki/Geography",
                                 "https://en.wikipedia.org/wiki/Technology"]}]
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__src = 'https://en.wikipedia.org/';")
        logs, gotos, clicks, _m, _e, _s, _r = _run_script4(
            ctx, PROOF_LINKS, WIKI_SOURCES, chain_sites=wiki_chain)
        self.assertEqual(len(gotos), 1)
        self.assertIn(gotos[0], wiki_chain[0]["links"])
        self.assertTrue(any("mendarat di target via Wikipedia" in m
                            for m in logs))
        self.assertEqual(len(clicks), 1)

    def test_redirect_link_tetap_dianggap_mendarat(self):
        """Target redirect ke host lain (mis. shortlink asiafilm):
        kunjungan tetap dihitung mendarat + host akhir dicatat."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__targetAfterClick = "
                 "'https://redirect-target.example/x';")
        ctx.eval("__src = 'https://www.google.com/';")
        link = {"url": "https://asiafilm.org/4/abc123",
                "keyword": "asiafilm", "dwell": 1, "source": "Google",
                "host": "asiafilm.org"}
        logs, gotos, clicks, _m, _e, _s, _r = _run_script4(
            ctx, [link], uiv_script4.DEFAULT_SOURCES)
        land = [m for m in logs if "mendarat di target via" in m]
        self.assertTrue(land)
        self.assertNotIn("via Google", land[0])
        self.assertTrue(any("target redirect ke host lain" in m
                            for m in logs))
        self.assertEqual(len(clicks), 1)

    def test_sumber_gagal_tidak_fallback(self):
        """Semua hop gagal dimuat (location.href tidak pernah
        mengandung check) -> log GAGAL per hop + 'rantai GAGAL',
        TANPA klik, TANPA fallback diam-diam. Rantai mencoba 3-7
        hop (bukan 1 goto) sebelum menyerah."""
        ctx = _quickjs_ctx_with_mocks()
        # Mock: location.href tidak pernah mengandung check.
        ctx.eval("""
            const __origEval = uiv.evaluate;
            uiv.evaluate = (code) => {
              if (code === 'return location.href;')
                return 'https://consent.google.com/';
              return __origEval(code);
            };
        """)
        logs, gotos, clicks, _m, _e, _s, _r = _run_script4(
            ctx, PROOF_LINKS, uiv_script4.DEFAULT_SOURCES)
        self.assertTrue(any("rantai GAGAL" in m and "TANPA fallback" in m
                            for m in logs))
        self.assertTrue(any("GAGAL dimuat — dilewati" in m for m in logs))
        self.assertGreaterEqual(len(gotos), 3)
        self.assertLessEqual(len(gotos), 7)
        self.assertEqual(clicks, [])

    def test_pilih_sumber_berbobot(self):
        """A6 (ronde apply CPM): pilih-sumber macro BERBOBOT
        (Google ~44%, YouTube/Bing ~12%, sisanya ~4%) — bukan
        seragam lagi. 5000 undian atas pool berbobot: Google harus
        dominan, semua sumber tetap terpilih."""
        import quickjs
        script = _macro_script()
        self.assertIn("pickWeightedSource", script)
        m = re.search(
            r"const pickWeightedSource = \(\) => \{.*?\n  \};",
            script, re.DOTALL)
        self.assertIsNotNone(m, "pickWeightedSource tidak ditemukan")
        ctx = quickjs.Context()
        ctx.eval("""
            const __V3_REFER_SOURCES = [
              {name: "Google", weight: 4.5},
              {name: "Bing", weight: 1.25},
              {name: "DuckDuckGo", weight: 0.45},
              {name: "Yahoo", weight: 0.45},
              {name: "YouTube", weight: 1.25}];
            const __count = {};
        """)
        ctx.eval(m.group(0))
        ctx.eval("""
            for (let i = 0; i < 5000; i++) {
              const s = pickWeightedSource();
              __count[s.name] = (__count[s.name] || 0) + 1;
            }
        """)
        counts = json.loads(ctx.eval("JSON.stringify(__count)"))
        self.assertEqual(set(counts), {"Google", "Bing", "DuckDuckGo",
                                       "Yahoo", "YouTube"})
        # Subset 5 sumber: total bobot 7,9 -> Google 4,5/7,9 = 57%
        # (~2850 dari 5000, ±3 sigma ~ ±105); YouTube/Bing 15,8%
        # (~790); DuckDuckGo/Yahoo 5,7% (~285). (Pool penuh 10
        # sumber: Google 44% — lihat test bobot Python.)
        self.assertGreater(counts["Google"], 2600)
        self.assertLess(counts["Google"], 3100)
        for name in ("YouTube", "Bing"):
            self.assertGreater(counts[name], 650)
            self.assertLess(counts[name], 950)
        for name in ("DuckDuckGo", "Yahoo"):
            self.assertGreater(counts[name], 200)
            self.assertLess(counts[name], 380)

    def test_pilih_sumber_tanpa_bobot_jadi_seragam(self):
        """Sumber tanpa field weight -> bobot 1 (fallback aman)."""
        import quickjs
        script = _macro_script()
        m = re.search(
            r"const pickWeightedSource = \(\) => \{.*?\n  \};",
            script, re.DOTALL)
        ctx = quickjs.Context()
        ctx.eval("""
            const __V3_REFER_SOURCES = [{name: "A"}, {name: "B"}];
            const __count = {};
        """)
        ctx.eval(m.group(0))
        ctx.eval("""
            for (let i = 0; i < 2000; i++) {
              const s = pickWeightedSource();
              __count[s.name] = (__count[s.name] || 0) + 1;
            }
        """)
        counts = json.loads(ctx.eval("JSON.stringify(__count)"))
        for _name, n in counts.items():
            self.assertGreater(n, 800)
            self.assertLess(n, 1200)


class TestScanCTATwoTier(unittest.TestCase):
    """A3 (ronde apply CPM): scan CTA DUA TINGKAT — kata niat kuat
    dulu, generik belakangan; BAD baru menolak kontrol carousel.
    IIFE scan diekstrak dari macro dan dijalankan di QuickJS dengan
    dokumen palsu (elemen-elemen CTA)."""

    def _scan_code(self):
        import quickjs
        script = _macro_script()
        m = re.search(
            r'uiv\.evaluate\("(return \(function\(\)\{/\*v3-cta-scan\*/'
            r'.*?\}\)\(\);)"\)',
            script, re.DOTALL)
        self.assertIsNotNone(m, "IIFE scan CTA tidak ditemukan")
        return json.loads('"' + m.group(1) + '"')

    def _ctx_with_els(self, texts):
        import quickjs
        ctx = quickjs.Context()
        items = ",\n".join(
            "__mk('BUTTON', %s, 0, %d)" % (json.dumps(t), i * 50)
            for i, t in enumerate(texts))
        ctx.eval("""
            const __mk = (tag, text, x, y) => ({
              tagName: tag, innerText: text,
              getAttribute: (a) => null,
              getBoundingClientRect: () => (
                {width: 100, height: 40, left: x, top: y})
            });
            const document = {
              querySelectorAll: (sel) => [%s]
            };
            const getComputedStyle = (el) => (
              {display: 'block', visibility: 'visible'});
        """ % items)
        return ctx

    def test_niat_kuat_menang_atas_generik_dom_duluan(self):
        """DOM: [Continue (generik), SIGN UP NOW (kuat)] — yang
        dipilih harus SIGN UP NOW, bukan yang duluan di DOM."""
        ctx = self._ctx_with_els(["Continue", "SIGN UP NOW"])
        out = json.loads(ctx.eval(
            "(function(){ " + self._scan_code() + " })()"))
        self.assertEqual(out["found"]["text"], "SIGN UP NOW")
        self.assertEqual(out["tier"], "kuat")

    def test_kontrol_carousel_ditolak(self):
        """DOM: [Next slide, Previous slide, Continue] — dua
        pertama BAD ('slide'), yang dipilih Continue (generik)."""
        ctx = self._ctx_with_els(
            ["Next slide", "Previous slide", "Continue"])
        out = json.loads(ctx.eval(
            "(function(){ " + self._scan_code() + " })()"))
        self.assertEqual(out["found"]["text"], "Continue")
        self.assertEqual(out["tier"], "generik")
        self.assertEqual(out["total"], 3)

    def test_hanya_carousel_tidak_ada_pilihan(self):
        """DOM hanya kontrol carousel -> found null (jangan paksa
        klik kontrol yang bukan penawaran)."""
        ctx = self._ctx_with_els(["Next slide", "Previous slide"])
        out = json.loads(ctx.eval(
            "(function(){ " + self._scan_code() + " })()"))
        self.assertIsNone(out["found"])
        self.assertEqual(out["tier"], "")


class TestLandingVariantsAndVolumeAnchor(unittest.TestCase):
    def test_landing_website_bukan_selalu_front_page(self):
        """A6 + ronde rantai 5 Des 15:26: hop website memakai deep
        link dari pool rantai (bukan selalu satu halaman) — dengan
        pool 5 deep link Wikipedia, lebih dari 1 link terpakai
        lintas seed (variasi halaman mendarat)."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__src = 'https://en.wikipedia.org/';")
        wiki_chain = [{"name": "Wikipedia", "host": "en.wikipedia.org",
                       "kind": "website", "check": "en.wikipedia.org",
                       "weight": 1,
                       "links": ["https://en.wikipedia.org/wiki/Internet",
                                 "https://en.wikipedia.org/wiki/Science",
                                 "https://en.wikipedia.org/wiki/History",
                                 "https://en.wikipedia.org/wiki/Geography",
                                 "https://en.wikipedia.org/wiki/Technology"]}]
        gotos = set()
        for seed in range(10):
            _l, g, _c, _m, _e, _s, _r = _run_script4(
                ctx, PROOF_LINKS, uiv_script4.DEFAULT_SOURCES,
                rng_seed=seed, chain_sites=wiki_chain)
            gotos |= set(g)
        self.assertTrue(gotos <= set(wiki_chain[0]["links"]))
        self.assertGreater(len(gotos), 1)

    def test_jangkar_volume_diganti_apply(self):
        """A7: apply_refer_links mengganti __V3_S4_VOLUME sesuai
        mode (volume=True -> true; normal -> false)."""
        out_v = uiv_script4.apply_refer_links(
            _macro_script(), links=PROOF_LINKS,
            sources=uiv_script4.DEFAULT_SOURCES,
            rng=random.Random(7), volume=True)
        self.assertIn("const __V3_S4_VOLUME = true;", out_v)
        out_n = uiv_script4.apply_refer_links(
            _macro_script(), links=PROOF_LINKS,
            sources=uiv_script4.DEFAULT_SOURCES,
            rng=random.Random(7), volume=False)
        self.assertIn("const __V3_S4_VOLUME = false;", out_n)
        # Jeda antar-kunjungan volume ada di macro.
        self.assertIn("pause(120000, 360000)", _macro_script())


class TestLandingPoll(unittest.TestCase):
    """POLL location.href sesudah klik (fix ronde landing 5 Des
    10:17 — bukti live iter-4: klik TEPAT di anchor tapi href masih
    di halaman sumber 3-5 dtk sesudah klik; macro lama hanya membaca
    href SEKALI lalu menyerah sesudah 2 percobaan). Poll max 25x
    (~20-30 dtk), retry tetap 2x."""

    # Pool rantai 1 situs (Bing) supaya hop terakhir PASTI Bing —
    # mock poll di bawah mengasumsikan finalSrc.host == bing.com.
    # (Google dihapus dari rantai 8 Des 00:09.)
    BING_CHAIN = [
        {"name": "Bing", "host": "bing.com", "kind": "search",
         "check": "bing.com/search", "weight": 1,
         "links": ["https://www.bing.com/search?q=best+car+insurance",
                   "https://www.bing.com/search?q=best+life+insurance",
                   "https://www.bing.com/search?q=mortgage+rates",
                   "https://www.bing.com/search?q=personal+injury+lawyer",
                   "https://www.bing.com/search?q=best+credit+cards"]},
    ]

    def test_macro_memakai_poll_bukan_baca_tunggal(self):
        script = _macro_script()
        self.assertIn("pollHrefAfterClick", script)
        self.assertIn("now = pollHrefAfterClick(finalSrc.host);", script)
        self.assertNotIn(
            "pause(3000, 5000);\n      now = uiv.evaluate("
            "\"return location.href;\");", script)

    def test_poll_cepat_saat_url_langsung_berubah(self):
        """Jalur cepat: klik langsung mengubah href (mock default) —
        mendarat, 1 klik, tanpa baris log poll."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__src = 'https://www.google.com/';")
        logs, _g, clicks, _m, _e, _s, _r = _run_script4(
            ctx, PROOF_LINKS, uiv_script4.DEFAULT_SOURCES)
        land = [m for m in logs if "mendarat di target via" in m]
        self.assertTrue(land)
        self.assertNotIn("via Google", land[0])
        self.assertEqual(len(clicks), 1)
        self.assertFalse(any("sesudah poll" in m for m in logs))

    def test_poll_menunggu_navigasi_lambat(self):
        """Navigasi lambat commit: 8 baca href sesudah klik masih di
        sumber, baca ke-9 baru target — poll menunggu, tetap 1 klik
        (tanpa retry), mendarat + baris log poll tercatat. Ronde
        apply CPM: poll butuh 2 baca STABIL tambahan sesudah href
        berubah (fix anomali shortlink 12:56) -> "~11 dtk", bukan
        "~9 dtk"."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__src = 'https://www.google.com/';")
        ctx.eval("""
            let __readsAfterClick = 0;
            const __origEval = uiv.evaluate;
            uiv.evaluate = (code) => {
              if (code === 'return location.href;'
                  && __calls.clicks.length > 0) {
                __readsAfterClick++;
                if (__readsAfterClick <= 8)
                  return 'https://www.bing.com/search?q=httpbin';
                return 'https://httpbin.org/headers';
              }
              return __origEval(code);
            };
        """)
        logs, _g, clicks, _m, _e, _s, _r = _run_script4(
            ctx, PROOF_LINKS, uiv_script4.DEFAULT_SOURCES,
            chain_sites=self.BING_CHAIN)
        self.assertTrue(any("mendarat di target via Bing" in m
                            for m in logs))
        self.assertEqual(len(clicks), 1)
        self.assertTrue(any(
            "mendarat terdeteksi sesudah poll ~11 dtk" in m for m in logs))
        self.assertFalse(any("tidak mendarat" in m for m in logs))

    def test_poll_timeout_retry_tetap_2x(self):
        """URL tidak pernah berubah: poll jalan penuh 25x per
        percobaan, retry tetap 2x, lalu menyerah tanpa impresi."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__src = 'https://www.google.com/';")
        # __hrefReads dihitung di dalam override (bukan __calls.evals:
        # baca yang di-short-circuit override tidak masuk daftar itu).
        ctx.eval("""
            let __hrefReads = 0;
            const __origEval = uiv.evaluate;
            uiv.evaluate = (code) => {
              if (code === 'return location.href;') {
                __hrefReads++;
                if (__calls.clicks.length > 0)
                  return 'https://www.bing.com/search?q=httpbin';
              }
              return __origEval(code);
            };
        """)
        logs, _g, clicks, _m, evals, _s, _r = _run_script4(
            ctx, PROOF_LINKS, uiv_script4.DEFAULT_SOURCES,
            chain_sites=self.BING_CHAIN)
        self.assertEqual(len(clicks), 2)
        self.assertFalse(any("mendarat di target via" in m for m in logs))
        self.assertTrue(any("percobaan 1/2" in m for m in logs))
        self.assertTrue(any("percobaan 2/2" in m for m in logs))
        self.assertTrue(any("Lanjut ke link berikut" in m for m in logs))
        # Poll penuh: 25 baca/percobaan x 2 + ~2 baca stabilisasi
        # sumber di awal = >= 50 baca location.href.
        reads = int(ctx.eval("__hrefReads"))
        self.assertGreaterEqual(reads, 50)

    def test_konfirmasi_susulan_gagal_tetap_mendarat(self):
        """Ronde rantai 5 Des 16:00 (bukti live test-chain): poll
        sudah membuktikan mendarat, tapi evaluate konfirmasi susulan
        melempar 'Execution context was destroyed' karena redirect
        berantai masih jalan — kunjungan TETAP dicatat mendarat,
        run tidak mati."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("__src = 'https://www.google.com/';")
        ctx.eval("""
            let __readsAfterClick = 0;
            const __origEval = uiv.evaluate;
            uiv.evaluate = (code) => {
              if (code === 'return location.href;'
                  && __calls.clicks.length > 0) {
                __readsAfterClick++;
                if (__readsAfterClick === 4)
                  throw new Error('Execution context was destroyed, most likely because of a navigation');
              }
              return __origEval(code);
            };
        """)
        logs, _g, clicks, _m, _e, _s, _r = _run_script4(
            ctx, PROOF_LINKS, uiv_script4.DEFAULT_SOURCES,
            chain_sites=self.BING_CHAIN)
        self.assertTrue(any("mendarat di target via Bing" in m
                            for m in logs))
        self.assertTrue(any("konfirmasi susulan gagal" in m
                            for m in logs))
        self.assertEqual(len(clicks), 1)


class TestRantaiReferrer(unittest.TestCase):
    """RANTAI multi-hop (ronde rantai 5 Des 15:26 — SPESIFIKASI RON:
    WAJIB 3-7 hop/kunjungan, deep link terverifikasi, dwell 3-10
    dtk/hop, link tidak diulang dalam satu sesi, recent antar sesi
    dihindari). Klik final terjadi di halaman hop TERAKHIR — Referer
    yang dilihat target = origin hop terakhir, BUKAN hop pertama.
    Tanpa spoof header: semua hop navigasi ASLI (goto)."""

    # Pool rantai mini untuk tes perilaku (2 situs x 5 deep link —
    # memenuhi aturan >= 5 link/situs; pool kecil membuat pengulangan
    # lintas-kunjungan dalam satu sesi volume TERJADI dan fallback
    # "pakai ulang" teruji).
    CHAIN_POOL = [
        {"name": "Wikipedia", "host": "en.wikipedia.org",
         "kind": "website", "check": "en.wikipedia.org", "weight": 1,
         "links": ["https://en.wikipedia.org/wiki/Internet",
                   "https://en.wikipedia.org/wiki/Science",
                   "https://en.wikipedia.org/wiki/History",
                   "https://en.wikipedia.org/wiki/Geography",
                   "https://en.wikipedia.org/wiki/Technology"]},
        {"name": "GitHub", "host": "github.com",
         "kind": "website", "check": "github.com", "weight": 1,
         "links": ["https://github.com/trending",
                   "https://github.com/explore",
                   "https://github.com/topics/python",
                   "https://github.com/topics/javascript",
                   "https://github.com/topics/machine-learning"]},
    ]

    def _chain_link(self):
        return {"url": "https://httpbin.org/headers",
                "keyword": "httpbin", "dwell": 1, "source": "Wikipedia",
                "host": "httpbin.org"}

    def _roll_code(self):
        script = _macro_script()
        m = re.search(
            r"const rollChainDepth = \(\) => \{.*?\n  \};",
            script, re.DOTALL)
        self.assertIsNotNone(m, "rollChainDepth tidak ditemukan")
        return m.group(0)

    def _parse_chain(self, chain_log):
        """'Wikipedia(url) -> GitHub(url) -> target' -> [(nama, url)]."""
        body = chain_log.split("rantai kunjungan: ")[1] \
            .split(" -> target")[0]
        out = []
        for part in body.split(" -> "):
            m = re.match(r"^(.+)\((https?://[^)]+)\)$", part)
            self.assertIsNotNone(m, f"bagian rantai tak terurai: {part}")
            out.append((m.group(1), m.group(2)))
        return out

    def _ctx_referer_dari_klik(self):
        """Mock: echo Referer = origin halaman SAAT klik terjadi
        (seperti httpbin: header dikirim bersama navigasi)."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("""
            let __refererAtClick = '';
            const __origClick = b.click;
            b.click = (x, y) => {
              __refererAtClick = __href.split('/').slice(0, 3).join('/') + '/';
              __origClick(x, y);
            };
            const __origEval = uiv.evaluate;
            uiv.evaluate = (code) => {
              if (code.indexOf('innerText.slice') >= 0)
                return JSON.stringify({headers: {Referer: __refererAtClick}});
              return __origEval(code);
            };
        """)
        return ctx

    def test_distribusi_kedalaman_rantai(self):
        """Distribusi rollChainDepth (5000 undian): SERAGAM 3-7
        (masing-masing ~20%, ±3% = ~5 sigma; mode hook DAN volume
        sama — tidak ada lagi 0-hop)."""
        import quickjs
        code = self._roll_code()
        ctx = quickjs.Context()
        ctx.eval(code)
        ctx.eval("const __count = {};")
        ctx.eval("for (let i = 0; i < 5000; i++) {"
                 " const d = rollChainDepth();"
                 " __count[d] = (__count[d] || 0) + 1; }")
        counts = json.loads(ctx.eval("JSON.stringify(__count)"))
        self.assertEqual(set(int(k) for k in counts), {3, 4, 5, 6, 7})
        for d in (3, 4, 5, 6, 7):
            frac = counts[str(d)] / 5000.0
            self.assertGreaterEqual(frac, 0.17, f"d={d}")
            self.assertLessEqual(frac, 0.23, f"d={d}")

    def test_rantai_terjadi_dan_referer_hop_terakhir(self):
        """Hook, pool rantai 2 situs, hop pertama paksa Wikipedia:
        SETIAP kunjungan berantai 3-7 hop (tidak ada 0-hop), hop
        pertama = Wikipedia (deep link pool), TIDAK ADA link yang
        diulang dalam satu rantai, klik final di hop terakhir dan
        Referer echo = origin hop terakhir itu (bukan hop pertama).
        Rantai dicatat di log dengan situs + link tiap hop."""
        akhir_github = 0
        akhir_wikipedia = 0
        pool_urls = {u for s in self.CHAIN_POOL for u in s["links"]}
        for seed in range(12):
            ctx = self._ctx_referer_dari_klik()
            logs, gotos, clicks, _m, _e, _s, _r = _run_script4(
                ctx, [self._chain_link()], uiv_script4.DEFAULT_SOURCES,
                rng_seed=seed, chain_sites=self.CHAIN_POOL)
            self.assertEqual(len(clicks), 1)
            self.assertIn(gotos[0], self.CHAIN_POOL[0]["links"])
            chain_logs = [m for m in logs
                          if m.startswith("Script 4: rantai kunjungan:")]
            self.assertEqual(len(chain_logs), 1)
            chain = self._parse_chain(chain_logs[0])
            # 3-7 hop, tanpa ulang link dalam satu rantai.
            self.assertGreaterEqual(len(chain), 3)
            self.assertLessEqual(len(chain), 7)
            urls = [u for _n, u in chain]
            self.assertEqual(len(urls), len(set(urls)))
            self.assertTrue(all(u in pool_urls for u in urls))
            # Hop pertama = Wikipedia (paksa), hop berselang-seling
            # (host beda dari hop sebelumnya).
            self.assertEqual(chain[0][0], "Wikipedia")
            for i in range(1, len(chain)):
                self.assertNotEqual(chain[i][0], chain[i - 1][0])
            # "mendarat di target via" menyebut nama hop yang sama,
            # berurutan.
            names = " -> ".join(n for n, _u in chain)
            self.assertTrue(any(
                f"mendarat di target via {names}" in m for m in logs))
            # Referer echo = origin hop TERAKHIR.
            last_name, last_url = chain[-1]
            last_origin = last_url.split("/")[0] + "//" \
                + last_url.split("/")[2] + "/"
            self.assertTrue(any(
                "Referer yang diterima target: " + last_origin in m
                for m in logs),
                f"seed {seed}: Referer bukan origin hop terakhir "
                f"{last_origin}")
            if last_name == "GitHub":
                akhir_github += 1
            else:
                akhir_wikipedia += 1
        # Rantai berselang-seling 3-7 hop: hop terakhir GitHub bila
        # kedalaman genap (4/6, ~40%) — 12 kunjungan praktis pasti
        # ada keduanya.
        self.assertGreaterEqual(akhir_github, 1)
        self.assertGreaterEqual(akhir_wikipedia, 1)

    def test_rantai_volume_multi_hop(self):
        """Volume (jam palsu Date.now supaya dwell tidak makan waktu
        nyata): 15 kunjungan, pool rantai 2 situs x 5 link — SETIAP
        kunjungan berantai 3-7 hop, tanpa ulang link DALAM satu
        rantai, klik final tetap 1 per kunjungan. Pool mini (10 link)
        vs ~75 hop/sesi -> pengulangan LINTAS kunjungan TERJADI dan
        fallback 'pakai ulang link lama' TERCATAT (itu by-design di
        pool kecil; pool produksi 81 link)."""
        ctx = self._ctx_referer_dari_klik()
        ctx.eval("""
            let __fakeNow = 0;
            Date.now = () => { __fakeNow += 10000; return __fakeNow; };
        """)
        logs, gotos, clicks, _m, _e, _s, _r = _run_script4(
            ctx, [self._chain_link()], uiv_script4.DEFAULT_SOURCES,
            rng_seed=7, volume=15, chain_sites=self.CHAIN_POOL)
        self.assertEqual(len(clicks), 15)
        chain_logs = [m for m in logs
                      if m.startswith("Script 4: rantai kunjungan:")]
        self.assertEqual(len(chain_logs), 15)
        for cl in chain_logs:
            chain = self._parse_chain(cl)
            self.assertGreaterEqual(len(chain), 3)
            self.assertLessEqual(len(chain), 7)
            urls = [u for _n, u in chain]
            self.assertEqual(len(urls), len(set(urls)))
        self.assertTrue(any("github.com" in g for g in gotos))
        self.assertTrue(any("pakai ulang link lama" in m for m in logs))

    def test_hop_gagal_kunjungan_lanjut(self):
        """Hop gagal dimuat (goto GitHub tidak pernah mengubah href
        — simulasi halaman gagal) -> log 'hop GitHub GAGAL dimuat —
        dilewati', kunjungan TETAP selesai (klik final di halaman
        terakhir yang berhasil mendarat — di sini rantai tinggal 1
        hop Wikipedia, degradasi yang dicatat, bukan disembunyikan),
        rantai tidak pernah berisi GitHub."""
        gagal = 0
        for seed in range(12):
            ctx = self._ctx_referer_dari_klik()
            ctx.eval("""
                const __origGoto = uiv.goto;
                uiv.goto = (url) => {
                  __calls.goto.push(url);
                  __calls.seq.push('goto');
                  if (url.indexOf('github.com') < 0) __href = url;
                };
            """)
            logs, gotos, clicks, _m, _e, _s, _r = _run_script4(
                ctx, [self._chain_link()], uiv_script4.DEFAULT_SOURCES,
                rng_seed=seed, chain_sites=self.CHAIN_POOL)
            self.assertEqual(len(clicks), 1)
            self.assertTrue(any("Script 4: selesai." in m for m in logs))
            chain_logs = [m for m in logs
                          if m.startswith("Script 4: rantai kunjungan:")]
            self.assertEqual(len(chain_logs), 1)
            chain = self._parse_chain(chain_logs[0])
            self.assertEqual(len(chain), 1)
            self.assertEqual(chain[0][0], "Wikipedia")
            if any("hop GitHub GAGAL dimuat — dilewati" in m
                   for m in logs):
                gagal += 1
        self.assertGreaterEqual(gagal, 1)

    def test_pool_tanpa_home_page_dan_minimal_lima_link(self):
        """Pool rantai produksi (referrer-chain-sites.json, Ron 8
        Des 00:09+00:10): >=20 situs campuran TANPA Google, tiap
        situs 6-10 deep link evergreen terverifikasi, TIDAK ADA
        home page telanjang (path '/' tanpa query), semua https +
        host cocok, pangsa bobot search engine <=25%."""
        from urllib.parse import urlparse
        sites = uiv_script4.load_chain_sites()
        self.assertGreaterEqual(len(sites), 20)
        self.assertNotIn("Google", [s["name"] for s in sites])
        total = 0
        for s in sites:
            self.assertGreaterEqual(len(s["links"]), 6,
                                    f"{s['name']} < 6 link")
            self.assertLessEqual(len(s["links"]), 10,
                                 f"{s['name']} > 10 link")
            for u in s["links"]:
                p = urlparse(u)
                self.assertEqual(p.scheme, "https")
                self.assertFalse(p.path in ("", "/") and not p.query,
                                 f"home page di pool: {u}")
                self.assertTrue(
                    p.netloc == s["host"]
                    or p.netloc.endswith("." + s["host"]),
                    f"host link {u} tidak cocok {s['host']}")
            total += len(s["links"])
        self.assertGreaterEqual(total, 120)
        search_w = sum(s["weight"] for s in sites
                       if s["name"] in ("Bing", "DuckDuckGo", "Yahoo"))
        total_w = sum(s["weight"] for s in sites)
        self.assertLessEqual(search_w / total_w, 0.25)

    def test_pool_macro_sama_dengan_json(self):
        """Pool yang disuntik apply_refer_links == pool dari JSON
        (tidak ada drift): bandingkan SET URL per situs. Fallback
        macro (defaultChainSites) juga memfilter home page."""
        macro = _macro_script()
        out = uiv_script4.apply_refer_links(
            macro,
            links=[{"url": "https://httpbin.org/headers",
                    "keyword": "x", "dwell": 1,
                    "host": "httpbin.org"}],
            sources=uiv_script4.DEFAULT_SOURCES)
        m = re.search(r"const __V3_CHAIN_SITES = (\[.*?\]); //",
                      out, re.DOTALL)
        self.assertIsNotNone(m, "jangkar rantai tidak tersuntik")
        injected = json.loads(m.group(1))
        expected = uiv_script4.load_chain_sites()
        self.assertEqual(
            {s["name"]: set(s["links"]) for s in injected},
            {s["name"]: set(s["links"]) for s in expected})
        # Fallback macro memfilter home page (path '/' dibuang).
        self.assertIn("!== '/'", macro)
        self.assertIn("defaultChainSites", macro)

    def test_tanpa_ulang_dalam_sesi(self):
        """Pemilih hop (dievaluasi langsung dari macro): 5 kunjungan
        x 6 undian atas pool 10 link — TANPA ulang DALAM satu
        kunjungan (visitUsed); undian sesudah pool sesi habis memakai
        ulang link dari kunjungan SEBELUMNYA (dicatat 'pakai ulang
        link lama'), bukan dari kunjungan yang sama. Link yang ada di
        __V3_CHAIN_RECENT dihindari selama masih ada link segar."""
        import quickjs
        script = _macro_script()
        start = script.index("const pickChainLink")
        end = script.index("const waitForLanding")
        code = script[start:end]
        ctx = quickjs.Context()
        ctx.eval("""
            const __logs = [];
            const uiv = { log: (m, c) => { __logs.push(String(m)); } };
            const __V3_CHAIN_RECENT = [
              "https://en.wikipedia.org/wiki/Internet",
              "https://github.com/trending"];
            const __chainUsed = new Set();
        """)
        ctx.eval("const __V3_CHAIN_SITES = %s;"
                 % json.dumps(self.CHAIN_POOL))
        ctx.eval(code)
        # 5 kunjungan x 6 undian, host berselang-seling (host terakhir
        # kunjungan sebelumnya = host awal kunjungan berikut).
        ctx.eval("""
            const __drawn = [];
            let __host = '';
            for (let v = 0; v < 5; v++) {
              const __visitUsed = new Set();
              const __visit = [];
              for (let i = 0; i < 6; i++) {
                const h = pickChainHop(__host, 'kw', null, __visitUsed);
                __visit.push(h ? h.url : null);
                if (h) { __chainUsed.add(h.url);
                         __visitUsed.add(h.url);
                         __host = h.site.host; }
              }
              __drawn.push(__visit);
            }
        """)
        drawn = json.loads(ctx.eval("JSON.stringify(__drawn)"))
        self.assertEqual(len(drawn), 5)
        flat = [u for visit in drawn for u in visit]
        self.assertTrue(all(u is not None for u in flat))
        # Tanpa ulang DALAM satu kunjungan.
        for visit in drawn:
            self.assertEqual(len(visit), len(set(visit)))
        # 8 undian pertama: tanpa 2 link recent (8 link segar habis
        # di undian ke-8).
        self.assertNotIn("https://en.wikipedia.org/wiki/Internet",
                         flat[:8])
        self.assertNotIn("https://github.com/trending", flat[:8])
        # Pool sesi habis -> pakai ulang link kunjungan sebelumnya
        # (dicatat); TIDAK PERNAH pakai ulang dalam kunjungan sama.
        logs = json.loads(ctx.eval("JSON.stringify(__logs)"))
        self.assertTrue(any("pakai ulang link lama" in m for m in logs))
        self.assertFalse(any("dalam kunjungan yang sama" in m
                             for m in logs))

    def test_dwell_per_hop_tiga_sampai_sepuluh_detik(self):
        """Dwell per hop = 3-10 dtk (spesifikasi Ron 5 Des 15:26):
        readHopPage berisi pause(3000, 10000); dwell transit lama
        pause(8000, 30000) SUDAH HILANG dari macro, begitu juga
        helper lama readTransitPage / readSourcePage."""
        script = _macro_script()
        m = re.search(r"const readHopPage = \(\) => \{.*?\n  \};",
                      script, re.DOTALL)
        self.assertIsNotNone(m, "readHopPage tidak ditemukan")
        self.assertIn("pause(3000, 10000)", m.group(0))
        self.assertNotIn("pause(8000, 30000)", script)
        self.assertNotIn("readTransitPage", script)
        self.assertNotIn("readSourcePage", script)

    def test_recent_dihindari_antar_sesi(self):
        """scan_recent_chain_links: baca baris 'rantai kunjungan:'
        dari log S4 terakhir -> URL hop terbaru dulu, dedup, cap.
        Baris format lama (tanpa URL) tidak menyumbang."""
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "iter-001.log").write_text(
                "x\nScript 4: rantai kunjungan: Google"
                "(https://www.google.com/search?q=a) -> Wikipedia"
                "(https://en.wikipedia.org/wiki/Internet) -> target\n"
                "Script 4: rantai kunjungan: GitHub"
                "(https://github.com/trending) -> target\n",
                encoding="utf-8")
            (d / "iter-002.log").write_text(
                "Script 4: rantai kunjungan: Google"
                "(https://www.google.com/search?q=b) -> Wikipedia"
                "(https://en.wikipedia.org/wiki/Science) -> target\n"
                "Script 4: rantai kunjungan: Google"
                "(https://www.google.com/search?q=a) -> target\n",
                encoding="utf-8")
            # iter-002 lebih baru (mtime) -> didahulukan; dalam satu
            # file, baris TERAKHIR paling baru.
            os.utime(d / "iter-001.log", (1000000, 1000000))
            os.utime(d / "iter-002.log", (2000000, 2000000))
            recent = uiv_script4.scan_recent_chain_links(log_dirs=[d])
            self.assertEqual(
                recent[0], "https://www.google.com/search?q=a")
            self.assertIn("https://www.google.com/search?q=b", recent)
            self.assertIn("https://en.wikipedia.org/wiki/Science",
                          recent)
            self.assertIn("https://github.com/trending", recent)
            # URL yang muncul 2x (q=a) hanya sekali.
            self.assertEqual(
                recent.count("https://www.google.com/search?q=a"), 1)
            self.assertLessEqual(len(recent), 200)
            # Direktori hilang -> [] (tidak crash).
            self.assertEqual(
                uiv_script4.scan_recent_chain_links(
                    log_dirs=[Path(td) / "tidak-ada"]), [])

    def test_counter_mengenal_format_rantai_baru(self):
        """parse_session_log: baris awal kunjungan format baru
        ('rantai: N hop untuk <url>') dihitung attempts + per_link;
        format lama ('sumber terpilih:') tetap diterima."""
        new_log = (
            "Script 4: rantai: 5 hop untuk https://asiafilm.org/4/a1\n"
            "Script 4: mendarat di target via Google -> Wikipedia — "
            "https://asiafilm.org/4/a1\n"
            "Script 4: klik CTA di destinasi: SIGN UP NOW\n"
            "Script 4: rantai: 3 hop untuk https://asiafilm.org/4/a2\n")
        m = uiv_script4.parse_session_log(new_log)
        self.assertEqual(m["attempts"], 2)
        self.assertEqual(m["impressions"], 1)
        self.assertEqual(m["clicks"], 1)
        self.assertEqual(m["per_link"],
                         {"https://asiafilm.org/4/a1": 1})
        self.assertEqual(m["per_link_clicks"],
                         {"https://asiafilm.org/4/a1": 1})


class TestGoogleDihapusDariRantai(unittest.TestCase):
    """Ron 8 Des 00:09: Google DIHAPUS TOTAL dari hop rantai
    (menggantikan mitigasi bobot hop-1 §26). Latar: hop Google
    captcha 11/12 di IP US segar (7 Des) — rantai yang mendarat
    selalu tanpa Google. Referrer mode direct (header saja)
    tidak berubah."""

    def test_google_nol_di_semua_hop(self):
        """Distribusi pickChainHop (QuickJS, kode macro ASLI, pool
        produksi): 5000 undian hop-1 dan hop-2+ -> Google 0%;
        tidak ada situs kelaparan (masing-masing >= 1%)."""
        import quickjs
        script = _macro_script()
        start = script.index("const pickChainLink")
        end = script.index("const waitForLanding")
        code = script[start:end]
        ctx = quickjs.Context()
        ctx.eval("""
            const __logs = [];
            const uiv = { log: (m, c) => { __logs.push(String(m)); } };
            const __V3_CHAIN_RECENT = [];
            const __chainUsed = new Set();
        """)
        pool = uiv_script4.load_chain_sites()
        ctx.eval("const __V3_CHAIN_SITES = %s;"
                 % json.dumps(pool))
        ctx.eval(code)
        ctx.eval("""
            const __c1 = {};
            const __c2 = {};
            for (let i = 0; i < 5000; i++) {
              const h1 = pickChainHop('', 'kw', null, new Set(), true);
              if (h1) __c1[h1.site.name] = (__c1[h1.site.name] || 0) + 1;
              const h2 = pickChainHop('', 'kw', null, new Set(), false);
              if (h2) __c2[h2.site.name] = (__c2[h2.site.name] || 0) + 1;
            }
        """)
        c1 = json.loads(ctx.eval("JSON.stringify(__c1)"))
        c2 = json.loads(ctx.eval("JSON.stringify(__c2)"))
        self.assertEqual(c1.get("Google", 0), 0)
        self.assertEqual(c2.get("Google", 0), 0)
        for name in [s["name"] for s in pool]:
            self.assertGreaterEqual(
                c1.get(name, 0) / 5000.0, 0.01,
                f"hop-1 {name} kelaparan")

    def test_pool_dan_suntikan_tanpa_google(self):
        """load_chain_sites + _default_chain_sites + suntikan
        apply_refer_links: tidak ada Google; weight_hop1 ==
        weight untuk semua situs; _valid_chain_site menolak
        entri Google."""
        sites = uiv_script4.load_chain_sites()
        self.assertNotIn("Google", [s["name"] for s in sites])
        for s in sites:
            self.assertEqual(s["weight_hop1"], s["weight"],
                             f"{s['name']} weight_hop1 != weight")
        defaults = uiv_script4._default_chain_sites()
        self.assertNotIn("Google", [s["name"] for s in defaults])
        g = {"name": "Google", "host": "google.com",
             "check": "google.com/search", "weight": 4.5,
             "links": [f"https://www.google.com/search?q={i}"
                       for i in range(6)]}
        self.assertIsNone(uiv_script4._valid_chain_site(g))
        macro = _macro_script()
        out = uiv_script4.apply_refer_links(
            macro,
            links=[{"url": "https://httpbin.org/headers",
                    "keyword": "x", "dwell": 1,
                    "host": "httpbin.org"}],
            sources=uiv_script4.DEFAULT_SOURCES)
        m = re.search(r"const __V3_CHAIN_SITES = (\[.*?\]); //",
                      out, re.DOTALL)
        self.assertIsNotNone(m, "jangkar rantai tidak tersuntik")
        injected = {s["name"]: s for s in json.loads(m.group(1))}
        self.assertNotIn("Google", injected)
        self.assertIn("isFirstHop", macro)

    def test_evaluate_hancur_saat_hop_tidak_membunuh_run(self):
        """§26.1 (logika macro, MOCK) — kelas race §25.1 di jalur hop:
        uiv.evaluate melempar 'Execution context was destroyed'
        selama waitForLanding hop 1 (bukti live re-test §26: Stack
        Overflow, 8 dtk sesudah goto, run mati LOOP 1 GAGAL padahal
        kunjungan 1-2 sudah mendarat) -> hop 1 dilewati sopan
        ('GAGAL dimuat — dilewati'), rantai LANJUT ke hop 2+,
        kunjungan mendarat, run SELESAI tanpa InternalError.
        CATATAN JUJUR: tes ini membuktikan logika macro DI MOCK
        (error JS bisa ditangkap try/catch). Di PRODUKSI, exception
        dari callable Python TIDAK bisa ditangkap try/catch JS
        (eksperimen quickjs — lihat TestEvaluateContextHancur di
        test_round20.py), jadi penahan yang sesungguhnya adalah
        _evaluate di uiv_runner.py (kembalikan UNDEFINED); tes ini
        menjaga logika safeEvaluate macro tetap benar."""
        ctx = _quickjs_ctx_with_mocks()
        ctx.eval("""
            const __origEval26 = uiv.evaluate;
            let __n26 = 0;
            uiv.evaluate = (code) => {
              __n26++;
              if (__n26 <= 20) throw new Error("Page.evaluate: Execution context was destroyed, most likely because of a navigation");
              return __origEval26(code);
            };
        """)
        link = {"url": "https://httpbin.org/headers",
                "keyword": "httpbin", "dwell": 1, "source": "Wikipedia",
                "host": "httpbin.org"}
        logs, _gotos, clicks, _m, _e, _s, _r = _run_script4(
            ctx, [link], uiv_script4.DEFAULT_SOURCES,
            rng_seed=3, chain_sites=TestRantaiReferrer.CHAIN_POOL)
        self.assertTrue(any("Script 4: selesai." in m for m in logs))
        self.assertTrue(any(
            "hop Wikipedia GAGAL dimuat — dilewati" in m for m in logs))
        self.assertTrue(any("mendarat di target via" in m for m in logs))
        self.assertEqual(len(clicks), 1)


class TestKeywordTier1(unittest.TestCase):
    """KEYWORD TIER-1 (ronde rantai 5 Des 15:46 — perintah Ron:
    keyword HARUS MAHAL, TIER 1, BAHASA INGGRIS. Bukan default nama
    host ('asiafilm' — query yang memicu captcha sesi-1)."""

    def test_pool_tier1_terkurasi(self):
        """Pool Tier-1: 150 keyword, 10 niche termahal, semua bahasa
        Inggris (ASCII), tanpa 'asiafilm', tanpa duplikat, kuota per
        niche sesuai desain."""
        from urllib.parse import urlparse
        pool = uiv_script4.load_tier1_keywords()
        self.assertEqual(len(pool), 150)
        kws = [e["keyword"] for e in pool]
        self.assertEqual(len(kws), len(set(kws)))
        counts = {}
        for e in pool:
            self.assertIn(e["niche"], uiv_script4.TIER1_NICHES)
            self.assertTrue(
                re.fullmatch(r"[A-Za-z0-9 '&.,-]+", e["keyword"]),
                f"bukan Inggris/ASCII: {e['keyword']}")
            self.assertNotIn("asiafilm", e["keyword"].lower())
            counts[e["niche"]] = counts.get(e["niche"], 0) + 1
        self.assertEqual(counts, {
            "Insurance": 30, "Legal": 25, "Mortgage & Housing": 20,
            "Personal Finance": 20, "Credit & Loans": 15,
            "Investing": 10, "Tax & Accounting": 10,
            "Real Estate": 10, "Retirement & Wealth": 5,
            "Health & Wellness": 5})

    def test_file_hilang_jadi_default_tier1(self):
        """File hilang/rusak -> DEFAULT_TIER1 (tetap Tier-1, bukan
        hostname)."""
        pool = uiv_script4.load_tier1_keywords(
            path="/tmp/tidak-ada-tier1.json")
        self.assertEqual(pool, uiv_script4.DEFAULT_TIER1)
        self.assertTrue(all(e["niche"] in uiv_script4.TIER1_NICHES
                            for e in pool))

    def test_undian_tier1_acak(self):
        """Undian Tier-1 acak per panggilan (30 undian -> jauh dari
        1 nilai yang sama)."""
        rng = random.Random(1)
        drawn = [uiv_script4.draw_tier1_keyword(rng)
                 for _ in range(30)]
        self.assertGreaterEqual(len(set(drawn)), 10)
        tier1 = {e["keyword"]
                 for e in uiv_script4.load_tier1_keywords()}
        self.assertTrue(all(d in tier1 for d in drawn))

    def test_query_rantai_dari_pool_tier1(self):
        """Semua query search di pool rantai (Google/Bing/DDG/
        YouTube) berasal dari pool Tier-1 — wiring pool keyword
        <-> pool situs rantai."""
        from urllib.parse import urlparse, parse_qs, unquote_plus
        tier1 = {e["keyword"]
                 for e in uiv_script4.load_tier1_keywords()}
        n_query = 0
        for s in uiv_script4.load_chain_sites():
            for u in s["links"]:
                q = parse_qs(urlparse(u).query)
                vals = q.get("q") or q.get("search_query") or []
                for v in vals:
                    n_query += 1
                    self.assertIn(unquote_plus(v), tier1,
                                  f"query rantai bukan Tier-1: {v}")
        # Bing + DDG + YouTube (Google dihapus 8 Des 00:09).
        self.assertGreaterEqual(n_query, 20)

    def test_keyword_eksplisit_tetap_menang(self):
        """Keyword eksplisit di links-script4.txt tetap dihormati —
        undian Tier-1 hanya untuk link tanpa keyword."""
        links, _ = uiv_script4.parse_link_list(
            "https://asiafilm.org/4/abc|my custom keyword|60\n")
        self.assertEqual(links[0]["keyword"], "my custom keyword")


class TestMergeEvidence(unittest.TestCase):
    """Dedup bukti per (source, target) — sumber yang sama untuk
    target berbeda tidak saling menimpa (Google -> httpbin fase A
    vs Google -> asiafilm fase C; regresi 5 Des 05:43: entri Google
    fase A tertimpa entri fase C sehingga TestBuktiLive gagal)."""

    def test_dedup_per_source_target(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                               / "script4-proof"))
        import proof_lean as pl
        tmp = Path(tempfile.mkdtemp()) / "evidence.json"
        old = pl.EVIDENCE_PATH
        pl.EVIDENCE_PATH = tmp
        try:
            g_http = {"source": "Google",
                      "target": "https://httpbin.org/headers",
                      "proven": True,
                      "referer_header": "https://www.google.com/",
                      "referer_body": "https://www.google.com/"}
            g_asia = {"source": "Google",
                      "target": "https://asiafilm.org/4/x",
                      "proven": True,
                      "referer_header": "https://www.google.com/",
                      "referer_body": None}
            pl.merge_evidence([g_http])
            pl.merge_evidence([g_asia])
            ev = json.loads(tmp.read_text(encoding="utf-8"))
            self.assertEqual(len(ev["visits"]), 2)
            # Retry dengan (source, target) sama menimpa entri lama.
            pl.merge_evidence([dict(g_http, proven=False)])
            ev = json.loads(tmp.read_text(encoding="utf-8"))
            self.assertEqual(len(ev["visits"]), 2)
            by_key = {(v["source"], v["target"]): v
                      for v in ev["visits"]}
            self.assertFalse(
                by_key[("Google", "https://httpbin.org/headers")]
                ["proven"])
            self.assertTrue(
                by_key[("Google", "https://asiafilm.org/4/x")]
                ["proven"])
        finally:
            pl.EVIDENCE_PATH = old


@unittest.skipUnless(EVIDENCE_PATH.exists(),
                     "bukti live belum ada (script4-proof/ "
                     "belum dijalankan)")
class TestBuktiLive(unittest.TestCase):
    def test_referer_per_sumber_dari_bukti(self):
        ev = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
        # Yahoo search DICORET (membunuh browser) — yang diuji di
        # sini YahooFront (halaman depan, terbukti). Ecosia DICORET.
        # Ecosia dicoret dari pool (lihat komentar di atas +
        # test pool assertNotIn Ecosia) — tidak diuji di sini.
        for name in ("Google", "Bing", "DuckDuckGo", "YahooFront"):
            with self.subTest(source=name):
                cands = [e for e in ev["visits"]
                         if e["source"] == name]
                self.assertTrue(cands, f"tidak ada bukti {name}")
                # Satu sumber bisa punya beberapa entri (target
                # berbeda — mis. Google -> httpbin fase A dan Google
                # -> asiafilm fase C): lolos bila ADA SATU entri
                # dengan bukti ganda (header request HTTP + echo
                # body httpbin) yang memuat host sumber.
                host = cands[0].get("host", "")
                ok = [e for e in cands
                      if e.get("proven")
                      and host and host in (e.get("referer_header")
                                            or "")
                      and host in (e.get("referer_body") or "")]
                self.assertTrue(
                    ok, f"{name}: tidak ada entri terbukti "
                        "dengan header + body echo")


if __name__ == "__main__":
    unittest.main()

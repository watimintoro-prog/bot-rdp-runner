"""Tes tab paralel Script 4 (Ron 8 Des 00:08 + 00:09 + 00:10).

Yang dijaga:
- State machine S4TabController dengan FakePage: transisi
  gap -> hop -> injeksi -> klik -> poll mendarat -> browse ->
  gap; marker log mendarat + klik CTA terbit.
- Captcha di hop: kunjungan diakhiri, situs dikecualikan sesi
  ini, kunjungan berikut lanjut tanpa situs itu.
- Txt kosong (links=[]) -> controller nonaktif (diam).
- Anti-dobel: _s4_tab_start menolak bila REFER_MARKER ada di
  combined (4.refer ikut alur).
- Pool hop tanpa Google; pangsa bobot search engine <= 25%;
  >= 20 situs; tiap situs >= 6 deep link.
- Teks injeksi locale US = Inggris, tanpa string Indonesia;
  gaya native (font:inherit + article/main) di tab + makro.
"""
import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uiv_runner  # noqa: E402
import uiv_script4  # noqa: E402

LINKS = [{"url": "https://asiafilm.org/4/aaa", "host": "asiafilm.org",
          "keyword": "best home insurance quotes", "dwell": 25,
          "dwell_kind": "pendek", "click_through": True}]

SITES = [
    {"name": "Bing", "host": "bing.com", "kind": "search",
     "check": "bing.com/search", "weight": 0.6, "weight_hop1": 0.6,
     "links": [f"https://www.bing.com/search?q=q{i}" for i in range(6)]},
    {"name": "Wikipedia", "host": "en.wikipedia.org",
     "kind": "website", "check": "en.wikipedia.org",
     "weight": 0.5, "weight_hop1": 0.5,
     "links": [f"https://en.wikipedia.org/wiki/Topic_{i}"
               for i in range(6)]},
    {"name": "GitHub", "host": "github.com", "kind": "website",
     "check": "github.com", "weight": 0.45, "weight_hop1": 0.45,
     "links": [f"https://github.com/trending/{i}" for i in range(6)]},
]


class FakeMouse:
    def __init__(self, page):
        self.page = page
        self.clicks = []

    def move(self, x, y):
        pass

    def wheel(self, dx, dy):
        pass

    def click(self, x, y):
        self.clicks.append((x, y))
        self.page.after_click()


class FakePage:
    """Page palsu: goto mencatat URL; klik anchor -> navigasi
    ke target sesudah 2 bacaan href; klik CTA -> navigasi
    pengiklan. captcha_site: nama situs yang goto-nya jatuh ke
    halaman /sorry Google."""

    def __init__(self, captcha_site=None):
        self.url = "about:blank"
        self.mouse = FakeMouse(self)
        self.captcha_site = captcha_site
        self._pending_target = None
        self._reads_since_click = 0
        self._clicked_cta = False
        self.gotos = []

    def goto(self, url, wait_until=None, timeout=None):
        self.gotos.append(url)
        if self.captcha_site and self.captcha_site in url:
            self.url = "https://www.google.com/sorry/index?continue=x"
        else:
            self.url = url

    def after_click(self):
        if self._pending_target is None:
            self._pending_target = "https://financebuzz.com/landing"
            self._reads_since_click = 0
        elif not self._clicked_cta:
            self._clicked_cta = True
            self.url = "https://financebuzz.com/offer"

    def evaluate(self, js):
        if "v3-refer-link" in js and "getBoundingClientRect" in js:
            return json.dumps({"x": 300, "y": 200, "w": 120, "h": 24})
        if "createElement" in js:
            self._injected = True
            return None
        if "STRONG" in js:  # CTA scan
            return json.dumps({
                "found": {"tag": "BUTTON", "text": "Get Started",
                          "x": 400, "y": 300},
                "tier": "kuat", "total": 3,
                "sample": ["Get Started"]})
        return ""

    @property
    def url(self):
        return self._url

    @url.setter
    def url(self, v):
        self._url = v


class FakePageNav(FakePage):
    """Href berubah ke target sesudah klik + 1 bacaan."""

    @property
    def url(self):
        if self._pending_target is not None:
            self._reads_since_click += 1
            if self._reads_since_click >= 2:
                self._url = self._pending_target
        return self._url

    @url.setter
    def url(self, v):
        self._url = v


def _drive(ctrl, seconds=600, dt=0.3):
    now = 1000.0
    states = []
    for _ in range(int(seconds / dt)):
        st = ctrl.step(now)
        if not states or states[-1] != st:
            states.append(st)
        now += dt
        if ctrl.visits_done >= 1 and ctrl.state == "gap":
            break
    return states, now


class TestStateMachineTab(unittest.TestCase):
    def _ctrl(self, page=None, links=None, sites=None, **kw):
        logs = []
        page = page or FakePageNav()
        ctrl = uiv_runner.S4TabController(
            page, logs.append, rng=random.Random(11),
            links=LINKS if links is None else links,
            chain_sites=SITES if sites is None else sites,
            registry={}, count_path=kw.pop("count_path", None),
            **kw)
        return ctrl, logs, page

    def test_alur_penuh_mendarat_dan_klik_cta(self):
        ctrl, logs, page = self._ctrl()
        states, _now = _drive(ctrl)
        self.assertEqual(ctrl.landings, 1)
        self.assertEqual(ctrl.visits_done, 1)
        blob = "\n".join(logs)
        self.assertIn("Script 4: rantai:", blob)
        self.assertIn("Script 4: mendarat di target via", blob)
        self.assertIn("Script 4: klik CTA di destinasi:", blob)
        self.assertIn("Script 4: selesai browsing", blob)
        self.assertTrue(page.mouse.clicks)
        # marker terhitung parser sesi yang sama dengan worker UI
        m = uiv_script4.parse_session_log(blob)
        self.assertEqual(m["impressions"], 1)
        self.assertEqual(m["clicks"], 1)

    def test_captcha_hop_kecualikan_situs(self):
        page = FakePageNav(captcha_site="bing.com")
        ctrl, logs, _p = self._ctrl(page=page)
        # paksa hop pertama Bing lewat rng yang mengundi Bing:
        # bobot Bing tertinggi di SITES; coba beberapa seed.
        for seed in range(30):
            ctrl2, logs2, _ = self._ctrl(
                page=FakePageNav(captcha_site="bing.com"))
            ctrl2.rng = random.Random(seed)
            _drive(ctrl2, seconds=120)
            if "Bing" in ctrl2.excluded_sites:
                break
        self.assertIn("Bing", ctrl2.excluded_sites)
        blob = "\n".join(logs2)
        self.assertIn("dikecualikan sesi ini", blob)
        # kunjungan berikut tidak mengundi Bing lagi
        site = uiv_runner.s4_pick_hop_site(
            SITES, "", ctrl2.excluded_sites, True,
            random.Random(1))
        self.assertNotEqual(site["name"], "Bing")

    def test_captcha_hop_tidak_menulis_flag(self):
        """Ron 8 Des 2026: captcha di tab Script 4 mengakhiri
        kunjungan + mengecualikan situs sesi ini, dan TIDAK
        menulis FLAG / rotation request / event captcha apa pun
        (registry + state anticaptcha tetap kosong)."""
        import tempfile
        from pathlib import Path as _P

        import anticaptcha

        with tempfile.TemporaryDirectory(prefix="v3-s4tab-cap-") as td:
            old = anticaptcha.DATA_DIR
            anticaptcha.DATA_DIR = _P(td)
            try:
                for seed in range(30):
                    ctrl, logs, _ = self._ctrl(
                        page=FakePageNav(captcha_site="bing.com"))
                    ctrl.rng = random.Random(seed)
                    _drive(ctrl, seconds=120)
                    if "Bing" in ctrl.excluded_sites:
                        break
                self.assertIn("Bing", ctrl.excluded_sites)
                # Tidak ada penulisan anticaptcha sama sekali:
                # file state/registry/rotation tidak terbentuk,
                # tidak ada IP ter-flag, tidak ada rotation.
                self.assertEqual(anticaptcha.get_rotation_requests(),
                                 [])
                self.assertFalse(
                    (_P(td) / anticaptcha.STATE_FILE).exists(),
                    "tab captcha tidak boleh menulis state captcha")
                self.assertFalse(
                    (_P(td) / anticaptcha.FLAGS_FILE).exists(),
                    "tab captcha tidak boleh menulis FLAG")
            finally:
                anticaptcha.DATA_DIR = old

    def test_txt_kosong_diam(self):
        ctrl, logs, _p = self._ctrl(links=[])
        self.assertFalse(ctrl.enabled)
        self.assertEqual(ctrl.step(1000.0), "gap")
        self.assertEqual(logs, [])

    def test_anti_dobel_refer_di_alur(self):
        class FakeDriver:
            def __init__(self):
                self.logs = []
                self.s4 = "belum"
                self._tab_owned = set()
                self.rng = random.Random(1)

                class Ctx:
                    def new_page(self_inner):
                        raise AssertionError("tidak boleh buka tab")
                self.context = Ctx()

            def log(self, m):
                self.logs.append(m)

        d = FakeDriver()
        combined = "x " + uiv_script4.REFER_MARKER + " y"
        uiv_runner._s4_tab_start(d, combined)
        self.assertEqual(d.s4, "belum")
        self.assertTrue(any("anti-dobel" in m for m in d.logs))


class TestPoolTanpaGoogle(unittest.TestCase):
    def test_pool_tanpa_google_dan_search_terbatas(self):
        sites = uiv_script4.load_chain_sites()
        names = [s["name"] for s in sites]
        self.assertNotIn("Google", names)
        self.assertGreaterEqual(len(sites), 20)
        for s in sites:
            self.assertGreaterEqual(len(s["links"]), 6, s["name"])
            self.assertFalse(
                uiv_script4._is_google_site(s["name"], s["host"]))
        search_w = sum(s["weight"] for s in sites
                       if s["name"] in ("Bing", "DuckDuckGo", "Yahoo"))
        total_w = sum(s["weight"] for s in sites)
        self.assertLessEqual(search_w / total_w, 0.25)

    def test_valid_chain_site_tolak_google(self):
        g = {"name": "Google", "host": "google.com",
             "check": "google.com/search", "weight": 4.5,
             "links": [f"https://www.google.com/search?q={i}"
                       for i in range(6)]}
        self.assertIsNone(uiv_script4._valid_chain_site(g))


class TestTeksInjeksiLocale(unittest.TestCase):
    ID_WORDS = ["Kunjungi", "Lihat selengkapnya", "Buka situs",
                "Kunjungi website"]

    def test_locale_us_inggris(self):
        texts = uiv_script4.link_texts_for(locale="en-US")
        self.assertIn("Read more", texts)
        for w in self.ID_WORDS:
            self.assertNotIn(w, texts)
        self.assertEqual(
            uiv_script4.link_texts_for(country="GB"),
            uiv_script4.LINK_TEXTS_EN)

    def test_injeksi_tab_native_inggris(self):
        ctrl, _logs, _p = TestStateMachineTab()._ctrl()
        ctrl.link = LINKS[0]
        js = ctrl._inject_js()
        self.assertIn("font:inherit", js)
        self.assertIn("article p, main p", js)
        self.assertIn("scrollIntoView", js)
        for w in self.ID_WORDS:
            self.assertNotIn(w, js)

    def test_injeksi_makro_native_inggris(self):
        data_dir = (Path(__file__).resolve().parent.parent
                    / "runs" / "pusaka-2026-11-25-1")
        out = uiv_runner.load_script(data_dir, "4.refer.js.json")
        for w in self.ID_WORDS:
            self.assertNotIn(w, out)
        self.assertIn("Read more", out)
        self.assertIn("font:inherit", out)
        self.assertIn("article p, main p", out)
        self.assertIn("scrollIntoView", out)


class _ExpectPage:
    def __init__(self, ctx):
        self.ctx = ctx
        self.value = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.value = self.ctx._pending
        return False


class _TabPage:
    def __init__(self, ctx, name):
        self.ctx = ctx
        self.name = name
        self.front = 0
        self.closed = False
        self.evals = []

    def bring_to_front(self):
        self.front += 1

    def evaluate(self, js):
        self.evals.append(js)
        if "window.open" in js:
            p = _TabPage(self.ctx, "s4")
            self.ctx.pages.append(p)
            self.ctx._pending = p
        return None

    def is_closed(self):
        return self.closed

    def close(self):
        self.closed = True


class _TabCtx:
    def __init__(self, fail_open=False):
        self.pages = [_TabPage(self, "utama")]
        self._pending = None
        self.fail_open = fail_open
        self.new_page_calls = 0

    def expect_page(self, timeout=None):
        if self.fail_open:
            raise TimeoutError("tidak ada page baru")
        return _ExpectPage(self)

    def new_page(self):
        self.new_page_calls += 1
        p = _TabPage(self, "jendela")
        self.pages.append(p)
        return p


class _TabDriver:
    def __init__(self, ctx):
        self.context = ctx
        self.page = ctx.pages[0]
        self.logs = []
        self.s4 = None
        self.s4_page = None
        self._tab_owned = set()
        self.rng = random.Random(7)

    def log(self, m):
        self.logs.append(m)


class TestTabBersebelahan(unittest.TestCase):
    """Ron 8 Des 12:27: Script 4 = TAB tepat di samping tab
    YouTube di jendela yang sama (bukan jendela sendiri)."""

    def test_window_open_jadi_tab_bersebelahan(self):
        ctx = _TabCtx()
        d = _TabDriver(ctx)
        page = uiv_runner.open_tab_beside(d)
        self.assertEqual(ctx.pages.index(page),
                         ctx.pages.index(d.page) + 1)
        self.assertIn(id(page), d._tab_owned)
        self.assertEqual(ctx.new_page_calls, 0)
        # fokus kembali ke tab utama sesudah tab S4 dibuka
        self.assertGreaterEqual(d.page.front, 2)
        self.assertTrue(any("window.open" in e
                            for e in d.page.evals))

    def test_fallback_new_page_bila_window_open_gagal(self):
        ctx = _TabCtx(fail_open=True)
        d = _TabDriver(ctx)
        page = uiv_runner.open_tab_beside(d)
        self.assertEqual(ctx.new_page_calls, 1)
        self.assertIn(id(page), d._tab_owned)
        self.assertTrue(any("fallback" in m or "new_page" in m
                            for m in d.logs))

    def test_start_membuka_tab_dan_log_bersebelahan(self):
        ctx = _TabCtx()
        d = _TabDriver(ctx)
        orig = (uiv_script4.load_links_file,
                uiv_script4.load_chain_sites,
                uiv_script4.register_links,
                uiv_script4.scan_recent_chain_links)
        uiv_script4.load_links_file = lambda: (LINKS, [])
        uiv_script4.load_chain_sites = lambda: SITES
        uiv_script4.register_links = lambda links: {}
        uiv_script4.scan_recent_chain_links = lambda: []
        try:
            uiv_runner._s4_tab_start(d, "combined tanpa marker")
        finally:
            (uiv_script4.load_links_file,
             uiv_script4.load_chain_sites,
             uiv_script4.register_links,
             uiv_script4.scan_recent_chain_links) = orig
        self.assertIsNotNone(d.s4)
        self.assertIs(d.s4_page, ctx.pages[1])
        self.assertTrue(any("bersebelahan" in m for m in d.logs))
        self.assertTrue(any("di samping tab utama" in m
                            for m in d.logs))

    def test_txt_kosong_tab_tidak_dibuka(self):
        ctx = _TabCtx()
        d = _TabDriver(ctx)
        orig = uiv_script4.load_links_file
        uiv_script4.load_links_file = lambda: ([], [])
        try:
            uiv_runner._s4_tab_start(d, "combined")
        finally:
            uiv_script4.load_links_file = orig
        self.assertIsNone(d.s4)
        self.assertEqual(len(ctx.pages), 1)
        self.assertTrue(any("TIDAK AKTIF" in m for m in d.logs))

    def test_stop_menutup_tab(self):
        ctx = _TabCtx()
        d = _TabDriver(ctx)
        page = uiv_runner.open_tab_beside(d)
        d.s4_page = page
        d.s4 = object()
        uiv_runner._s4_tab_stop(d)
        self.assertTrue(page.closed)
        self.assertIsNone(d.s4_page)
        self.assertIsNone(d.s4)
        self.assertTrue(any("ditutup" in m for m in d.logs))
        # stop kedua: tidak melempar
        uiv_runner._s4_tab_stop(d)

    def test_pref_tab_tidak_menyela(self):
        prefs = uiv_runner.prefs_browser_dasar()
        self.assertEqual(prefs["browser.link.open_newwindow"], 3)
        self.assertFalse(
            prefs["browser.tabs.insertRelatedAfterCurrent"])


class TestAudit10Des(unittest.TestCase):
    """Audit Script 4 (Ron 10 Des): celah senyap ditutup —
    txt pusaka otoritatif, batas keras search 1/4 hop, log
    saat tidak ada link terpilih, tab tertutup dibuka ulang,
    link injeksi target _self, cadence rantai 2-4 hop +
    jeda 10-40 dtk, hop kosong gagal cepat."""

    def test_links_pusaka_kosong_otoritatif(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "pusaka").mkdir()
            (root / "pusaka" / "links-script4.txt").write_text(
                "", encoding="utf-8")
            (root / "links-script4.txt").write_text(
                "https://asiafilm.org/4/aaa\n", encoding="utf-8")
            p = uiv_script4.links_path(base=root)
            self.assertEqual(p, root / "pusaka" / "links-script4.txt")
            links, _sk = uiv_script4.load_links_file(path=p)
            self.assertEqual(links, [])
            st = uiv_script4.links_file_status(base=root)
            self.assertIn("kosong", st["error"])
            (root / "pusaka" / "links-script4.txt").unlink()
            self.assertEqual(uiv_script4.links_path(base=root),
                             root / "links-script4.txt")

    def test_batas_keras_search_satu_per_rantai(self):
        rng = random.Random(3)
        for _ in range(80):
            s = uiv_runner.s4_pick_hop_site(
                SITES, "", set(), False, rng,
                search_used=1, max_search=1)
            self.assertNotEqual(s["kind"], "search")
        logs = []
        page = FakePageNav()
        ctrl = uiv_runner.S4TabController(
            page, logs.append, rng=random.Random(5),
            links=LINKS, chain_sites=SITES)
        orig = (uiv_script4.cap_status,
                uiv_script4.pick_links_volume)
        uiv_script4.cap_status = lambda count_path=None: (0, 0, False)
        uiv_script4.pick_links_volume = (
            lambda links, **kw: [dict(LINKS[0])])
        try:
            ctrl.step(1000.0)
        finally:
            (uiv_script4.cap_status,
             uiv_script4.pick_links_volume) = orig
        self.assertIn(ctrl.depth, (2, 3, 4))
        self.assertEqual(ctrl.max_search, 1)
        self.assertEqual(ctrl.search_used, 0)
        ctrl.cur_site = SITES[0]
        ctrl.cur_url = SITES[0]["links"][0]
        ctrl.state = "hop_wait"
        ctrl.deadline = 2000.0
        ctrl.last_read = 0.0
        page.url = ctrl.cur_url
        ctrl.prev_href = ctrl.cur_url
        ctrl.step(1001.0)
        self.assertEqual(ctrl.state, "hop_dwell")
        self.assertEqual(ctrl.search_used, 1)

    def test_tidak_ada_link_terpilih_terlog(self):
        logs = []
        ctrl = uiv_runner.S4TabController(
            FakePage(), logs.append, rng=random.Random(5),
            links=LINKS, chain_sites=SITES)
        orig = (uiv_script4.cap_status,
                uiv_script4.pick_links_volume)
        uiv_script4.cap_status = lambda count_path=None: (0, 0, False)
        uiv_script4.pick_links_volume = lambda links, **kw: []
        try:
            ctrl.step(1000.0)
            ctrl.step(1061.0)
            ctrl.step(1122.0)
        finally:
            (uiv_script4.cap_status,
             uiv_script4.pick_links_volume) = orig
        hits = [m for m in logs if "tidak ada link" in m]
        self.assertEqual(len(hits), 1)

    def test_link_injeksi_target_self(self):
        ctrl = uiv_runner.S4TabController(
            FakePage(), lambda m: None, rng=random.Random(5),
            links=LINKS, chain_sites=SITES)
        ctrl.link = dict(LINKS[0])
        self.assertIn("a.target = '_self'", ctrl._inject_js())

    def test_tab_tertutup_dibuka_ulang(self):
        ctx = _TabCtx()
        d = _TabDriver(ctx)
        d.mark_progress = lambda: None
        page = uiv_runner.open_tab_beside(d)
        ctrl = uiv_runner.S4TabController(
            page, d.log, rng=random.Random(5),
            links=LINKS, chain_sites=SITES)
        d.s4 = ctrl
        d.s4_page = page
        page.closed = True
        uiv_runner.UivDriver._s4_pump(d)
        self.assertIsNotNone(d.s4)
        self.assertIsNot(ctrl.page, page)
        self.assertFalse(ctrl.page.closed)
        self.assertTrue(any("dibuka ulang" in m for m in d.logs))
        ctrl.page.closed = True
        uiv_runner.UivDriver._s4_pump(d)
        self.assertEqual(d._s4_reopens, 2)
        ctrl.page.closed = True
        for _ in range(3):
            uiv_runner.UivDriver._s4_pump(d)
        self.assertIsNone(d.s4)
        self.assertTrue(any("TIDAK AKTIF" in m for m in d.logs))

    def test_jeda_gagal_lebih_pendek_dan_hop_kosong_cepat(self):
        logs = []
        page = FakePage()
        ctrl = uiv_runner.S4TabController(
            page, logs.append, rng=random.Random(5),
            links=LINKS, chain_sites=SITES)
        ctrl._end_visit(1000.0, failed=True)
        self.assertGreaterEqual(ctrl.next_at - 1000.0, 10)
        self.assertLessEqual(ctrl.next_at - 1000.0, 30)
        ctrl._end_visit(1000.0)
        self.assertGreaterEqual(ctrl.next_at - 1000.0, 10)
        self.assertLessEqual(ctrl.next_at - 1000.0, 40)
        ctrl.state = "hop_wait"
        ctrl.cur_site = SITES[1]
        ctrl.cur_url = SITES[1]["links"][0]
        ctrl.hop_started = 1000.0
        ctrl.deadline = 1020.0
        ctrl.last_read = 0.0
        ctrl.prev_href = ""
        page.url = "about:blank"
        ctrl.step(1006.0)
        self.assertEqual(ctrl.state, "hop_wait")
        ctrl.last_read = 0.0
        ctrl.step(1007.5)
        self.assertEqual(ctrl.state, "hop_goto")
        self.assertTrue(any("halaman kosong" in m for m in logs))


if __name__ == "__main__":
    unittest.main()

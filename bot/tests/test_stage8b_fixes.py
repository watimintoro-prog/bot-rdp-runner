"""Tes tiga perbaikan tahap 8b (11 Des 2026):

1. Retry launch Camoufox di runner (timeout launch tidak lagi
   membunuh sesi; proses yatim profile dibunuh sebelum retry).
2. Anggaran dinding per hop Script 4 <=30 dtk + timeout
   panggilan tab S4 dibatasi; eskalasi stuck tanpa membunuh
   konteks (tab utama diganti tab baru lebih dulu).
3. Harness: rotasi proxy sesudah 2 sesi/loop beruntun
   nol-pendaratan.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "uji-pc-ron" / "staged"))

import uiv_runner  # noqa: E402


class FakeCamoufox:
    """Camoufox palsu: __enter__ gagal N kali pertama."""

    instances = 0
    fail_times = 0
    fail_exc = TimeoutError("launch timeout gBrowser")

    def __init__(self, **kwargs):
        type(self).instances += 1
        self.kwargs = kwargs
        self.exited = False

    def __enter__(self):
        if type(self).instances <= type(self).fail_times:
            raise type(self).fail_exc
        return object()  # context palsu

    def __exit__(self, *a):
        self.exited = True
        return False


class LaunchRetryTest(unittest.TestCase):
    def setUp(self):
        FakeCamoufox.instances = 0
        FakeCamoufox.fail_times = 0
        FakeCamoufox.fail_exc = TimeoutError("launch timeout")
        self.logs = []
        self.kills = []
        self._orig_kill = uiv_runner._kill_orphan_profile_processes
        uiv_runner._kill_orphan_profile_processes = (
            lambda p, log=None: self.kills.append(str(p)) or 1)
        self._orig_locks = uiv_runner._clear_stale_profile_locks
        uiv_runner._clear_stale_profile_locks = lambda p: None

    def tearDown(self):
        uiv_runner._kill_orphan_profile_processes = self._orig_kill
        uiv_runner._clear_stale_profile_locks = self._orig_locks

    def _launch(self, **kw):
        return uiv_runner.launch_camoufox_with_retry(
            {}, "/tmp/profile-x", self.logs.append,
            sleep_fn=lambda s: None, camoufox_cls=FakeCamoufox,
            **kw)

    def test_retry_succeeds_after_two_timeouts(self):
        FakeCamoufox.fail_times = 2
        mgr, ctx = self._launch()
        self.assertIsNotNone(ctx)
        self.assertEqual(FakeCamoufox.instances, 3)
        self.assertEqual(len(self.kills), 2)
        self.assertTrue(any("percobaan ke-3" in m
                            for m in self.logs))

    def test_gives_up_after_max_attempts(self):
        FakeCamoufox.fail_times = 99
        with self.assertRaises(TimeoutError):
            self._launch()
        self.assertEqual(FakeCamoufox.instances, 3)

    def test_geo_fallback_does_not_consume_attempts(self):
        FakeCamoufox.fail_times = 1
        FakeCamoufox.fail_exc = RuntimeError("geoip lookup failed")
        called = []
        mgr, ctx = self._launch(
            max_attempts=1, geo_fallback=lambda: called.append(1))
        self.assertIsNotNone(ctx)
        self.assertEqual(called, [1])
        self.assertEqual(FakeCamoufox.instances, 2)


class FakePage:
    def __init__(self, name="page"):
        self.name = name
        self.closed = False
        self.url = "https://www.youtube.com/"
        self.gotos = []
        self.default_timeout = None
        self.nav_timeout = None

    def close(self):
        self.closed = True

    def is_closed(self):
        return self.closed

    def goto(self, url, **kw):
        self.gotos.append(url)
        self.url = url

    def evaluate(self, js):
        return ""

    def set_default_timeout(self, ms):
        self.default_timeout = ms

    def set_default_navigation_timeout(self, ms):
        self.nav_timeout = ms


class FakeContext:
    def __init__(self):
        self.new_pages = []
        self.closed = False

    def new_page(self):
        p = FakePage(f"new-{len(self.new_pages)}")
        self.new_pages.append(p)
        return p

    def close(self):
        self.closed = True


class FakeDriver:
    def __init__(self):
        self.context = FakeContext()
        self.page = FakePage("main")
        self.s4_page = FakePage("s4")
        self.logs = []

    def log(self, m):
        self.logs.append(m)


class EscalateStuckTest(unittest.TestCase):
    def test_escalation_v3_keeps_s4_tab_as_context_keeper(self):
        # v3 (sesudah 8b-R2): v2 menutup tab utama DAN tab S4
        # -> nol halaman -> konteks mati 9x. v3 menutup HANYA
        # tab utama; tab S4 hidup menjaga konteks. Tetap tanpa
        # new_page() dari thread watchdog (deadlock 8b-r2 W04).
        d = FakeDriver()
        uiv_runner._escalate_stuck(d)
        self.assertTrue(d.page.closed)
        self.assertFalse(d.s4_page.closed)
        self.assertEqual(d.context.new_pages, [])
        self.assertFalse(d.context.closed)
        self.assertTrue(any("penjaga" in m or "menjaga konteks" in m
                            for m in d.logs))

    def test_escalation_v4_last_stage_kills_browser_processes(self):
        # v4 (tahap 12-R3) menggantikan last_resort v3: bukti
        # tahap 12, menutup tab penjaga tidak melepas worker
        # (18/19) — tahap terakhir membunuh proses browser
        # profile supaya sesi berakhir cepat untuk relaunch.
        d = FakeDriver()
        d.profile_dir = "/tmp/profile-x"
        killed = []
        orig = uiv_runner._kill_orphan_profile_processes
        uiv_runner._kill_orphan_profile_processes = (
            lambda p, log=None: killed.append(p) or 2)
        try:
            uiv_runner._escalate_stuck(d, stage=3)
        finally:
            uiv_runner._kill_orphan_profile_processes = orig
        self.assertEqual(killed, ["/tmp/profile-x"])
        self.assertEqual(d.context.new_pages, [])
        self.assertTrue(any("tahap 3" in m for m in d.logs))

    def test_escalation_v3_without_keeper_closes_main_only(self):
        # Tanpa tab S4 (S4 nonaktif): perilaku sama seperti
        # sebelumnya — tab utama ditutup, tidak ada yang lain.
        d = FakeDriver()
        d.s4_page = None
        uiv_runner._escalate_stuck(d)
        self.assertTrue(d.page.closed)
        self.assertEqual(d.context.new_pages, [])
        self.assertTrue(any("tidak ada tab penjaga" in m
                            for m in d.logs))

    def test_escalation_v3_closed_s4_is_not_keeper(self):
        d = FakeDriver()
        d.s4_page.closed = True
        self.assertEqual(uiv_runner._keeper_pages(d), [])
        uiv_runner._escalate_stuck(d)
        self.assertTrue(d.page.closed)

    def test_recovery_after_v3_escalation_context_survives(self):
        # Rangkaian v3 penuh: eskalasi (tab S4 hidup) lalu
        # pemulihan di thread worker membuka tab utama baru
        # dan mencatat urutan tab bersebelahan.
        d = FakeDriver()
        d.context.pages = [d.page, d.s4_page]
        orig_new = d.context.new_page

        def new_page():
            p = orig_new()
            d.context.pages.append(p)
            return p

        d.context.new_page = new_page
        uiv_runner._escalate_stuck(d)
        d.context.pages.remove(d.page)
        d.page_is_closed = lambda: True
        result = uiv_runner._recover_stuck_page(d)
        self.assertIn("tab baru dibuka", result)
        self.assertFalse(d.s4_page.closed)
        self.assertTrue(any("konteks selamat" in m
                            and "bersebelahan" in m
                            for m in d.logs))

    def test_recovery_retries_new_page(self):
        d = FakeDriver()
        d.page.closed = True
        d.page_is_closed = lambda: True
        calls = {"n": 0}
        orig_new = d.context.new_page

        def flaky_new_page():
            calls["n"] += 1
            if calls["n"] < 3:
                raise RuntimeError("konteks sibuk")
            return orig_new()

        d.context.new_page = flaky_new_page
        orig_sleep = uiv_runner.time.sleep
        uiv_runner.time.sleep = lambda s: None
        try:
            result = uiv_runner._recover_stuck_page(d)
        finally:
            uiv_runner.time.sleep = orig_sleep
        self.assertIn("tab baru dibuka", result)
        self.assertEqual(calls["n"], 3)

    def test_watchdog_uses_escalate_not_direct_main_close(self):
        text = (ROOT / "uiv_runner.py").read_text(encoding="utf-8")
        wd = text.split("def stuck_watchdog", 1)[1].split(
            "def _recover_stuck_page", 1)[0]
        self.assertIn("_escalate_stuck(driver, stage=1", wd)
        self.assertNotIn("driver.page.close()", wd)
        # v4: diagnosis panggilan terakhir + tahapan eskalasi.
        self.assertIn("diagnosis:", wd)
        self.assertIn("stage=stage", wd)


class S4HopBudgetTest(unittest.TestCase):
    def _controller(self):
        page = FakePage("s4")
        logs = []
        ctl = uiv_runner.S4TabController(
            page, logs.append,
            links=[{"url": "https://example.com/x"}],
            chain_sites=[{"name": "Dev.to", "host": "dev.to",
                          "check": "dev.to"}])
        return ctl, page, logs

    def test_default_timeouts_bounded_on_init(self):
        ctl, page, logs = self._controller()
        self.assertEqual(page.default_timeout, 5000)
        self.assertEqual(page.nav_timeout, 8000)

    def test_hop_over_30s_is_cut_and_chain_continues(self):
        ctl, page, logs = self._controller()
        ctl.state = "hop_wait"
        ctl.cur_site = {"name": "Dev.to", "host": "dev.to",
                        "check": "dev.to"}
        ctl.hop_started = 100.0
        ctl.hop_deadline_abs = 130.0
        ctl.state_entered = 100.0
        ctl.step(now=200.0)
        self.assertEqual(ctl.state, "hop_goto")
        self.assertIn("about:blank", page.gotos)
        self.assertTrue(any("melewati batas 30 dtk" in m
                            for m in logs))

    def test_hop_within_budget_not_cut(self):
        ctl, page, logs = self._controller()
        ctl.state = "hop_wait"
        ctl.cur_site = {"name": "Dev.to", "host": "dev.to",
                        "check": "dev.to"}
        ctl.hop_started = 100.0
        ctl.hop_deadline_abs = 130.0
        ctl.deadline = 120.0
        ctl.state_entered = 100.0
        ctl.last_read = 0.0
        page.url = "https://dev.to/artikel"
        ctl.prev_href = page.url
        ctl.step(now=110.0)
        # Mendarat normal -> dwell, bukan diputus anggaran.
        self.assertEqual(ctl.state, "hop_dwell")

    def test_short_state_over_45s_ends_visit(self):
        ctl, page, logs = self._controller()
        ctl.state = "inject_wait"
        ctl.state_entered = 100.0
        ctl.deadline = 1000.0
        ctl.step(now=200.0)
        self.assertEqual(ctl.state, "gap")
        self.assertTrue(any("melewati batas 45 dtk" in m
                            for m in logs))


class HarnessZeroStreakTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import staged_test
        cls.st = staged_test

    def test_two_zero_sessions_rotate(self):
        st = self.st
        streak = 0
        streak = st.update_zero_streak(streak, 0)
        self.assertFalse(st.zero_streak_should_rotate(streak))
        streak = st.update_zero_streak(streak, 0)
        self.assertTrue(st.zero_streak_should_rotate(streak))

    def test_landing_resets_streak(self):
        st = self.st
        streak = st.update_zero_streak(0, 0)
        streak = st.update_zero_streak(streak, 5)
        self.assertEqual(streak, 0)
        streak = st.update_zero_streak(streak, 0)
        self.assertFalse(st.zero_streak_should_rotate(streak))

    def test_fetch_fail_retries_before_giving_up(self):
        st = self.st
        self.assertTrue(st.fetch_fail_should_retry(1))
        self.assertTrue(st.fetch_fail_should_retry(2))
        self.assertFalse(st.fetch_fail_should_retry(3))

    def test_run_slot_wires_zero_rotation(self):
        # VM: uji-pc-ron/staged/staged_test.py; repo publik:
        # bot/staged_test.py (sebelah tests/).
        cand = [ROOT / "uji-pc-ron" / "staged" / "staged_test.py",
                ROOT / "staged_test.py"]
        path = next((p for p in cand if p.exists()), cand[0])
        text = path.read_text(encoding="utf-8")
        self.assertIn("2 sesi nol-pendaratan beruntun", text)
        self.assertIn("2 loop nol-pendaratan beruntun", text)
        self.assertIn("zero_session_streak", text)


if __name__ == "__main__":
    unittest.main()

"""Tes tiga perbaikan tahap 12-R3 (11 Des 2026 malam):

1. Antrean launch lintas slot (maks 2 launch Camoufox
   bersamaan) + timeout launch 90 dtk — bukti tahap 12:
   11x timeout 180 dtk berkaskade.
2. Eskalasi stuck v4 berbasis diagnosis panggilan terakhir
   (tab/op) — bukti tahap 12: v3 menutup tab utama buta,
   worker tidak lepas 18/19.
3. Retry jembatan JS-Python untuk evaluate baca; evaluate
   aksi tidak di-retry buta.
"""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "uji-pc-ron" / "staged"))

import uiv_runner  # noqa: E402


# ---------------------------------------------------------------- gerbang
class LaunchGateTest(unittest.TestCase):
    def test_max_two_concurrent_third_waits(self):
        with tempfile.TemporaryDirectory() as td:
            g1 = uiv_runner.LaunchGate(td, 2, poll_s=0.02)
            g2 = uiv_runner.LaunchGate(td, 2, poll_s=0.02)
            g3 = uiv_runner.LaunchGate(td, 2, poll_s=0.02)
            self.assertTrue(g1.acquire())
            self.assertTrue(g2.acquire())
            acquired = []
            t = threading.Thread(
                target=lambda: acquired.append(g3.acquire()))
            t.start()
            time.sleep(0.25)
            self.assertEqual(acquired, [])  # masih antre
            g1.release()
            t.join(timeout=5)
            self.assertEqual(acquired, [True])
            g2.release()
            g3.release()

    def test_release_frees_token_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            g = uiv_runner.LaunchGate(td, 1, poll_s=0.02)
            g.acquire()
            g.release()
            g.release()  # tidak melempar
            self.assertEqual(list(Path(td).glob("launch-*.lock")),
                             [])

    def test_stale_token_is_stolen(self):
        with tempfile.TemporaryDirectory() as td:
            token = Path(td) / "launch-0.lock"
            token.write_text("999999 0")
            old = time.time() - 1000
            os.utime(token, (old, old))
            g = uiv_runner.LaunchGate(td, 1, stale_s=240,
                                      poll_s=0.02)
            self.assertTrue(g.acquire())
            g.release()

    def test_fresh_token_not_stolen_fails_open_after_max_wait(self):
        with tempfile.TemporaryDirectory() as td:
            token = Path(td) / "launch-0.lock"
            token.write_text(f"{os.getpid()} {time.time():.0f}")
            logs = []
            g = uiv_runner.LaunchGate(td, 1, stale_s=240,
                                      max_wait_s=0.3,
                                      poll_s=0.02, log=logs.append)
            self.assertTrue(g.acquire())  # fail-open
            self.assertTrue(any("fail-open" in m for m in logs))

    def test_gate_from_env(self):
        old = os.environ.pop("UIV_LAUNCH_GATE_DIR", None)
        try:
            self.assertIsNone(uiv_runner._launch_gate_from_env())
            os.environ["UIV_LAUNCH_GATE_DIR"] = "/tmp/gate-x"
            os.environ["UIV_LAUNCH_GATE_MAX"] = "3"
            g = uiv_runner._launch_gate_from_env()
            self.assertEqual(g.max_concurrent, 3)
        finally:
            os.environ.pop("UIV_LAUNCH_GATE_DIR", None)
            os.environ.pop("UIV_LAUNCH_GATE_MAX", None)
            if old is not None:
                os.environ["UIV_LAUNCH_GATE_DIR"] = old


class FakeCamoufox:
    instances = 0
    fail_times = 0
    last_kwargs = None

    def __init__(self, **kwargs):
        type(self).instances += 1
        type(self).last_kwargs = kwargs

    def __enter__(self):
        if type(self).instances <= type(self).fail_times:
            raise TimeoutError("launch timeout gBrowser")
        return object()

    def __exit__(self, *a):
        return False


class LaunchRetryGateTest(unittest.TestCase):
    def setUp(self):
        FakeCamoufox.instances = 0
        FakeCamoufox.fail_times = 0
        FakeCamoufox.last_kwargs = None

    def test_retry_holds_and_releases_gate_per_attempt(self):
        FakeCamoufox.fail_times = 1
        events = []

        class Gate:
            def acquire(self):
                events.append("acquire")
                return True

            def release(self):
                events.append("release")

        mgr, ctx = uiv_runner.launch_camoufox_with_retry(
            {"timeout": uiv_runner.LAUNCH_TIMEOUT_MS}, "/tmp/p",
            lambda m: None, sleep_fn=lambda s: None,
            camoufox_cls=FakeCamoufox, gate=Gate())
        self.assertEqual(events, ["acquire", "release",
                                  "acquire", "release"])
        self.assertEqual(FakeCamoufox.last_kwargs["timeout"],
                         90_000)

    def test_launch_timeout_wired_in_run_flow(self):
        self.assertEqual(uiv_runner.LAUNCH_TIMEOUT_MS, 90_000)
        text = (ROOT / "uiv_runner.py").read_text(encoding="utf-8")
        self.assertIn("timeout=LAUNCH_TIMEOUT_MS", text)

    def test_no_gate_without_env_still_retries(self):
        FakeCamoufox.fail_times = 2
        mgr, ctx = uiv_runner.launch_camoufox_with_retry(
            {}, "/tmp/p", lambda m: None,
            sleep_fn=lambda s: None, camoufox_cls=FakeCamoufox)
        self.assertEqual(FakeCamoufox.instances, 3)


# ---------------------------------------------------------------- eskalasi v4
class FakePage:
    def __init__(self, name="p"):
        self.name = name
        self.closed = False
        self.gotos = []
        self.url = "https://example.com/"

    def close(self):
        self.closed = True

    def is_closed(self):
        return self.closed

    def goto(self, url, **kw):
        self.gotos.append(url)
        self.url = url


class FakeDriverV4:
    def __init__(self):
        self.page = FakePage("main")
        self.s4_page = FakePage("s4")
        self.warm_tab = None
        self.profile_dir = "/tmp/profile-x"
        self.logs = []
        self._last_call = {"tab": "-", "op": "-", "detail": "",
                           "started": 0.0, "done": 0.0}

    def log(self, m):
        self.logs.append(m)

    # salinan metode diagnosis driver asli
    def note_call_start(self, tab, op, detail=""):
        self._last_call = {"tab": tab, "op": op,
                           "detail": str(detail)[:120],
                           "started": time.time(), "done": 0.0}

    def note_call_end(self):
        self._last_call = {**self._last_call,
                           "done": time.time()}

    def last_call_diag(self, now=None):
        now = time.time() if now is None else now
        c = dict(self._last_call)
        c["in_flight"] = bool(c["started"]) and not c["done"]
        c["age_s"] = (now - c["started"]) if c["started"] else 0.0
        return c


class EscalateV4Test(unittest.TestCase):
    def setUp(self):
        self.killed = []
        self._orig_kill = uiv_runner._kill_orphan_profile_processes
        self._orig_clear = uiv_runner._clear_stale_profile_locks
        uiv_runner._kill_orphan_profile_processes = (
            lambda p, log=None: self.killed.append(p) or 3)
        uiv_runner._clear_stale_profile_locks = lambda p: None

    def tearDown(self):
        uiv_runner._kill_orphan_profile_processes = self._orig_kill
        uiv_runner._clear_stale_profile_locks = self._orig_clear

    def test_diag_tracks_in_flight_and_done(self):
        d = FakeDriverV4()
        d.note_call_start("s4", "klik", "(64, 995)")
        diag = d.last_call_diag()
        self.assertTrue(diag["in_flight"])
        self.assertEqual(diag["tab"], "s4")
        self.assertEqual(diag["op"], "klik")
        d.note_call_end()
        self.assertFalse(d.last_call_diag()["in_flight"])

    def test_stage1_s4_hang_navigates_s4_keeper_stays(self):
        d = FakeDriverV4()
        d.note_call_start("s4", "klik", "(64, 995)")
        uiv_runner._escalate_stuck(d, stage=1)
        self.assertEqual(d.s4_page.gotos, ["about:blank"])
        self.assertFalse(d.s4_page.closed)
        self.assertFalse(d.page.closed)
        self.assertEqual(self.killed, [])

    def test_stage1_main_hang_closes_main_keeper_stays(self):
        d = FakeDriverV4()
        d.note_call_start("utama", "resize")
        uiv_runner._escalate_stuck(d, stage=1)
        self.assertTrue(d.page.closed)
        self.assertFalse(d.s4_page.closed)
        self.assertEqual(d.s4_page.gotos, [])

    def test_stage1_no_in_flight_closes_main(self):
        d = FakeDriverV4()
        d.note_call_start("utama", "sleep")
        d.note_call_end()
        uiv_runner._escalate_stuck(d, stage=1)
        self.assertTrue(d.page.closed)
        self.assertFalse(d.s4_page.closed)

    def test_stage2_s4_hang_closes_s4_only(self):
        d = FakeDriverV4()
        d.note_call_start("s4", "goto", "https://dev.to/x")
        uiv_runner._escalate_stuck(d, stage=2)
        self.assertTrue(d.s4_page.closed)
        self.assertFalse(d.page.closed)
        self.assertEqual(self.killed, [])

    def test_stage2_main_hang_kills_browser_processes(self):
        # Bukti tahap 12: panggilan utama level window (resize)
        # tidak putus oleh tutup tab — hanya kematian proses.
        d = FakeDriverV4()
        d.note_call_start("utama", "resize")
        uiv_runner._escalate_stuck(d, stage=2)
        self.assertEqual(self.killed, ["/tmp/profile-x"])
        self.assertFalse(d.s4_page.closed)

    def test_stage3_kills_browser_processes(self):
        d = FakeDriverV4()
        d.note_call_start("s4", "evaluate")
        uiv_runner._escalate_stuck(d, stage=3)
        self.assertEqual(self.killed, ["/tmp/profile-x"])

    def test_watchdog_logs_diagnosis_and_stages(self):
        text = (ROOT / "uiv_runner.py").read_text(encoding="utf-8")
        wd = text.split("def stuck_watchdog", 1)[1].split(
            "def _recover_stuck_page", 1)[0]
        self.assertIn("diagnosis:", wd)
        self.assertIn("_escalate_stuck(driver, stage=1", wd)
        # Perbaikan 12 browser: jeda tahap kini per-tahap lewat
        # _escalation_wait (90/150 dtk), bukan satu ESCALATE_STAGE_S.
        self.assertIn("_escalation_wait(stage)", wd)
        self.assertIn("SIG_HANG_GRACE_S", wd)
        self.assertNotIn("driver.page.close()", wd)


# ---------------------------------------------------------------- jembatan
class ScriptedPage:
    """page.evaluate gagal sesuai skrip lalu berhasil."""

    def __init__(self, failures, result=42):
        self.failures = list(failures)
        self.result = result
        self.calls = 0
        self.url = "https://www.youtube.com/"

    def evaluate(self, code):
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        return self.result


def make_driver(page):
    d = uiv_runner.UivDriver.__new__(uiv_runner.UivDriver)
    d.context = None
    d.page = page
    d.data_sources = {}
    d.log_fp = None
    d.log_sink = None
    d.vars = {"!TIMEOUT_PAGELOAD": 60, "!TIMEOUT_WAIT": 30}
    d.abort = threading.Event()
    d.abort_reason = ""
    d.session_started = time.time()
    d.loop_started = time.time()
    d.run_started = d.loop_started
    d.loop_active = False
    d.captcha_detected = False
    d.captcha_evidence = ""
    d.tag = "T"
    d.closed_by_script = False
    d._logs = []
    d.log_sink = d._logs.append
    return d


class BridgeRetryTest(unittest.TestCase):
    def setUp(self):
        self._orig_sleep = uiv_runner.time.sleep
        uiv_runner.time.sleep = lambda s: None

    def tearDown(self):
        uiv_runner.time.sleep = self._orig_sleep

    def test_read_evaluate_retries_internal_error_then_succeeds(self):
        page = ScriptedPage([
            Exception("InternalError: too much recursion"),
            Exception("Protocol error (Runtime.callFunctionOn)"),
        ])
        d = make_driver(page)
        out = d._evaluate("() => { return 42; }")
        self.assertEqual(out, "42")
        self.assertEqual(page.calls, 3)

    def test_read_evaluate_exhausted_returns_undefined(self):
        page = ScriptedPage([
            Exception("InternalError: x")] * 3)
        d = make_driver(page)
        out = d._evaluate("() => { return 42; }")
        self.assertEqual(out, uiv_runner.UNDEFINED)
        self.assertEqual(page.calls, 3)
        self.assertTrue(any("jembatan gagal" in m
                            for m in d._logs))

    def test_action_evaluate_never_retried(self):
        # Klik bisa dobel bila di-retry buta: satu percobaan,
        # lalu UNDEFINED supaya makro membaca ulang halaman.
        page = ScriptedPage([Exception("InternalError: x")])
        d = make_driver(page)
        out = d._evaluate(
            "() => { document.querySelector('a').click(); }")
        self.assertEqual(out, uiv_runner.UNDEFINED)
        self.assertEqual(page.calls, 1)

    def test_syntax_error_still_raises(self):
        page = ScriptedPage([Exception("SyntaxError: bad")])
        d = make_driver(page)
        with self.assertRaises(RuntimeError):
            d._evaluate("() => { return 1; }")
        self.assertEqual(page.calls, 1)

    def test_transient_context_read_retries_then_undefined(self):
        page = ScriptedPage([
            Exception("Execution context was destroyed")] * 3)
        d = make_driver(page)
        out = d._evaluate("() => { return 1; }")
        self.assertEqual(out, uiv_runner.UNDEFINED)
        self.assertEqual(page.calls, 3)

    def test_action_classification(self):
        self.assertTrue(uiv_runner._evaluate_is_action(
            "el.click()"))
        self.assertTrue(uiv_runner._evaluate_is_action(
            "location.href = 'https://x'"))
        self.assertTrue(uiv_runner._evaluate_is_action(
            "history.back()"))
        self.assertFalse(uiv_runner._evaluate_is_action(
            "return document.title"))
        self.assertFalse(uiv_runner._evaluate_is_action(
            "document.querySelectorAll('a').length"))


if __name__ == "__main__":
    unittest.main()

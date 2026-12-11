import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "uiv_runner.py"


class StuckHeartbeatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = SRC.read_text(encoding="utf-8")

    def test_find_and_role_loops_mark_progress(self):
        # v8: loop find/role menyampel tanda tangan kemajuan
        # nyata (bukan memajukan heartbeat per binding).
        find_block = self.text.split("def _find", 1)[1].split(
            "def _get_by_role", 1)[0]
        role_block = self.text.split("def _get_by_role", 1)[1].split(
            "def _clamp_xy", 1)[0]
        self.assertIn("self._sample_progress_signature()", find_block)
        self.assertIn("self._s4_pump()", find_block)
        self.assertIn("self._sample_progress_signature()", role_block)
        self.assertIn("self._s4_pump()", role_block)
        self.assertIn("FIND_MAX_TIMEOUT_S", find_block)

    def test_s4_pump_marks_progress_and_goto_is_bounded(self):
        pump_block = self.text.split("def _s4_pump", 1)[1].split(
            "def _sleep_plain", 1)[0]
        self.assertIn("self.mark_progress()", pump_block)
        self.assertIn("finally:", pump_block)
        s4_block = self.text.split(
            "class S4TabController", 1)[1].split("def _inject_js", 1)[0]
        self.assertNotIn("timeout=30000", s4_block)
        self.assertIn('wait_until="commit"', s4_block)
        self.assertIn("tab Script 4 tertutup", s4_block)

    def test_watchdog_rechecks_progress_and_closes_s4_tab(self):
        wd_block = self.text.split("def stuck_watchdog", 1)[1].split(
            "def _recover_stuck_page", 1)[0]
        self.assertIn("kemajuan terdeteksi lagi", wd_block)
        # Perbaikan tahap 8b: eskalasi lewat _escalate_stuck,
        # bukan driver.page.close() langsung.
        self.assertIn("_escalate_stuck(driver, stage=1", wd_block)
        esc_block = self.text.split(
            "def _escalate_stuck", 1)[1].split(
            "def stuck_watchdog", 1)[0]
        # Eskalasi v4 (tahap 12-R3): berbasis diagnosis
        # panggilan terakhir — S4 menggantung dinavigasi ulang
        # (penjaga tidak ditutup), utama menggantung ditutup
        # tabnya, tahap terakhir membunuh proses browser.
        # new_page dari thread watchdog tetap dilarang
        # (deadlock 8b-r2 W04).
        self.assertIn("_keeper_pages(driver)", esc_block)
        self.assertIn('hang_tab == "s4"', esc_block)
        self.assertIn("about:blank", esc_block)
        self.assertIn("_kill_orphan_profile_processes", esc_block)
        self.assertNotIn("context.new_page", esc_block)
        self.assertIn("diagnosis:", wd_block)


if __name__ == "__main__":
    unittest.main()

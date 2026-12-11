"""Tes toleransi proxy_watchdog (diagnosis Ron 2026-11-27).

Dua run 27 Nov gugur di menit ~32 karena cek exit IP gagal 4x
beruntun (60 dtk) saat jalur exit proxy outage — padahal proxy
hidup lagi sesudahnya. Sejak perbaikan ini toleransinya 8x gagal
beruntun (120 dtk) dan cek punya DUA jalur yang jalan (manual
SOCKS5 + httpx; yang kedua dulu mati diam-diam karena paket
`socksio` tidak terpasang di venv).

Tes memakai fetch + sleep palsu supaya cepat (tanpa jaringan dan
tanpa menunggu 120 dtk sungguhan).
"""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import watchdog as watchdog_mod  # noqa: E402
import uiv_runner as ur  # noqa: E402


class FakeDriver:
    def __init__(self):
        self.abort = threading.Event()
        self.abort_reason = ""
        self.logs = []

    def log(self, msg):
        self.logs.append(msg)


def _run_watchdog(results, expected="1.2.3.4"):
    """Jalankan proxy_watchdog dengan fetch palsu.

    results: daftar hasil fetch berurutan (None = gagal). Setelah
    daftar habis, fetch menandai abort supaya loop berhenti (bukan
    keputusan watchdog). Mengembalikan (driver, jumlah_panggilan).
    """
    calls = {"n": 0}
    driver = FakeDriver()

    def fake_fetch(url):
        calls["n"] += 1
        if calls["n"] > len(results):
            driver.abort.set()
            return expected
        return results[calls["n"] - 1]

    with mock.patch.object(watchdog_mod, "fetch_exit_ip",
                           side_effect=fake_fetch):
        with mock.patch.object(ur.time, "sleep", lambda s: None):
            # §20.6: heartbeat watchdog tidak boleh menulis file
            # asli saat tes (isinya data palsu).
            with tempfile.TemporaryDirectory() as td:
                with mock.patch.object(
                        ur, "HEARTBEAT_FILE",
                        Path(td) / "hb.json"):
                    ur.proxy_watchdog(driver, "socks5://u:p@h:1",
                                     expected)
    return driver, calls["n"]


class TestWatchdogToleransi(unittest.TestCase):
    def test_toleransi_8_gagal_beruntun(self):
        self.assertEqual(ur.PROXY_WATCHDOG_MAX_FAILS, 8,
                         "toleransi harus 8x gagal = 120 dtk")

    def test_delapan_gagal_beruntun_mematikan_run(self):
        driver, n = _run_watchdog([None] * 8)
        self.assertTrue(driver.abort.is_set())
        self.assertIn("proxy berubah/mati", driver.abort_reason)
        self.assertEqual(n, 8)

    def test_tujuh_gagal_lalu_sukses_tidak_mematikan(self):
        # 7 gagal + 1 sukses = fails reset ke 0; abort TIDAK boleh
        # datang dari watchdog (abort di sini hanya stopper tes).
        driver, n = _run_watchdog([None] * 7 + ["1.2.3.4"])
        self.assertEqual(driver.abort_reason, "",
                         "7 gagal + sukses tidak boleh mematikan run")
        self.assertEqual(n, 9)  # 8 hasil + 1 panggilan stopper

    def test_ip_berubah_juga_dihitung_gagal(self):
        driver, _n = _run_watchdog(["9.9.9.9"] * 8)
        self.assertTrue(driver.abort.is_set())
        self.assertIn("9.9.9.9", driver.abort_reason)


if __name__ == "__main__":
    unittest.main(verbosity=2)

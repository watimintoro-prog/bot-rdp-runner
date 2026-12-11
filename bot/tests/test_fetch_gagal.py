"""Tes v7: error fetch shopsocks tidak membunuh worker.

Audit flow 9 Des 2026: _panggil_fetch tanpa try/except membuat
error HTTP/timeout naik ke except luar worker -> RUN GAGAL -> thread
worker mati permanen. Fetch satuan pertama terjadi di profile
ke-(n+1), jadi gejalanya persis "9 profile selesai lalu bot berhenti
ambil proxy". Perbaikan: error diubah jadi ([], raw) supaya worker
memperlakukan sebagai IP gugur dan retry.

Juga: penanda cap habis (_raw_cap_habis) dan sisa cap
(shopsocks_client.sisa_cap_hari_ini) untuk peringatan target vs cap.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import layar_awal
import shopsocks_client


class _SCGagal:
    @staticmethod
    def fetch_proxies(**kwargs):
        raise RuntimeError("HTTP 503 dari shopsocks (simulasi)")


class _SCTimeout:
    @staticmethod
    def fetch_proxies(**kwargs):
        raise TimeoutError("timed out (simulasi)")


class _SCBerhasil:
    @staticmethod
    def fetch_proxies(**kwargs):
        return ["proxy-simulasi"], {"success": True}


CFG = {"sock_type": "residential", "level": "1",
       "shopsocks_user_name": "user-uji",
       "shopsocks_api_token": "token-uji"}


class TestFetchGagal(unittest.TestCase):
    def test_error_http_jadi_kosong_bukan_exception(self):
        proxies, raw = layar_awal.LayarAwal._panggil_fetch(
            _SCGagal, "US", CFG)
        self.assertEqual(proxies, [])
        self.assertFalse(raw["success"])
        self.assertTrue(raw["fetch_error"])
        self.assertIn("fetch gagal", raw["message"])
        self.assertIn("RuntimeError", raw["message"])

    def test_timeout_jadi_kosong_bukan_exception(self):
        proxies, raw = layar_awal.LayarAwal._panggil_fetch(
            _SCTimeout, "US", CFG)
        self.assertEqual(proxies, [])
        self.assertTrue(raw["fetch_error"])

    def test_berhasil_tetap_diteruskan(self):
        proxies, raw = layar_awal.LayarAwal._panggil_fetch(
            _SCBerhasil, "US", CFG)
        self.assertEqual(proxies, ["proxy-simulasi"])
        self.assertTrue(raw["success"])

    def test_pesan_error_tidak_membocorkan_token(self):
        _proxies, raw = layar_awal.LayarAwal._panggil_fetch(
            _SCGagal, "US", CFG)
        self.assertNotIn("token-uji", raw["message"])


class TestCapHabis(unittest.TestCase):
    def test_pesan_cap_terdeteksi(self):
        raw = {"success": False,
               "message": "batas 150 proxy/hari (aturan Ron) "
                          "tercapai — fetch tidak dilakukan"}
        self.assertTrue(layar_awal._raw_cap_habis(raw))

    def test_pesan_lain_bukan_cap(self):
        self.assertFalse(layar_awal._raw_cap_habis(
            {"success": False, "message": "fetch gagal (x)"}))
        self.assertFalse(layar_awal._raw_cap_habis(None))
        self.assertFalse(layar_awal._raw_cap_habis({"success": True}))

    def test_sisa_cap_konsisten(self):
        sisa = shopsocks_client.sisa_cap_hari_ini()
        self.assertGreaterEqual(sisa, 0)
        self.assertLessEqual(sisa, shopsocks_client.MAX_FETCH_PER_DAY)
        self.assertEqual(
            sisa,
            max(0, shopsocks_client.MAX_FETCH_PER_DAY
                - shopsocks_client.hitung_fetch_hari_ini()))


if __name__ == "__main__":
    unittest.main()

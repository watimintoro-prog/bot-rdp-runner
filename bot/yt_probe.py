#!/usr/bin/env python3
"""Probe YouTube lewat proxy (perintah Ron 8 Des 2026 08:35 WIB).

"Chapta ip di flag itu ilangin aja. Gausah di flag. Tetep gunain
aja. Yg penting bisa untuk buka yt" — captcha TIDAK lagi mem-FLAG
IP. Sesudah captcha terdeteksi, penentu IP dipertahankan atau
rotasi adalah: YouTube bisa dibuka lewat proxy yang sama atau
tidak. Modul ini menjawab pertanyaan itu:

  probe_youtube(proxy_url) -> (True, detail)  bila youtube.com
      termuat (HTTP 200 + penanda halaman YouTube) dan bukan
      halaman blokir/captcha.
  -> (False, detail) bila timeout, HTTP bukan 200, redirect
      /sorry/, atau penanda blokir ("unusual traffic" dsb.).

Dipakai runner CLI (uiv_runner._tangani_captcha_cli), GUI
(layar_awal._rekam_captcha), dan loop VM sebagai CLI:

    python yt_probe.py    # baca shopsocks_raw.json seperti
                          # probe_proxy.py; exit 0 = YT OK,
                          # exit 1 = YT tidak bisa dibuka

CLI memakai deadline keras menyeluruh (pola probe_proxy.py):
socket gateway yang menggantung tidak boleh menahan loop.
"""
import json
import os
import sys
import threading
from pathlib import Path

BOT = Path(__file__).resolve().parent
sys.path.insert(0, str(BOT))

RAW_FILE = BOT / "shopsocks_raw.json"
YT_URL = "https://www.youtube.com/"

# Penanda halaman blokir/captcha Google. "captcha" polos SENGAJA
# tidak dipakai: HTML YouTube normal memuat string itu di konfigurasi
# JS-nya — yang dihitung hanya penanda blokir yang spesifik.
_BLOCKED_MARKERS = (
    "/sorry/",
    "unusual traffic",
    "are you a robot",
    "systems have detected",
    "our systems have detected",
)
# Penanda halaman YouTube benar-benar termuat (termasuk halaman
# consent wilayah — itu tetap berarti YT bisa dibuka).
_OK_MARKERS = (
    "ytinitialdata",
    "<title>youtube",
    "before you continue to youtube",
    "youtube.com",
)

DEFAULT_DEADLINE_S = 60.0
_USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) "
               "Gecko/20100101 Firefox/128.0")


def _fetch(proxy_url: str, timeout: float):
    """GET youtube.com lewat proxy. Kembalikan (status, url_akhir,
    teks). Melempar bila jaringan gagal — pemanggil yang menilai."""
    import httpx

    with httpx.Client(proxy=proxy_url, timeout=timeout,
                      follow_redirects=True,
                      headers={"User-Agent": _USER_AGENT}) as client:
        r = client.get(YT_URL)
        return r.status_code, str(r.url), r.text[:300_000]


def probe_youtube(proxy_url: str, timeout: float = 20.0,
                  attempts: int = 2, _fetch_fn=None):
    """Bisa YouTube dibuka lewat proxy ini? Kembalikan (ok, detail).

    ok=True hanya bila HTTP 200, URL akhir bukan /sorry/, badan
    halaman memuat penanda YouTube, dan tidak ada penanda blokir.
    Proxy kosong / semua percobaan gagal -> (False, ...) — YT tidak
    bisa diverifikasi berarti tidak bisa dibuka (rotasi, tanpa FLAG).
    _fetch_fn disuntik tes supaya tidak ada jaringan sungguhan.
    """
    if not proxy_url:
        return False, ("proxy URL kosong — YouTube tidak bisa "
                       "diverifikasi")
    fetch = _fetch_fn or _fetch
    last = "tidak ada percobaan"
    for i in range(max(1, attempts)):
        try:
            status, final_url, text = fetch(proxy_url, timeout)
        except Exception as exc:
            last = f"percobaan {i + 1}: {type(exc).__name__}: {exc}"
            continue
        low_url = (final_url or "").lower()
        low_text = (text or "").lower()
        if status != 200:
            last = f"percobaan {i + 1}: HTTP {status} ({final_url})"
            continue
        blocked = next((m for m in _BLOCKED_MARKERS
                        if m in low_url or m in low_text), None)
        if blocked:
            return False, (f"halaman blokir/captcha (penanda "
                           f"{blocked!r}, URL akhir {final_url})")
        if any(m in low_text for m in _OK_MARKERS) \
                or "youtube.com" in low_url:
            return True, (f"youtube.com termuat (HTTP 200, "
                          f"URL akhir {final_url})")
        last = (f"percobaan {i + 1}: HTTP 200 tapi penanda "
                f"YouTube tidak ditemukan ({final_url})")
    return False, f"YouTube tidak bisa dibuka — {last}"


def _deadline_s() -> float:
    try:
        v = float(os.environ.get("YT_PROBE_DEADLINE_S", ""))
    except ValueError:
        return DEFAULT_DEADLINE_S
    return v if v > 0 else DEFAULT_DEADLINE_S


def _probe_with_deadline(url: str, deadline: float):
    """probe_youtube dengan batas waktu keras menyeluruh (pola
    probe_proxy.py): thread daemon + os._exit(1) bila menggantung."""
    box: dict = {}

    def work():
        try:
            box["hasil"] = probe_youtube(url)
        except Exception as exc:
            box["hasil"] = (False, f"probe gagal: {exc}")

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(deadline)
    if t.is_alive():
        print(f"probe YouTube timeout: tidak ada hasil dalam "
              f"{deadline:g} dtk — YT dianggap tidak bisa dibuka",
              file=sys.stderr, flush=True)
        os._exit(1)
    return box.get("hasil", (False, "probe tanpa hasil"))


def main() -> int:
    try:
        raw = json.loads(RAW_FILE.read_text(encoding="utf-8"))
    except Exception:
        print("probe YouTube: shopsocks_raw.json tidak terbaca — "
              "YT tidak bisa diverifikasi", flush=True)
        return 1
    import shopsocks_client

    found = shopsocks_client._find_proxies(raw)
    if not found:
        print("probe YouTube: tidak ada proxy di file sesi — "
              "YT tidak bisa diverifikasi", flush=True)
        return 1
    ok, detail = _probe_with_deadline(found[0].url(), _deadline_s())
    print(f"probe YouTube: {'OK' if ok else 'GAGAL'} — {detail}",
          flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

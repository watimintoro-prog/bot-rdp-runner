#!/usr/bin/env python3
"""Probe proxy pegangan (aturan Ron 6 Des 19:28 WIB).

"Kalau proxy masih aktif, aktifin lagi dan mulai bot. Tapi kalau
proxy udah mati ya ganti yg baru." Loop memanggil probe ini sebelum
memakai ulang proxy pegangan (termasuk sesudah VM restart): exit 0 +
cetak exit IP bila proxy masih aktif; exit 1 bila mati/tidak ada.
Pakai fetch_exit_ip_patient (3 percobaan) — nyatakan mati hanya
setelah semua percobaan gagal.

Deadline keras (7 Des 2026): probe pernah menggantung ±39 menit di
socket gateway tanpa data (kemungkinan ditahan lapisan persetujuan
jaringan runtime) sampai guard membunuh prosesnya — timeout
per-socket tidak menolong. Sekarang satu pemanggilan probe dibatasi
DEADLINE detik menyeluruh: lewat batas, probe keluar exit 1
(dianggap mati) apa pun penyebab hang-nya.
"""
import json
import os
import sys
import threading
from pathlib import Path

BOT = Path(__file__).resolve().parent
sys.path.insert(0, str(BOT))

import shopsocks_client
import watchdog

RAW_FILE = BOT / "shopsocks_raw.json"

# 90 dtk: proxy sehat menjawab 2-5 dtk; proxy mati-ditolak ~11 dtk;
# retry patient (3x) untuk sesi yang baru aktif selesai jauh di
# bawah 90 dtk. Proxy blackhole yang menerima koneksi tapi tak
# pernah membalas dinyatakan mati di batas ini — menunggu percobaan
# ketiganya tidak mengubah vonis, hanya membuang waktu loop.
# Env PROBE_DEADLINE_S menimpa (dipakai tes hang).
DEFAULT_DEADLINE_S = 90.0


def _deadline_s() -> float:
    try:
        v = float(os.environ.get("PROBE_DEADLINE_S", ""))
    except ValueError:
        return DEFAULT_DEADLINE_S
    return v if v > 0 else DEFAULT_DEADLINE_S


def _probe_with_deadline(url: str, deadline: float) -> str | None:
    """fetch_exit_ip_patient dengan batas waktu keras menyeluruh.

    Kerja jaringan jalan di thread daemon; thread utama menunggu
    paling lama `deadline` detik. Bila thread kerja masih hidup
    sesudah itu (socket/DNS/lapisan jaringan menggantung), proses
    diakhiri paksa dengan os._exit(1) — satu-satunya cara yang
    menjamin proses berakhir walau thread kerja terjebak di
    panggilan C yang tidak pernah kembali.
    """
    box: dict = {}

    def work():
        try:
            box["ip"] = watchdog.fetch_exit_ip_patient(url)
        except Exception:
            box["ip"] = None

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(deadline)
    if t.is_alive():
        print(f"probe timeout: tidak ada hasil dalam {deadline:g} dtk "
              f"— proxy dianggap mati", file=sys.stderr, flush=True)
        os._exit(1)
    return box.get("ip")


def _expected_exit(raw) -> str | None:
    """Exit IP yang dijanjikan fetch shopsocks (field ip_real), bila ada.

    Kasus 8 Des 2026 20:00 WIB: sesi proxy pegangan berputar exit
    sendiri dari Austin US (136.49.100.77) ke Thailand (1.0.140.6)
    di tengah putaran. Probe lama hanya memeriksa "ada exit IP",
    jadi exit Thailand dinyatakan AKTIF dan Script 4 lanjut di GEO
    yang salah — impresinya mengotori sel H1 US. Runner utama sudah
    memperlakukan exit berubah sebagai abort; probe kini konsisten:
    exit hasil probe yang berbeda dari ip_real fetch = proxy berubah,
    dinyatakan mati supaya loop fetch proxy segar sesuai negara
    pegangan. Tanpa ip_real di raw (bentuk lama/stub tes), perilaku
    lama dipertahankan.
    """
    stack = [raw]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            v = node.get("ip_real")
            if isinstance(v, str) and shopsocks_client._valid_host(v):
                return v
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return None


def main() -> int:
    try:
        raw = json.loads(RAW_FILE.read_text(encoding="utf-8"))
    except Exception:
        return 1
    found = shopsocks_client._find_proxies(raw)
    if not found:
        return 1
    ip = _probe_with_deadline(found[0].url(), _deadline_s())
    if not ip:
        return 1
    expected = _expected_exit(raw)
    if expected and ip != expected:
        print(f"probe: exit berubah {expected} -> {ip} — proxy "
              f"dianggap mati, fetch segar", file=sys.stderr, flush=True)
        return 1
    print(ip)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

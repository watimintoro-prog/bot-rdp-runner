"""Jalanin 9 browser paralel di Windows sampai proxy masing-masing mati.

Tes beban konfigurasi PC Ron: 9 worker Camoufox sekaligus, tiap worker
1 proxy shopsocks US sendiri, tab Script 4 aktif. Slot berhenti bila
proxy-nya mati/berubah (watchdog runner menghentikan run) — tidak ada
fetch pengganti: 9 proxy saja. Slot yang menyelesaikan putaran dengan
proxy masih hidup diulang putaran berikutnya sampai proxy mati atau
batas global tercapai.

Jalankan dari folder bot/: python ../tests-windows/jalanin_9browser.py
Kredensial dari env SHOPSOCKS_USER_NAME / SHOPSOCKS_API_TOKEN.
Log per slot: ../slot-W0N.log ; ringkasan: ../ringkasan-9browser.txt
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bot"))

from shopsocks_client import fetch_proxies  # noqa: E402

JUMLAH_SLOT = 9
BATAS_GLOBAL_DETIK = 5 * 3600  # 5 jam
PUTARAN_PER_RUN = 14


def url_proxy(it: dict) -> str:
    sock = str(it.get("sock_ip") or "")
    host, _, port = sock.partition(":")
    port = port or "1080"
    user = it.get("user_name") or ""
    pw = it.get("password") or ""
    return (f"socks5://{user}:{pw}@{host}:{port}" if user
            else f"socks5://{host}:{port}")


def main() -> int:
    user = os.environ.get("SHOPSOCKS_USER_NAME", "")
    token = os.environ.get("SHOPSOCKS_API_TOKEN", "")
    if not user or not token:
        print("GAGAL: kredensial shopsocks tidak ada di env", flush=True)
        return 1

    proxies, raw = fetch_proxies(country="US", sock_type="residential",
                                 level="1", qty=str(JUMLAH_SLOT),
                                 user_name=user, api_token=token)
    items = raw.get("response", []) if isinstance(raw, dict) else []
    if len(items) < JUMLAH_SLOT:
        print(f"GAGAL: hanya dapat {len(items)} proxy dari {JUMLAH_SLOT}",
              flush=True)
        return 1

    bot_dir = Path.cwd()
    slots = []
    for i in range(JUMLAH_SLOT):
        tag = f"W{i + 1:02d}"
        it = items[i]
        slots.append({
            "tag": tag,
            "url": url_proxy(it),
            "exit": it.get("ip_real"),
            "city": it.get("city"),
            "proc": None,
            "run_ke": 0,
            "mati": False,
            "alasan": "",
            "mulai": time.time(),
            "mati_pada": None,
        })
        print(f"[{tag}] proxy siap exit {it.get('ip_real')} "
              f"{it.get('city')} {it.get('country')}", flush=True)

    def mulai_slot(s: dict) -> None:
        s["run_ke"] += 1
        log = bot_dir.parent / f"slot-{s['tag']}.log"
        cmd = [sys.executable, "uiv_runner.py",
               "--data-dir", "pusaka",
               "--loops", str(PUTARAN_PER_RUN),
               "--proxy-url", s["url"],
               "--profile-dir", f"profile-{s['tag']}",
               "--log-file", str(log),
               "--tag", s["tag"],
               "--s4-tab"]
        s["proc"] = subprocess.Popen(
            cmd, cwd=str(bot_dir),
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        print(f"[{s['tag']}] run ke-{s['run_ke']} dimulai "
              f"(pid {s['proc'].pid})", flush=True)

    for s in slots:
        mulai_slot(s)
        time.sleep(5)  # stagger start supaya tidak berebut CPU

    t0 = time.time()
    while time.time() - t0 < BATAS_GLOBAL_DETIK:
        hidup = 0
        for s in slots:
            if s["mati"]:
                continue
            rc = s["proc"].poll()
            if rc is None:
                hidup += 1
                continue
            # Runner berhenti: cek apakah karena proxy mati/berubah.
            log = bot_dir.parent / f"slot-{s['tag']}.log"
            teks = ""
            try:
                teks = log.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                pass
            ekor = teks[-4000:]
            if "proxy berubah/mati" in ekor or "Proxy sesi mati" in ekor:
                s["mati"] = True
                s["alasan"] = "proxy mati/berubah (watchdog)"
                s["mati_pada"] = time.time()
                print(f"[{s['tag']}] PROXY MATI sesudah "
                      f"{int(s['mati_pada'] - s['mulai'])} dtk", flush=True)
            elif "TARGET" in ekor and "TERCAPAI" in ekor or "berhasil=" in ekor:
                print(f"[{s['tag']}] putaran selesai, proxy masih "
                      f"hidup — ulang run berikutnya", flush=True)
                mulai_slot(s)
                hidup += 1
            else:
                # Berhenti tanpa penanda proxy: anggap slot selesai
                # (jangan loop tanpa batas pada error tak dikenal).
                s["mati"] = True
                s["alasan"] = f"runner berhenti rc={rc} tanpa penanda proxy"
                s["mati_pada"] = time.time()
                print(f"[{s['tag']}] berhenti: {s['alasan']}", flush=True)
        if hidup == 0:
            break
        time.sleep(20)

    # Batas global: hentikan yang masih jalan.
    for s in slots:
        if not s["mati"] and s["proc"] and s["proc"].poll() is None:
            s["proc"].terminate()
            s["alasan"] = "batas global 5 jam tercapai, proxy masih hidup"
            s["mati_pada"] = time.time()

    baris = ["RINGKASAN 9 BROWSER — sampai proxy mati"]
    total_mendarat = 0
    for s in slots:
        log = bot_dir.parent / f"slot-{s['tag']}.log"
        mendarat = 0
        try:
            mendarat = log.read_text(
                encoding="utf-8", errors="ignore").count("mendarat di target")
        except Exception:
            pass
        total_mendarat += mendarat
        umur = int((s["mati_pada"] or time.time()) - s["mulai"])
        baris.append(
            f"{s['tag']}: exit {s['exit']} {s['city']} | umur {umur} dtk "
            f"| run {s['run_ke']}x | Script 4 mendarat {mendarat}x "
            f"| akhir: {s['alasan'] or 'masih hidup'}")
    baris.append(f"TOTAL Script 4 mendarat: {total_mendarat}")
    ringkasan = "\n".join(baris)
    (bot_dir.parent / "ringkasan-9browser.txt").write_text(
        ringkasan, encoding="utf-8")
    print(ringkasan, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

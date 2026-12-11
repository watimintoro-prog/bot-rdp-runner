"""BOT V3 — Script 4 mode volume PARALEL (5 Des 2026; perintah Ron
08:20 WIB: "Bangun dua duanya" — volume di VM Linux DAN paralel di
PC Windows Ron).

Satu ronde = ambil N proxy segar via API shopsocks5 -> jalankan N
worker uiv_runner.py SERENTAK, tiap worker SATU SESI VOLUME Script 4
(--script4-volume: 10-15 kunjungan, HARD CAP 15/sesi, dwell berlapis
70% pendek 20-40 dtk / 30% panjang 60-180 dtk, klik-through 5-20%
per sesi, referrer acak dari 10 sumber terbukti) -> tunggu semua
selesai -> hitung impresi/klik/CTR ronde itu ke penghitung harian ->
jeda acak 60-300 dtk -> ronde berikutnya. Berhenti bila file
run-script4-parallel-stop.txt ada, atau Ctrl+C (semua anak dimatikan).

Arsitektur SAMA dengan run_parallel.py yang sudah terbukti (satu sesi
per worker = satu proses runner; tiap worker profil + proxy + log
sendiri) — hanya master + flag + profil/log yang berbeda:
- master: flow_script4.js.json (HANYA 4.refer.js.json)
- flag: --script4-volume (tanpa nilai = acak 10-15 kunjungan/sesi)
- profil: profile-s4-NN (TERPISAH dari profil YT profile-uiv-NN)
- log: runs/par-logs/S4WNN.log (+ .out.log untuk stdout runner)
- jeda antar ronde: 60-300 dtk (bukan 60-180, sesi S4 lebih panjang)
- ronde apply CPM: dwell bounce/ekor + jeda 2-6 mnt antar kunjungan
  (sesi ~60-90 mnt) + klik-through 1-5% + cap harian (A11: minggu 1:
  200, minggu 2: 500, minggu 3: 1000) + diurnal (A8: tidak ada ronde
  baru 03:00-06:00 waktu setempat GEO target)

Kebutuhan file di folder bot (Windows): uiv_runner.py,
uiv_script4.py, links-script4.txt, referrer-sources.json,
shopsocks_client.py, atomic_json.py, anticaptcha.py, socks_relay.py
+ folder pusaka/ berisi 4.refer.js.json + flow_script4.js.json
(pusaka 1.agre/2.yt/3.click TIDAK dipakai mode ini, tapi boleh tetap
ada di folder pusaka/). Kredensial shopsocks dibaca dari
runner_config.json (shopsocks_user_name / shopsocks_api_token) —
diisi Ron di Settings layar awal, atau langsung di file itu.
Nilai tidak pernah dicetak.

Angka: 9 worker x ~12 kunjungan/sesi x ~6-8 sesi/jam/worker
(sesi 10-25 mnt + jeda) = ~700-1000+ kunjungan/jam bila semua
worker jalan; target 1000+/hari tercapai dalam 1-2 jam pertama,
loop jalan terus (tidak berhenti di 1000). Kebutuhan proxy: 1
proxy segar per worker per ronde (~9 proxy/ronde, ~50-70 proxy/jam).

Keamanan Adsterra (fokus Ron 5 Des 08:22 — di atas volume mentah):
CTR dijaga 1-5% oleh pick_links_volume (ronde apply CPM: tarif sesi
dijitter 0.01-0.05, cap keras <= 1 klik/sesi, guard harian mematikan
klik bila CTR harian >= 5% pada n >= 50); penghitung harian
(runs/script4-volume-count.json) mencatat impresi vs klik vs CTR
terpisah — bila CTR harian keluar dari 1-5%, TURUNKAN
CLICK_THROUGH_RANGE di uiv_script4.py (lihat SCRIPT4-SUMMARY.md
§12-§13).

Perbedaan dari run_parallel.py: --dry-run di sini TIDAK butuh
kredensial dan TIDAK fetch proxy (URL placeholder saja) — supaya
dry-run bisa dites tanpa akun shopsocks.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))

import shopsocks_client  # noqa: E402
import uiv_script4  # noqa: E402

STOP_FILE = APP_DIR / "run-script4-parallel-stop.txt"
PAR_LOG = APP_DIR / "run-script4-parallel.log"


def log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%F %T')}] {msg}"
    print(line, flush=True)
    try:
        with PAR_LOG.open("a", encoding="utf-8") as fp:
            fp.write(line + "\n")
    except OSError:
        pass


def load_creds(app_dir: Path = APP_DIR) -> tuple[str, str]:
    """(user_name, api_token) dari runner_config.json.

    Cermin run_parallel.load_creds — diduplikasi supaya skrip ini
    berdiri sendiri. Raises ValueError bila kosong.
    """
    cfg_path = app_dir / "runner_config.json"
    cfg: dict = {}
    if cfg_path.exists():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
    user = str(cfg.get("shopsocks_user_name") or "").strip()
    token = str(cfg.get("shopsocks_api_token") or "").strip()
    if not user or not token:
        raise ValueError(
            "Kredensial shopsocks kosong di runner_config.json "
            "(shopsocks_user_name / shopsocks_api_token). Isi dulu lewat "
            "Settings di layar awal (run.bat), atau langsung di file itu."
        )
    return user, token


def build_s4_worker_cmd(
    worker_no: int,
    proxy_url: str,
    data_dir: str,
    master: str,
    app_dir: Path = APP_DIR,
    geo: str = "CA",
) -> tuple[list[str], dict[str, str], Path, Path]:
    """Perintah + env + file stdout + file log untuk satu worker S4.
    Murni (tanpa efek samping) supaya bisa diuji tanpa browser."""
    tag = f"S4W{worker_no:02d}"
    profile_dir = app_dir / f"profile-s4-{worker_no:02d}"
    log_file = app_dir / "runs" / "par-logs" / f"{tag}.log"
    out_file = app_dir / "runs" / "par-logs" / f"{tag}.out.log"
    cmd = [
        sys.executable,
        str(app_dir / "uiv_runner.py"),
        "--data-dir", data_dir,
        "--master", master,
        "--loops", "1",
        "--proxy-url", proxy_url,
        "--profile-dir", str(profile_dir),
        "--log-file", str(log_file),
        "--tag", tag,
        "--script4-volume",
    ]
    env = dict(os.environ)
    # GEO proxy ronde ini (A13/N3: koherensi referrer-GEO + zona
    # diurnal) — uiv_script4.py membaca env ini saat injeksi.
    env["S4_GEO"] = geo
    if sys.platform != "win32":
        # Linux/VM: tiap worker display virtual sendiri (xvfb-run -a
        # memilih nomor display bebas) + ukuran virtual 1920x1080
        # (wajib — bug v12: display 1x1 membuat semua XMove 0,0).
        cmd = ["xvfb-run", "-a"] + cmd
        env["CAMOUFOX_VIRTUAL_DISPLAY_SIZE"] = "1920x1080"
    return cmd, env, out_file, log_file


def fetch_round(
    workers: int, country: str, user: str, token: str
) -> list[str]:
    """Ambil `workers` proxy segar; kembalikan daftar URL proxy."""
    proxies, _raw = shopsocks_client.fetch_proxies(
        country=country, sock_type="residential", level="1",
        qty=str(workers), user_name=user, api_token=token,
    )
    return [p.url() for p in proxies]


def run_s4_round(
    round_no: int,
    proxy_urls: list[str],
    data_dir: str,
    master: str,
    dry_run: bool = False,
    geo: str = "CA",
) -> tuple[dict[str, int], dict[str, tuple[Path, int]]]:
    """Jalankan satu ronde paralel S4.

    Kembalikan (results {tag: exit_code}, log_offsets {tag:
    (log_file, offset_byte_sebelum_ronde)}). Offset dipakai
    count_round supaya penghitung harian hanya membaca baris BARU
    ronde ini (file log worker menumpuk antar ronde).
    """
    results: dict[str, int] = {}
    offsets: dict[str, tuple[Path, int]] = {}
    procs: list[tuple[str, subprocess.Popen]] = []
    for i, url in enumerate(proxy_urls, start=1):
        tag = f"S4W{i:02d}"
        cmd, env, out_file, log_file = build_s4_worker_cmd(
            i, url, data_dir, master, geo=geo)
        offsets[tag] = (log_file,
                        log_file.stat().st_size
                        if log_file.exists() else 0)
        if dry_run:
            log(f"[dry-run] {tag} :: {' '.join(cmd)}")
            results[tag] = 0
            continue
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_fp = out_file.open("w", encoding="utf-8")
        try:
            proc = subprocess.Popen(
                cmd, env=env, stdout=out_fp, stderr=subprocess.STDOUT)
        except Exception as exc:
            log(f"Ronde {round_no} {tag}: gagal spawn ({exc})")
            out_fp.close()
            results[tag] = -1
            continue
        procs.append((tag, proc))
        log(f"Ronde {round_no} {tag}: jalan (pid {proc.pid})")
    for tag, proc in procs:
        try:
            code = proc.wait()
        except KeyboardInterrupt:
            raise
        results[tag] = code
        log(f"Ronde {round_no} {tag}: selesai exit={code}")
    return results, offsets


def count_round(offsets: dict[str, tuple[Path, int]]) -> dict:
    """Hitung impresi/klik ronde ini dari baris log BARU tiap worker
    (sejak offset) ke penghitung harian. Worker tanpa kunjungan
    (gagal start / gate ditolak) tidak dihitung sebagai sesi.
    Kembalikan dict counter terbaru (atau {} bila tidak ada kunjungan
    sama sekali di ronde ini)."""
    texts: list[str] = []
    sessions = 0
    for tag in sorted(offsets):
        log_file, offset = offsets[tag]
        try:
            blob = log_file.read_bytes()[offset:]
        except OSError:
            continue
        text = blob.decode("utf-8", errors="replace")
        m = uiv_script4.parse_session_log(text)
        if m["attempts"] > 0:
            texts.append(text)
            sessions += 1
    if not texts:
        return {}
    return uiv_script4.update_volume_count(
        "\n".join(texts), sessions=sessions)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="run_script4_parallel.py",
        description="Script 4 mode volume paralel: N browser headed "
                    "serentak, tiap worker 1 sesi volume (10-15 "
                    "kunjungan), ronde demi ronde sampai stop file ada.")
    ap.add_argument("--workers", type=int, default=9,
                    help="jumlah browser paralel (bawaan 9; sesuaikan "
                         "dengan RAM: 9 browser ~14GB, ideal RAM 16GB+)")
    ap.add_argument("--data-dir", default="pusaka",
                    help="folder script+data pusaka (bawaan pusaka/)")
    ap.add_argument("--master", default="flow_script4.js.json",
                    help="file master macro di data-dir")
    ap.add_argument("--country", default="CA",
                    help="kode negara proxy (bawaan CA)")
    ap.add_argument("--rounds", type=int, default=0,
                    help="jumlah ronde (0 = selamanya, bawaan 0)")
    ap.add_argument("--pause-min", type=int, default=60)
    ap.add_argument("--pause-max", type=int, default=300)
    ap.add_argument("--dry-run", action="store_true",
                    help="hanya tampilkan perintah worker, jangan jalan "
                         "(tidak butuh kredensial / fetch proxy)")
    args = ap.parse_args(argv)

    if args.workers < 1:
        print("workers minimal 1.", file=sys.stderr)
        return 2
    data_path = APP_DIR / args.data_dir
    if not (data_path / args.master).exists():
        print(f"Master tidak ditemukan: {data_path / args.master}\n"
              f"Isi folder {args.data_dir}/ dengan 4.refer.js.json + "
              f"flow_script4.js.json, atau pakai --data-dir/--master "
              f"lain.", file=sys.stderr)
        return 2
    if STOP_FILE.exists():
        print(f"Stop file ada ({STOP_FILE}) — hapus dulu untuk jalan.",
              file=sys.stderr)
        return 2

    if args.dry_run:
        log(f"=== PARALEL SCRIPT 4 (DRY-RUN): {args.workers} worker, "
            f"data-dir={args.data_dir}, master={args.master} ===")
        run_s4_round(1, ["socks5://dry-run:0@127.0.0.1:1"]
                     * args.workers, args.data_dir, args.master,
                     dry_run=True)
        log("=== DRY-RUN SELESAI ===")
        return 0

    try:
        user, token = load_creds()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    log(f"=== PARALEL SCRIPT 4 DIMULAI: {args.workers} worker, "
        f"data-dir={args.data_dir}, master={args.master} ===")
    round_no = 0
    fetch_fails = 0
    try:
        while True:
            round_no += 1
            if args.rounds and round_no > args.rounds:
                break
            if STOP_FILE.exists():
                log("Stop file ada — berhenti.")
                break
            # Cap harian (A11) + diurnal (A8) sebelum ambil proxy:
            # cap tercapai -> tidur 1 jam, cek lagi (jangan bakar
            # proxy); jendela 03:00-06:00 -> tidur sampai 06:00.
            _cap, _used, _reached = uiv_script4.cap_status()
            if _reached:
                log(f"Ronde {round_no}: cap harian tercapai "
                    f"(cap={_cap} dipakai={_used}) — tidur 3600 dtk")
                time.sleep(3600)
                continue
            _sleep = uiv_script4.diurnal_sleep_seconds()
            if _sleep > 0:
                log(f"Ronde {round_no}: jendela diurnal "
                    f"(03:00-06:00 setempat) — tidur {_sleep} dtk")
                time.sleep(_sleep)
                continue
            log(f"--- RONDE {round_no}: ambil {args.workers} proxy ---")
            try:
                urls = fetch_round(args.workers, args.country,
                                   user, token)
            except Exception as exc:
                fetch_fails += 1
                # v8: batas kegagalan fetch beruntun.
                if fetch_fails >= 10:
                    log(f"Ronde {round_no}: fetch proxy gagal "
                        f"{fetch_fails}x beruntun — berhenti "
                        "(batas keras v8).")
                    break
                log(f"Ronde {round_no}: fetch proxy GAGAL ({exc}) — "
                    f"tidur 300 dtk lalu coba lagi "
                    f"({fetch_fails}/10)")
                time.sleep(300)
                continue
            fetch_fails = 0
            if len(urls) < args.workers:
                log(f"Ronde {round_no}: API hanya memberi "
                    f"{len(urls)}/{args.workers} proxy — jalan dengan "
                    f"yang ada")
            if not urls:
                log(f"Ronde {round_no}: 0 proxy — tidur 300 dtk")
                time.sleep(300)
                continue
            results, offsets = run_s4_round(
                round_no, urls, args.data_dir, args.master,
                geo=args.country)
            ok = sum(1 for c in results.values() if c == 0)
            log(f"Ronde {round_no} selesai: {ok}/{len(results)} worker "
                f"exit=0")
            counted = count_round(offsets)
            if counted:
                log(f"Ronde {round_no}: +{counted['total_impressions']} "
                    f"impresi total hari ini / "
                    f"{counted['total_clicks']} klik / "
                    f"CTR {counted['ctr']:.1%} / "
                    f"{counted['total_sessions']} sesi")
            else:
                log(f"Ronde {round_no}: tidak ada kunjungan — "
                    f"penghitung tidak berubah")
            if STOP_FILE.exists():
                log("Stop file ada — berhenti.")
                break
            pause = random.randint(args.pause_min, args.pause_max)
            log(f"Jeda {pause} dtk sebelum ronde berikutnya...")
            time.sleep(pause)
    except KeyboardInterrupt:
        log("Dihentikan (Ctrl+C).")
        return 130
    log("=== PARALEL SCRIPT 4 SELESAI ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

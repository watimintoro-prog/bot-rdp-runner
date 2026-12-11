"""BOT V3 — orkestrator paralel (28 Nov 2026; perintah Ron: "jalanin 10 langsung").

Satu ronde = ambil N proxy segar via API shopsocks5 -> jalankan N worker
uiv_runner.py SERENTAK (satu browser headed per worker, profile + log +
proxy sendiri-sendiri) -> tunggu semua selesai -> jeda acak 60-180 dtk
-> ronde berikutnya. Berhenti bila file run-parallel-stop.txt ada, atau
Ctrl+C (semua anak dimatikan).

Kenapa Windows: 1 browser headed makan ~1,5GB RAM; 10 browser ~15GB.
VM Linux ini (8GB total, ~650MB tersedia 28 Nov) TIDAK MUAT — di sana
loop sekuensial 1 browser (loop_continuous.sh) tetap dipakai. Di PC
Windows Ron (RAM 16GB+) 10 worker paralel jalan normal.

Tiap worker: --data-dir sama (hanya dibaca), --master sama,
--proxy-url beda (socks5://user:pass@host:port dari API),
--profile-dir profile-uiv-NN (fingerprint dikunci per profile),
--log-file runs/par-logs/WNN.log, --tag WNN.
Relay SOCKS lokal tiap worker bind port 0 (bebas, lihat socks_relay.py)
jadi tidak bentrok. Kartu persetujuan gateway hanya ada di VM Muse,
bukan di Windows Ron — di sana proxy langsung tersambung.

Kredensial shopsocks dibaca dari runner_config.json
(shopsocks_user_name / shopsocks_api_token) — diisi Ron di Settings
layar awal, atau langsung di file itu. Nilai tidak pernah dicetak.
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

STOP_FILE = APP_DIR / "run-parallel-stop.txt"
PAR_LOG = APP_DIR / "run-parallel.log"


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

    Raises ValueError dengan pesan yang jelas bila kosong — Ron isi
    dulu di Settings layar awal / langsung di runner_config.json.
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


def build_worker_cmd(
    worker_no: int,
    proxy_url: str,
    data_dir: str,
    master: str,
    loops: int,
    app_dir: Path = APP_DIR,
) -> tuple[list[str], dict[str, str], Path]:
    """Perintah + env + file stdout untuk satu worker. Murni (tanpa
    efek samping) supaya bisa diuji tanpa menjalankan browser."""
    tag = f"W{worker_no:02d}"
    profile_dir = app_dir / f"profile-uiv-{worker_no:02d}"
    log_file = app_dir / "runs" / "par-logs" / f"{tag}.log"
    out_file = app_dir / "runs" / "par-logs" / f"{tag}.out.log"
    cmd = [
        sys.executable,
        str(app_dir / "uiv_runner.py"),
        "--data-dir", data_dir,
        "--master", master,
        "--loops", str(loops),
        "--proxy-url", proxy_url,
        "--profile-dir", str(profile_dir),
        "--log-file", str(log_file),
        "--tag", tag,
        # Ron 8 Des 00:08: Script 4 tab paralel selama bot run
        # (input hanya links-script4.txt; anti-dobel di runner).
        "--s4-tab",
    ]
    env = dict(os.environ)
    if sys.platform != "win32":
        # Linux/VM: tiap worker display virtual sendiri (xvfb-run -a
        # memilih nomor display bebas) + ukuran virtual 1920x1080
        # (wajib — bug v12: display 1x1 membuat semua XMove 0,0).
        cmd = ["xvfb-run", "-a"] + cmd
        env["CAMOUFOX_VIRTUAL_DISPLAY_SIZE"] = "1920x1080"
    return cmd, env, out_file


def fetch_round(
    workers: int, country: str, user: str, token: str
) -> list[str]:
    """Ambil `workers` proxy segar; kembalikan daftar URL proxy."""
    proxies, _raw = shopsocks_client.fetch_proxies(
        country=country, sock_type="residential", level="1",
        qty=str(workers), user_name=user, api_token=token,
    )
    return [p.url() for p in proxies]


def run_round(
    round_no: int,
    proxy_urls: list[str],
    data_dir: str,
    master: str,
    loops: int,
    dry_run: bool = False,
) -> dict[str, int]:
    """Jalankan satu ronde paralel; kembalikan {tag: exit_code}."""
    results: dict[str, int] = {}
    procs: list[tuple[str, subprocess.Popen]] = []
    for i, url in enumerate(proxy_urls, start=1):
        tag = f"W{i:02d}"
        cmd, env, out_file = build_worker_cmd(
            i, url, data_dir, master, loops)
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
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="run_parallel.py",
        description="BOT V3 paralel: N browser headed serentak, "
                    "ronde demi ronde sampai stop file ada.")
    ap.add_argument("--workers", type=int, default=10,
                    help="jumlah browser paralel (bawaan 10; sesuaikan "
                         "dengan RAM: 10 browser ~15GB, ideal RAM 16GB+)")
    ap.add_argument("--loops", type=int, default=1,
                    help="loop pusaka per worker per ronde (bawaan 1)")
    ap.add_argument("--data-dir", default="pusaka",
                    help="folder script+data pusaka (bawaan pusaka/)")
    ap.add_argument("--master", default="flow_master_full.js.json",
                    help="file master macro di data-dir")
    ap.add_argument("--country", default="CA",
                    help="kode negara proxy (bawaan CA)")
    ap.add_argument("--rounds", type=int, default=0,
                    help="jumlah ronde (0 = selamanya, bawaan 0)")
    ap.add_argument("--pause-min", type=int, default=60)
    ap.add_argument("--pause-max", type=int, default=180)
    ap.add_argument("--dry-run", action="store_true",
                    help="hanya tampilkan perintah worker, jangan jalan")
    args = ap.parse_args(argv)

    if args.workers < 1:
        print("workers minimal 1.", file=sys.stderr)
        return 2
    data_path = APP_DIR / args.data_dir
    if not (data_path / args.master).exists():
        print(f"Master tidak ditemukan: {data_path / args.master}\n"
              f"Isi folder {args.data_dir}/ dengan script pusaka + file "
              f"master, atau pakai --data-dir/--master lain.",
              file=sys.stderr)
        return 2
    if STOP_FILE.exists():
        print(f"Stop file ada ({STOP_FILE}) — hapus dulu untuk jalan.",
              file=sys.stderr)
        return 2

    try:
        user, token = load_creds()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    log(f"=== PARALEL DIMULAI: {args.workers} worker, "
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
            results = run_round(round_no, urls, args.data_dir,
                                args.master, args.loops,
                                dry_run=args.dry_run)
            ok = sum(1 for c in results.values() if c == 0)
            log(f"Ronde {round_no} selesai: {ok}/{len(results)} worker "
                f"exit=0")
            if args.dry_run:
                break
            if STOP_FILE.exists():
                log("Stop file ada — berhenti.")
                break
            pause = random.randint(args.pause_min, args.pause_max)
            log(f"Jeda {pause} dtk sebelum ronde berikutnya...")
            time.sleep(pause)
    except KeyboardInterrupt:
        log("Dihentikan (Ctrl+C).")
        return 130
    log("=== PARALEL SELESAI ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

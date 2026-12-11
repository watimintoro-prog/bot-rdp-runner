#!/usr/bin/env python3
"""Harness tes bertahap PC Ron (4 -> 8 -> 12 browser), 10 Des 2026.

Menjalankan N slot uiv_runner.py paralel di PC Windows:
- tiap slot: 1 proxy US dipegang lintas putaran (maks 14 putaran /
  basi 90 mnt), fetch baru hanya bila proxy mati / probe YouTube
  gagal / basi; retry fetch 1x proxy segar.
- start slot di-stagger; jendela ditata grid via SetWindowPos;
  metrik CPU/RAM/disk + pendaratan S4 per slot disampling tiap 60 dtk.
- state persisten ke out/state.json sesudah tiap fetch/putaran
  (tahan restart VM — harness jalan di PC via scheduled task).
- kredensial shopsocks dibaca dari runner_config.json, tidak pernah
  dicetak/ditulis ke log. URL proxy tidak ditulis ke log (hanya
  host:port + exit IP bila terprobe).

Berhenti: buat file STOP di folder out, atau durasi tahap habis.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import random
import socket
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))

import shopsocks_client  # noqa: E402
import yt_probe  # noqa: E402

LANDING_MARK = "mendarat di target"
STALL_MARKS = ("macet", "buffering terlalu lama", "GAGAL: posisi")


def now_s() -> str:
    return datetime.now().strftime("%H:%M:%S")


# --- Rotasi proxy nol-pendaratan (perbaikan tahap 8b, 11 Des) ---
# W07 mempertahankan proxy yang sama 4 sesi (rc=0 bukan
# proxy_problem) dan hanya menghasilkan 1 pendaratan. Sesudah
# 2 sesi beruntun nol-pendaratan pada proxy yang sama — atau
# 2 loop tuntas beruntun nol-pendaratan di dalam satu sesi —
# proxy dirotasi (fetch segar; dedupe exit IP + verifikasi geo
# + budget fetch tetap berlaku).
ZERO_STREAK_ROTATE_AT = 2


def update_zero_streak(streak: int, gained: int) -> int:
    """Perbarui streak nol-pendaratan: gained<=0 menambah,
    gained>0 mereset ke 0."""
    return streak + 1 if gained <= 0 else 0


def zero_streak_should_rotate(streak: int,
                              threshold: int = ZERO_STREAK_ROTATE_AT
                              ) -> bool:
    """True bila streak nol-pendaratan mencapai ambang rotasi."""
    return streak >= threshold


# Fetch kosong sesaat (pool/API shopsocks fluktuatif) tidak
# boleh membunuh slot seumur run (tahap 8b-r2 awal: W02 mati
# permanen oleh 2 fetch kosong transient). Slot menunggu lalu
# mencoba lagi, maks FETCH_FAIL_MAX_CYCLES siklus.
FETCH_FAIL_MAX_CYCLES = 3
FETCH_FAIL_WAIT_S = 300


def fetch_fail_should_retry(cycles: int,
                            max_cycles: int = FETCH_FAIL_MAX_CYCLES
                            ) -> bool:
    """True bila slot masih boleh mencoba fetch lagi sesudah
    `cycles` siklus fetch-gagal beruntun."""
    return cycles < max_cycles


def assign_slot_countries(workers: int, countries: list[str],
                          seed: int | None = None) -> dict[int, str]:
    """Negara acak per slot, distribusi merata (Ron 11 Des 20:08).

    Daftar negara diacak lalu diulang sampai semua slot
    terisi, kemudian hasil akhir diacak lagi — tiap negara
    kebagian selisih maksimal 1 slot. Seed dicatat supaya
    penugasan bisa direproduksi dari state.json."""
    pool = [c.strip().upper() for c in countries if c.strip()]
    if not pool:
        return {}
    rng = random.Random(seed)
    bag: list[str] = []
    while len(bag) < workers:
        round_ = pool[:]
        rng.shuffle(round_)
        bag.extend(round_)
    bag = bag[:workers]
    rng.shuffle(bag)
    return {slot: bag[slot - 1] for slot in range(1, workers + 1)}


class Harness:
    def __init__(self, args):
        self.args = args
        self.out = Path(args.out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.profile_root = Path(args.profile_root)
        self.profile_root.mkdir(parents=True, exist_ok=True)
        self.start_ts = time.time()
        self.end_ts = self.start_ts + args.minutes * 60
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.fetches = 0
        self.proxies_in_use = set()  # host:port aktif antar slot
        self.slots = {}
        self.log_path = self.out / "harness.log"
        self.state_path = self.out / "state.json"
        self.metrics_path = self.out / "metrics.jsonl"
        self.creds = self._load_creds()
        self.hwnd_first_seen = {}
        self.cpu_prev = None
        # Negara acak per slot (Ron 11 Des 20:08): --countries
        # "US,GB,DE,AU,CA,NL" → tiap slot negara tier-1 acak,
        # merata. Kosong = semua slot --country (perilaku lama).
        countries = [c for c in (getattr(args, "countries", "") or "")
                     .split(",") if c.strip()]
        self.country_seed = int(time.time())
        self.slot_countries = assign_slot_countries(
            args.workers, countries, seed=self.country_seed) \
            if countries else {}

    def slot_country(self, slot: int) -> str:
        return self.slot_countries.get(
            slot, (self.args.country or "US").upper())

    # ---------- util ----------
    def log(self, msg: str):
        line = f"[{now_s()}] {msg}"
        print(line, flush=True)
        try:
            with self.log_path.open("a", encoding="utf-8") as fp:
                fp.write(line + "\n")
        except OSError:
            pass

    def _load_creds(self):
        # Rantai sumber sama seperti fetch_proxy.py: env >
        # runner_config.json > DPAPI > credentials.json > api.txt.
        def nyata(v):
            s = str(v or "").strip()
            return s if s and not s.startswith("ISI_") else ""

        def baca_json(p):
            try:
                d = json.loads(Path(p).read_text(encoding="utf-8"))
                return d if isinstance(d, dict) else {}
            except Exception:
                return {}

        cfg = baca_json(APP_DIR / "runner_config.json")
        user = nyata(os.environ.get("SHOPSOCKS_USER_NAME")) \
            or nyata(cfg.get("shopsocks_user_name"))
        token = nyata(os.environ.get("SHOPSOCKS_API_TOKEN")) \
            or nyata(cfg.get("shopsocks_api_token"))
        if not token and cfg.get("shopsocks_api_token_dpapi"):
            token = nyata(self._dpapi_unprotect(
                str(cfg.get("shopsocks_api_token_dpapi") or "")))
        if not token:
            token = nyata(baca_json(
                APP_DIR / "credentials.json").get("shopsocks_api_token"))
        if not token:
            try:
                token = nyata((APP_DIR / "api.txt").read_text(
                    encoding="utf-8"))
            except Exception:
                token = ""
        if not user or not token:
            raise SystemExit(
                "kredensial shopsocks tidak ditemukan (env/"
                "runner_config/DPAPI/credentials.json/api.txt)")
        return user, token

    @staticmethod
    def _dpapi_unprotect(b64: str) -> str:
        if sys.platform != "win32" or not b64:
            return ""
        try:
            import base64

            class DATA_BLOB(ctypes.Structure):
                _fields_ = [("cbData", wintypes.DWORD),
                            ("pbData", ctypes.POINTER(ctypes.c_char))]

            raw = base64.b64decode(str(b64).encode("ascii"))
            buf = ctypes.create_string_buffer(raw, len(raw))
            blob_in = DATA_BLOB(
                len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
            blob_out = DATA_BLOB()
            ok = ctypes.windll.crypt32.CryptUnprotectData(
                ctypes.byref(blob_in), None, None, None, None,
                0x1, ctypes.byref(blob_out))
            if not ok:
                return ""
            try:
                return ctypes.string_at(
                    blob_out.pbData, blob_out.cbData).decode("utf-8")
            finally:
                ctypes.windll.kernel32.LocalFree(blob_out.pbData)
        except Exception:
            return ""

    def save_state(self):
        with self.lock:
            state = {
                "stage_workers": self.args.workers,
                "start": datetime.fromtimestamp(self.start_ts).isoformat(),
                "end_planned": datetime.fromtimestamp(self.end_ts).isoformat(),
                "fetches_harness": self.fetches,
                "fetch_budget": self.args.fetch_budget,
                "slot_countries": {str(k): v for k, v in
                                   sorted(self.slot_countries.items())},
                "country_seed": self.country_seed,
                "slots": self.slots,
            }
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
            tmp.replace(self.state_path)

    def _exit_ip(self, p):
        """Exit IP proxy via api.ipify (None bila gagal)."""
        try:
            import httpx
            with httpx.Client(proxy=p.url(), timeout=15.0) as c:
                r = c.get("https://api.ipify.org?format=json")
                return r.json().get("ip")
        except Exception:
            return None

    def _exit_geo(self, p):
        """(exit_ip, country_code) via ip-api lewat proxy.

        Verifikasi geo per slot (temuan tahap 4: satu jendela UI
        Thai — exit fetch 'US' tergeolokasi bukan US)."""
        try:
            import httpx
            with httpx.Client(proxy=p.url(), timeout=15.0) as c:
                r = c.get("http://ip-api.com/json/?fields=query,countryCode")
                d = r.json()
                return d.get("query"), (d.get("countryCode") or "").upper()
        except Exception:
            return None, ""

    def fetch_proxy(self, slot: int, _dup_tries: int = 0):
        """Fetch 1 proxy segar; hormati budget harness + cap modul.

        Dedupe per EXIT IP, bukan gateway: pool shopsocks US
        mengembalikan gateway host:port yang sama berulang kali
        (tahap 12: 7 duplikat gateway beruntun membakar budget),
        padahal satu gateway bisa memberi exit IP berbeda per
        sesi. Exit IP sama untuk dua persona bersamaan tetap
        dihindari (maks 3 fetch ulang, sesudah itu diterima —
        slot hidup lebih penting daripada slot mati)."""
        with self.lock:
            if self.fetches >= self.args.fetch_budget:
                self.log(f"W{slot:02d}: budget fetch harness habis "
                         f"({self.fetches}/{self.args.fetch_budget})")
                return None
            self.fetches += 1
            n = self.fetches
        user, token = self.creds
        try:
            proxies, _raw = shopsocks_client.fetch_proxies(
                country=self.slot_country(slot), qty="1",
                user_name=user, api_token=token)
        except Exception as exc:
            self.log(f"W{slot:02d}: fetch #{n} error {type(exc).__name__}")
            return None
        if not proxies:
            self.log(f"W{slot:02d}: fetch #{n} kosong (cap/API)")
            return None
        p = proxies[0]
        key = f"{p.host}:{p.port}"
        exit_ip, exit_cc = self._exit_geo(p)
        if exit_ip is None:
            exit_ip = self._exit_ip(p)
        p._exit_ip = exit_ip
        p._exit_cc = exit_cc
        target_cc = self.slot_country(slot)
        if exit_cc and target_cc and exit_cc != target_cc \
                and _dup_tries < 2:
            self.log(f"W{slot:02d}: fetch #{n} geo exit {exit_cc} "
                     f"!= target {target_cc} ({key} exit {exit_ip}) "
                     f"— fetch ulang")
            return self.fetch_proxy(slot, _dup_tries + 1)
        if exit_cc and target_cc and exit_cc != target_cc:
            self.log(f"W{slot:02d}: fetch #{n} geo exit {exit_cc} "
                     f"!= target {target_cc} diterima "
                     f"(fetch ulang geo habis) — dicatat")
        with self.lock:
            dup = exit_ip is not None and exit_ip in self.proxies_in_use
            if not dup and exit_ip is not None:
                self.proxies_in_use.add(exit_ip)
        if dup and _dup_tries < 3:
            self.log(f"W{slot:02d}: fetch #{n} exit duplikat {exit_ip} "
                     f"({key}) — fetch ulang")
            return self.fetch_proxy(slot, _dup_tries + 1)
        if dup:
            self.log(f"W{slot:02d}: fetch #{n} exit duplikat {exit_ip} "
                     f"diterima (3x fetch ulang habis)")
            with self.lock:
                self.proxies_in_use.add(exit_ip)
        self.log(f"W{slot:02d}: fetch #{n} OK {key} exit {exit_ip} "
                 f"geo {exit_cc or '?'}")
        return p

    def release_proxy(self, p):
        if p is not None:
            with self.lock:
                exit_ip = getattr(p, "_exit_ip", None)
                if exit_ip:
                    self.proxies_in_use.discard(exit_ip)

    def probe_proxy(self, p) -> tuple[bool, str]:
        try:
            with socket.create_connection((p.host, p.port), timeout=10):
                pass
        except Exception as exc:
            return False, f"TCP gagal: {type(exc).__name__}"
        ok, detail = yt_probe.probe_youtube(p.url(), timeout=20.0, attempts=2)
        return ok, detail[:160]

    def _gate_wait_minutes(self, console_file: Path):
        """Menit pacing tersisa bila console terakhir menolak gate."""
        try:
            text = console_file.read_text(encoding="utf-8",
                                           errors="ignore")
        except OSError:
            return None
        tail = text[-3000:]
        if "GATE ANTI-CAPTCHA DITOLAK" not in tail:
            return None
        import re
        m = re.search(r"(\d+)\s*mnt lagi", tail)
        return int(m.group(1)) if m else 5

    # ---------- slot worker ----------
    def _count_re(self, log_file: Path, pattern: str) -> int:
        import re
        try:
            return len(re.findall(pattern, log_file.read_text(
                encoding="utf-8", errors="ignore")))
        except OSError:
            return 0

    def _count_mark(self, log_file: Path, mark: str) -> int:
        try:
            return log_file.read_text(
                encoding="utf-8", errors="ignore").count(mark)
        except OSError:
            return 0

    def count_landings(self, log_file: Path) -> int:
        try:
            text = log_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return 0
        return text.count(LANDING_MARK)

    def count_stalls(self, log_file: Path) -> dict:
        try:
            text = log_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return {}
        return {m: text.count(m) for m in STALL_MARKS}

    def run_slot(self, slot: int):
        tag = f"STG{self.args.workers}-W{slot:02d}"
        profile_dir = self.profile_root / f"slot{slot:02d}"
        log_file = self.out / f"slot{slot:02d}.log"
        console_file = self.out / f"slot{slot:02d}-console.txt"
        slot_state = {
            "tag": tag, "started": None, "rounds": 0,
            "landings": 0, "proxies": [], "round_results": [],
            "status": "menunggu stagger",
            "country": self.slot_country(slot),
        }
        with self.lock:
            self.slots[str(slot)] = slot_state
        # stagger
        delay = (slot - 1) * self.args.stagger_min * 60
        if delay:
            self.log(f"W{slot:02d}: stagger {delay // 60} mnt")
            if self.stop_event.wait(delay):
                return
        slot_state["started"] = datetime.now().isoformat()
        slot_state["status"] = "jalan"
        self.save_state()

        proxy = None
        proxy_fetched_ts = 0.0
        rounds_on_proxy = 0
        landings_on_proxy = 0
        # Perbaikan tahap 8b: streak sesi nol-pendaratan pada
        # proxy yang sama (W07: 4 sesi, 1 pendaratan).
        zero_session_streak = 0
        fetch_fail_cycles = 0
        while not self.stop_event.is_set() and time.time() < self.end_ts - 600:
            # pastikan proxy
            need_fetch = proxy is None
            if proxy is not None:
                age_min = (time.time() - proxy_fetched_ts) / 60
                if rounds_on_proxy >= self.args.max_rounds_per_proxy:
                    need_fetch = True
                    self.log(f"W{slot:02d}: proxy mencapai "
                             f"{rounds_on_proxy} putaran — ganti")
                elif age_min >= self.args.stale_min:
                    need_fetch = True
                    self.log(f"W{slot:02d}: proxy basi {age_min:.0f} mnt — ganti")
                else:
                    ok, detail = self.probe_proxy(proxy)
                    if not ok:
                        need_fetch = True
                        self.log(f"W{slot:02d}: probe gagal ({detail}) — ganti")
            if need_fetch:
                if proxy is not None:
                    slot_state["proxies"].append({
                        "host": f"{proxy.host}:{proxy.port}", "exit_ip": getattr(proxy, "_exit_ip", None), "exit_cc": getattr(proxy, "_exit_cc", ""),
                        "rounds": rounds_on_proxy,
                        "landings": landings_on_proxy,
                        "ended": datetime.now().isoformat(),
                    })
                    self.release_proxy(proxy)
                proxy = self.fetch_proxy(slot)
                if proxy is None:
                    proxy = self.fetch_proxy(slot)  # retry 1x segar
                if proxy is None:
                    # Perbaikan tahap 8b-r2: fetch kosong bisa
                    # transient (pool/API) — tunggu lalu coba
                    # lagi, jangan bunuh slot seumur run.
                    fetch_fail_cycles += 1
                    if fetch_fail_should_retry(fetch_fail_cycles):
                        self.log(
                            f"W{slot:02d}: fetch gagal 2x (siklus "
                            f"{fetch_fail_cycles}/"
                            f"{FETCH_FAIL_MAX_CYCLES}) — tunggu "
                            f"{FETCH_FAIL_WAIT_S // 60} mnt lalu "
                            "coba lagi")
                        slot_state["status"] = (
                            "fetch gagal — menunggu retry")
                        self.save_state()
                        if self.stop_event.wait(FETCH_FAIL_WAIT_S):
                            return
                        continue
                    slot_state["status"] = "fetch gagal — slot berhenti"
                    self.log(f"W{slot:02d}: fetch gagal "
                             f"{fetch_fail_cycles} siklus — "
                             "slot berhenti")
                    self.save_state()
                    return
                fetch_fail_cycles = 0
                proxy_fetched_ts = time.time()
                rounds_on_proxy = 0
                landings_on_proxy = 0
                zero_session_streak = 0
                ok, detail = self.probe_proxy(proxy)
                self.log(f"W{slot:02d}: probe proxy baru: "
                         f"{'OK' if ok else 'GAGAL'} ({detail})")
                if not ok:
                    self.release_proxy(proxy)
                    proxy = None
                    continue
                self.save_state()

            # Sesi produksi: SATU proses runner per proxy dengan
            # --loops 14 (browser + tab S4 hidup terus antar loop,
            # seperti worker layar_awal). Harness memantau log:
            # hitung loop selesai/gagal dari penanda, rotasi proxy
            # bila 2 loop gagal beruntun / pencarian kosong 2x /
            # proxy basi (dibunuh di batas loop berikutnya).
            loops_n = self.args.max_rounds_per_proxy
            cmd = [sys.executable, str(APP_DIR / "uiv_runner.py"),
                   "--data-dir", "pusaka", "--loops", str(loops_n),
                   "--proxy-url", proxy.url(),
                   "--profile-dir", str(profile_dir),
                   "--log-file", str(log_file),
                   "--tag", tag, "--s4-tab"]
            self.log(f"W{slot:02d}: sesi mulai (proxy "
                     f"{proxy.host}:{proxy.port}, loops {loops_n})")
            rc = None
            kill_reason = None
            session_land_start = slot_state["landings"]
            zero_loop_streak = 0
            try:
                with console_file.open("a", encoding="utf-8") as cf:
                    # Tahap 12-R3: gerbang launch bersama semua
                    # slot (direktori token di folder out).
                    gate_dir = self.out / "launch-gate"
                    gate_dir.mkdir(parents=True, exist_ok=True)
                    env = dict(os.environ)
                    env["UIV_LAUNCH_GATE_DIR"] = str(gate_dir)
                    env["UIV_LAUNCH_GATE_MAX"] = str(
                        self.args.launch_gate_max)
                    proc = subprocess.Popen(
                        cmd, cwd=str(APP_DIR), stdout=cf,
                        stderr=subprocess.STDOUT, env=env)
                    slot_state["pid"] = proc.pid
                    self.save_state()
                    seen_done = self._count_re(log_file, r"LOOP \d+/\d+ SELESAI")
                    seen_fail = self._count_re(log_file, r"LOOP \d+ GAGAL")
                    seen_land = self.count_landings(log_file)
                    seen_search_empty = self._count_mark(
                        log_file, "Tidak menemukan video")
                    consec_fail = 0
                    search_streak = 0
                    loop_start = time.time()
                    stale_kill_at = None
                    last_log_size = -1
                    last_log_change = time.time()
                    while True:
                        rc = proc.poll()
                        if rc is not None:
                            break
                        now = time.time()
                        done = self._count_re(log_file, r"LOOP \d+/\d+ SELESAI")
                        fail = self._count_re(log_file, r"LOOP \d+ GAGAL")
                        if done > seen_done or fail > seen_fail:
                            land = self.count_landings(log_file)
                            gained = land - seen_land
                            failed_now = fail > seen_fail
                            slot_state["rounds"] += 1
                            rounds_on_proxy += 1
                            landings_on_proxy += gained
                            slot_state["landings"] = land
                            slot_state["round_results"].append({
                                "round": slot_state["rounds"],
                                "loop_failed": failed_now,
                                "landings": gained,
                                "minutes": round((now - loop_start) / 60, 1),
                                "stalls": self.count_stalls(log_file),
                                "ended": datetime.now().isoformat(),
                            })
                            self.log(
                                f"W{slot:02d}: loop {slot_state['rounds']} "
                                f"{'GAGAL' if failed_now else 'selesai'} "
                                f"pendaratan +{gained} (total {land})")
                            se = self._count_mark(
                                log_file, "Tidak menemukan video")
                            if failed_now and se > seen_search_empty:
                                search_streak += 1
                            elif not failed_now:
                                search_streak = 0
                            seen_search_empty = se
                            consec_fail = consec_fail + 1 if failed_now else 0
                            # Perbaikan tahap 8b: loop tuntas tapi
                            # nol pendaratan S4 juga sinyal proxy/
                            # sesi sakit (tab S4 mati diam-diam).
                            zero_loop_streak = update_zero_streak(
                                zero_loop_streak, gained)
                            seen_done, seen_fail, seen_land = done, fail, land
                            loop_start = now
                            self.save_state()
                            if consec_fail >= 2:
                                kill_reason = "2 loop gagal beruntun"
                            elif zero_streak_should_rotate(
                                    zero_loop_streak):
                                kill_reason = (
                                    "2 loop nol-pendaratan beruntun")
                            elif search_streak >= 2:
                                kill_reason = "pencarian kosong 2x"
                            elif stale_kill_at is not None:
                                kill_reason = "proxy basi (batas loop)"
                        age_min = (now - proxy_fetched_ts) / 60
                        if age_min >= self.args.stale_min and stale_kill_at is None:
                            stale_kill_at = now + 300
                            self.log(f"W{slot:02d}: proxy basi "
                                     f"{age_min:.0f} mnt — sesi diakhiri "
                                     f"di batas loop berikut")
                        if stale_kill_at is not None and now > stale_kill_at \
                                and kill_reason is None:
                            kill_reason = "proxy basi (timeout batas loop)"
                        # Watchdog sesi macet: log slot tidak berubah
                        # >10 mnt = runner menggantung (terbukti W04
                        # 4e: pemulihan stuck runner sendiri macet
                        # sesudah menutup tab utama).
                        try:
                            sz = log_file.stat().st_size
                        except OSError:
                            sz = -1
                        if sz != last_log_size:
                            last_log_size = sz
                            last_log_change = now
                        elif now - last_log_change > 600 and kill_reason is None:
                            kill_reason = "sesi macet (log diam >10 mnt)"
                        if now > self.end_ts + 900:
                            kill_reason = "akhir tahap"
                        if self.stop_event.is_set():
                            kill_reason = "STOP"
                        if kill_reason:
                            self.log(f"W{slot:02d}: sesi dimatikan "
                                     f"({kill_reason})")
                            subprocess.run(
                                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                                capture_output=True)
                            rc = proc.wait()
                            break
                        time.sleep(10)
            except Exception as exc:
                self.log(f"W{slot:02d}: error menjalankan runner: "
                         f"{type(exc).__name__}: {exc}")
                rc = -99
            # Gate anti-captcha pacing di awal proses: rc=4 +
            # penanda di console = tunggu pacing, bukan kegagalan.
            gate_wait = self._gate_wait_minutes(console_file)
            if rc == 4 and gate_wait is not None and kill_reason is None:
                slot_state["gate_waits"] = slot_state.get("gate_waits", 0) + 1
                self.log(f"W{slot:02d}: gate pacing — tunggu "
                         f"{gate_wait} mnt (bukan putaran gagal)")
                self.save_state()
                self.stop_event.wait(gate_wait * 60 + 30)
                continue
            # Sesi berakhir: catat sisa pendaratan loop terakhir
            # yang belum terhitung (proses mati di tengah loop).
            land = self.count_landings(log_file)
            if land > slot_state["landings"]:
                gained = land - slot_state["landings"]
                landings_on_proxy += gained
                slot_state["landings"] = land
                slot_state["round_results"].append({
                    "round": slot_state["rounds"] + 1,
                    "loop_failed": True, "partial": True,
                    "landings": gained,
                    "ended": datetime.now().isoformat(),
                })
            # Sesi mati karena browser (konteks tertutup di loop 2,
            # terbukti 4e) BUKAN alasan membuang proxy: proxy yang
            # sama dipakai lagi untuk sesi berikut selama probe OK,
            # umur <90 mnt, putaran <14. Proxy hanya dilepas bila
            # alasan sesi berakhir menunjuk proxy (pencarian kosong,
            # 2 loop gagal beruntun, basi, macet) — selain itu
            # yield/proxy runtuh oleh churn sesi (4e: 6,7/proxy).
            proxy_problem = kill_reason in (
                "pencarian kosong 2x", "2 loop gagal beruntun",
                "2 loop nol-pendaratan beruntun",
                "proxy basi (batas loop)", "proxy basi (timeout batas loop)",
                "sesi macet (log diam >10 mnt)")
            # Perbaikan tahap 8b: rotasi proxy sesudah 2 sesi
            # beruntun nol-pendaratan pada proxy yang sama,
            # walau sesi berakhir rc=0 (pola W07).
            session_gained = (slot_state["landings"]
                              - session_land_start)
            zero_session_streak = update_zero_streak(
                zero_session_streak, session_gained)
            rotate_zero = (
                zero_streak_should_rotate(zero_session_streak)
                and kill_reason not in ("akhir tahap", "STOP"))
            if rotate_zero:
                self.log(f"W{slot:02d}: {zero_session_streak} sesi "
                         "beruntun nol-pendaratan pada proxy "
                         f"{proxy.host}:{proxy.port} — proxy "
                         "dirotasi (fetch segar).")
                if not kill_reason:
                    kill_reason = "2 sesi nol-pendaratan beruntun"
                proxy_problem = True
            if proxy_problem or kill_reason in ("akhir tahap", "STOP"):
                slot_state["proxies"].append({
                    "host": f"{proxy.host}:{proxy.port}", "exit_ip": getattr(proxy, "_exit_ip", None), "exit_cc": getattr(proxy, "_exit_cc", ""),
                    "rounds": rounds_on_proxy,
                    "landings": landings_on_proxy,
                    "ended": datetime.now().isoformat(),
                    "reason": kill_reason or f"proses selesai rc={rc}",
                })
                self.release_proxy(proxy)
                proxy = None
                rounds_on_proxy = 0
                landings_on_proxy = 0
                zero_session_streak = 0
            else:
                self.log(f"W{slot:02d}: sesi mati ({kill_reason or 'rc=' + str(rc)}) "
                         f"— proxy {proxy.host}:{proxy.port} dipertahankan "
                         f"(putaran-proxy {rounds_on_proxy})")
            self.log(f"W{slot:02d}: sesi berakhir rc={rc} "
                     f"({kill_reason or 'loops tuntas'}) — total "
                     f"pendaratan {slot_state['landings']}")
            self.save_state()
            if time.time() < self.end_ts - 600 and not self.stop_event.is_set():
                gap = random.randint(60, 180)
                self.log(f"W{slot:02d}: jeda antar sesi {gap} dtk")
                self.stop_event.wait(gap)

        if proxy is not None:
            slot_state["proxies"].append({
                "host": f"{proxy.host}:{proxy.port}", "exit_ip": getattr(proxy, "_exit_ip", None), "exit_cc": getattr(proxy, "_exit_cc", ""),
                "rounds": rounds_on_proxy,
                "landings": landings_on_proxy,
                "ended": datetime.now().isoformat(),
            })
            self.release_proxy(proxy)
        slot_state["status"] = "selesai"
        slot_state["ended"] = datetime.now().isoformat()
        self.save_state()
        self.log(f"W{slot:02d}: slot selesai — {slot_state['rounds']} putaran, "
                 f"{slot_state['landings']} pendaratan")

    # ---------- tiler ----------
    def _enum_camoufox_windows(self):
        user32 = ctypes.windll.user32
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _lp):
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                cls = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, cls, 64)
                if "Mozilla" not in cls.value:
                    return True
                n = user32.GetWindowTextLengthW(hwnd)
                if n == 0:
                    return True
                rect = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rect))
                if rect.right - rect.left < 200 or rect.bottom - rect.top < 150:
                    return True
                found.append(hwnd)
            except Exception:
                pass
            return True

        user32.EnumWindows(cb, 0)
        return found

    def _grid_cell(self, slot, total, sw, sh, taskbar=40):
        total = max(1, total)
        cols = math.ceil(math.sqrt(total))
        rows = math.ceil(total / cols)
        avail_h = max(200, sh - taskbar)
        cw, ch = max(200, sw // cols), max(200, avail_h // rows)
        return (((slot - 1) % cols) * cw, ((slot - 1) // cols) * ch, cw, ch)

    def tiler(self):
        # Tile SEKALI per jendela (20 dtk sesudah pertama terlihat),
        # bukan SetWindowPos berulang tiap 30 dtk: resize berulang
        # melawan resize persona runner dan diduga memicu context
        # hancur ("window is null" / Python call failed) di tahap
        # 4/8. Mode grid bawaan runner juga menata sekali di awal.
        user32 = ctypes.windll.user32
        sw = user32.GetSystemMetrics(0)
        sh = user32.GetSystemMetrics(1)
        self.log(f"tiler: layar {sw}x{sh}, grid untuk {self.args.workers} "
                 f"(tile sekali per jendela)")
        tiled = set()
        while not self.stop_event.is_set():
            try:
                hwnds = self._enum_camoufox_windows()
                now = time.time()
                for h in hwnds:
                    self.hwnd_first_seen.setdefault(h, now)
                alive = sorted(hwnds, key=lambda h: self.hwnd_first_seen[h])
                for i, h in enumerate(alive[: self.args.workers], start=1):
                    if h in tiled:
                        continue
                    if now - self.hwnd_first_seen[h] < 20:
                        continue
                    x, y, w, hh = self._grid_cell(i, self.args.workers, sw, sh)
                    if user32.SetWindowPos(h, 0, x, y, w, hh, 0x0004 | 0x0010):
                        tiled.add(h)
                        self.log(f"tiler: jendela slot {i} -> ({x},{y}) {w}x{hh}")
                tiled &= set(hwnds)
            except Exception as exc:
                self.log(f"tiler error: {type(exc).__name__}")
            self.stop_event.wait(15)

    # ---------- sampler ----------
    def _cpu_percent(self):
        class FILETIME(ctypes.Structure):
            _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

        def ft_val(ft):
            return (ft.hi << 32) | ft.lo

        idle, kern, user = FILETIME(), FILETIME(), FILETIME()
        ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
        cur = (ft_val(idle), ft_val(kern), ft_val(user))
        if self.cpu_prev is None:
            self.cpu_prev = cur
            return None
        d_idle = cur[0] - self.cpu_prev[0]
        d_total = (cur[1] - self.cpu_prev[1]) + (cur[2] - self.cpu_prev[2])
        self.cpu_prev = cur
        if d_total <= 0:
            return None
        return round(100.0 * (1 - d_idle / d_total), 1)

    def _ram(self):
        class MEMSTAT(ctypes.Structure):
            _fields_ = [("dwLength", wintypes.DWORD),
                        ("dwMemoryLoad", wintypes.DWORD),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        ms = MEMSTAT()
        ms.dwLength = ctypes.sizeof(MEMSTAT)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
        return (round(ms.ullAvailPhys / 2**30, 2),
                round(ms.ullTotalPhys / 2**30, 2))

    def sampler(self):
        while not self.stop_event.is_set():
            try:
                ram_free, ram_total = self._ram()
                per_slot = {}
                for slot in range(1, self.args.workers + 1):
                    per_slot[str(slot)] = self.count_landings(
                        self.out / f"slot{slot:02d}.log")
                rec = {
                    "ts": datetime.now().isoformat(),
                    "elapsed_min": round((time.time() - self.start_ts) / 60, 1),
                    "cpu_pct": self._cpu_percent(),
                    "ram_free_gb": ram_free, "ram_total_gb": ram_total,
                    "disk_c_free_gb": round(
                        __import__("shutil").disk_usage("C:\\").free / 2**30, 2),
                    "disk_d_free_gb": round(
                        __import__("shutil").disk_usage("D:\\").free / 2**30, 2),
                    "fetches": self.fetches,
                    "landings_per_slot": per_slot,
                    "landings_total": sum(per_slot.values()),
                }
                with self.metrics_path.open("a", encoding="utf-8") as fp:
                    fp.write(json.dumps(rec) + "\n")
            except Exception as exc:
                self.log(f"sampler error: {type(exc).__name__}")
            self.stop_event.wait(60)

    # ---------- screenshot ----------
    def screenshot(self, name: str):
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms;"
            "Add-Type -AssemblyName System.Drawing;"
            "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds;"
            "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
            "$g=[System.Drawing.Graphics]::FromImage($bmp);"
            "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
            f"$bmp.Save('{self.out}\\{name}');"
        )
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                           capture_output=True, timeout=60)
            self.log(f"screenshot: {name}")
        except Exception as exc:
            self.log(f"screenshot gagal: {type(exc).__name__}")

    def shotter(self):
        marks = sorted({600, int(self.args.minutes * 30),
                        self.args.minutes * 60 - 300})
        for m in marks:
            wait = self.start_ts + m - time.time()
            if wait > 0 and self.stop_event.wait(wait):
                return
            self.screenshot(f"shot-{m // 60:03d}m.png")

    # ---------- main ----------
    def run(self):
        negara_log = (", ".join(
            f"W{s:02d}={c}" for s, c in
            sorted(self.slot_countries.items()))
            if self.slot_countries else self.args.country)
        self.log(f"TAHAP {self.args.workers} browser, {self.args.minutes} mnt, "
                 f"negara {negara_log}, stagger "
                 f"{self.args.stagger_min} mnt, budget fetch "
                 f"{self.args.fetch_budget}, cap modul "
                 f"{shopsocks_client.MAX_FETCH_PER_DAY}, antrean "
                 f"launch maks {self.args.launch_gate_max} bersamaan")
        self.save_state()
        threads = []
        for slot in range(1, self.args.workers + 1):
            t = threading.Thread(target=self.run_slot, args=(slot,),
                                 daemon=True, name=f"slot{slot}")
            t.start()
            threads.append(t)
        for fn, name in ((self.tiler, "tiler"), (self.sampler, "sampler"),
                         (self.shotter, "shotter")):
            t = threading.Thread(target=fn, daemon=True, name=name)
            t.start()
            threads.append(t)
        # tunggu sampai akhir tahap / file STOP
        while time.time() < self.end_ts + 900:
            if (self.out / "STOP").exists():
                self.log("file STOP ditemukan — berhenti")
                break
            alive = [t for t in threads if t.is_alive() and
                     t.name.startswith("slot")]
            if not alive and time.time() > self.start_ts + 60:
                break
            time.sleep(10)
        self.stop_event.set()
        time.sleep(20)
        self.screenshot("shot-akhir.png")
        self.summarize()

    def summarize(self):
        summary = {"workers": self.args.workers,
                   "minutes_planned": self.args.minutes,
                   "fetches_harness": self.fetches, "slots": {}}
        total_landings = 0
        rates = []
        for slot in range(1, self.args.workers + 1):
            st = self.slots.get(str(slot), {})
            landings = self.count_landings(self.out / f"slot{slot:02d}.log")
            total_landings += landings
            active_h = None
            rate = None
            if st.get("started"):
                t0 = datetime.fromisoformat(st["started"]).timestamp()
                t1 = min(time.time(), self.end_ts)
                active_h = round((t1 - t0) / 3600, 2)
                if active_h and active_h > 0.05:
                    rate = round(landings / active_h, 1)
                    rates.append(rate)
            yields = [p["landings"] for p in st.get("proxies", [])]
            summary["slots"][str(slot)] = {
                "country": st.get("country") or self.slot_country(slot),
                "landings": landings, "rounds": st.get("rounds", 0),
                "active_hours": active_h, "rate_per_hour": rate,
                "proxies_used": len(st.get("proxies", [])),
                "yield_per_proxy": yields,
                "status": st.get("status"),
                "round_results": st.get("round_results", []),
            }
        summary["landings_total"] = total_landings
        summary["rate_avg_per_browser"] = (
            round(sum(rates) / len(rates), 1) if rates else None)
        summary["rate_min_per_browser"] = min(rates) if rates else None
        summary["yield_avg_per_proxy"] = (
            round(total_landings / self.fetches, 1) if self.fetches else None)
        # CPU/RAM dari metrics
        try:
            recs = [json.loads(x) for x in
                    self.metrics_path.read_text(encoding="utf-8").splitlines()
                    if x.strip()]
            cpus = [r["cpu_pct"] for r in recs if r.get("cpu_pct") is not None]
            summary["cpu_avg_pct"] = round(sum(cpus) / len(cpus), 1) if cpus else None
            summary["cpu_peak_pct"] = max(cpus) if cpus else None
            summary["ram_free_min_gb"] = min(r["ram_free_gb"] for r in recs)
        except Exception:
            pass
        (self.out / "summary.json").write_text(
            json.dumps(summary, indent=1), encoding="utf-8")
        self.log(f"RINGKASAN TAHAP {self.args.workers}: total pendaratan "
                 f"{total_landings}, laju rata-rata "
                 f"{summary['rate_avg_per_browser']}/jam/browser, fetch "
                 f"{self.fetches}, yield "
                 f"{summary['yield_avg_per_proxy']}/proxy")
        self.save_state()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, required=True)
    ap.add_argument("--minutes", type=int, default=90)
    ap.add_argument("--country", default="US")
    # Negara acak per slot (Ron 11 Des 20:08): daftar dipisah
    # koma, tiap slot kebagian acak merata. Kosong = --country.
    ap.add_argument("--countries", default="")
    ap.add_argument("--stagger-min", type=float, default=4)
    ap.add_argument("--profile-root", default=r"D:\bot-staged\profiles")
    ap.add_argument("--out", required=True)
    ap.add_argument("--fetch-budget", type=int, default=40)
    ap.add_argument("--max-rounds-per-proxy", type=int, default=14)
    ap.add_argument("--stale-min", type=int, default=90)
    ap.add_argument("--round-timeout-min", type=int, default=55)
    # Tahap 12-R3: antrean launch lintas slot (maks N launch
    # Camoufox bersamaan) — tahap 12: 11x timeout 180 dtk
    # berkaskade karena stagger 2 mnt < waktu launch di bawah
    # beban. Runner membaca gerbang dari env ini.
    ap.add_argument("--launch-gate-max", type=int, default=3)
    args = ap.parse_args()
    Harness(args).run()


if __name__ == "__main__":
    main()

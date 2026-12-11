"""Anti-captcha ALWAYS-ON — subsistem permanen BOT V3.

Port dari server/anticaptcha.py BOT v2 (baca penuh saat porting),
disesuaikan untuk V3 (desktop Windows, Python + tkinter, stdlib saja):

  - TIDAK mengimpor apa pun dari bot-baru (server/settings/store
    tidak ada di V3). Semua helper file lokal di modul ini.
  - Data dir = folder aplikasi (di samping anticaptcha.py):
    flagged_ips.json, anticaptcha_state.json, rotation_requests.json,
    usage_daily.json. Semua tulis via atomic_json (tulis atomik +
    kunci file antar-proses + kunci thread) — pelajaran B1.
  - check_virtual_launch PLATFORM-AWARE (keputusan Ron 2026-11-25
    20:09 WIB — V3 cross-platform Windows + Linux):
      Linux: WAJIB cek CAMOUFOX_VIRTUAL_DISPLAY_SIZE == "1920x1080"
      (tolak bila hilang/salah — tanpa itu display virtual 1x1 dan
      semua gerakan mouse ter-clamp ke (0,0)); bila
      require_virtual_flag=True, perintah launch harus mengandung
      "--virtual" (jalur Xvfb launch.py).
      Windows: TIDAK ADA Xvfb dan tidak ada display virtual
      terpisah — kembalikan (True, ...) dengan penjelasan jujur
      bahwa gerakan mouse/kursor bot terjadi di dalam jendela
      browser Camoufox sendiri, bukan kursor sistem.
    JANGAN klaim perlindungan yang tidak ada di platform mana pun.
  - TIDAK PERNAH mengalokasi IP dan TIDAK PERNAH memegang token
    (record_captcha hanya menulis rotation request; parent/GUI yang
    alokasi IP segar).

Lapisan ini TIDAK PERNAH bisa dimatikan dari UI. Ia bekerja di:
  1. CATATAN FLAG LAMA — registry flagged_ips.json tetap ada
     sebagai catatan riwayat (seed + disposisi manusia), TAPI sejak
     perintah Ron 2026-12-08 08:35 WIB registry TIDAK lagi
     memblokir apa pun dan captcha TIDAK lagi menulis FLAG baru.
  2. PRE-RUN GATE — sebelum Start/run: hanya pacing yang
     menegakkan penolakan (jeda acak 5-15 menit antar run penuh
     di IP yang sama). Cek "flag" dan "cooldown" tetap dilaporkan
     untuk transparansi, tapi selalu lolos: FLAG lama hanya
     catatan, cooldown captcha 120 menit DIHAPUS.
  3. POST-RUN HANDLING — log run dipindai captcha; bila kena,
     YouTube di-probe lewat proxy yang sama (yt_probe.py).
     YT bisa dibuka -> IP DIPERTAHANKAN (tanpa FLAG, tanpa
     rotation request). YT tidak bisa dibuka -> rotation request
     ditulis (rotasi biasa TANPA FLAG permanen; parent yang
     alokasi IP segar). Penentu tunggalnya kemampuan membuka YT.

Aturan Ron: solusi captcha hanya GRATIS. Tidak ada solver berbayar.
JANGAN nyalakan koneksi API UI.Vision (port 8899).
"""
from __future__ import annotations

import os
import random
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import atomic_json

# ---- Konstanta aturan (SAMA dengan v2) ----
COOLDOWN_MINUTES = 120        # konstanta lama — cooldown captcha DIHAPUS
                              # (Ron 8 Des 2026); tidak lagi menegakkan gate
PACE_MIN_MINUTES = 5          # jeda minimum antar run penuh di IP yang sama
PACE_MAX_MINUTES = 15         # ...diacak per run (5-15 mnt) supaya tidak berpola
VIRTUAL_DISPLAY_SIZE = "1920x1080"  # ukuran display virtual (Linux/Xvfb)

# Folder data = folder aplikasi (di samping anticaptcha.py). Variabel
# module-level supaya tes bisa mengarahkannya ke folder sementara.
DATA_DIR = Path(__file__).resolve().parent

FLAGS_FILE = "flagged_ips.json"
STATE_FILE = "anticaptcha_state.json"
ROTATION_FILE = "rotation_requests.json"
USAGE_FILE = "usage_daily.json"

_lock = threading.RLock()

# ---- Disposisi IP ter-FLAG (perintah Ron 2026-11-12 18:41 WIB) ----
DISPOSITIONS = ("quarantine", "script2", "discard", "keep")
DEFAULT_DISPOSITION = "quarantine"
DISPOSITION_LABELS = {
    "quarantine": "Karantina (tahan — pilih dulu)",
    "script2": "Pakai untuk Script 2 saja",
    "discard": "Buang (tolak semua)",
    "keep": "Tetap pakai (dengan peringatan)",
}
DISPOSITION_DESCRIPTIONS = {
    "quarantine": "Catatan lama 'karantina' — sejak 8 Des 2026 tidak memblokir; pemakaian IP ditentukan probe YouTube.",
    "script2": "Catatan lama 'Script 2 saja' — sejak 8 Des 2026 tidak memblokir slot mana pun; penentu probe YouTube.",
    "discard": "Catatan lama 'buang' — sejak 8 Des 2026 tidak memblokir; entri tetap disimpan sebagai riwayat.",
    "keep": "Catatan lama 'tetap pakai' — IP dipakai normal; gate menampilkan catatan FLAG lama sebagai peringatan.",
}


# ---- Seed: IP yang SUDAH terbukti kena captcha (jangan dipakai lagi) ----
# Data IP publik dari riwayat tes (bukan kredensial) — boleh ditulis.
SEED_FLAGS = [
    {
        "ip": "0.0.0.0", "order": 0, "city": "REDACTED",
        "country": "GB", "isp": "Virgin Media",
        "reason": "Captcha di run UK2 (v9 fixed, captchaFound=true, /sorry/)",
        "detected_at": "2026-11-11", "source": "ronde v9 UK2",
    },
    {
        "ip": "0.0.0.0", "order": 0, "city": "REDACTED",
        "country": "DE", "isp": "Deutsche Telekom",
        "reason": "Captcha headless (/sorry/, reCAPTCHA Jerman)",
        "detected_at": "2026-11-11", "source": "ronde v8 DE headless",
    },
    {
        "ip": "0.0.0.0", "order": 0, "city": "REDACTED",
        "country": "GB", "isp": "Sky UK",
        "reason": "Captcha pertama di tes alur pencarian (redirect /sorry/)",
        "detected_at": "2026-11-12", "source": "ronde XModules",
    },
    {
        "ip": "0.0.0.0", "order": 0, "city": "REDACTED",
        "country": "GB", "isp": "Virgin Media",
        "reason": "Captcha 3/3 pencarian (bisect)",
        "detected_at": "2026-11-12", "source": "ronde bisect",
    },
    {
        "ip": "0.0.0.0", "order": 0, "city": "REDACTED",
        "country": "GB", "isp": "Virgin Media",
        "reason": "Rotasi ke Thailand (1.0.140.74) + flaky + captcha",
        "detected_at": "2026-11-12", "source": "ronde bisect lanjutan",
    },
    {
        "ip": "0.0.0.0", "order": 0, "city": "REDACTED",
        "country": "GB", "isp": "Sky UK",
        "reason": "Captcha di pencarian pertama run fix2b (btnOK=false status=captcha)",
        "detected_at": "2026-11-12", "source": "ronde v13-fix2b run 1",
    },
]

# ---- Pola log captcha (BUKTI EKSEKUSI, bukan string di source macro) ----
# Yang TIDAK dipakai (sengaja): "CAPTCHA_FOUND" (label di source macro)
# dan vonis runner string-match (false positive terbukti). Hanya pola
# di bawah yang dihitung.
_CAPTCHA_PATTERNS = [
    (re.compile(r"captchaFound\s*=\s*true", re.I),
     "captchaFound=true (deteksi macro)"),
    (re.compile(r"CAPTCHA\s+TERDETEKSI", re.I),
     "CAPTCHA TERDETEKSI (echo macro / vonis rotasi runner)"),
    (re.compile(r"halaman blokir/captcha terdeteksi", re.I),
     "halaman blokir/captcha terdeteksi (deteksi runner)"),
    (re.compile(r"/sorry/", re.I),
     "redirect /sorry/ Google"),
    (re.compile(r"status\s*=\s*captcha", re.I),
     "status=captcha (log runner JS)"),
    (re.compile(r"sorry/index", re.I),
     "sorry/index (halaman blokir Google)"),
]
_NEGATIVE_GUARD = re.compile(r"captchaFound\s*=\s*false", re.I)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_ts(value: str):
    """Parse ISO '...Z' atau tanggal 'YYYY-MM-DD' -> datetime (UTC)."""
    if not value:
        return None
    try:
        if len(value) == 10:
            return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _read(name: str, default):
    p = DATA_DIR / name
    if not p.exists():
        return default
    try:
        import json

        data = json.loads(p.read_text(encoding="utf-8"))
        return data if type(data) is type(default) or default is None else default
    except Exception:
        return default


def _write(name: str, data) -> None:
    atomic_json.atomic_write_json(DATA_DIR / name, data)


def _update(name: str, default, fn):
    """Baca-ubah-tulis di bawah kunci thread + kunci file (B1)."""
    with _lock:
        return atomic_json.locked_json_update(DATA_DIR / name, default, fn)


# ---- FLAG registry ----
def ensure_seed_flags() -> list:
    """Buat flagged_ips.json dari seed bila belum ada; gabungkan seed
    yang belum ada bila file sudah ada. Tidak pernah menghapus entri
    manusia. Migrasi: entri lama tanpa disposisi diberi disposisi
    default karantina + riwayat (aditif)."""
    with _lock:
        flags = _read(FLAGS_FILE, None)
        if flags is None:
            flags = []
            for seed in SEED_FLAGS:
                e = dict(seed)
                e["disposition"] = DEFAULT_DISPOSITION
                e["disposition_history"] = [{
                    "at": seed.get("detected_at", ""),
                    "from": None, "to": DEFAULT_DISPOSITION,
                    "by": "system (seed)",
                    "note": "Disposisi awal karantina — pilih di halaman Proxies.",
                }]
                flags.append(e)
            _write(FLAGS_FILE, flags)
            return flags
        have = {f.get("ip") for f in flags if isinstance(f, dict)}
        changed = False
        for seed in SEED_FLAGS:
            if seed["ip"] not in have:
                e = dict(seed)
                e["disposition"] = DEFAULT_DISPOSITION
                e["disposition_history"] = [{
                    "at": seed.get("detected_at", ""),
                    "from": None, "to": DEFAULT_DISPOSITION,
                    "by": "system (seed)",
                    "note": "Disposisi awal karantina — pilih di halaman Proxies.",
                }]
                flags.append(e)
                changed = True
        for f in flags:
            if isinstance(f, dict) and f.get("disposition") not in DISPOSITIONS:
                f["disposition"] = DEFAULT_DISPOSITION
                f.setdefault("disposition_history", []).append({
                    "at": _iso(_now_utc()), "from": None,
                    "to": DEFAULT_DISPOSITION, "by": "system (migrasi)",
                    "note": "Entri lama tanpa disposisi -> karantina (default).",
                })
                changed = True
        if changed:
            _write(FLAGS_FILE, flags)
        return flags


def get_flags() -> list:
    return ensure_seed_flags()


def is_flagged(ip: str):
    """Kembalikan entri FLAG untuk IP itu, atau None bila bersih."""
    if not ip:
        return None
    for f in get_flags():
        if f.get("ip") == ip:
            return f
    return None


def get_default_disposition() -> str:
    """Disposisi default untuk IP yang BARU ter-flag (default: karantina).
    Disimpan di anticaptcha_state.json; diubah manusia lewat Settings."""
    d = _state().get("default_disposition")
    return d if d in DISPOSITIONS else DEFAULT_DISPOSITION


def set_default_disposition(disposition: str) -> dict:
    """Ubah disposisi default (keputusan manusia lewat Settings)."""
    if disposition not in DISPOSITIONS:
        return {"ok": False,
                "error": f"disposisi tidak dikenal: {disposition} "
                         f"(pilih: {', '.join(DISPOSITIONS)})"}

    def _upd(st: dict) -> dict:
        old = st.get("default_disposition") \
            if st.get("default_disposition") in DISPOSITIONS \
            else DEFAULT_DISPOSITION
        st["default_disposition"] = disposition
        st.setdefault("default_disposition_history", []).append({
            "at": _iso(_now_utc()), "from": old, "to": disposition,
            "by": "UI (Settings)",
        })
        return st

    _update(STATE_FILE, {"captcha_events": {}, "last_runs": {}}, _upd)
    return {"ok": True, "default_disposition": disposition,
            "label": DISPOSITION_LABELS[disposition]}


def set_disposition(exit_ip: str, disposition: str, by: str = "UI") -> dict:
    """Ubah disposisi satu IP ter-FLAG (keputusan manusia lewat UI).
    Sistem TIDAK PERNAH memanggil ini sendiri — tidak ada auto-buang.
    Riwayat perubahan dicatat di entri (disposition_history)."""
    if disposition not in DISPOSITIONS:
        return {"ok": False,
                "error": f"disposisi tidak dikenal: {disposition} "
                         f"(pilih: {', '.join(DISPOSITIONS)})"}
    if not exit_ip:
        return {"ok": False, "error": "exit_ip kosong"}
    with _lock:
        flags = ensure_seed_flags()
        entry = next((f for f in flags if f.get("ip") == exit_ip), None)
        if entry is None:
            return {"ok": False,
                    "error": f"IP {exit_ip} tidak ada di FLAG registry — "
                             f"disposisi hanya untuk IP ter-flag"}
        old = entry.get("disposition", DEFAULT_DISPOSITION)
        entry["disposition"] = disposition
        entry.setdefault("disposition_history", []).append({
            "at": _iso(_now_utc()), "from": old, "to": disposition,
            "by": by,
            "note": DISPOSITION_DESCRIPTIONS[disposition],
        })
        _write(FLAGS_FILE, flags)
    return {"ok": True, "ip": exit_ip, "disposition": disposition,
            "label": DISPOSITION_LABELS[disposition], "previous": old}


# ---- State: captcha_events + last_runs ----
def _state() -> dict:
    st = _read(STATE_FILE, None)
    if not isinstance(st, dict):
        st = {"captcha_events": {}, "last_runs": {}}
    st.setdefault("captcha_events", {})
    st.setdefault("last_runs", {})
    return st


def _save_state(st: dict) -> None:
    _write(STATE_FILE, st)


def record_captcha(profile_id: str, exit_ip: str, order, evidence: list,
                   source: str = "log scan", yt_ok=None,
                   yt_detail: str = "") -> dict:
    """Catat event captcha TANPA mem-FLAG IP (Ron 8 Des 2026:
    "Gausah di flag. Tetep gunain aja. Yg penting bisa untuk buka
    yt"). Registry flagged_ips.json TIDAK disentuh di sini — ia
    hanya catatan riwayat lama.

    Rotation request ditulis HANYA bila yt_ok is False (YouTube
    tidak bisa dibuka lewat IP ini) atau yt_ok None (pemanggil lama
    yang belum mem-probe YT — rotasi demi keamanan, tetap tanpa
    FLAG). yt_ok True -> IP dipertahankan, tidak ada rotation
    request. TIDAK mengalokasi IP (parent/GUI yang alokasi IP
    segar) dan TIDAK memegang token."""
    now = _iso(_now_utc())
    rotate = yt_ok is not True
    req = None
    with _lock:
        def _upd_state(st: dict) -> dict:
            st.setdefault("captcha_events", {})
            st.setdefault("last_runs", {})
            st["captcha_events"][exit_ip] = {
                "profile_id": profile_id, "order": order,
                "detected_at": now, "evidence": evidence[:5],
                "source": source,
                "yt_ok": yt_ok, "yt_detail": yt_detail,
                "decision": "keep" if yt_ok else "rotate",
            }
            return st

        _update(STATE_FILE, {"captcha_events": {}, "last_runs": {}}, _upd_state)

        if rotate:
            def _upd_reqs(reqs: list) -> list:
                nonlocal req
                pending = next((r for r in reqs
                                if r.get("profile_id") == profile_id
                                and r.get("old_ip") == exit_ip
                                and r.get("status") == "pending"), None)
                if pending is None:
                    alasan = ("YT tidak bisa dibuka" if yt_ok is False
                              else "Captcha (YT belum terverifikasi)")
                    req = {
                        "id": "rot-" + time.strftime("%Y%m%d-%H%M%S"),
                        "created_at": now, "profile_id": profile_id,
                        "old_ip": exit_ip, "old_order": order,
                        "reason": (f"{alasan}: "
                                   + "; ".join(evidence[:2])
                                   + (f" — {yt_detail}" if yt_detail
                                      else "")),
                        "status": "pending",
                        "note": ("Parent yang alokasi IP segar — "
                                 "launcher tidak alokasi. IP lama "
                                 "TIDAK di-FLAG (Ron 8 Des 2026); "
                                 "rotasi hanya karena YT tidak bisa "
                                 "dibuka lewat IP ini."),
                    }
                    reqs.append(req)
                return reqs

            _update(ROTATION_FILE, [], _upd_reqs)
    return {"flagged_ip": None, "flagged": False, "exit_ip": exit_ip,
            "yt_ok": yt_ok, "rotation_request": req}


def handle_captcha(profile_id: str, exit_ip: str, order, evidence: list,
                   proxy_url: str = None, yt_probe=None,
                   source: str = "log scan") -> dict:
    """Penanganan captcha utuh (Ron 8 Des 2026): probe YouTube
    lewat proxy yang sama, lalu putuskan IP dipertahankan atau
    rotasi — TANPA FLAG di kedua cabang.

    yt_probe: callable(proxy_url) -> (ok, detail); bawaan
    yt_probe.probe_youtube. Tanpa proxy_url / probe gagal ->
    yt_ok False (YT tidak bisa diverifikasi = tidak bisa dibuka)
    -> rotasi. Kembalikan {"decision": "keep"|"rotate", "yt_ok",
    "yt_detail", "exit_ip", "flagged": False, "rotation_request"}.
    Tidak pernah melempar."""
    if yt_probe is None:
        try:
            import yt_probe as _yt_probe_mod

            yt_probe = _yt_probe_mod.probe_youtube
        except Exception:
            yt_probe = None
    if yt_probe is not None and proxy_url:
        try:
            yt_ok, yt_detail = yt_probe(proxy_url)
        except Exception as exc:
            yt_ok, yt_detail = False, f"probe YouTube gagal ({exc})"
    else:
        yt_ok, yt_detail = False, ("probe YouTube tidak tersedia "
                                   "(proxy URL kosong) — YT tidak "
                                   "bisa diverifikasi")
    rec = record_captcha(profile_id, exit_ip, order, evidence,
                         source=source, yt_ok=bool(yt_ok),
                         yt_detail=yt_detail)
    return {"decision": "keep" if yt_ok else "rotate",
            "yt_ok": bool(yt_ok), "yt_detail": yt_detail,
            "exit_ip": exit_ip, "flagged": False,
            "rotation_request": rec.get("rotation_request")}


def bump_usage(kind: str) -> dict:
    """Naikkan penghitung harian pemakaian proxy — bentuk PERSIS
    proxy_usage.json bot lama: {tanggal: {run, tes, total, warm}}.
    kind: 'run' (akhir run live), 'tes' (satu chain check proxy), atau
    'warm' (satu pemanasan cookies berhasil).
    'total' = run + tes + warm.
    File: usage_daily.json di folder aplikasi."""
    if kind not in ("run", "tes", "warm"):
        return {}
    today = time.strftime("%Y-%m-%d")

    def _upd(usage: dict) -> dict:
        if not isinstance(usage, dict):
            usage = {}
        day = usage.get(today) or {"run": 0, "tes": 0, "total": 0, "warm": 0}
        day[kind] = int(day.get(kind, 0)) + 1
        day["total"] = int(day.get("run", 0)) + int(day.get("tes", 0)) + int(day.get("warm", 0))
        usage[today] = day
        return usage

    with _lock:
        usage = _update(USAGE_FILE, {}, _upd)
    return dict(usage.get(today, {}))


def get_usage_daily() -> dict:
    """Penghitung harian (bentuk proxy_usage.json bot lama) + total."""
    usage = _read(USAGE_FILE, {})
    if not isinstance(usage, dict):
        usage = {}
    total_run = sum(int(d.get("run", 0)) for d in usage.values() if isinstance(d, dict))
    return {"days": usage, "total_run": total_run,
            "note": "Bentuk sama dengan proxy_usage.json bot lama "
                    "(per hari: run/tes/total/warm)."}


def record_run_end(profile_id: str, exit_ip: str, run_id: str) -> dict:
    """Catat akhir run penuh (live saja) + tentukan jeda pacing acak
    5-15 menit sebelum IP itu boleh dipakai run penuh lagi."""
    if not exit_ip:
        return {}
    gap = random.randint(PACE_MIN_MINUTES, PACE_MAX_MINUTES)

    def _upd(st: dict) -> dict:
        st.setdefault("captcha_events", {})
        st.setdefault("last_runs", {})
        ended = _now_utc()
        st["last_runs"][exit_ip] = {
            "profile_id": profile_id, "run_id": run_id,
            "ended_at": _iso(ended),
            "next_allowed_at": _iso(ended + timedelta(minutes=gap)),
            "pace_gap_minutes": gap,
        }
        return st

    _update(STATE_FILE, {"captcha_events": {}, "last_runs": {}}, _upd)
    bump_usage("run")
    return {"next_allowed_at": _iso(_now_utc() + timedelta(minutes=gap)),
            "pace_gap_minutes": gap}


# ---- Pre-run gate ----
def pre_run_gate(profile_id: str, exit_ip: str = None,
                 include_pacing: bool = True, macro_slot=None) -> dict:
    """Nilai boleh/tidaknya Start/run untuk profil itu.

    Sejak perintah Ron 2026-12-08 08:35 WIB hanya PACING yang bisa
    menolak gate. Checks tetap tiga untuk transparansi:
    (a) "flag" — catatan FLAG lama TIDAK memblokir (selalu lolos;
        penentu pemakaian IP adalah probe YouTube saat captcha),
    (b) "cooldown" — cooldown captcha 120 menit DIHAPUS (selalu
        lolos), (c) "pacing" — jeda acak 5-15 menit antar run
        penuh di IP yang sama (tetap berlaku).

    macro_slot: "script1" | "script2" | None — kini hanya
    keterangan; disposisi lama tidak lagi membedakan slot.
    Respons membawa 'warning' bila IP punya catatan FLAG lama
    supaya UI menampilkannya, plus 'flag_disposition' (catatan
    disposisi lama) dan 'macro_slot' untuk penjelasan.
    """
    checks = []
    now = _now_utc()
    slot = macro_slot
    warning = None

    flag = is_flagged(exit_ip) if exit_ip else None
    flag_ok = True
    if flag is None:
        flag_detail = (f"IP {exit_ip} tidak ada di catatan FLAG lama"
                       if exit_ip else "Profil ini belum punya exit IP")
    else:
        reason = flag.get("reason", "")
        detected = flag.get("detected_at", "")
        flag_detail = (f"IP {exit_ip} ada di catatan FLAG lama "
                       f"({reason}, {detected}) — catatan saja, "
                       f"TIDAK memblokir (Ron 8 Des 2026); penentu "
                       f"pemakaian IP adalah probe YouTube saat "
                       f"captcha terdeteksi")
        warning = flag_detail
    checks.append({
        "name": "flag",
        "ok": flag_ok,
        "detail": flag_detail,
    })

    st = _state()
    ev = st["captcha_events"].get(exit_ip) if exit_ip else None
    cooldown_ok = True
    if ev:
        cooldown_detail = (f"Captcha terakhir tercatat "
                           f"{ev.get('detected_at')} — cooldown "
                           f"captcha dihapus (Ron 8 Des 2026); IP "
                           f"tetap boleh dipakai selama YouTube "
                           f"bisa dibuka")
    else:
        cooldown_detail = "Tidak ada captcha tercatat untuk IP ini"
    checks.append({"name": "cooldown", "ok": cooldown_ok, "detail": cooldown_detail})

    pace_ok, pace_detail = True, "Tidak ada run penuh sebelumnya di IP ini"
    if include_pacing and exit_ip:
        last = st["last_runs"].get(exit_ip)
        if last:
            nxt = _parse_ts(last.get("next_allowed_at"))
            if nxt and now < nxt:
                left = int((nxt - now).total_seconds() // 60) + 1
                pace_ok = False
                pace_detail = (f"Pacing: jeda antar run penuh belum habis, "
                               f"{left} mnt lagi (run {last.get('run_id')}, "
                               f"jeda acak {last.get('pace_gap_minutes')} mnt)")
            elif nxt:
                pace_detail = (f"Pacing lolos (run terakhir {last.get('run_id')} "
                               f"berakhir {last.get('ended_at')})")
    checks.append({"name": "pacing", "ok": pace_ok, "detail": pace_detail})

    failed = [c for c in checks if not c["ok"]]
    return {
        "allowed": not failed,
        "profile_id": profile_id,
        "exit_ip": exit_ip,
        "macro_slot": slot,
        "flag_disposition": (flag.get("disposition", DEFAULT_DISPOSITION)
                             if flag else None),
        "warning": warning,
        "checks": checks,
        "reason": ("; ".join(c["detail"] for c in failed)
                   if failed else "Gate lolos — catatan FLAG lama "
                                  "tidak memblokir, cooldown captcha "
                                  "dihapus, pacing OK"),
    }


def next_allowed_at(exit_ip: str):
    """ISO next_allowed_at pacing untuk IP itu, atau None bila tidak ada."""
    if not exit_ip:
        return None
    last = _state()["last_runs"].get(exit_ip)
    return last.get("next_allowed_at") if last else None


def pacing_only_denial(gate: dict) -> bool:
    """True bila gate ditolak HANYA karena pacing (flag + cooldown
    lolos — sejak 8 Des 2026 keduanya selalu lolos, jadi penolakan
    gate praktis selalu pacing). Penolakan pacing boleh ditunggu
    (jeda 5-15 mnt, lalu lolos sendiri)."""
    if gate.get("allowed"):
        return False
    checks = {c["name"]: c["ok"] for c in gate.get("checks", [])}
    return (checks.get("flag", True) and checks.get("cooldown", True)
            and not checks.get("pacing", True))


def ip_status(exit_ip: str) -> dict:
    """Status anti-captcha satu IP untuk halaman Proxies."""
    if not exit_ip:
        return {"status": "unknown", "detail": "Tidak ada exit IP",
                "disposition": None}
    flag = is_flagged(exit_ip)
    st = _state()
    last = st["last_runs"].get(exit_ip)
    if last:
        nxt = _parse_ts(last.get("next_allowed_at"))
        if nxt and _now_utc() < nxt:
            left = int((nxt - _now_utc()).total_seconds() // 60) + 1
            return {"status": "pacing",
                    "detail": f"Jeda pacing {left} mnt lagi"}
    if flag:
        # Ron 8 Des 2026: catatan FLAG lama tidak memblokir —
        # status tetap "ok" dengan keterangan catatan.
        disp = flag.get("disposition", DEFAULT_DISPOSITION)
        return {"status": "ok",
                "detail": ("Catatan FLAG lama: "
                           + flag.get("reason", "Ter-flag")
                           + " — tidak memblokir; penentu probe "
                             "YouTube"),
                "since": flag.get("detected_at"),
                "disposition": disp,
                "disposition_label": DISPOSITION_LABELS.get(disp, disp),
                "flagged_record": True}
    return {"status": "ok",
            "detail": "Bersih — tidak ada catatan FLAG/pacing"}


# ---- Log parser ----
def scan_log_for_captcha(text: str):
    """Pindai teks log run. Kembalikan (ketemu, [bukti]).
    Hanya pola bukti eksekusi; string di source macro / vonis runner
    string-match SENGAJA tidak dihitung (false positive terbukti).
    Guard: captchaFound=false saja (tanpa =true) bukan bukti."""
    evidence = []
    if not text:
        return False, evidence
    for pattern, label in _CAPTCHA_PATTERNS:
        if pattern.search(text):
            evidence.append(label)
    if not evidence:
        return False, evidence
    return True, evidence


# ---- Kursor virtual (platform-aware: Linux Xvfb vs Windows) ----
def virtual_display_env() -> dict:
    """Env untuk subprocess engine/runner — nilai virtual display
    DIPAKSA (bukan setdefault): bila parent env kebetulan berisi nilai
    salah (mis. 1x1), nilai itu TIDAK BOLEH bocor ke browser.
    Cross-platform: di Windows variabel ini tidak dipakai Xvfb
    (tidak ada efek), di Linux ia yang mengaktifkan display virtual
    Camoufox 1920x1080."""
    env = dict(os.environ)
    env["CAMOUFOX_VIRTUAL_DISPLAY_SIZE"] = VIRTUAL_DISPLAY_SIZE
    return env


def check_virtual_launch(cmd=None, env=None, require_virtual_flag: bool = True):
    """Guard launch virtual — PLATFORM-AWARE (V3 cross-platform).

    Linux (POSIX):
      - env CAMOUFOX_VIRTUAL_DISPLAY_SIZE harus == "1920x1080",
        bila hilang/salah -> (False, ...) — launch DITOLAK. Tanpa
        ini display virtual jatuh ke 1x1 dan semua gerakan mouse
        ter-clamp ke (0,0) (pelajaran Camoufox, akar masalah v12).
      - bila require_virtual_flag=True, perintah launch harus
        mengandung "--virtual" (jalur Xvfb launch.py).
    Windows:
      - TIDAK ADA Xvfb dan tidak ada display virtual terpisah —
        selalu (True, ...) dengan penjelasan jujur: gerakan
        mouse/kursor bot terjadi di dalam jendela browser Camoufox
        sendiri (via Playwright/Camoufox `humanize`), BUKAN di
        kursor sistem. Tidak ada klaim perlindungan yang tidak ada.
    """
    if sys.platform == "win32":
        return (True, "Windows: tidak memakai Xvfb; gerakan mouse/kursor "
                      "bot terjadi di dalam jendela browser Camoufox sendiri, "
                      "bukan kursor sistem")
    if not env or env.get("CAMOUFOX_VIRTUAL_DISPLAY_SIZE") != VIRTUAL_DISPLAY_SIZE:
        return (False, "Display virtual tidak ter-set "
                       f"(CAMOUFOX_VIRTUAL_DISPLAY_SIZE="
                       f"{(env or {}).get('CAMOUFOX_VIRTUAL_DISPLAY_SIZE')!r}, "
                       f"harus {VIRTUAL_DISPLAY_SIZE!r}) — launch ditolak "
                       f"supaya kursor utama tidak tersentuh")
    if require_virtual_flag and "--virtual" not in (cmd or []):
        return (False, "Perintah launch tanpa --virtual — "
                       "bot hanya boleh jalan lewat Xvfb (display virtual)")
    return (True, f"Virtual display {VIRTUAL_DISPLAY_SIZE} (Xvfb) — "
                  f"kursor utama aman")


def get_rotation_requests() -> list:
    return _read(ROTATION_FILE, [])


def mark_rotation_done(req_id: str) -> dict:
    def _upd(reqs: list) -> list:
        for r in reqs:
            if r.get("id") == req_id:
                r["status"] = "done"
                r["done_at"] = _iso(_now_utc())
                break
        return reqs

    with _lock:
        reqs = _update(ROTATION_FILE, [], _upd)
    for r in reqs:
        if r.get("id") == req_id:
            return {"ok": True, "id": req_id}
    return {"ok": False, "error": f"rotation request tidak ditemukan: {req_id}"}


def get_status() -> dict:
    """Ringkasan untuk halaman Settings/Proxies."""
    flags = get_flags()
    st = _state()
    reqs = get_rotation_requests()
    if sys.platform == "win32":
        cursor_rule = ("Windows: tidak memakai Xvfb; gerakan mouse/kursor bot "
                       "terjadi di dalam jendela browser Camoufox sendiri, "
                       "bukan kursor sistem")
        cursor = "di dalam jendela browser Camoufox sendiri — bukan kursor sistem (Windows, tanpa Xvfb)"
        virtual_display = None
    else:
        cursor_rule = (f"Kursor bot SELALU virtual (Xvfb {VIRTUAL_DISPLAY_SIZE}) "
                       "— tidak pernah menyentuh kursor utama")
        cursor = f"virtual (Xvfb {VIRTUAL_DISPLAY_SIZE}) — kursor utama tidak terganggu"
        virtual_display = VIRTUAL_DISPLAY_SIZE
    return {
        "always_on": True,
        "rules": [
            "Anti-captcha ALWAYS-ON — tidak bisa dimatikan dari UI",
            "Captcha TIDAK mem-FLAG IP (Ron 8 Des 2026): IP dipertahankan selama YouTube bisa dibuka lewat IP itu; rotasi hanya bila YouTube tidak bisa dibuka (tanpa FLAG permanen)",
            "Registry FLAG lama hanya catatan riwayat — tidak memblokir Start/run; cooldown captcha 120 menit dihapus",
            f"Pacing: jeda acak {PACE_MIN_MINUTES}-{PACE_MAX_MINUTES} menit antar run penuh di IP yang sama",
            "Captcha hanya dihindari (perilaku manusia + ketik, bukan GET) — tidak ada solver; solusi gratis saja",
            cursor_rule,
        ],
        "cooldown_minutes": COOLDOWN_MINUTES,
        "pace_min_minutes": PACE_MIN_MINUTES,
        "pace_max_minutes": PACE_MAX_MINUTES,
        "virtual_display": virtual_display,
        "cursor": cursor,
        "flagged_count": len(flags),
        "flagged_ips": flags,
        "default_disposition": get_default_disposition(),
        "dispositions": [
            {"value": d, "label": DISPOSITION_LABELS[d],
             "description": DISPOSITION_DESCRIPTIONS[d]}
            for d in DISPOSITIONS
        ],
        "disposition_note": ("Catatan FLAG lama tidak memblokir apa pun "
                             "(Ron 8 Des 2026) — disposisi hanya "
                             "keterangan riwayat; pemakaian IP "
                             "ditentukan probe YouTube saat captcha."),
        "captcha_events": st["captcha_events"],
        "pending_rotation_requests": [r for r in reqs if r.get("status") == "pending"],
        "rotation_requests": reqs,
    }

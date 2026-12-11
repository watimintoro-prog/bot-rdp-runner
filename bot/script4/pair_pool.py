#!/usr/bin/env python3
"""Pool proxy x profil untuk Script 4 DIRECT — rotasi pasangan (proxy, profil).

Aturan Ron 5 Des 23:26: proxy boleh dipakai bebas berapa kali, TAPI tidak
boleh dengan profil yang sama. Satu kunjungan = satu pasangan (proxy, profil)
yang belum pernah dipakai + link acak. Profil = folder profil Camoufox
(profile-s4d-01, ...) — tiap profil punya fingerprint sendiri (dikunci
muat_atau_buat_fingerprint di s4_direct.py) + cookie sendiri, jadi tiap
pasangan = identitas browser + IP yang berbeda.

Pool disimpan di runs/s4-direct-pool.json (lokal saja — berisi kredensial
proxy seperti shopsocks_raw.json; JANGAN dibagikan): {proxies: [{host, port,
username, password, last_used, uses}], pairs: ["host:port|profil", ...],
profiles: ["profile-s4d-01", ...]}. Kunjungan jalan sekuensial (satu proses
dalam satu waktu), jadi baca/tulis biasa cukup; simpan atomik via temp file.

Jeda pakai-ulang per proxy: MIN_REUSE_GAP_S = 180 dtk (backstop — dengan
pool ~10 proxy + pilih acak, jeda alami antar pakai proxy yang sama sudah
menitan). Bila semua proxy masih "panas", ambil proxy segar dari API
(1 panggilan, qty=1) daripada menunggu.
"""

from __future__ import annotations

import json
import os
import random
import time
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parent.parent
POOL_FILE = BOT_DIR / "runs" / "s4-direct-pool.json"
# Lokasi kredensial shopsocks. Resolusi placeholder-aware (7 Des,
# integrasi UI Layar Awal): nilai kosong atau diawali "ISI_" (template
# paket) dianggap TIDAK ADA dan resolusi lanjut ke sumber berikutnya.
#   username: env SHOPSOCKS_USER_NAME
#             > runner_config.json["shopsocks_user_name"] (folder bot)
#             > runner_config.json VM bot-v1 (fallback lama)
#   token:    env SHOPSOCKS_API_TOKEN
#             > runner_config.json["shopsocks_api_token"]
#             > dekripsi DPAPI runner_config.json
#               ["shopsocks_api_token_dpapi"] (Windows, token yang
#               disimpan UI Layar Awal dengan "Ingat token")
#             > credentials.json["shopsocks_api_token"] (file token
#               terpisah UI di non-Windows, mode 0600)
#             > api.txt (folder bot)
#             > api.txt VM bot-v1 (fallback lama)
# Nilai kredensial tidak pernah dicetak.
_VM_BOT_V1 = Path("/home/hatch/workspace/bot-v1")


def _nilai_nyata(v) -> str:
    """Nilai kredensial yang benar-benar ada: bukan kosong dan bukan
    placeholder template paket (awalan "ISI_")."""
    s = str(v or "").strip()
    return s if s and not s.startswith("ISI_") else ""


def _baca_json(path) -> dict:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _dpapi_unprotect(b64: str) -> str:
    """Dekripsi DPAPI (CryptUnprotectData) token tersimpan UI.

    Tiruan minimal layar_awal._dpapi. Windows saja; OS lain / gagal
    -> "" (resolusi lanjut ke sumber berikutnya)."""
    import sys
    if sys.platform != "win32" or not b64:
        return ""
    try:
        import base64
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_char))]

        raw = base64.b64decode(str(b64).encode("ascii"))
        buf = ctypes.create_string_buffer(raw, len(raw))
        blob_in = DATA_BLOB(
            len(raw),
            ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        blob_out = DATA_BLOB()
        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None,
            0x1, ctypes.byref(blob_out))  # UI_FORBIDDEN
        if not ok:
            return ""
        try:
            return ctypes.string_at(
                blob_out.pbData, blob_out.cbData).decode("utf-8")
        finally:
            ctypes.windll.kernel32.LocalFree(blob_out.pbData)
    except Exception:
        return ""

POOL_TARGET = 6       # jumlah proxy di pool (diisi bertahap dari API;
                      # 6 x 20 profil = 120 pasangan — cukup buat rotasi
                      # dan lebih hemat kuota harian 50, aturan Ron 6 Des)
MAX_PROFILES = 120    # jumlah profil maksimum. §35 (7 Des): 40 habis —
                      # gateway shopsocks dipakai ulang lintas fetch
                      # (11 gateway unik, 185 pasangan; gateway
                      # 51.79.193.11:8999 mencapai 40/40 -> S4 exit=2
                      # beruntun). Kunci pasangan kini exit IP (lihat
                      # pick_profile_for), 120 = ruang aman jauh di
                      # atas kebutuhan satu exit IP (~20 kunjungan/sesi).
MIN_REUSE_GAP_S = 180  # jeda minimum sebelum satu proxy dipakai lagi
# Sesi proxy shopsocks kedaluwarsa: bukti 6 Des 01:32 — proxy yang diambil
# 23:26 masih jalan 00:20-00:40 (54-74 mnt) tapi 5/5 kunjungan S4 gagal
# NS_ERROR_CONNECTION_REFUSED pada 01:32 (126 mnt). Proxy fallback yang
# diambil 23:50 masih jalan 01:16-01:32 (86-102 mnt). Batas aman: 90 mnt.
PROXY_MAX_AGE_S = 5400  # buang proxy yang diambil >90 mnt lalu


def _proxy_key(proxy: dict) -> str:
    return f"{proxy['host']}:{proxy['port']}"


def _default_pool() -> dict:
    return {"proxies": [], "pairs": [], "profiles": []}


def load_pool() -> dict:
    try:
        data = json.loads(POOL_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("proxies", [])
            data.setdefault("pairs", [])
            data.setdefault("profiles", [])
            return data
    except Exception:
        pass
    return _default_pool()


def save_pool(pool: dict) -> None:
    POOL_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = POOL_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(pool, indent=1), encoding="utf-8")
    os.replace(tmp, POOL_FILE)


def _read_credentials():
    """Kredensial shopsocks (placeholder-aware, rantai di atas).

    Nilai tidak pernah dicetak. Gagal semua -> FileNotFoundError dengan
    petunjuk lokasi pengisian (diagnostik Windows membacanya).
    """
    user_name = _nilai_nyata(os.environ.get("SHOPSOCKS_USER_NAME"))
    api_token = _nilai_nyata(os.environ.get("SHOPSOCKS_API_TOKEN"))
    cfg = _baca_json(BOT_DIR / "runner_config.json")
    if not user_name:
        user_name = _nilai_nyata(cfg.get("shopsocks_user_name"))
    if not api_token:
        api_token = _nilai_nyata(cfg.get("shopsocks_api_token"))
    if not api_token:
        api_token = _nilai_nyata(_dpapi_unprotect(
            cfg.get("shopsocks_api_token_dpapi") or ""))
    if not api_token:
        api_token = _nilai_nyata(_baca_json(
            BOT_DIR / "credentials.json").get("shopsocks_api_token"))
    if not api_token:
        try:
            api_token = _nilai_nyata(
                (BOT_DIR / "api.txt").read_text(encoding="utf-8"))
        except Exception:
            api_token = ""
    if not user_name:
        user_name = _nilai_nyata(_baca_json(
            _VM_BOT_V1 / "runner_config.json").get(
                "shopsocks_user_name"))
    if not api_token:
        try:
            api_token = _nilai_nyata(
                (_VM_BOT_V1 / "api.txt").read_text(encoding="utf-8"))
        except Exception:
            api_token = ""
    if user_name and api_token:
        return user_name, api_token
    raise FileNotFoundError(
        "kredensial shopsocks tidak ditemukan — isi lewat UI Layar "
        "Awal (kolom API shopsocks5 lalu Submit API), atau "
        "runner_config.json (shopsocks_user_name) + api.txt di folder "
        "utama bot, atau set env SHOPSOCKS_USER_NAME/"
        "SHOPSOCKS_API_TOKEN")


def _held_country() -> str:
    """Negara proxy dari runs/held-country.txt (cermin fetch_proxy.py).

    Nilai harus 2 huruf; tidak valid/kosong -> "CA".
    """
    try:
        val = (BOT_DIR / "runs" / "held-country.txt").read_text(
            encoding="utf-8").strip().upper()
    except OSError:
        return "CA"
    return val if len(val) == 2 and val.isalpha() else "CA"


def fetch_fresh_proxies(n: int) -> list:
    """Ambil n proxy CA segar dari API shopsocks (1 panggilan, qty=n).
    Kembalikan list ProxyInfo (kosong bila gagal) — tidak pernah melempar."""
    import sys
    sys.path.insert(0, str(BOT_DIR))
    try:
        from shopsocks_client import fetch_proxies
        user_name, api_token = _read_credentials()
        proxies, _raw = fetch_proxies(
            country=_held_country(), sock_type="residential", level="1",
            qty=str(n), user_name=user_name, api_token=api_token)
        return list(proxies or [])
    except Exception:
        return []


def _proxy_to_dict(p) -> dict:
    return {"host": p.host, "port": p.port,
            "username": p.username or "", "password": p.password or "",
            "last_used": 0.0, "uses": 0, "fetched_at": time.time()}


def _prune_pool(pool: dict, now: float) -> None:
    """Buang proxy basi (diambil >PROXY_MAX_AGE_S lalu, atau tanpa
    fetched_at = entri lama sebelum penanda ini ada) + duplikat host:port.
    Dipanggil di _ensure_pool sebelum isi ulang — pool yang sudah basi
    tidak pernah dipakai lagi, diganti proxy segar dari API."""
    seen = set()
    kept = []
    for p in pool["proxies"]:
        key = _proxy_key(p)
        if key in seen:
            continue
        seen.add(key)
        fetched = p.get("fetched_at") or 0
        if now - float(fetched) > PROXY_MAX_AGE_S:
            continue
        kept.append(p)
    pool["proxies"] = kept


def _ensure_pool(pool: dict, target: int = POOL_TARGET) -> None:
    """Buang proxy basi/duplikat, lalu isi pool sampai target proxy
    (dedupe host:port). Gagal fetch = diam."""
    _prune_pool(pool, time.time())
    have = {_proxy_key(p) for p in pool["proxies"]}
    need = target - len(pool["proxies"])
    if need <= 0:
        return
    for p in fetch_fresh_proxies(need):
        key = f"{p.host}:{p.port}"
        if key not in have:
            pool["proxies"].append(_proxy_to_dict(p))
            have.add(key)


def _new_profile_name(pool: dict) -> str:
    n = len(pool["profiles"]) + 1
    name = f"profile-s4d-{n:02d}"
    (BOT_DIR / name).mkdir(parents=True, exist_ok=True)
    pool["profiles"].append(name)
    return name


def pick_pair(pool: dict | None = None, now: float | None = None):
    """Pilih satu pasangan (proxy, profil) yang belum pernah dipakai.
    Kembalikan (proxy_dict, profile_name) atau None bila tidak ada
    pasangan yang bisa dipakai (pool kosong + fetch gagal).
    Efek samping: pasangan dicatat + last_used/uses di-update + pool disimpan.
    """
    rng = random.Random()
    now = now if now is not None else time.time()
    pool = pool if pool is not None else load_pool()
    _ensure_pool(pool)
    if not pool["proxies"]:
        return None

    def _feasible():
        out = []
        for p in pool["proxies"]:
            if now - float(p.get("last_used") or 0) < MIN_REUSE_GAP_S:
                continue
            key = _proxy_key(p)
            used = {pair.split("|", 1)[1] for pair in pool["pairs"]
                    if pair.startswith(key + "|")}
            avail = [pr for pr in pool["profiles"] if pr not in used]
            out.append((p, avail))
        return out

    feasible = _feasible()
    if not feasible:
        # Semua proxy masih panas — ambil 1 segar (langsung dingin).
        fresh = fetch_fresh_proxies(1)
        if not fresh:
            return None
        d = _proxy_to_dict(fresh[0])
        if _proxy_key(d) not in {_proxy_key(p) for p in pool["proxies"]}:
            pool["proxies"].append(d)
            feasible = [(d, list(pool["profiles"]))]
        else:
            # Proxy segar ternyata sudah ada di pool — pakai yang ada.
            feasible = [(p, list(pool["profiles"]))
                        for p in pool["proxies"]
                        if _proxy_key(p) == _proxy_key(d)]
    # Proxy yang kehabisan profil (semua profil sudah pernah dipasangkan):
    # buat profil baru bila masih ada slot; bila tidak, proxy itu dilewati.
    choices = []
    for p, avail in feasible:
        if not avail:
            # Hitung ulang dari daftar profil TERKINI — profil yang baru
            # dibuat untuk proxy sebelumnya sudah tersedia (tanpa ini,
            # 1 profil dibuat per proxy pada pick pertama).
            key = _proxy_key(p)
            used_now = {pair.split("|", 1)[1] for pair in pool["pairs"]
                        if pair.startswith(key + "|")}
            avail = [pr for pr in pool["profiles"] if pr not in used_now]
        if not avail:
            if len(pool["profiles"]) < MAX_PROFILES:
                avail = [_new_profile_name(pool)]
            else:
                continue
        for pr in avail:
            choices.append((p, pr))
    if not choices:
        return None
    proxy, profile = rng.choice(choices)
    pool["pairs"].append(f"{_proxy_key(proxy)}|{profile}")
    proxy["last_used"] = now
    proxy["uses"] = int(proxy.get("uses") or 0) + 1
    save_pool(pool)
    return proxy, profile


def _probe_exit_ip(proxy_info) -> str | None:
    """Exit IP proxy (watchdog.fetch_exit_ip, timeout pendek).
    None bila probe gagal — pemanggil jatuh ke kunci gateway."""
    try:
        sys.path.insert(0, str(BOT_DIR))
        import watchdog
        return watchdog.fetch_exit_ip(proxy_info.url(), timeout=5.0)
    except Exception:
        return None


def pick_profile_for(proxy_info, pool: dict | None = None,
                     now: float | None = None,
                     exit_ip: str | None = None):
    """Pilih profil untuk proxy TERTENTU — proxy iterasi loop (aturan
    Ron 6 Des 15:02: script 1,2,3,4 untuk 1 proxy; S4 6-10 impresi per
    loop di proxy iterasi yang sama). Profil dirotasi: pasangan (IP
    yang dilihat Adsterra, profil) tidak pernah diulang (aturan
    5 Des 23:26). §35 (7 Des): kunci pasangan = EXIT IP, bukan
    gateway host:port — gateway shopsocks dipakai ulang lintas
    fetch dengan exit IP berganti, dan kunci gateway menghabiskan
    40 profil untuk satu gateway (S4 exit=2 beruntun putaran
    10-11). Probe exit IP gagal -> kunci gateway (fallback lama).
    Proxy iterasi dimasukkan ke pool bila belum ada (fetched_at =
    sekarang) supaya pasangan tercatat; TIDAK fetch apa pun (proxy sudah
    diambil loop — hemat kuota). Jeda pakai-ulang tidak diterapkan di
    sini: kunjungan S4 sekuensial dengan jeda manusia 30-120 dtk +
    dwell, jadi proxy yang sama memang dipakai beruntun dalam satu loop.
    Kembalikan (proxy_dict, profile_name) atau None bila semua profil
    (maks MAX_PROFILES) sudah pernah dipasangkan dengan exit IP ini."""
    rng = random.Random()
    now = now if now is not None else time.time()
    pool = pool if pool is not None else load_pool()
    gw_key = f"{proxy_info.host}:{proxy_info.port}"
    ip = exit_ip if exit_ip is not None else _probe_exit_ip(proxy_info)
    key = f"exit:{ip}" if ip else gw_key
    proxy = None
    for p in pool["proxies"]:
        if _proxy_key(p) == gw_key:
            proxy = p
            break
    if proxy is None:
        proxy = _proxy_to_dict(proxy_info)
        pool["proxies"].append(proxy)
    used = {pair.split("|", 1)[1] for pair in pool["pairs"]
            if pair.startswith(key + "|")}
    avail = [pr for pr in pool["profiles"] if pr not in used]
    if not avail:
        if len(pool["profiles"]) < MAX_PROFILES:
            avail = [_new_profile_name(pool)]
        else:
            return None
    profile = rng.choice(avail)
    pool["pairs"].append(f"{key}|{profile}")
    proxy["last_used"] = now
    proxy["uses"] = int(proxy.get("uses") or 0) + 1
    save_pool(pool)
    return proxy, profile


def proxy_info_from_dict(d: dict):
    """ProxyInfo dari dict pool (untuk s4_direct.py)."""
    import sys
    sys.path.insert(0, str(BOT_DIR))
    from shopsocks_client import ProxyInfo
    return ProxyInfo(host=d["host"], port=int(d["port"]),
                     username=d.get("username") or "",
                     password=d.get("password") or "")

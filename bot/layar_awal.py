"""Layar awal Profile Bot Runner — tahap 1: submit API shopsocks5.

Isi layar ini (sesuai urutan kerja user):
  - Kolom API shopsocks5: user_name, api_token, negara (multi-centang
    + opsi Acak), sock_type, level.
  - Pemilih negara: tombol membuka daftar centang berisi negara-negara
    yang proxynya akan diambil. Boleh lebih dari satu — tiap ambil
    proxy, negara dipilih bergiliran/acak dari yang dicentang. Opsi
    "Acak" = negara dipilih acak dari daftar lengkap tiap ambil proxy.
  - Tombol "Submit API": memvalidasi isian lalu menyimpan konfigurasi
    ke runner_config.json di folder yang sama. Token hanya ikut
    disimpan bila kotak "Ingat token" dicentang; tanpa centang, token
    hanya hidup di ingatan selama aplikasi terbuka.
  - Tombol "Tes Ambil Proxy": submit + ambil 1 proxy dari API, lalu
    laporkan negara yang terpakai dan IP exit-nya (dicek lewat proxy
    itu sendiri). Struktur respons API (nama field saja, tanpa nilai)
    ikut dicatat di log.
  - Tombol "Hangatkan Cookies": submit + ambil 1 proxy, lalu buka
    Camoufox (profil persisten "profile-hangat") lewat proxy itu dan
    kunjungi beberapa situs populer — menerima banner cookie bila ada —
    supaya profil terkumpul cookie & riwayat seperti pengguna betulan.
    Cookie tersimpan di folder profile-hangat dan menumpuk tiap
    pemanasan. Butuh camoufox terpasang (pip install "camoufox[geoip]"
    lalu python -m camoufox fetch).
  - Ceklis "Simpan profile" + pemilih folder simpan: profile hasil
    pemanasan disimpan PER LOKASI koneksi (kunci: kode negara +
    provinsi dari respons API; mode proxy tetap: per IP exit). Bila
    nanti ada koneksi baru yang lokasinya sama dengan profile yang
    tersimpan, profile itu dipakai lagi. Indeksnya profiles_index.json
    di folder simpan (lihat profile_store.py).
  - Panel "File Data Makro": lampirkan file data untuk makro
    Ui.Vision — di panel ini HANYA file .txt (satu entri per baris);
    file .json adalah file makro dan ditolak. Nama file dicari
    makro persis (mis. keyword.txt dibaca 2.yt, videomusic.txt
    dibaca 3.click). Daftar lampiran tersimpan di runner_config.json
    (data_files). Panel ini dan Log tampil sebagai dua tab
    berdampingan di bagian bawah layar.
  - Tombol "Jalankan Bot": menjalankan file-file makro (.json,
    ditambahkan di panel Makro Ui.Vision — boleh lebih dari satu,
    dijalankan berurutan sebagai satu alur) sebanyak 'Putaran makro
    (loop)' pada sebanyak 'Browser dibuka sekaligus' profile
    bersamaan — tiap pekerja mengambil proxy sendiri, memverifikasi
    exit IP, memakai folder profile per lokasi (atau profile-run),
    lalu memanggil uiv_runner.run_flow. Tombol "Berhenti"
    menghentikan semua pekerja lewat stop_event (driver.abort).
  - Mode "Proxy tetap" untuk uji tanpa API (satu URL proxy manual).

Jalan:  python layar_awal.py        (butuh: pip install "httpx[socks]")
"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

# (kode, nama) — kode 2 huruf seperti yang dipakai API shopsocks5.
COUNTRIES = [
    ("ZA", "Afrika Selatan"), ("US", "Amerika Serikat"), ("SA", "Arab Saudi"),
    ("AR", "Argentina"), ("AU", "Australia"), ("BD", "Bangladesh"),
    ("NL", "Belanda"), ("BR", "Brasil"), ("CZ", "Ceko"), ("CL", "Chili"),
    ("DK", "Denmark"), ("PH", "Filipina"), ("FI", "Finlandia"),
    ("HK", "Hong Kong"), ("HU", "Hungaria"), ("IN", "India"),
    ("ID", "Indonesia"), ("GB", "Inggris"), ("IE", "Irlandia"),
    ("IL", "Israel"), ("IT", "Italia"), ("JP", "Jepang"), ("DE", "Jerman"),
    ("CA", "Kanada"), ("KE", "Kenya"), ("CO", "Kolombia"),
    ("KR", "Korea Selatan"), ("MY", "Malaysia"), ("EG", "Mesir"),
    ("MX", "Meksiko"), ("NG", "Nigeria"), ("NO", "Norwegia"),
    ("PK", "Pakistan"), ("PE", "Peru"), ("FR", "Prancis"),
    ("PL", "Polandia"), ("PT", "Portugal"), ("RO", "Rumania"),
    ("RU", "Rusia"), ("NZ", "Selandia Baru"), ("SG", "Singapura"),
    ("ES", "Spanyol"), ("SE", "Swedia"), ("CH", "Swiss"),
    ("TW", "Taiwan"), ("TH", "Thailand"), ("CN", "Tiongkok"),
    ("TR", "Turki"), ("UA", "Ukraina"), ("AE", "Uni Emirat Arab"),
    ("VN", "Vietnam"), ("GR", "Yunani"),
]
ALL_CODES = [c for c, _ in COUNTRIES]
NAME_OF = dict(COUNTRIES)

# API shopsocks5 menolak permintaan yang tumpang tindih, jadi semua
# pengambilan proxy (run/warm/tes) harus lewat satu kunci bersama.
_FETCH_LOCK = threading.Lock()
_COUNTRY_LOCK = threading.Lock()

LOCALE_OF = {
    "CA": "en-CA", "US": "en-US", "GB": "en-GB", "AU": "en-AU",
    "NZ": "en-NZ", "IE": "en-IE", "SG": "en-SG", "IN": "en-IN",
    "DE": "de-DE", "AT": "de-AT", "CH": "de-CH", "FR": "fr-FR",
    "BE": "fr-BE", "NL": "nl-NL", "ES": "es-ES", "MX": "es-MX",
    "IT": "it-IT", "PT": "pt-PT", "BR": "pt-BR", "JP": "ja-JP",
    "KR": "ko-KR", "PL": "pl-PL", "SE": "sv-SE", "NO": "nb-NO",
    "DK": "da-DK", "FI": "fi-FI", "ID": "id-ID", "MY": "ms-MY",
    "TH": "th-TH", "VN": "vi-VN", "PH": "en-PH", "TR": "tr-TR",
    "ZA": "en-ZA", "AE": "ar-AE", "SA": "ar-SA", "IL": "he-IL",
    "RU": "ru-RU", "UA": "uk-UA", "CZ": "cs-CZ", "RO": "ro-RO",
    "HU": "hu-HU", "GR": "el-GR",
}


def locale_of(code) -> str:
    """Locale browser untuk negara tujuan (bahasa tampilan situs
    mengikuti negara yang dipilih user, bukan tebakan database)."""
    return LOCALE_OF.get((code or "").upper(), "en-US")


# --- Persona browser ala antidetect (build .13) ---------------------------
# Tiap dropdown menyimpan NILAI internal; label tampilannya dipetakan di
# _OS_LABELS/_RES_LABELS/_LANG_LABELS agar combobox enak dibaca.
_OS_LABELS = [("Acak (bot memilih)", "acak"), ("Windows", "windows"),
              ("macOS", "macos"), ("Linux", "linux"),
              ("Android (mobile)", "android"),
              ("iPhone (mobile)", "ios")]
_DEVICE_LABELS = [("Acak (bot memilih)", "acak"), ("Desktop", "desktop"),
                  ("Mobile", "mobile")]
_PHONE_RES = {"android": ["412x915", "393x873", "360x800", "384x854"],
              "ios": ["390x844", "393x852", "430x932", "375x812"]}
_RES_CHOICES = ["1280x720", "1366x768", "1440x900", "1536x864",
                "1600x900", "1680x1050", "1920x1080", "1920x1200",
                "2560x1440", "2560x1600"]
# Resolusi yang fpgen sanggup hasilkan per OS (build .36): macOS
# + 2560x1600 terbukti RestrictiveConstraints (launch gagal
# total), jadi undian acak memakai daftar per OS ini.
_RES_BY_OS = {
    "windows": _RES_CHOICES,
    "macos": ["1440x900", "1512x982", "1680x1050", "1920x1080",
              "2560x1440"],
    "linux": ["1366x768", "1440x900", "1600x900", "1920x1080",
              "2560x1440"],
}
_RES_LABELS = [("Acak (bot memilih)", "acak")] + [(r, r) for r in _RES_CHOICES]
_LANG_LABELS = [("Ikut negara proxy", "ikut"), ("Acak", "acak")] + \
    [(loc, loc) for loc in sorted(set(LOCALE_OF.values()))]
# Bobot undian persona (build .36, perintah Ron 8 Des 2026: device
# format/OS/browser harus benar-benar random). Desktop vs mobile
# dan OS di dalam tiap format diundi berbobot menyerupai pangsa
# pasar nyata supaya panel Adsterra membaca keragaman yang masuk
# akal, bukan 50/50 yang mencolok.
_DEVICE_ACAK = [("desktop", 0.55), ("mobile", 0.45)]
_OS_DESKTOP_ACAK = [("windows", 0.55), ("macos", 0.30), ("linux", 0.15)]
_OS_MOBILE_ACAK = [("android", 0.70), ("ios", 0.30)]
_OS_ACAK = [os_ for os_, _w in _OS_DESKTOP_ACAK]


def _undi_berbobot(pairs):
    import random
    return random.choices([p[0] for p in pairs],
                          weights=[p[1] for p in pairs])[0]


def persona_for_slot(cfg: dict, slot: int, country_code: str) -> dict:
    """Persona satu profile: {"os", "screen", "locale", "res_label",
    "mobile", "device", "dpr", "acak"}.

    Build .36 (perintah Ron 8 Des 2026): undian sekarang mencakup
    device format (desktop/mobile) dan OS di dalam formatnya.
    Aturan preseden: pilihan OS spesifik menang atas device
    (android/ios -> mobile; windows/macos/linux -> desktop);
    device spesifik + OS acak -> undi OS di dalam device itu;
    dua-duanya acak -> undi device dulu, lalu OS. "acak" True
    bila ada dimensi yang diundi — runner membekukan hasil undian
    ke profile (persona.json) supaya profile yang sama selalu
    menyajikan persona yang sama.

    Persona mobile: fingerprint dibangun khusus di uiv_runner
    (Firefox Android / FxiOS yang selaras UA-platform-touch-
    layar), bukan lagi UA Chrome/Safari ditempel di mesin
    Windows seperti build .14.
    """
    import random

    del slot  # undian murni acak; slot hanya penanda urutan di log
    os_choice = cfg.get("persona_os") or "acak"
    device = cfg.get("persona_device") or "acak"
    acak = os_choice == "acak" or device == "acak"
    mobile = None
    if os_choice in ("android", "ios"):
        mobile = os_choice
        device = "mobile"
        os_choice = "linux" if mobile == "android" else "macos"
    elif os_choice in ("windows", "macos", "linux"):
        device = "desktop"
    else:  # os acak
        if device == "acak":
            device = _undi_berbobot(_DEVICE_ACAK)
        if device == "mobile":
            mobile = _undi_berbobot(_OS_MOBILE_ACAK)
            os_choice = "linux" if mobile == "android" else "macos"
        else:
            os_choice = _undi_berbobot(_OS_DESKTOP_ACAK)
    res = cfg.get("persona_res") or "acak"
    if res == "acak":
        acak = True
        res = random.choice(_PHONE_RES[mobile] if mobile
                            else _RES_BY_OS.get(os_choice,
                                                _RES_CHOICES))
    screen = None
    if "x" in str(res):
        try:
            w, h = (int(x) for x in str(res).split("x"))
            screen = (w, h)
        except ValueError:
            screen = None
    dpr = None
    if mobile == "android":
        dpr = 2.625
    elif mobile == "ios":
        dpr = 3.0
    lang = cfg.get("persona_lang") or "ikut"
    if lang == "ikut":
        locale = locale_of(country_code)
    elif lang == "acak":
        locale = random.choice(sorted(set(LOCALE_OF.values())))
    else:
        locale = lang
    return {"os": os_choice, "screen": screen, "locale": locale,
            "res_label": res, "mobile": mobile, "device": device,
            "dpr": dpr, "acak": acak,
            "locale_ip": locale_of(country_code),
            "country_code": (country_code or "").upper()}


def persona_efektif(cfg: dict, slot: int, country_code: str,
                    gagal_mobile: int) -> dict:
    """Persona untuk satu percobaan, dengan fallback mobile ->
    desktop (build .30; di .31 hitungannya berlaku sepanjang
    SESI profile, lintas pergantian IP). Persona mobile
    (Android/iOS) di Pixelscan nyaris selalu merah, jadi
    setelah 3 persona mobile ditolak gerbang dalam satu sesi,
    sisa sesi dipaksa memakai persona desktop (windows) —
    keputusan pengguna 2026-10-29."""
    if gagal_mobile >= 3:
        cfg = {**cfg, "persona_os": "windows"}
    return persona_for_slot(cfg, slot, country_code)


def klasifikasi_hasil_run(res, dihentikan: bool = False,
                          yt_ok=None) -> str:
    """Build .31: petakan hasil satu peluncuran run_flow ke
    keputusan loop sesi (persona dulu, IP kemudian):
      "tuntas"        — sesi profile ini selesai (makro tuntas
                        atau script meminta browser ditutup).
      "persona_gagal" — gerbang Pixelscan merah, browser
                        tertutup tak terduga, halaman stuck
                        berulang (build .33), atau captcha dengan
                        YouTube tetap bisa dibuka (Ron 8 Des
                        2026): coba persona BERIKUTNYA pada IP
                        yang sama.
      "ip_gagal"      — watchdog memutus (proxy mati di tengah
                        sesi) atau captcha dengan YT tidak bisa
                        dibuka: IP ini gugur, lanjut IP berikut
                        (rotasi tanpa FLAG).
      "berhenti"      — run terputus karena pengguna menekan
                        Berhenti.
    yt_ok: hasil probe YouTube sesudah captcha (True/False);
    None = belum terverifikasi -> perlakukan sebagai YT tidak
    bisa dibuka (rotasi). Hasil yang bukan dict (bentuk lama)
    diperlakukan sebagai persona_gagal agar loop tidak pernah
    menggantung."""
    if dihentikan:
        return "berhenti"
    if not isinstance(res, dict):
        return "persona_gagal"
    if res.get("script_closed"):
        return "tuntas"
    if res.get("ended") == "pixelscan":
        return "persona_gagal"
    if res.get("ended") == "mobile_patch_gagal":
        # v8 fail-fast patch mobile: persona berikutnya di IP sama.
        return "persona_gagal"
    if res.get("ended") == "captcha":
        # Ron 8 Des 2026: captcha TIDAK menggugurkan IP selama
        # YouTube bisa dibuka — coba persona berikutnya di IP
        # yang sama. YT tidak bisa dibuka -> IP gugur (rotasi
        # tanpa FLAG).
        return "persona_gagal" if yt_ok else "ip_gagal"
    if res.get("aborted"):
        return "ip_gagal"
    if res.get("ended") == "browser_closed":
        return "persona_gagal"
    if res.get("ended") == "stuck":
        return "persona_gagal"
    return "tuntas"


# Batas skema persona-dulu (build .31; dipakai Script 1 dan
# Script 2): persona dicoba sampai 10x pada satu IP sebelum IP
# diganti; total 5 IP per profile di Script 1.
MAKS_PERSONA_PER_IP = 10
MAKS_IP = 5


def label_value(labels: list[tuple[str, str]], shown: str) -> str:
    """Nilai internal dari label combobox yang tampil; fallback aman."""
    return dict(labels).get(shown, labels[0][1])

# Situs pemanasan cookie: populer, kaya cookie, netral wilayah.
WARM_SITES = [
    "https://www.google.com",
    "https://www.youtube.com",
    "https://www.wikipedia.org",
    "https://www.bbc.com",
    "https://www.amazon.com",
    "https://www.reddit.com",
]
# Label tombol persetujuan cookie yang dicoba diklik saat pemanasan.
CONSENT_LABELS = [
    "Accept all", "I agree", "Accept cookies", "Allow all",
    "Terima semua", "Setuju",
]


def _raw_cap_habis(raw) -> bool:
    """True bila respons fetch menandai cap fetch harian habis (v7).

    shopsocks_client mengembalikan pesan "batas 150 proxy/hari
    (aturan Ron) tercapai — fetch tidak dilakukan" tanpa memanggil
    API. Worker memakai penanda ini untuk log eksplisit cap habis,
    bukan spam "IP gugur" yang menyesatkan."""
    if not isinstance(raw, dict):
        return False
    pesan = str(raw.get("message") or "")
    return "proxy/hari" in pesan and "tercapai" in pesan


def _ringkasan_api(raw) -> str:
    """Ringkasan jawaban API untuk log: nama field + nilai success dan
    message (teks status dari penyedia — bukan kredensial)."""
    info = ""
    if isinstance(raw, dict):
        info = (f" success={raw.get('success')!r},"
                f" pesan={raw.get('message')!r}.")
    try:
        from shopsocks_client import describe_shape

        shape = json.dumps(describe_shape(raw))[:600]
    except Exception:  # noqa: BLE001
        shape = "(bentuk tidak terbaca)"
    return f"Struktur respons API (nama field saja): {shape}.{info}"


def app_dir() -> Path:
    """Folder data aplikasi: folder .exe bila dibekukan, else folder file ini."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


CONFIG_PATH = app_dir() / "runner_config.json"
# B3 (Tahap 2C): token di non-Windows TIDAK masuk runner_config.json —
# bila "Ingat token" dicentang di Linux/macOS ia disimpan di file
# TERPISAH ini (mode 0600), bukan DPAPI.
CREDENTIALS_PATH = app_dir() / "credentials.json"


def fresh_default_config() -> dict:
    """Config bawaan instalasi SEGAR (nilai Ron, V1-STUDY §5):
    9 profile sekaligus / target 300 / 9 putaran / persona Windows.
    Slot macro + data KOSONG — Ron yang mengisi macro + data
    pusakanya sendiri ke pusaka/ dan pusaka2/ (lihat README di
    tiap folder). Script 2 tetap disabled + kosong."""
    return {
        "shopsocks_user_name": "",
        "shopsocks_api_token": "",
        "countries": ["CA"],
        "country_random": False,
        "country": "CA",
        "sock_type": "residential",
        "level": "1",
        "proxy_mode": "api",
        "fixed_proxy_url": "socks5://user:pass@host:port",
        "concurrent_profiles": 9,
        "target_profiles": 300,
        "headless": False,
        "warm_parallel": True,
        "grid_layout": True,
        "pixelscan_check": True,
        "human_random": True,
        "mute_audio": True,
        "warm_during_run": False,
        "persona_os": "acak",
        "persona_device": "acak",
        "persona_res": "acak",
        "persona_lang": "ikut",
        "macro_loops": 9,
        "macro_files": [],
        "master_macro": "",
        "save_profile": True,
        "use_saved_profile": True,
        "profiles_dir": "profiles",
        "data_files": [],
        "remember_token": False,
        "script2_enabled": False,
        "macro_files2": [],
        "data_files2": [],
        "concurrent_profiles2": 2,
        "target_profiles2": 5,
        "macro_loops2": 1,
        "headless2": False,
        "grid_layout2": True,
        "pixelscan_check2": True,
        "human_random2": True,
        "mute_audio2": True,
        "warm_during_run2": False,
        "persona_os2": "acak",
        "persona_device2": "acak",
        "persona_res2": "acak",
        "persona_lang2": "ikut",
        "use_saved_profile2": True,
        "save_profile2": True,
        "schema_version": 1,
    }


def _meta_dari_respons(raw):
    """B5: ambil meta (item respons API pertama) dengan guard penuh.

    Bila raw bukan dict / "response" bukan list / list kosong /
    elemen bukan dict -> meta={} + peringatan (lokasi kunci tetap
    bisa dihitung dari negara). JANGAN biarkan KeyError/IndexError/
    TypeError membunuh thread worker."""
    try:
        resp = raw.get("response") if isinstance(raw, dict) else None
        if isinstance(resp, list) and resp and isinstance(resp[0], dict):
            return dict(resp[0]), None
    except Exception:
        pass
    return {}, ("bentuk respons API tak terduga "
                "(bukan {\"response\": [dict, ...]}) — meta dikosongkan; "
                "lokasi kunci dihitung dari negara.")


def _pid_hidup(pid: int) -> bool:
    """True bila proses `pid` masih hidup."""
    if not pid:
        return False
    if sys.platform == "win32":
        try:
            out = subprocess.run(
                ["tasklist", "/FI", f"PID eq {int(pid)}", "/NH"],
                capture_output=True, text=True, timeout=10)
            return str(int(pid)) in out.stdout
        except Exception:
            return False
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def _daftar_pid_browser(profile_dir=None) -> set:
    """PID proses browser (Camoufox/Firefox) yang sedang hidup.

    Linux: pindai /proc/<pid>/cmdline; bila profile_dir diberikan,
    hanya PID yang cmdline-nya menyebut folder profile itu (tepat
    per slot — browser worker lain tidak ikut terhitung). Windows:
    `tasklist` berdasarkan nama image (firefox.exe/camoufox.exe);
    tanpa cmdline, jadi hanya dipakai sebagai diff terhadap
    snapshot sebelum run. Gagal membaca -> set kosong (jangan
    pernah menebak). Dipakai untuk melacak browser yang dimulai
    run ini supaya tidak ada zombie saat Berhenti/timeout."""
    pids = set()
    try:
        if sys.platform == "win32":
            import csv
            import io

            out = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=15)
            for row in csv.reader(io.StringIO(out.stdout)):
                if len(row) >= 2 and row[0].lower() in (
                        "firefox.exe", "camoufox.exe"):
                    try:
                        pids.add(int(row[1]))
                    except ValueError:
                        pass
            return pids
        proc = Path("/proc")
        if not proc.is_dir():
            return pids
        kunci = str(profile_dir).encode() if profile_dir else None
        for entry in proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                cmd = (entry / "cmdline").read_bytes()
            except Exception:
                continue
            low = cmd.lower()
            if b"firefox" in low or b"camoufox" in low:
                if kunci is None or kunci in cmd:
                    pids.add(int(entry.name))
    except Exception:
        pass
    return pids


def _bunuh_pid(pid: int) -> bool:
    """Matikan satu PID (SIGTERM lalu SIGKILL di POSIX;
    taskkill /F di Windows). True bila akhirnya mati."""
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"],
                           capture_output=True, timeout=15)
            return not _pid_hidup(pid)
        os.kill(int(pid), 15)
        for _ in range(30):
            if not _pid_hidup(pid):
                return True
            time.sleep(0.1)
        os.kill(int(pid), 9)
        time.sleep(0.2)
        return not _pid_hidup(pid)
    except Exception:
        return False


def _bunuh_browser_tersisa(pids, log=None) -> int:
    """Bunuh PID browser run ini yang masih hidup. Kembalikan jumlah
    yang berhasil dimatikan."""
    mati = 0
    for pid in sorted(pids or set()):
        if _pid_hidup(pid):
            if _bunuh_pid(pid):
                mati += 1
                if log is not None:
                    try:
                        log(f"Proses browser zombie PID {pid} dimatikan.")
                    except Exception:
                        pass
            elif log is not None:
                try:
                    log(f"PERINGATAN: proses browser PID {pid} masih "
                        "hidup dan gagal dimatikan.")
                except Exception:
                    pass
    return mati


def _lacak_browser_baru(state: dict, sebelum: set,
                        profile_dir=None) -> set:
    """PID browser yang muncul sejak `sebelum` (difilter folder
    profile bila diberikan); dicatat di state supaya bisa dibunuh
    saat stop/timeout. Kembalikan himpunan baru itu."""
    try:
        baru = _daftar_pid_browser(profile_dir) - set(sebelum or set())
    except Exception:
        baru = set()
    if baru:
        try:
            with state["lock"]:
                state.setdefault("browser_pids", set()).update(baru)
        except Exception:
            pass
    return baru


def _tunggu_sampai(iso_ts, stop_event, log=None) -> bool:
    """Tunggu sampai waktu ISO (UTC, '...Z'). True bila waktunya tiba,
    False bila stop diminta di tengah penungguan (dicek tiap 5 dtk).
    Waktu yang tak terbaca dianggap sudah tiba."""
    from datetime import timezone

    try:
        target = datetime.strptime(
            str(iso_ts), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except Exception:
        return True
    if log is not None:
        try:
            sisa = (target - datetime.now(timezone.utc)).total_seconds()
            log(f"Pacing anti-captcha: menunggu "
                f"{max(1, int(sisa // 60) + 1)} mnt lagi "
                "(bisa dibatalkan tombol Berhenti)...")
        except Exception:
            pass
    while True:
        if stop_event is not None and stop_event.is_set():
            return False
        if datetime.now(timezone.utc) >= target:
            return True
        time.sleep(5)


def _gate_ip(profile_id, exit_ip, macro_slot, log, stop_event):
    """Pre-run gate anti-captcha (ALWAYS-ON) sebelum exit IP dipakai.

    Kembalikan (keputusan, gate): keputusan "lolos" | "ditolak" |
    "dibatalkan". Sejak Ron 8 Des 2026 gate hanya menolak karena
    pacing (catatan FLAG lama tidak memblokir, cooldown captcha
    dihapus): penolakan pacing -> tunggu sampai next_allowed_at
    (batal bila stop diminta), lalu gate dicek ulang sekali.
    Warning catatan FLAG lama ditampilkan di log."""
    try:
        import anticaptcha
    except Exception as exc:
        if log is not None:
            log(f"PERINGATAN: modul anti-captcha tidak bisa dimuat "
                f"({exc}) — gate dilewati.")
        return "lolos", {}
    try:
        gate = anticaptcha.pre_run_gate(profile_id, exit_ip,
                                        macro_slot=macro_slot)
    except Exception as exc:
        if log is not None:
            log(f"PERINGATAN: pre-run gate gagal ({exc}) — IP dipakai "
                "tanpa gate.")
        return "lolos", {}
    if gate.get("allowed"):
        if gate.get("warning") and log is not None:
            log(f"PERINGATAN anti-captcha: {gate['warning']}")
        return "lolos", gate
    if anticaptcha.pacing_only_denial(gate):
        nxt = anticaptcha.next_allowed_at(exit_ip)
        if log is not None:
            log(f"Gate anti-captcha: {gate.get('reason')}")
        if _tunggu_sampai(nxt, stop_event, log):
            try:
                gate2 = anticaptcha.pre_run_gate(
                    profile_id, exit_ip, macro_slot=macro_slot)
            except Exception:
                return "lolos", gate
            if gate2.get("allowed"):
                return "lolos", gate2
            return "ditolak", gate2
        return "dibatalkan", gate
    return "ditolak", gate


def _rekam_captcha(profile_id, exit_ip, order, evidence, log=None,
                   proxy_url=None) -> dict:
    """Tangani captcha (Ron 8 Des 2026): IP TIDAK di-FLAG. YouTube
    di-probe lewat proxy yang sama — YT bisa dibuka -> IP
    dipertahankan; YT tidak bisa dibuka -> rotation request
    (rotasi tanpa FLAG; GRATIS saja — tidak ada solver). Tidak
    pernah melempar. Kembalikan dict keputusan handle_captcha
    ({"decision": "keep"|"rotate", "yt_ok": bool, ...})."""
    try:
        import anticaptcha

        yt_probe_fn = None
        try:
            import yt_probe as _yt_probe_mod

            yt_probe_fn = _yt_probe_mod.probe_youtube
        except Exception:
            yt_probe_fn = None
        hasil = anticaptcha.handle_captcha(
            profile_id, exit_ip, order, list(evidence or []),
            proxy_url=proxy_url, yt_probe=yt_probe_fn)
        if log is not None:
            if hasil.get("decision") == "keep":
                log(f"Anti-captcha: captcha terdeteksi tapi "
                    f"YouTube bisa dibuka — IP {exit_ip} "
                    "dipertahankan (tanpa FLAG).")
            else:
                log(f"Anti-captcha: YT tidak bisa dibuka lewat "
                    f"IP {exit_ip} — rotation request dicatat "
                    "(tanpa FLAG); IP segar dialokasi "
                    "manual/parent.")
        return hasil
    except Exception as exc:
        if log is not None:
            try:
                log(f"PERINGATAN: penanganan captcha gagal ({exc})")
            except Exception:
                pass
        return {"decision": "rotate", "yt_ok": False,
                "yt_detail": f"penanganan gagal: {exc}",
                "exit_ip": exit_ip, "flagged": False,
                "rotation_request": None}


def _tulis_status_run(state: dict, status: str):
    """Snapshot status run ke logs/run-<run_id>-status.json (atomik)
    supaya run yang ditutup paksa tetap meninggalkan jejak. Status
    JANGAN pernah "selesai" bila kenyataannya tidak tuntas."""
    try:
        import atomic_json

        run_id = str(state.get("run_id")
                     or datetime.now().strftime("%Y%m%d-%H%M%S"))
        data = {
            "run_id": run_id,
            "kind": state.get("run_kind", "run"),
            "status": status,
            "tuntas": int(state.get("tuntas_count", 0)),
            "target": int(state.get("target",
                                    state.get("n_profiles", 0)) or 0),
            "done": int(state.get("done", 0)),
            "attempts": int(state.get("attempts", 0)),
            "rej_proxy": int(state.get("rej_proxy", 0)),
            "rej_pixel": int(state.get("rej_pixel", 0)),
            "rej_browser": int(state.get("rej_browser", 0)),
            "rej_anticaptcha": int(state.get("rej_anticaptcha", 0)),
            "loops_ok": int(state.get("loops_ok", 0)),
            "loops_total": int(state.get("loops_total", 0)),
            "exit_ips": sorted({ip for _p, ip, _o
                                in state.get("exit_ips", []) if ip}),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        folder = app_dir() / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{run_id}-status.json"
        atomic_json.atomic_write_json(path, data)
        return path
    except Exception:
        return None


_USAGE_LOCK = threading.Lock()


def _usage_file() -> Path:
    return app_dir() / "proxy_usage.json"


def catat_proxy(n: int, purpose: str) -> None:
    """Catat n proxy yang BERHASIL diambil (build .23) ke riwayat
    harian proxy_usage.json di folder aplikasi — purpose:
    "run" | "warm" | "tes". Panel Statistik hanya hidup di memori;
    riwayat inilah yang membuat laporan per hari (tab Riwayat
    Proxy) mungkin. Tulis via locked_json_update atomik (B1) —
    6 worker paralel tidak boleh saling menimpa. Tidak pernah
    melempar."""
    try:
        import atomic_json

        n = int(n)
        if n <= 0:
            return
        today = datetime.now().strftime("%Y-%m-%d")

        def _upd(data):
            if not isinstance(data, dict):
                data = {}
            day = data.setdefault(
                today, {"run": 0, "warm": 0, "tes": 0, "total": 0})
            day[purpose] = int(day.get(purpose, 0)) + n
            day["total"] = int(day.get("total", 0)) + n
            return data

        atomic_json.locked_json_update(_usage_file(), {}, _upd)
    except Exception:
        pass


def baca_riwayat_proxy() -> dict:
    """Baca seluruh riwayat pemakaian proxy ({} bila belum ada)."""
    try:
        pth = _usage_file()
        if pth.exists():
            data = json.loads(pth.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}

# ------------------------------------------------ pool proxy merah (.32)
# Build .32 (fitur Script 2, keputusan pengguna 2026-10-29):
# proxy yang DIBUANG Script 1 (merah di Pixelscan setelah 10
# persona, mati di tengah sesi, atau mati saat tiba) tidak
# hilang begitu saja — proxy itu sudah dibayar dari kuota.
# Ia ditampung di pool ini dan Script 2 (tab tersendiri)
# menjalankannya dengan skrip + file data yang berbeda.
# File pool menyimpan URL LENGKAP (perlu untuk memakai ulang
# proxy) di folder aplikasi — sama seperti runner_config.json
# menyimpan token bila pengguna mencentang "Ingat". URL TIDAK
# PERNAH ditulis ke log/UI: label hanya menampilkan host:port.
POOL_MERAH_PATH = app_dir() / "proxy_merah.json"
POOL_MERAH_CAP = 500


def muat_pool_merah(path=None) -> list:
    """Baca pool proxy merah; [] bila file belum ada/rusak."""
    p = Path(path) if path else POOL_MERAH_PATH
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [d for d in data
                    if isinstance(d, dict) and d.get("url")]
    except Exception:
        pass
    return []


def simpan_pool_merah(items, path=None) -> None:
    p = Path(path) if path else POOL_MERAH_PATH
    try:
        import atomic_json

        atomic_json.atomic_write_json(p, list(items))
    except Exception:
        pass


def tambah_pool_merah(items, *, url, meta, exit_ip, alasan,
                      cap=POOL_MERAH_CAP) -> list:
    """Tambah/perbarui satu entri pool. Dedup per URL (entri
    lama diganti yang baru, pindah ke depan); list dibatasi
    `cap` entri terbaru. Mengembalikan list BARU — masukan
    tidak diubah."""
    entri = {"url": url, "meta": dict(meta or {}),
             "exit_ip": exit_ip or "", "alasan": alasan,
             "waktu": datetime.now().isoformat(timespec="seconds")}
    baru = [entri] + [d for d in items if d.get("url") != url]
    return baru[:cap]


def label_pool_merah(entri) -> str:
    """Label aman satu entri pool untuk UI/log: host:port +
    exit IP + negara + alasan + waktu. Kredensial TIDAK ikut —
    URL penuh tidak pernah ditampilkan."""
    host = "?"
    try:
        from urllib.parse import urlparse
        u = urlparse(str(entri.get("url") or ""))
        if u.hostname:
            host = u.hostname + (f":{u.port}" if u.port else "")
    except Exception:
        pass
    meta = entri.get("meta") or {}
    negara = meta.get("country_code") or "?"
    waktu = (entri.get("waktu") or "")[:16].replace("T", " ")
    return (f"{host} • exit {entri.get('exit_ip') or '?'} • "
            f"{negara} • {entri.get('alasan') or '?'} • {waktu}")


_AUDIT_LOCK = threading.Lock()
_AUDIT_SENSITIF = ("token", "password", "passwd", "secret", "kredensial")


def _audit_file() -> Path:
    return app_dir() / "audit_log.jsonl"


def catat_audit(event: str, **fields) -> None:
    """Catat satu event audit ke audit_log.jsonl (build .25,
    adaptasi Master Prompt bagian Audit Service): run mulai/
    selesai, berhenti diminta, config disimpan, kunci basi
    dibersihkan, slot menyerah. Satu baris JSON per event.

    KEAMANAN: field bernama token/password/secret SELALU dibuang,
    dan kredensial di dalam URL (user:pass@) disamarkan — audit
    tidak boleh menjadi tempat bocornya secret. Tidak pernah
    melempar."""
    try:
        rec = {"ts": datetime.now().isoformat(timespec="seconds"),
               "event": str(event)}
        for k, v in fields.items():
            lk = str(k).lower()
            if any(x in lk for x in _AUDIT_SENSITIF):
                continue
            if isinstance(v, str) and "://" in v:
                head, rest = v.split("://", 1)
                if "@" in rest:
                    v = head + "://***@" + rest.split("@", 1)[1]
            rec[str(k)] = v
        line = json.dumps(rec, ensure_ascii=False)
        with _AUDIT_LOCK:
            with _audit_file().open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    except Exception:
        pass


def _dpapi(data: bytes, encrypt: bool):
    """Windows DPAPI (CryptProtectData/CryptUnprotectData) via
    ctypes — enkripsi terikat akun pengguna Windows ini, tanpa
    dependensi tambahan. None di OS lain / saat gagal."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_char))]

        buf = ctypes.create_string_buffer(data, len(data))
        blob_in = DATA_BLOB(
            len(data),
            ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        blob_out = DATA_BLOB()
        fn = (ctypes.windll.crypt32.CryptProtectData if encrypt
              else ctypes.windll.crypt32.CryptUnprotectData)
        ok = fn(ctypes.byref(blob_in), None, None, None, None,
                0x1, ctypes.byref(blob_out))  # UI_FORBIDDEN
        if not ok:
            return None
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(blob_out.pbData)
    except Exception:
        return None


def enkripsi_token(token: str):
    """Token API -> string base64 DPAPI (Windows). None bila bukan
    Windows / token kosong / enkripsi gagal."""
    if not token:
        return None
    blob = _dpapi(token.encode("utf-8"), True)
    if blob is None:
        return None
    import base64
    return base64.b64encode(blob).decode("ascii")


def dekripsi_token(b64: str):
    """Kebalikan enkripsi_token. None bila gagal — pemanggil
    memperlakukan token tersimpan sebagai tidak ada."""
    if not b64:
        return None
    try:
        import base64
        raw = base64.b64decode(str(b64).encode("ascii"))
    except Exception:
        return None
    blob = _dpapi(raw, False)
    if blob is None:
        return None
    try:
        return blob.decode("utf-8")
    except Exception:
        return None


class LayarAwal(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Profile Bot Runner — Layar Awal (build 2026-10-23.37)")
        self.geometry("880x960")
        self.minsize(760, 640)
        self._session_token = ""  # token sesi ini (bila tidak disimpan ke file)
        self.data_files: list[str] = []  # lampiran file data makro (path penuh)
        self.macro_files: list[str] = []  # file makro Ui.Vision (path penuh)
        # Build .32: Script 2 — daftar file sendiri + pool proxy
        # merah yang ditampung dari Script 1.
        self.data_files2: list[str] = []
        self.macro_files2: list[str] = []
        self._pool_merah: list = muat_pool_merah()
        self._pool_lock = threading.Lock()
        self._run2_stats: dict | None = None
        self._run2_stop: threading.Event | None = None
        self._stats2_ticking = False
        self._run2_active = False
        self.sel_countries: set[str] = {"CA"}
        self.random_country = tk.BooleanVar(value=False)
        self._build()
        self._load_config()
        # Config belum ada -> _load_config return dini; pastikan
        # tombol Jalankan Bot tetap nonaktif bila slot kosong.
        self._sync_run_button()
        self._refresh_country_summary()
        self._log("Siap. Isi API shopsocks5 Anda, lalu klik Submit API.")
        # Build .25: status engine + rekonsiliasi kunci profile
        # basi (sisa crash) di folder penyimpanan terpilih.
        try:
            import camoufox as _cf
            self._log("Mesin: Camoufox (Firefox level engine) "
                      f"v{getattr(_cf, '__version__', '?')} \u2014 "
                      "fingerprint dikunci per profile (build .24).")
        except Exception:
            pass
        try:
            from profile_store import sweep_stale_locks
            _pdir = self.f_profiles_dir.var.get().strip()
            if _pdir:
                for _nama in sweep_stale_locks(Path(_pdir)):
                    self._log("Rekonsiliasi: kunci basi sisa crash "
                              f"dibersihkan dari profile {_nama}.")
                    catat_audit("stale_lock_cleaned", folder=_nama)
        except Exception:
            pass

    # ------------------------------------------------------------------ UI
    def _build(self):
        pad = {"padx": 6, "pady": 3}

        # Kanvas bergulir (build .14, catatan pengguna): seluruh isi
        # jendela bisa digulir — tidak perlu maximize untuk melihat
        # bagian bawah.
        self.geometry("1000x780")
        self.minsize(720, 480)
        canvas = tk.Canvas(self, highlightthickness=0)
        vbar = ttk.Scrollbar(self, orient="vertical",
                             command=canvas.yview)
        canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        body = ttk.Frame(canvas)
        win_id = canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(
            win_id, width=e.width))

        def _wheel(event):
            if event.widget.winfo_class() in ("Listbox", "TCombobox"):
                return
            try:
                canvas.yview_scroll(int(-event.delta / 120), "units")
            except Exception:
                pass
        self.bind_all("<MouseWheel>", _wheel)
        self.bind_all("<Button-4>",
                      lambda e: canvas.yview_scroll(-3, "units"))
        self.bind_all("<Button-5>",
                      lambda e: canvas.yview_scroll(3, "units"))

        header = ttk.Frame(body)
        header.pack(fill="x", padx=10, pady=(10, 0))
        ttk.Label(header, text="Profile Bot Runner",
                  font=("TkDefaultFont", 15, "bold")).pack(side="left")
        self.status = ttk.Label(header, text="API: belum disubmit",
                                foreground="#b3541e")
        self.status.pack(side="right")

        api = ttk.LabelFrame(body, text="API shopsocks5")
        api.pack(fill="x", padx=10, pady=8)
        self.f_user = self._field(api, 0, "User name")
        self.f_token = self._field(api, 1, "API token", show="•")

        # --- Negara: ringkasan + tombol buka daftar centang ---
        ttk.Label(api, text="Negara proxy").grid(row=2, column=0, sticky="e", **pad)
        cframe = ttk.Frame(api)
        cframe.grid(row=2, column=1, columnspan=2, sticky="w", padx=6, pady=3)
        self.country_summary = tk.StringVar(value="")
        self.f_country = ttk.Entry(cframe, textvariable=self.country_summary,
                                   width=38, state="readonly")
        self.f_country.pack(side="left")
        self.btn_country = ttk.Button(cframe, text="Pilih Negara...",
                                      command=self._open_country_picker)
        self.btn_country.pack(side="left", padx=(6, 0))

        self.f_type = self._field(api, 3, "Sock type", default="residential")
        self.f_level = self._field(api, 4, "Level", default="1")
        self.remember = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            api, text="Ingat token (Windows: DPAPI di config; Linux/macOS: file credentials.json terpisah, mode 0600)",
            variable=self.remember,
        ).grid(row=5, column=1, sticky="w", **pad)

        self.mode = tk.StringVar(value="api")
        ttk.Radiobutton(api, text="Ambil proxy dari API",
                        variable=self.mode, value="api",
                        command=self._sync_mode).grid(row=6, column=1, sticky="w")
        ttk.Radiobutton(api, text="Proxy tetap (uji tanpa API)",
                        variable=self.mode, value="fixed",
                        command=self._sync_mode).grid(row=6, column=2, sticky="w")
        self.f_fixed = self._field(api, 7, "URL proxy tetap")
        self.f_fixed.insert(0, "socks5://user:pass@host:port")

        run = ttk.LabelFrame(body, text="Pengaturan Jalan")
        run.pack(fill="x", padx=10, pady=(0, 8))
        self.f_concurrent = self._spin(run, 0, "Browser dibuka sekaligus", 9, 1, 50)
        self.f_target = self._spin(run, 1, "Target browser terbuka", 300, 1, 500)
        self.f_loops = self._spin(run, 2, "Putaran makro (loop)", 9, 1, 50)
        self.headless_mode = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            run, text="Headless (jendela browser tidak ditampilkan)",
            variable=self.headless_mode,
        ).grid(row=3, column=1, sticky="w", padx=6, pady=3)
        self.warm_parallel = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            run, text="Hangatkan Cookies sekaligus — sebanyak 'Browser "
                     "dibuka sekaligus' (tidak satu-satu)",
            variable=self.warm_parallel,
        ).grid(row=4, column=1, sticky="w", padx=6, pady=3)
        self.grid_layout = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            run, text="Grid layout — tiap jendela browser ditata otomatis "
                     "memenuhi layar, tidak bertumpuk (Windows saja; "
                     "di Linux nonaktif)",
            variable=self.grid_layout,
        ).grid(row=5, column=1, sticky="w", padx=6, pady=3)
        self.pixelscan_check = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            run, text="Cek Pixelscan sebelum jalan — profile yang "
                      "tidak hijau ditutup & diganti proxy baru",
            variable=self.pixelscan_check,
        ).grid(row=7, column=1, sticky="w", padx=6, pady=3)
        self.mute_audio = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            run, text="Sembunyikan suara — situs tetap mendeteksi "
                      "kartu suara, tapi tidak ada suara keluar "
                      "dari perangkat saya",
            variable=self.mute_audio,
        ).grid(row=9, column=1, sticky="w", padx=6, pady=3)
        self.warm_during_run = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            run, text="Warming cookies di sela run — di antara "
                      "putaran, buka TAB BARU untuk warming & "
                      "terima semua cookie",
            variable=self.warm_during_run,
        ).grid(row=10, column=1, sticky="w", padx=6, pady=3)
        self.human_random = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            run, text="Human behavior acak — jeda diisi scroll & gerak "
                      "mouse acak; klik/ketik berirama manusia (beda "
                      "tiap profile)",
            variable=self.human_random,
        ).grid(row=8, column=1, sticky="w", padx=6, pady=3)
        ttk.Label(run, text="1 browser = 1 profile, masing-masing proses "
                            "browser sendiri-sendiri. Tanpa headless, "
                            "jendela ditata otomatis (Grid) atau 1000x500 "
                            "bertumpuk bila Grid dimatikan. Kursor asli "
                            "Anda tidak pernah disentuh gerakan makro.",
                  foreground="#666666", wraplength=700).grid(
                      row=6, column=1, sticky="w", padx=6, pady=(0, 4))

        per = ttk.LabelFrame(body, text="Persona Browser (ala antidetect)")
        per.pack(fill="x", padx=10, pady=(0, 8))
        self.persona_os = tk.StringVar(value=_OS_LABELS[0][0])
        self.persona_device = tk.StringVar(value=_DEVICE_LABELS[0][0])
        self.persona_res = tk.StringVar(value=_RES_LABELS[0][0])
        self.persona_lang = tk.StringVar(value=_LANG_LABELS[0][0])
        ttk.Label(per, text="OS").grid(row=0, column=0, sticky="e", **pad)
        ttk.Combobox(per, textvariable=self.persona_os, state="readonly",
                     width=24,
                     values=[label for label, _ in _OS_LABELS]).grid(
                         row=0, column=1, sticky="w", padx=6, pady=3)
        ttk.Label(per, text="Device format").grid(
            row=0, column=2, sticky="e", **pad)
        ttk.Combobox(per, textvariable=self.persona_device,
                     state="readonly", width=24,
                     values=[label for label, _ in _DEVICE_LABELS]).grid(
                         row=0, column=3, sticky="w", padx=6, pady=3)
        ttk.Label(per, text="Resolusi layar").grid(
            row=1, column=0, sticky="e", **pad)
        ttk.Combobox(per, textvariable=self.persona_res, state="readonly",
                     width=24,
                     values=[label for label, _ in _RES_LABELS]).grid(
                         row=1, column=1, sticky="w", padx=6, pady=3)
        ttk.Label(per, text="Bahasa").grid(
            row=1, column=2, sticky="e", **pad)
        ttk.Combobox(per, textvariable=self.persona_lang, state="readonly",
                     width=24,
                     values=[label for label, _ in _LANG_LABELS]).grid(
                         row=1, column=3, sticky="w", padx=6, pady=3)
        ttk.Label(per, text="'Acak' = tiap profile diundi sendiri "
                            "(device, OS, resolusi) lalu dibekukan di "
                            "profile-nya; pilihannya dicatat di log. "
                            "'Ikut negara proxy' = bahasa mengikuti "
                            "negara proxy (mencegah UI situs berbahasa "
                            "asing).",
                  foreground="#666666", wraplength=700).grid(
                      row=2, column=0, columnspan=4, sticky="w",
                      padx=6, pady=(0, 4))
        ttk.Label(per, text="Uji persona mobile").grid(
            row=3, column=0, sticky="e", **pad)
        ttk.Button(per, text="Uji Android",
                   command=lambda: self._uji_persona("android")).grid(
                       row=3, column=1, sticky="w", padx=6, pady=3)
        ttk.Button(per, text="Uji iPhone",
                   command=lambda: self._uji_persona("ios")).grid(
                       row=3, column=2, sticky="w", padx=6, pady=3)
        ttk.Label(per, text="preset 1 profile x 1 putaran, gerbang "
                            "Pixelscan ketat; pengaturan lama "
                            "dipulihkan otomatis setelah uji.",
                  foreground="#666666", wraplength=430).grid(
                      row=3, column=3, sticky="w", padx=6, pady=3)

        stat = ttk.LabelFrame(body, text="Statistik")
        stat.pack(fill="x", padx=10, pady=(0, 8))
        self.stats_var = tk.StringVar(
            value="Belum ada run — target & hasil tampil di sini "
                  "saat bot berjalan.")
        ttk.Label(stat, textvariable=self.stats_var,
                  foreground="#1a5276", wraplength=760).pack(
                      anchor="w", padx=6, pady=4)
        # Status Script 4 (Ron 8 Des 13:02): tampilan status
        # saja, BUKAN pengaturan — supaya Ron bisa memastikan
        # Script 4 jalan hanya dari UI. Diperbarui dari baris
        # log worker (AKTIF/TIDAK AKTIF, kunjungan terakhir,
        # impresi/klik hari ini dari counter).
        s4f = ttk.LabelFrame(body, text="Status Script 4")
        s4f.pack(fill="x", padx=10, pady=(0, 8))
        self._s4st = {"aktif": None, "alasan": "",
                      "kunjungan": "", "impresi": 0, "klik": 0}
        self.s4_status_var = tk.StringVar(
            value="Script 4: memeriksa links-script4.txt…")
        self.s4_status_label = ttk.Label(
            s4f, textvariable=self.s4_status_var,
            foreground="#1a5276", wraplength=760)
        self.s4_status_label.pack(anchor="w", padx=6, pady=4)
        ttk.Button(s4f, text="Unduh Log",
                   command=self._unduh_log).pack(
                       anchor="w", padx=6, pady=(0, 4))
        self.after(300, self._s4_status_awal)
        # Tick status dari thread utama: worker hanya mengubah
        # dict _s4st (after() dari thread pekerja tidak aman di
        # Tkinter), tampilan disegarkan berkala di sini.
        self.after(1000, self._s4_status_tick)
        prof = ttk.LabelFrame(body, text="Profile Tersimpan")
        prof.pack(fill="x", padx=10, pady=(0, 8))
        self.use_saved_profile = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            prof,
            text="Ambil dari profile tersimpan — pakai lagi profile "
                 "untuk lokasi koneksi yang sama",
            variable=self.use_saved_profile,
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=6, pady=3)
        self.save_profile = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            prof,
            text="Simpan profile — profile baru & hasil jalan disimpan "
                 "per lokasi koneksi",
            variable=self.save_profile,
        ).grid(row=1, column=0, columnspan=3, sticky="w", padx=6, pady=3)
        self.f_profiles_dir = self._field(prof, 2, "Lokasi simpan profile")
        self.f_profiles_dir.var.set(str(app_dir() / "profiles"))
        ttk.Button(prof, text="Pilih Folder...",
                   command=self._choose_profiles_dir).grid(
                       row=2, column=3, sticky="w", padx=6, pady=3)
        ttk.Label(prof, text="Dua centang ini bebas digabung. Persona "
                             "profile tersimpan dikunci dari sesi "
                             "pertamanya agar Pixelscan tetap hijau "
                             "saat dipakai lagi. 'Ambil' tanpa 'Simpan' "
                             "= profile dipakai dari salinan, aslinya "
                             "tidak diubah.",
                  foreground="#666666", wraplength=700).grid(
                      row=3, column=1, sticky="w", padx=6, pady=(0, 4))

        mak = ttk.LabelFrame(body, text="Makro Ui.Vision")
        mak.pack(fill="x", padx=10, pady=(0, 8))
        self.lst_macro = tk.Listbox(mak, height=4, activestyle="none",
                                    selectmode="extended")
        self.lst_macro.grid(row=0, column=0, columnspan=4, sticky="ew",
                            padx=6, pady=3)
        mak.columnconfigure(0, weight=1)
        ttk.Button(mak, text="Tambah File...",
                   command=self._add_macro_files).grid(
                       row=1, column=0, sticky="w", padx=6, pady=3)
        ttk.Button(mak, text="Tambah Folder...",
                   command=self._add_macro_folder).grid(
                       row=1, column=1, sticky="w", padx=6, pady=3)
        ttk.Button(mak, text="Hapus Terpilih",
                   command=self._remove_macro_files).grid(
                       row=1, column=2, sticky="w", padx=6, pady=3)
        ttk.Button(mak, text="Bersihkan",
                   command=self._clear_macro_files).grid(
                       row=1, column=3, sticky="w", padx=6, pady=3)
        ttk.Label(mak, text="File .json makro Ui.Vision yang dijalankan "
                            "tombol Jalankan Bot — boleh lebih dari "
                            "satu, dijalankan BERURUTAN dari atas ke "
                            "bawah, lalu diulang sebanyak 'Putaran "
                            "makro (loop)'. 'Tambah Folder...' "
                            "memasukkan semua .json dalam satu folder "
                            "sekaligus (file gabungan @include "
                            "dilewati agar tidak jalan dua kali). "
                            "File @include dicari di folder yang "
                            "sama dengan file-nya; file data .txt "
                            "dilampirkan di tab File Data Makro.",
                  foreground="#666666").grid(row=2, column=0, columnspan=4,
                                             sticky="w", padx=6, pady=(0, 4))

        btns = ttk.Frame(body)
        btns.pack(fill="x", padx=10)
        ttk.Button(btns, text="Submit API",
                   command=self._submit).pack(side="left", padx=(0, 6))
        self.btn_test = ttk.Button(btns, text="Tes Ambil Proxy",
                                   command=self._test_fetch)
        self.btn_test.pack(side="left", padx=(0, 6))
        self.btn_salin_url = ttk.Button(
            btns, text="Salin URL Proxy (uji DNS)",
            command=self._salin_url_fetch)
        self.btn_salin_url.pack(side="left", padx=(0, 6))
        self.btn_warm = ttk.Button(btns, text="Hangatkan Cookies",
                                   command=self._warm_cookies)
        self.btn_warm.pack(side="left", padx=(0, 6))
        self.btn_run = ttk.Button(btns, text="Jalankan Bot",
                                  command=self._start_run)
        self.btn_run.pack(side="left", padx=(0, 6))
        self.btn_stop = ttk.Button(btns, text="Berhenti",
                                   command=self._stop_run, state="disabled")
        self.btn_stop.pack(side="left", padx=(0, 6))
        ttk.Button(btns, text="Bersihkan Log",
                   command=self._clear_log).pack(side="left")

        tabs = ttk.Notebook(body)
        tabs.pack(fill="both", expand=True, padx=10, pady=8)

        dataf = ttk.Frame(tabs)
        tabs.add(dataf, text="File Data Makro")
        self.lst_data = tk.Listbox(dataf, height=5, activestyle="none",
                                   selectmode="extended")
        self.lst_data.grid(row=0, column=0, columnspan=3, sticky="ew",
                           padx=6, pady=3)
        dataf.columnconfigure(0, weight=1)
        ttk.Button(dataf, text="Tambah File...",
                   command=self._add_data_files).grid(
                       row=1, column=0, sticky="w", padx=6, pady=3)
        ttk.Button(dataf, text="Hapus Terpilih",
                   command=self._remove_data_files).grid(
                       row=1, column=1, sticky="w", padx=6, pady=3)
        ttk.Button(dataf, text="Bersihkan",
                   command=self._clear_data_files).grid(
                       row=1, column=2, sticky="w", padx=6, pady=3)
        ttk.Label(dataf, text="Hanya file .txt (satu entri per baris). "
                              "Nama file dicari makro persis — mis. "
                              "keyword.txt, videomusic.txt. File .json "
                              "adalah file makro, bukan file data — "
                              "tidak bisa dilampirkan di sini.",
                  foreground="#666666").grid(row=2, column=0, columnspan=3,
                                              sticky="w", padx=6, pady=(0, 4))

        logf = ttk.Frame(tabs)
        tabs.add(logf, text="Log")
        logbar = ttk.Frame(logf)
        logbar.pack(fill="x", padx=4, pady=(4, 0))
        ttk.Button(logbar, text="Buka Folder Log",
                   command=self._buka_folder_log).pack(side="left")
        ttk.Button(logbar, text="Unduh Log",
                   command=self._unduh_log).pack(
                       side="left", padx=(6, 0))
        ttk.Label(logbar, text="Log tiap run & pemanasan tersimpan "
                               "otomatis sebagai file di folder "
                               "logs aplikasi (build .29).",
                  foreground="#666666").pack(side="left", padx=(8, 0))
        self.log = tk.Text(logf, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True, padx=4, pady=4)

        riwf = ttk.Frame(tabs)
        tabs.add(riwf, text="Riwayat Proxy")
        self.riwayat_frame = riwf
        ttk.Label(riwf, text="Pemakaian proxy per hari — terekam "
                             "otomatis sejak build .23 (file "
                             "proxy_usage.json di folder aplikasi).",
                  foreground="#666666").pack(anchor="w", padx=6,
                                             pady=(6, 2))
        self.riwayat_canvas = tk.Canvas(riwf, height=190, bg="white")
        self.riwayat_canvas.pack(fill="x", padx=6, pady=2)
        self.riwayat_text = tk.Text(riwf, height=9, wrap="word",
                                    state="disabled")
        self.riwayat_text.pack(fill="both", expand=True, padx=6, pady=2)
        ttk.Button(riwf, text="Muat Ulang",
                   command=self._refresh_riwayat).pack(
                       anchor="w", padx=6, pady=(0, 6))
        kelolaf = ttk.Frame(tabs)
        tabs.add(kelolaf, text="Kelola Profile")
        self.profil_frame = kelolaf
        ttk.Label(kelolaf, text="Semua profile di folder simpan: "
                                "yang terdaftar di indeks + folder "
                                "yatim (varian lama, sisa perbaikan). "
                                "Hapus menolak folder yang sedang "
                                "terkunci proses hidup. Nama samaran "
                                "= tanda khusus: hanya profile "
                                "bernama samaran yang dipulihkan "
                                "tombol Pulihkan (build .34).",
                  foreground="#666666").pack(anchor="w", padx=6,
                                            pady=(6, 2))
        self.profil_tree = ttk.Treeview(
            kelolaf, show="headings", height=10,
            columns=("folder", "kunci", "alias", "ukuran", "pakai",
                     "terakhir", "fp", "pixel", "status"))
        for kolom, judul, lebar in (
                ("folder", "Folder", 200),
                ("kunci", "Kunci lokasi", 170),
                ("alias", "Nama Samaran", 150),
                ("ukuran", "Ukuran", 80),
                ("pakai", "Dipakai", 60),
                ("terakhir", "Terakhir dipakai", 130),
                ("fp", "Fingerprint", 85),
                ("pixel", "Pixelscan terakhir", 140),
                ("status", "Status", 90)):
            self.profil_tree.heading(kolom, text=judul)
            self.profil_tree.column(kolom, width=lebar, anchor="w")
        self.profil_tree.pack(fill="both", expand=True, padx=6, pady=2)
        barp = ttk.Frame(kelolaf)
        barp.pack(anchor="w", padx=6, pady=(0, 6))
        ttk.Button(barp, text="Muat Ulang",
                   command=self._refresh_profil).pack(side="left")
        ttk.Button(barp, text="Hapus Terpilih",
                   command=self._hapus_profil_terpilih).pack(
                       side="left", padx=(6, 0))
        ttk.Button(barp, text="Beri Nama Samaran",
                   command=self._beri_nama_samaran).pack(
                       side="left", padx=(6, 0))
        ttk.Button(barp, text="Hapus Nama Samaran",
                   command=self._hapus_nama_samaran).pack(
                       side="left", padx=(6, 0))
        ttk.Button(barp, text="Pulihkan yang Bernama Samaran",
                   command=self._pulihkan_beralias).pack(
                       side="left", padx=(6, 0))
        self._profil_rows: dict = {}

        audf = ttk.Frame(tabs)
        tabs.add(audf, text="Audit")
        self.audit_frame = audf
        ttk.Label(audf, text="Catatan audit (audit_log.jsonl di "
                             "folder aplikasi, sejak build .25) \u2014 "
                             "200 event terakhir.",
                  foreground="#666666").pack(anchor="w", padx=6,
                                             pady=(6, 2))
        self.audit_text = tk.Text(audf, height=12, wrap="word",
                                  state="disabled")
        self.audit_text.pack(fill="both", expand=True, padx=6, pady=2)
        ttk.Button(audf, text="Muat Ulang",
                   command=self._refresh_audit).pack(
                       anchor="w", padx=6, pady=(0, 6))

        # --------------------------------- Anti-Captcha (Tahap 2C §8)
        # Tab baru: status anti-captcha ALWAYS-ON (tidak bisa
        # dimatikan dari UI) + tabel IP FLAG dengan disposisi yang
        # dipilih manusia + rotation requests pending.
        acf = ttk.Frame(tabs)
        tabs.add(acf, text="Anti-Captcha")
        self.anticaptcha_frame = acf
        ttk.Label(acf, text="Anti-captcha ALWAYS-ON — tidak bisa "
                            "dimatikan dari UI.",
                  font=("TkDefaultFont", 10, "bold")).pack(
                      anchor="w", padx=6, pady=(6, 2))
        self.ac_status_var = tk.StringVar(value="")
        ttk.Label(acf, textvariable=self.ac_status_var,
                  foreground="#1a5276", wraplength=760).pack(
                      anchor="w", padx=6, pady=(0, 4))
        self.ac_tree = ttk.Treeview(
            acf, show="headings", height=8,
            columns=("ip", "kota", "alasan", "sejak", "disposisi"))
        for kolom, judul, lebar in (
                ("ip", "IP", 130),
                ("kota", "Kota", 130),
                ("alasan", "Alasan", 260),
                ("sejak", "Sejak", 110),
                ("disposisi", "Disposisi", 170)):
            self.ac_tree.heading(kolom, text=judul)
            self.ac_tree.column(kolom, width=lebar, anchor="w")
        self.ac_tree.pack(fill="x", padx=6, pady=2)
        acbar = ttk.Frame(acf)
        acbar.pack(anchor="w", padx=6, pady=(0, 2))
        ttk.Label(acbar, text="Disposisi IP terpilih:").pack(side="left")
        self.ac_disp_var = tk.StringVar(value="quarantine")
        ttk.Combobox(acbar, textvariable=self.ac_disp_var,
                     state="readonly", width=14,
                     values=["quarantine", "script2", "discard",
                             "keep"]).pack(side="left", padx=(6, 0))
        ttk.Button(acbar, text="Terapkan disposisi",
                   command=self._ac_terapkan_disposisi).pack(
                       side="left", padx=(6, 0))
        ttk.Button(acbar, text="Muat Ulang",
                   command=self._refresh_anticaptcha_tab).pack(
                       side="left", padx=(6, 0))
        ttk.Label(acf, text="quarantine = karantina (tahan) • script2 = "
                            "hanya untuk Script 2 • discard = buang • "
                            "keep = tetap pakai (dengan peringatan). "
                            "Keputusan disposisi SELALU di tangan "
                            "manusia — sistem tidak pernah auto-buang.",
                  foreground="#666666", wraplength=760).pack(
                      anchor="w", padx=6, pady=(0, 4))
        ttk.Label(acf, text="Rotation requests pending (IP kena captcha "
                            "— perlu IP segar):",
                  font=("TkDefaultFont", 10, "bold")).pack(
                      anchor="w", padx=6, pady=(0, 2))
        self.ac_rot_list = tk.Listbox(acf, height=4, activestyle="none")
        self.ac_rot_list.pack(fill="x", padx=6, pady=2)
        ttk.Button(acf, text="Tandai selesai (rotation request terpilih)",
                   command=self._ac_tandai_rotasi_selesai).pack(
                       anchor="w", padx=6, pady=(0, 4))
        self.ac_pacing_var = tk.StringVar(value="")
        ttk.Label(acf, textvariable=self.ac_pacing_var,
                  foreground="#1a5276", wraplength=760).pack(
                      anchor="w", padx=6, pady=(0, 6))
        self._ac_rot_ids: list = []
        try:
            self._refresh_anticaptcha_tab()
        except Exception:
            pass

        # --------------------------------------- Script 2 (build .32)
        s2f = ttk.Frame(tabs)
        tabs.add(s2f, text="Script 2")
        self.script2_frame = s2f
        self._s2_widgets: list = []
        self._s2_combos: list = []

        def s2reg(w):
            self._s2_widgets.append(w)
            return w

        def s2combo(w):
            self._s2_combos.append(w)
            return w

        self.script2_enabled = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            s2f,
            text="Aktifkan Script 2 — tampung proxy merah dari "
                 "Script 1, jalankan di sini dengan skrip berbeda",
            variable=self.script2_enabled,
            command=self._sync_script2_state,
        ).pack(anchor="w", padx=6, pady=(6, 2))
        ttk.Label(
            s2f,
            text="Proxy yang dibuang Script 1 (merah di Pixelscan "
                 "setelah 10 persona, mati di tengah sesi, atau "
                 "mati saat tiba) sudah terbayar dari kuota — di "
                 "sini proxy itu ditampung lalu dijalankan lagi "
                 "dengan makro + file data Script 2, tanpa ambil "
                 "proxy baru. Semua pengaturan jalan Script 1 "
                 "tersedia di tab ini. Folder simpan profile "
                 "dibagi dengan Script 1 (kunci folder mencegah "
                 "tabrakan). Bila gerbang Pixelscan di bawah tetap "
                 "menyala, proxy yang sama bisa merah lagi — "
                 "matikan bila Script 2 memang untuk tugas yang "
                 "tidak memerlukan gerbang.",
            foreground="#666666", wraplength=760).pack(
                anchor="w", padx=6, pady=(0, 4))

        poolf = ttk.LabelFrame(s2f, text="Pool Proxy Merah")
        poolf.pack(fill="x", padx=6, pady=(0, 6))
        self.pool_var = tk.StringVar(value="")
        ttk.Label(poolf, textvariable=self.pool_var,
                  foreground="#1a5276").pack(anchor="w", padx=6,
                                             pady=(4, 0))
        self.lst_pool = s2reg(tk.Listbox(poolf, height=4,
                                         activestyle="none"))
        self.lst_pool.pack(fill="x", padx=6, pady=3)
        poolbar = ttk.Frame(poolf)
        poolbar.pack(anchor="w", padx=6, pady=(0, 4))
        s2reg(ttk.Button(poolbar, text="Muat Ulang",
                         command=self._refresh_pool_list)).pack(
                             side="left")
        s2reg(ttk.Button(poolbar, text="Kosongkan Pool",
                         command=self._kosongkan_pool)).pack(
                             side="left", padx=(6, 0))

        mak2 = ttk.LabelFrame(s2f, text="Makro Script 2")
        mak2.pack(fill="x", padx=6, pady=(0, 6))
        self.lst_macro2 = s2reg(tk.Listbox(mak2, height=4,
                                           activestyle="none",
                                           selectmode="extended"))
        self.lst_macro2.grid(row=0, column=0, columnspan=4,
                             sticky="ew", padx=6, pady=3)
        mak2.columnconfigure(0, weight=1)
        s2reg(ttk.Button(mak2, text="Tambah File...",
                         command=self._add_macro_files2)).grid(
                             row=1, column=0, sticky="w", padx=6, pady=3)
        s2reg(ttk.Button(mak2, text="Tambah Folder...",
                         command=self._add_macro_folder2)).grid(
                             row=1, column=1, sticky="w", padx=6, pady=3)
        s2reg(ttk.Button(mak2, text="Hapus Terpilih",
                         command=self._remove_macro_files2)).grid(
                             row=1, column=2, sticky="w", padx=6, pady=3)
        s2reg(ttk.Button(mak2, text="Bersihkan",
                         command=self._clear_macro_files2)).grid(
                             row=1, column=3, sticky="w", padx=6, pady=3)
        ttk.Label(mak2, text="File .json makro yang dijalankan "
                             "tombol Jalankan Script 2 — berurutan "
                             "dari atas ke bawah, diulang sebanyak "
                             "Putaran makro Script 2.",
                  foreground="#666666").grid(
                      row=2, column=0, columnspan=4, sticky="w",
                      padx=6, pady=(0, 4))

        dat2 = ttk.LabelFrame(s2f, text="File Data Script 2")
        dat2.pack(fill="x", padx=6, pady=(0, 6))
        self.lst_data2 = s2reg(tk.Listbox(dat2, height=4,
                                          activestyle="none",
                                          selectmode="extended"))
        self.lst_data2.grid(row=0, column=0, columnspan=3,
                            sticky="ew", padx=6, pady=3)
        dat2.columnconfigure(0, weight=1)
        s2reg(ttk.Button(dat2, text="Tambah File...",
                         command=self._add_data_files2)).grid(
                             row=1, column=0, sticky="w", padx=6, pady=3)
        s2reg(ttk.Button(dat2, text="Hapus Terpilih",
                         command=self._remove_data_files2)).grid(
                             row=1, column=1, sticky="w", padx=6, pady=3)
        s2reg(ttk.Button(dat2, text="Bersihkan",
                         command=self._clear_data_files2)).grid(
                             row=1, column=2, sticky="w", padx=6, pady=3)
        ttk.Label(dat2, text="Hanya file .txt — file data untuk "
                             "makro Script 2 (dicari persis menurut "
                             "nama file).",
                  foreground="#666666").grid(
                      row=2, column=0, columnspan=3, sticky="w",
                      padx=6, pady=(0, 4))

        run2 = ttk.LabelFrame(s2f, text="Pengaturan Jalan Script 2")
        run2.pack(fill="x", padx=6, pady=(0, 6))
        self.f_concurrent2 = s2reg(self._spin(
            run2, 0, "Browser dibuka sekaligus", 2, 1, 50))
        self.f_target2 = s2reg(self._spin(
            run2, 1, "Target proxy merah diproses", 5, 1, 500))
        self.f_loops2 = s2reg(self._spin(
            run2, 2, "Putaran makro (loop)", 1, 1, 50))
        self.headless_mode2 = tk.BooleanVar(value=False)
        s2reg(ttk.Checkbutton(
            run2, text="Headless (jendela browser tidak "
                       "ditampilkan)",
            variable=self.headless_mode2)).grid(
                row=3, column=1, sticky="w", padx=6, pady=3)
        self.grid_layout2 = tk.BooleanVar(value=True)
        s2reg(ttk.Checkbutton(
            run2, text="Grid layout — jendela ditata otomatis (Windows saja; di Linux nonaktif)",
            variable=self.grid_layout2)).grid(
                row=4, column=1, sticky="w", padx=6, pady=3)
        self.pixelscan_check2 = tk.BooleanVar(value=True)
        s2reg(ttk.Checkbutton(
            run2, text="Cek Pixelscan sebelum jalan — persona "
                       "diundi ulang di IP yang sama bila merah "
                       "(maks 10 persona, seperti Script 1)",
            variable=self.pixelscan_check2)).grid(
                row=5, column=1, sticky="w", padx=6, pady=3)
        self.human_random2 = tk.BooleanVar(value=True)
        s2reg(ttk.Checkbutton(
            run2, text="Human behavior acak",
            variable=self.human_random2)).grid(
                row=6, column=1, sticky="w", padx=6, pady=3)
        self.mute_audio2 = tk.BooleanVar(value=True)
        s2reg(ttk.Checkbutton(
            run2, text="Sembunyikan suara",
            variable=self.mute_audio2)).grid(
                row=7, column=1, sticky="w", padx=6, pady=3)
        self.warm_during_run2 = tk.BooleanVar(value=False)
        s2reg(ttk.Checkbutton(
            run2, text="Warming cookies di sela run (tab baru)",
            variable=self.warm_during_run2)).grid(
                row=8, column=1, sticky="w", padx=6, pady=3)
        self.use_saved_profile2 = tk.BooleanVar(value=True)
        s2reg(ttk.Checkbutton(
            run2, text="Ambil dari profile tersimpan (folder "
                       "simpan sama dengan Script 1)",
            variable=self.use_saved_profile2)).grid(
                row=9, column=1, sticky="w", padx=6, pady=3)
        self.save_profile2 = tk.BooleanVar(value=True)
        s2reg(ttk.Checkbutton(
            run2, text="Simpan profile hasil Script 2",
            variable=self.save_profile2)).grid(
                row=10, column=1, sticky="w", padx=6, pady=3)

        per2 = ttk.LabelFrame(s2f, text="Persona Browser Script 2")
        per2.pack(fill="x", padx=6, pady=(0, 6))
        self.persona_os2 = tk.StringVar(value=_OS_LABELS[0][0])
        self.persona_device2 = tk.StringVar(value=_DEVICE_LABELS[0][0])
        self.persona_res2 = tk.StringVar(value=_RES_LABELS[0][0])
        self.persona_lang2 = tk.StringVar(value=_LANG_LABELS[0][0])
        ttk.Label(per2, text="OS").grid(row=0, column=0, sticky="e",
                                        **pad)
        s2combo(ttk.Combobox(per2, textvariable=self.persona_os2,
                           state="readonly", width=24,
                           values=[label for label, _
                                   in _OS_LABELS])).grid(
                                       row=0, column=1, sticky="w",
                                       padx=6, pady=3)
        ttk.Label(per2, text="Device format").grid(
            row=0, column=2, sticky="e", **pad)
        s2combo(ttk.Combobox(per2, textvariable=self.persona_device2,
                           state="readonly", width=24,
                           values=[label for label, _
                                   in _DEVICE_LABELS])).grid(
                                       row=0, column=3, sticky="w",
                                       padx=6, pady=3)
        ttk.Label(per2, text="Resolusi layar").grid(
            row=1, column=0, sticky="e", **pad)
        s2combo(ttk.Combobox(per2, textvariable=self.persona_res2,
                           state="readonly", width=24,
                           values=[label for label, _
                                   in _RES_LABELS])).grid(
                                       row=1, column=1, sticky="w",
                                       padx=6, pady=3)
        ttk.Label(per2, text="Bahasa").grid(row=1, column=2,
                                            sticky="e", **pad)
        s2combo(ttk.Combobox(per2, textvariable=self.persona_lang2,
                           state="readonly", width=24,
                           values=[label for label, _
                                   in _LANG_LABELS])).grid(
                                       row=1, column=1, sticky="w",
                                       padx=6, pady=3)

        stat2 = ttk.LabelFrame(s2f, text="Statistik Script 2")
        stat2.pack(fill="x", padx=6, pady=(0, 6))
        self.stats2_var = tk.StringVar(
            value="Belum ada run Script 2.")
        ttk.Label(stat2, textvariable=self.stats2_var,
                  foreground="#1a5276", wraplength=760).pack(
                      anchor="w", padx=6, pady=4)

        btns2 = ttk.Frame(s2f)
        btns2.pack(anchor="w", padx=6, pady=(0, 8))
        self.btn_run2 = ttk.Button(btns2, text="Jalankan Script 2",
                                   command=self._start_run2)
        self.btn_run2.pack(side="left", padx=(0, 6))
        self.btn_stop2 = ttk.Button(btns2, text="Berhenti Script 2",
                                    command=self._stop_run2,
                                    state="disabled")
        self.btn_stop2.pack(side="left")
        self._s2_widgets.append(self.btn_run2)
        self._refresh_pool_list()
        self._sync_script2_state()

        self._tabs = tabs
        tabs.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        # Ctrl+A di dalam daftar file = pilih semua entri sekaligus
        # (selectmode "extended": klik + Ctrl/Shift juga bisa banyak).
        for lb in (self.lst_macro, self.lst_data,
                   self.lst_macro2, self.lst_data2):
            lb.bind("<Control-a>", self._select_all_in_list)
            lb.bind("<Control-A>", self._select_all_in_list)

        ttk.Label(
            body,
            text="Tahap berikutnya: pengaturan jalan + Ui.Vision + tabel profile.",
            foreground="#666666",
        ).pack(fill="x", padx=10, pady=(0, 8))
        self._sync_mode()

    def _field(self, parent, row, label, default="", show=None):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="e",
                                           padx=6, pady=3)
        var = tk.StringVar(value=default)
        e = ttk.Entry(parent, textvariable=var, width=52, show=show or "")
        e.grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=3)
        e.var = var
        return e

    def _spin(self, parent, row, label, default, lo, hi):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="e",
                                           padx=6, pady=3)
        var = tk.StringVar(value=str(default))
        s = ttk.Spinbox(parent, from_=lo, to=hi, textvariable=var, width=8)
        s.grid(row=row, column=1, sticky="w", padx=6, pady=3)
        s.var = var
        return s

    @staticmethod
    def _int_of(widget):
        try:
            return int(str(widget.var.get()).strip())
        except (ValueError, AttributeError):
            return None

    # ---------------------------------------------------------- pilih negara
    def _refresh_country_summary(self):
        if self.random_country.get():
            self.country_summary.set("Acak — negara dipilih acak tiap ambil proxy")
            return
        sel = [c for c in ALL_CODES if c in self.sel_countries]
        if not sel:
            self.country_summary.set("(belum ada negara dipilih)")
        elif len(sel) <= 4:
            self.country_summary.set(
                ", ".join(f"{c} ({NAME_OF[c]})" for c in sel))
        else:
            self.country_summary.set(
                ", ".join(sel[:4]) + f" +{len(sel) - 4} negara lain")

    def _open_country_picker(self):
        win = tk.Toplevel(self)
        win.title("Pilih Negara Proxy")
        win.geometry(f"430x540+{self.winfo_rootx() + 80}+{self.winfo_rooty() + 40}")
        win.transient(self)
        win.grab_set()

        vars_ = {c: tk.BooleanVar(value=c in self.sel_countries)
                 for c in ALL_CODES}
        rnd = tk.BooleanVar(value=self.random_country.get())

        ttk.Checkbutton(
            win, text="ACAK — negara dipilih acak dari daftar lengkap "
                      "tiap ambil proxy",
            variable=rnd,
        ).pack(fill="x", padx=10, pady=(10, 2))
        ttk.Label(win, text="atau centang negara-negara tertentu:",
                  foreground="#666666").pack(fill="x", padx=10)

        search = tk.StringVar()
        ent = ttk.Entry(win, textvariable=search)
        ent.pack(fill="x", padx=10, pady=6)
        ent.insert(0, "")
        ttk.Label(win, text="ketik untuk mencari negara...",
                  foreground="#999999").pack(fill="x", padx=10)

        outer = ttk.Frame(win)
        outer.pack(fill="both", expand=True, padx=10, pady=4)
        canvas = tk.Canvas(outer, highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>",
                   lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        def render():
            for w in inner.winfo_children():
                w.destroy()
            q = search.get().strip().lower()
            for code, name in COUNTRIES:
                if q and q not in name.lower() and q not in code.lower():
                    continue
                ttk.Checkbutton(inner, text=f"{name} ({code})",
                                variable=vars_[code]).pack(anchor="w")

        search.trace_add("write", lambda *a: render())
        render()

        btns = ttk.Frame(win)
        btns.pack(fill="x", padx=10, pady=8)

        def select_all():
            for v in vars_.values():
                v.set(True)

        def clear_all():
            for v in vars_.values():
                v.set(False)

        def ok():
            self.sel_countries = {c for c, v in vars_.items() if v.get()}
            self.random_country.set(bool(rnd.get()))
            self._refresh_country_summary()
            win.destroy()

        ttk.Button(btns, text="Pilih semua", command=select_all).pack(side="left")
        ttk.Button(btns, text="Bersihkan", command=clear_all).pack(
            side="left", padx=(6, 0))
        ttk.Button(btns, text="OK", command=ok).pack(side="right")
        ttk.Button(btns, text="Batal", command=win.destroy).pack(
            side="right", padx=(0, 6))

    def _ambil_proxy(self, country: str, cfg: dict, qty: str = "1"):
        """Ambil 1 proxy dari API — antri + tahan jawaban sibuk.

        API shopsocks5 menolak permintaan yang tumpang tindih
        ("Your previous API request is still being processed"), jadi
        semua pengambilan lewat kunci bersama dan jawaban sibuk itu
        ditunggu lalu dicoba lagi (maks 4 kali, jeda 6 detik).
        Mengembalikan (daftar_proxy, respons_mentah).
        """
        import shopsocks_client

        # B4: kredensial TIDAK PERNAH ditulis ke os.environ lagi —
        # dioper sebagai parameter ke fetch_proxies (Agen Tahap 1
        # sudah menyediakan signature user_name=/api_token=; bila
        # None, modul itu fallback ke env seperti dulu).
        with _FETCH_LOCK:
            proxies, raw = [], None
            for attempt in range(4):
                proxies, raw = self._panggil_fetch(
                    shopsocks_client, country, cfg, qty)
                if proxies:
                    break
                pesan = ""
                if isinstance(raw, dict):
                    pesan = str(raw.get("message") or "")
                if "still being processed" in pesan and attempt < 3:
                    time.sleep(6)
                    continue
                break
            return proxies, raw

    @staticmethod
    def _panggil_fetch(sc, country, cfg, qty="1"):
        # B4: kredensial sebagai parameter (bukan os.environ).
        # String kosong -> None supaya fetch_proxies fallback ke
        # env seperti dulu (kompatibilitas pemakaian lama).
        # v7: error HTTP/timeout/jaringan dari fetch_proxies TIDAK
        # boleh naik membunuh thread worker (RUN GAGAL permanen) —
        # fetch satuan pertama terjadi di profile ke-(n+1), jadi
        # satu error API tampak seperti "bot berhenti ambil proxy
        # sesudah batch awal selesai". Error diubah jadi hasil
        # kosong + pesan ringkas; worker memperlakukannya sebagai
        # "IP gugur" dan mencoba IP berikutnya seperti biasa.
        try:
            return sc.fetch_proxies(
                country=country,
                sock_type=cfg.get("sock_type", "residential"),
                level=cfg.get("level", "1"), qty=qty,
                user_name=cfg.get("shopsocks_user_name") or None,
                api_token=cfg.get("shopsocks_api_token") or None)
        except Exception as exc:  # noqa: BLE001
            pesan = f"{type(exc).__name__}: {exc}"[:300]
            return [], {"success": False,
                        "message": f"fetch gagal ({pesan})",
                        "fetch_error": True}

    def _ambil_massal(self, n: int, cfg: dict) -> list:
        """Ambil n proxy dalam SATU permintaan (qty=n) untuk n profile
        yang dibuka sekaligus — jumlah IP yang diminta disambungkan
        ke jumlah profile. Mengembalikan daftar (url, meta, detail);
        bisa lebih pendek dari n bila penyedia memberi kurang
        (sisanya diambil worker satu-satu lewat antrean)."""
        country = self._pick_country(cfg)
        proxies, raw = self._ambil_proxy(country, cfg, qty=str(n))
        resp = raw.get("response") if isinstance(raw, dict) else None
        items = []
        for i, pr in enumerate(proxies):
            meta = {}
            if isinstance(resp, list) and i < len(resp) \
                    and isinstance(resp[i], dict):
                meta = resp[i]
            items.append((pr.url(), meta,
                          f"{pr.host}:{pr.port} [{country}]"))
        return items

    def _pick_country(self, cfg: dict) -> str:
        """Negara untuk satu kali ambil proxy: KANTONG ACAK
        (shuffle-bag). Semua negara terpilih diundi tanpa pengulangan
        sampai kantong habis, lalu dikocok ulang — dalam satu sesi
        negara TIDAK diselesaikan satu-satu secara berurutan
        (mis. US, CA, GB tercampur), sesuai catatan pengguna."""
        if cfg.get("country_random"):
            pool = list(ALL_CODES)
        else:
            pool = list(cfg.get("countries") or ["CA"])
        with _COUNTRY_LOCK:
            bag = getattr(self, "_country_bag", None)
            if bag is None \
                    or getattr(self, "_country_pool", None) != pool:
                bag = pool[:]
                random.shuffle(bag)
                self._country_bag = bag
                self._country_pool = pool
            choice = self._country_bag.pop()
            if not self._country_bag:
                self._country_bag = None  # kocok ulang berikutnya
            return choice

    # --------------------------------------------------------------- config
    def _choose_profiles_dir(self):
        chosen = filedialog.askdirectory(
            title="Pilih folder simpan profile",
            initialdir=self.f_profiles_dir.var.get() or str(app_dir()),
        )
        if chosen:
            self.f_profiles_dir.var.set(chosen)

    # ---------------------------------------------------------- file data
    def _refresh_data_list(self) -> None:
        import data_files as df

        self.lst_data.delete(0, "end")
        for path in self.data_files:
            p = Path(path)
            try:
                n = df.count_entries(p)
                label = f"{p.name} — {n} baris"
            except Exception as exc:
                label = f"{p.name} — (gagal dibaca: {exc})"
            self.lst_data.insert("end", label)

    def _attach_data_file(self, p: Path) -> bool:
        """Lampirkan satu file data. Di panel ini HANYA .txt yang
        diterima — file .json adalah file makro, bukan file data."""
        import data_files as df

        if p.suffix.lower() != ".txt":
            if p.suffix.lower() == ".json":
                self._log(f"File data ditolak: {p.name} adalah file "
                          "makro (.json), bukan file data. Di sini "
                          "hanya file .txt yang bisa dilampirkan.")
            else:
                self._log(f"File data ditolak (di sini hanya .txt): "
                          f"{p.name}")
            return False
        if str(p) in self.data_files:
            return False
        try:
            n = df.count_entries(p)
        except Exception as exc:
            self._log(f"File data ditolak (tidak terbaca): {exc}")
            return False
        self.data_files.append(str(p))
        self._log(f"File data dilampirkan: {p.name} ({n} baris).")
        return True

    def _add_data_files(self) -> None:
        chosen = filedialog.askopenfilenames(
            title="Pilih file data makro (.txt)",
            filetypes=[("File teks", "*.txt")],
        )
        # splitlist menormalkan hasil dialog Windows (tuple ATAU string
        # gabungan bila path mengandung spasi) menjadi daftar path.
        added = 0
        for raw in self.tk.splitlist(chosen):
            if self._attach_data_file(Path(raw)):
                added += 1
        if added:
            self._refresh_data_list()
            self._log(f"Menambahkan {added} file data — total di "
                      f"daftar: {len(self.data_files)}.")

    def _remove_data_files(self) -> None:
        idxs = sorted(self.lst_data.curselection(), reverse=True)
        for i in idxs:
            removed = self.data_files.pop(i)
            self._log(f"File data dilepas: {Path(removed).name}")
        if idxs:
            self._refresh_data_list()

    def _clear_data_files(self) -> None:
        if self.data_files:
            self.data_files = []
            self._refresh_data_list()
            self._log("Semua file data dilepas.")

    def _collect(self) -> dict:
        sel = [c for c in ALL_CODES if c in self.sel_countries]
        return {
            "shopsocks_user_name": self.f_user.var.get().strip(),
            "shopsocks_api_token": self.f_token.var.get().strip(),
            "countries": sel,
            "country_random": bool(self.random_country.get()),
            # kompatibilitas dengan runner lama (kolom country tunggal):
            "country": "RANDOM" if self.random_country.get()
                       else (sel[0] if sel else ""),
            "sock_type": self.f_type.var.get().strip() or "residential",
            "level": self.f_level.var.get().strip() or "1",
            "proxy_mode": self.mode.get(),
            "fixed_proxy_url": self.f_fixed.var.get().strip(),
            "concurrent_profiles": self._int_of(self.f_concurrent),
            "target_profiles": self._int_of(self.f_target),
            "headless": bool(self.headless_mode.get()),
            "warm_parallel": bool(self.warm_parallel.get()),
            "grid_layout": bool(self.grid_layout.get()),
            "pixelscan_check": bool(self.pixelscan_check.get()),
            "human_random": bool(self.human_random.get()),
            "mute_audio": bool(self.mute_audio.get()),
            "warm_during_run": bool(self.warm_during_run.get()),
            "persona_os": label_value(_OS_LABELS, self.persona_os.get()),
            "persona_device": label_value(_DEVICE_LABELS,
                                          self.persona_device.get()),
            "persona_res": label_value(_RES_LABELS, self.persona_res.get()),
            "persona_lang": label_value(_LANG_LABELS,
                                        self.persona_lang.get()),
            "macro_loops": self._int_of(self.f_loops),
            "macro_files": list(self.macro_files),
            # kompatibilitas: master_macro = file pertama (pembaca lama)
            "master_macro": self.macro_files[0] if self.macro_files else "",
            "save_profile": bool(self.save_profile.get()),
            "use_saved_profile": bool(self.use_saved_profile.get()),
            "profiles_dir": self.f_profiles_dir.var.get().strip(),
            "data_files": list(self.data_files),
            "remember_token": bool(self.remember.get()),
            # Build .32: pengaturan Script 2 ikut disimpan;
            # script2_enabled dibaca worker Script 1 untuk
            # memutuskan menampung proxy merah atau tidak.
            "script2_enabled": bool(self.script2_enabled.get())
                if hasattr(self, "script2_enabled") else False,
            "macro_files2": list(getattr(self, "macro_files2", [])),
            "data_files2": list(getattr(self, "data_files2", [])),
            "concurrent_profiles2": self._int_of(self.f_concurrent2)
                if hasattr(self, "f_concurrent2") else None,
            "target_profiles2": self._int_of(self.f_target2)
                if hasattr(self, "f_target2") else None,
            "macro_loops2": self._int_of(self.f_loops2)
                if hasattr(self, "f_loops2") else None,
            "headless2": bool(self.headless_mode2.get())
                if hasattr(self, "headless_mode2") else False,
            "grid_layout2": bool(self.grid_layout2.get())
                if hasattr(self, "grid_layout2") else True,
            "pixelscan_check2": bool(self.pixelscan_check2.get())
                if hasattr(self, "pixelscan_check2") else True,
            "human_random2": bool(self.human_random2.get())
                if hasattr(self, "human_random2") else True,
            "mute_audio2": bool(self.mute_audio2.get())
                if hasattr(self, "mute_audio2") else True,
            "warm_during_run2": bool(self.warm_during_run2.get())
                if hasattr(self, "warm_during_run2") else False,
            "persona_os2": label_value(_OS_LABELS, self.persona_os2.get())
                if hasattr(self, "persona_os2") else "acak",
            "persona_device2": label_value(_DEVICE_LABELS,
                                           self.persona_device2.get())
                if hasattr(self, "persona_device2") else "acak",
            "persona_res2": label_value(_RES_LABELS,
                                        self.persona_res2.get())
                if hasattr(self, "persona_res2") else "acak",
            "persona_lang2": label_value(_LANG_LABELS,
                                         self.persona_lang2.get())
                if hasattr(self, "persona_lang2") else "ikut",
            "use_saved_profile2": bool(self.use_saved_profile2.get())
                if hasattr(self, "use_saved_profile2") else True,
            "save_profile2": bool(self.save_profile2.get())
                if hasattr(self, "save_profile2") else True,
        }

    def _save_config(self, cfg: dict) -> None:
        import atomic_json

        saved = dict(cfg)
        saved["schema_version"] = 1
        saved.pop("shopsocks_api_token_dpapi", None)
        token = str(cfg.get("shopsocks_api_token", "") or "")
        if not cfg["remember_token"]:
            saved["shopsocks_api_token"] = ""  # token tidak ditulis ke file
            # Token lama di file terpisah (bila ada) ikut dihapus —
            # pengguna sudah tidak mau token tersimpan.
            try:
                if CREDENTIALS_PATH.exists():
                    CREDENTIALS_PATH.unlink()
            except Exception:
                pass
        elif sys.platform == "win32":
            # Windows: DPAPI seperti dulu (terikat akun Windows ini).
            enc = enkripsi_token(token)
            if enc is not None:
                saved["shopsocks_api_token"] = ""
                saved["shopsocks_api_token_dpapi"] = enc
            else:
                saved["shopsocks_api_token"] = ""
                self._log_threadsafe(
                    "PERINGATAN: enkripsi DPAPI gagal \u2014 token "
                    "tidak disimpan ke file (tetap aktif di sesi "
                    "ini saja).")
        else:
            # B3 (fail-closed, non-Windows): JANGAN simpan token
            # plaintext ke runner_config.json. Bila "Ingat token"
            # dicentang, token disimpan ke file TERPISAH
            # credentials.json (mode 0600) — bukan DPAPI.
            saved["shopsocks_api_token"] = ""
            if token:
                try:
                    atomic_json.atomic_write_json(
                        CREDENTIALS_PATH,
                        {"shopsocks_api_token": token})
                    try:
                        os.chmod(CREDENTIALS_PATH, 0o600)
                    except Exception:
                        pass
                    self._log_threadsafe(
                        "PERINGATAN: token disimpan di file terpisah "
                        f"{CREDENTIALS_PATH.name} (mode 0600) \u2014 "
                        "bukan DPAPI; hapus file bila pindah mesin.")
                except Exception as exc:
                    self._log_threadsafe(
                        "PERINGATAN: token GAGAL disimpan ke file "
                        f"terpisah ({exc}) \u2014 token tidak ditulis "
                        "sama sekali (tetap aktif di sesi ini saja).")
        try:
            atomic_json.atomic_write_json(CONFIG_PATH, saved)
        except Exception:
            CONFIG_PATH.write_text(json.dumps(saved, indent=2),
                                   encoding="utf-8")

    @staticmethod
    def _resolve_app_path(p) -> Path:
        """Path config -> Path nyata: path relatif diartikan di
        bawah folder aplikasi (template paket memakai
        "pusaka/1.agre.js.json" supaya langsung aktif di PC mana
        pun tanpa tergantung folder instalasi)."""
        path = Path(str(p))
        return path if path.is_absolute() else app_dir() / path

    def _load_config(self) -> None:
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return
        # Hanya kunci yang ADA di file yang memulihkan kolom — config
        # parsial tidak boleh mengosongkan form.
        if "shopsocks_user_name" in data:
            self.f_user.var.set(data["shopsocks_user_name"])
        _tok = data.get("shopsocks_api_token", "")
        if data.get("shopsocks_api_token_dpapi"):
            _dec = dekripsi_token(data["shopsocks_api_token_dpapi"])
            if _dec:
                _tok = _dec
        # B3: non-Windows — token tersimpan di file terpisah
        # credentials.json (0600), bukan di runner_config.json.
        # Plaintext lama di runner_config.json tetap terbaca
        # (migrasi) bila file terpisah belum ada.
        _tok_dari_kredensial = False
        if sys.platform != "win32":
            try:
                _cred = json.loads(
                    CREDENTIALS_PATH.read_text(encoding="utf-8"))
                if isinstance(_cred, dict) \
                        and _cred.get("shopsocks_api_token"):
                    _tok = str(_cred["shopsocks_api_token"])
                    _tok_dari_kredensial = True
            except Exception:
                pass
        if "shopsocks_api_token" in data or data.get(
                "shopsocks_api_token_dpapi") or _tok_dari_kredensial:
            self.f_token.var.set(_tok)
            self._session_token = _tok
        countries = data.get("countries")
        if countries:
            self.sel_countries = {c for c in countries if c in ALL_CODES}
        elif data.get("country") and data["country"] in ALL_CODES:
            self.sel_countries = {data["country"]}
        if "country_random" in data:
            self.random_country.set(bool(data["country_random"]))
        if data.get("sock_type"):
            self.f_type.var.set(data["sock_type"])
        if data.get("level"):
            self.f_level.var.set(data["level"])
        if data.get("proxy_mode"):
            self.mode.set(data["proxy_mode"])
        if data.get("fixed_proxy_url"):
            self.f_fixed.var.set(data["fixed_proxy_url"])
        if data.get("concurrent_profiles"):
            self.f_concurrent.var.set(str(data["concurrent_profiles"]))
        if data.get("target_profiles"):
            self.f_target.var.set(str(data["target_profiles"]))
        if "headless" in data:
            self.headless_mode.set(bool(data["headless"]))
        if "warm_parallel" in data:
            self.warm_parallel.set(bool(data["warm_parallel"]))
        if "grid_layout" in data:
            self.grid_layout.set(bool(data["grid_layout"]))
        if "pixelscan_check" in data:
            self.pixelscan_check.set(bool(data["pixelscan_check"]))
        if "human_random" in data:
            self.human_random.set(bool(data["human_random"]))
        if "mute_audio" in data:
            self.mute_audio.set(bool(data["mute_audio"]))
        if "warm_during_run" in data:
            self.warm_during_run.set(bool(data["warm_during_run"]))
        rev_os = {v: k for k, v in _OS_LABELS}
        if data.get("persona_os") in rev_os:
            self.persona_os.set(rev_os[data["persona_os"]])
        rev_dev = {v: k for k, v in _DEVICE_LABELS}
        if data.get("persona_device") in rev_dev:
            self.persona_device.set(rev_dev[data["persona_device"]])
        rev_res = {v: k for k, v in _RES_LABELS}
        if data.get("persona_res") in rev_res:
            self.persona_res.set(rev_res[data["persona_res"]])
        rev_lang = {v: k for k, v in _LANG_LABELS}
        if data.get("persona_lang") in rev_lang:
            self.persona_lang.set(rev_lang[data["persona_lang"]])
        if data.get("macro_loops"):
            self.f_loops.var.set(str(data["macro_loops"]))
        restored = [str(self._resolve_app_path(p))
                    for p in data.get("macro_files", [])
                    if self._resolve_app_path(p).exists()]
        if not restored and data.get("master_macro") \
                and self._resolve_app_path(
                    data["master_macro"]).exists():
            restored = [str(self._resolve_app_path(
                data["master_macro"]))]
        if restored:
            self.macro_files = restored
            self._refresh_macro_list()
        if "save_profile" in data:
            self.save_profile.set(bool(data["save_profile"]))
        if "use_saved_profile" in data:
            self.use_saved_profile.set(bool(data["use_saved_profile"]))
        if data.get("profiles_dir"):
            # Config lama berisi path Windows (mis. F:/Database
            # Profile 3) dihormati apa adanya; path RELATIF
            # ("profiles") diartikan di bawah folder aplikasi.
            _pdir = Path(str(data["profiles_dir"]))
            if not _pdir.is_absolute():
                _pdir = app_dir() / _pdir
            self.f_profiles_dir.var.set(str(_pdir))
        if data.get("data_files"):
            # Panel data hanya menerima .txt (file .json = file makro).
            self.data_files = [
                str(self._resolve_app_path(p))
                for p in data["data_files"]
                if self._resolve_app_path(p).exists()
                and Path(p).suffix.lower() == ".txt"
            ]
            self._refresh_data_list()
        if "remember_token" in data:
            self.remember.set(bool(data["remember_token"]))
        # Build .32: pulihkan pengaturan Script 2.
        if "script2_enabled" in data:
            self.script2_enabled.set(bool(data["script2_enabled"]))
        restored2 = [str(self._resolve_app_path(p))
                     for p in data.get("macro_files2", [])
                     if self._resolve_app_path(p).exists()]
        if restored2:
            self.macro_files2 = restored2
            self._refresh_macro_list2()
        if data.get("data_files2"):
            self.data_files2 = [
                str(self._resolve_app_path(p))
                for p in data["data_files2"]
                if self._resolve_app_path(p).exists()
                and Path(p).suffix.lower() == ".txt"
            ]
            self._refresh_data_list2()
        if data.get("concurrent_profiles2"):
            self.f_concurrent2.var.set(str(data["concurrent_profiles2"]))
        if data.get("target_profiles2"):
            self.f_target2.var.set(str(data["target_profiles2"]))
        if data.get("macro_loops2"):
            self.f_loops2.var.set(str(data["macro_loops2"]))
        for kunci, var in (("headless2", self.headless_mode2),
                           ("grid_layout2", self.grid_layout2),
                           ("pixelscan_check2", self.pixelscan_check2),
                           ("human_random2", self.human_random2),
                           ("mute_audio2", self.mute_audio2),
                           ("warm_during_run2", self.warm_during_run2),
                           ("use_saved_profile2",
                            self.use_saved_profile2),
                           ("save_profile2", self.save_profile2)):
            if kunci in data:
                var.set(bool(data[kunci]))
        if data.get("persona_os2") in rev_os:
            self.persona_os2.set(rev_os[data["persona_os2"]])
        if data.get("persona_device2") in rev_dev:
            self.persona_device2.set(rev_dev[data["persona_device2"]])
        if data.get("persona_res2") in rev_res:
            self.persona_res2.set(rev_res[data["persona_res2"]])
        if data.get("persona_lang2") in rev_lang:
            self.persona_lang2.set(rev_lang[data["persona_lang2"]])
        self._refresh_pool_list()
        self._sync_script2_state()
        self._sync_mode()
        self._sync_run_button()
        try:
            self._refresh_anticaptcha_tab()
        except Exception:
            pass

    # ---------------------------------------------------------------- aksi
    def _sync_mode(self):
        # Kolom proxy tetap hanya relevan di mode fixed; kolom API sebaliknya.
        fixed = self.mode.get() == "fixed"
        self.f_fixed.configure(state="normal" if fixed else "disabled")
        for w in (self.f_user, self.f_token, self.f_type, self.f_level,
                  self.btn_country):
            w.configure(state="disabled" if fixed else "normal")

    def _validate(self, cfg: dict) -> list[str]:
        errs = []
        for key, label in (("concurrent_profiles", "Browser dibuka sekaligus"),
                           ("target_profiles", "Target browser terbuka"),
                           ("macro_loops", "Putaran makro")):
            v = cfg.get(key)
            if v is None or v < 1:
                errs.append(f"{label} harus angka >= 1")
        if (cfg.get("save_profile") or cfg.get("use_saved_profile")) \
                and not cfg.get("profiles_dir"):
            errs.append("Lokasi simpan profile belum diisi")
        if cfg["proxy_mode"] == "api":
            if not cfg["shopsocks_user_name"]:
                errs.append("User name shopsocks5 belum diisi")
            if not cfg["shopsocks_api_token"]:
                errs.append("API token belum diisi")
            if not cfg["country_random"] and not cfg["countries"]:
                errs.append("Pilih minimal 1 negara, atau aktifkan mode Acak")
        else:
            u = cfg["fixed_proxy_url"]
            if not (u.startswith("socks5://") or u.startswith("http://")
                    or u.startswith("https://")):
                errs.append("URL proxy tetap harus diawali socks5:// atau http://")
        return errs

    def _submit(self) -> dict | None:
        cfg = self._collect()
        errs = self._validate(cfg)
        if errs:
            for e in errs:
                self._log("DITOLAK: " + e)
            messagebox.showerror("Submit API", "\n".join(errs))
            self.status.configure(text="API: ditolak — periksa log",
                                  foreground="#c0392b")
            return None
        self._session_token = cfg["shopsocks_api_token"]
        self._save_config(cfg)
        catat_audit("config_saved",
                    remember_token=bool(cfg["remember_token"]))
        self.status.configure(text="API: tersubmit & tersimpan",
                              foreground="#1e8449")
        if cfg["proxy_mode"] == "api":
            negara = ("Acak (semua negara)" if cfg["country_random"]
                      else ", ".join(cfg["countries"]))
            self._log(
                f"Submit OK — user={cfg['shopsocks_user_name']}, "
                f"negara={negara}, type={cfg['sock_type']}, "
                f"level={cfg['level']}, token "
                f"{'disimpan ke file' if cfg['remember_token'] else 'hanya di sesi ini'} "
                f"(config: {CONFIG_PATH.name})."
            )
        else:
            self._log("Submit OK — mode proxy tetap (tanpa API).")
        self._log(
            f"Pengaturan jalan — browser dibuka sekaligus: "
            f"{cfg['concurrent_profiles']}, target browser terbuka: "
            f"{cfg['target_profiles']}.")
        if cfg.get("save_profile"):
            self._log(
                f"Profile per lokasi aktif — folder simpan: "
                f"{cfg['profiles_dir']}")
        if (cfg["concurrent_profiles"] or 0) > (cfg["target_profiles"] or 0):
            self._log("Catatan: jumlah sekaligus lebih besar dari target — "
                      "yang jalan sebanyak target saja.")
        return cfg

    # -- jalankan bot (makro Ui.Vision) ---------------------------------------

    @staticmethod
    def _select_all_in_list(event):
        event.widget.selection_set(0, "end")
        return "break"

    def _refresh_macro_list(self) -> None:
        self.lst_macro.delete(0, "end")
        for path in self.macro_files:
            p = Path(path)
            self.lst_macro.insert("end", f"{p.name}  ({p.parent})")
        self._sync_run_button()

    def _attach_macro_file(self, p: Path) -> bool:
        """Tambahkan satu file makro. Di panel ini HANYA .json yang
        diterima — file .txt adalah file data (tab File Data Makro)."""
        if p.suffix.lower() != ".json":
            self._log(f"File makro ditolak (di sini hanya .json): "
                      f"{p.name} — file .txt dilampirkan di tab "
                      "File Data Makro.")
            return False
        if not p.exists():
            self._log(f"File makro ditolak (tidak ditemukan): {p.name}")
            return False
        if str(p) in self.macro_files:
            return False
        self.macro_files.append(str(p))
        self._log(f"File makro ditambahkan: {p.name}.")
        return True

    def _add_macro_files(self) -> None:
        chosen = filedialog.askopenfilenames(
            title="Pilih file makro Ui.Vision (.json) — boleh banyak "
                  "sekaligus (Ctrl+klik)",
            filetypes=[("Makro Ui.Vision", "*.json")],
        )
        # splitlist menormalkan hasil dialog Windows (tuple ATAU string
        # gabungan bila path mengandung spasi) menjadi daftar path.
        added = 0
        for raw in self.tk.splitlist(chosen):
            if self._attach_macro_file(Path(raw)):
                added += 1
        if added:
            self._refresh_macro_list()
            self._log(f"Menambahkan {added} file makro — total di "
                      f"daftar: {len(self.macro_files)}.")

    @staticmethod
    def _script_includes(p: Path) -> set:
        """Nama-nama file yang dirujuk // @include oleh file makro."""
        import re

        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            return set()
        try:
            text = json.loads(text).get("Script", text)
        except Exception:
            pass
        return set(re.findall(r"//\s*@include\s+(\S+)", text))

    def _attach_macro_folder(self, folder) -> int:
        """Masukkan SEMUA file .json dalam folder (urut nama) dalam
        satu aksi. File gabungan — yang @include file lain di folder
        yang sama — dilewati: bagian-bagiannya yang dimasukkan, agar
        isinya tidak jalan dua kali."""
        folder = Path(folder)
        cands = sorted(folder.glob("*.json"),
                       key=lambda x: x.name.lower())
        names = [c.name for c in cands]

        def is_ref(ref: str, name: str) -> bool:
            return (ref == name or ref + ".json" == name
                    or (name.endswith(".json") and ref == name[:-5]))

        added = 0
        for p in cands:
            refs = self._script_includes(p)
            hits = sorted(r for r in refs
                          if any(is_ref(r, n) for n in names
                                 if n != p.name))
            if hits:
                self._log(
                    f"File makro dilewati: {p.name} adalah file "
                    f"gabungan (@include: {', '.join(hits)}) — "
                    "file-file bagiannya yang dimasukkan agar tidak "
                    "jalan dua kali. Tambahkan manual lewat Tambah "
                    "File bila memang hanya file gabungannya yang "
                    "mau dijalankan.")
                continue
            if self._attach_macro_file(p):
                added += 1
        return added

    def _add_macro_folder(self) -> None:
        chosen = filedialog.askdirectory(
            title="Pilih folder berisi file makro (.json)")
        if not chosen:
            return
        added = self._attach_macro_folder(Path(chosen))
        if added:
            self._refresh_macro_list()
            self._log(f"Menambahkan {added} file makro dari folder "
                      f"— total di daftar: {len(self.macro_files)}.")
        else:
            self._log("Tidak ada file .json baru yang dimasukkan "
                      "dari folder itu.")

    def _remove_macro_files(self) -> None:
        idxs = sorted(self.lst_macro.curselection(), reverse=True)
        for i in idxs:
            removed = self.macro_files.pop(i)
            self._log(f"File makro dilepas: {Path(removed).name}")
        if idxs:
            self._refresh_macro_list()

    def _clear_macro_files(self) -> None:
        if self.macro_files:
            self.macro_files = []
            self._refresh_macro_list()
            self._log("Semua file makro dilepas.")

    def _set_run_state(self, running: bool) -> None:
        # Penanda run aktif.
        self._run_aktif = bool(running)
        if running and not getattr(self, "_stats_ticking", False):
            self._stats_ticking = True
            self.after(300, self._tick_stats)
        elif not running:
            self._stats_ticking = False
            self._update_stats_label()
        def apply():
            try:
                # Slot kosong -> Jalankan Bot tetap nonaktif meski
                # tidak ada run yang berjalan (Tahap 2C §6c).
                kosong = not getattr(self, "macro_files", [])
                self.btn_run.configure(
                    state="disabled" if (running or kosong) else "normal")
                self.btn_stop.configure(
                    state="normal" if running else "disabled")
            except Exception:
                pass

        try:
            self.after(0, apply)
        except Exception:
            apply()

    def _missing_run_modules(self, names=("quickjs", "camoufox",
                                          "playwright")) -> list:
        """Modul pihak-ketiga yang belum terpasang (untuk preflight)."""
        import importlib
        missing = []
        for name in names:
            try:
                importlib.import_module(name)
            except Exception:
                missing.append(name)
        return missing

    def _log_missing_modules(self, missing) -> None:
        self._log("DIBATALKAN: modul Python belum terpasang: "
                  + ", ".join(missing) + ".")
        self._log("Perbaikan (satu kali saja): tutup aplikasi ini, "
                  "jalankan MULAI.bat (paket Windows — memasang "
                  "dependensi) atau "
                  "install-dependensi.bat di folder aplikasi, "
                  "lalu buka lagi lewat BOT.bat / run.bat.")
        if sys.version_info >= (3, 13) and "quickjs" in missing:
            self._log("CATATAN: quickjs TIDAK punya paket siap-pasang "
                      "untuk Python 3.13. Pasang Python 3.12 dari "
                      "python.org (centang 'py launcher') — kedua "
                      "file .bat itu otomatis memakai 3.12 bila ada.")

    def _start_run(self) -> None:
        cfg = self._submit()
        if cfg is None:
            return
        self._s4_status_awal()
        files = [Path(p) for p in cfg.get("macro_files", [])]
        if not files:
            self._log("JALANKAN DITOLAK: Slot Script 1 kosong \u2014 "
                      "masukkan file macro + data pusaka Ron ke "
                      "folder pusaka/ (lihat pusaka/README.txt).")
            messagebox.showwarning(
                "Slot Script 1 kosong",
                "Slot Script 1 kosong \u2014 masukkan file macro + "
                "data pusaka Ron ke folder pusaka/ (lihat "
                "pusaka/README.txt).")
            return
        hilang = [p for p in files if not p.exists()]
        if hilang:
            self._log("JALANKAN DITOLAK: file makro tidak ditemukan: "
                      + ", ".join(p.name for p in hilang) + ".")
            return
        missing = self._missing_run_modules()
        if missing:
            self._log_missing_modules(missing)
            return
        self._run_stop = threading.Event()
        self._set_run_state(True)
        threading.Thread(target=self._run_all, args=(cfg,),
                         daemon=True).start()

    def _stop_run(self) -> None:
        ev = getattr(self, "_run_stop", None)
        if ev is not None and not ev.is_set():
            ev.set()
            catat_audit("run_stop_requested")
            self._log("Perintah berhenti dikirim — run berhenti begitu "
                      "pengecekan langkah saat ini selesai...")
            # B16: jejak "dihentikan" ditulis SEKARANG (bukan hanya
            # di akhir run) supaya run yang ditutup paksa tetap
            # tercatat dengan hitungan sebenarnya saat itu.
            st = getattr(self, "_run_stats", None)
            if st is not None:
                _tulis_status_run(
                    st, "dihentikan (menunggu worker berhenti)")

    @staticmethod
    def _bump(state: dict, key: str) -> None:
        with state["lock"]:
            state[key] = state.get(key, 0) + 1

    def _stats_text(self, state: dict) -> str:
        n = state.get("n_profiles", 0)
        per = state.get("loops_per", 0)
        tuntas = state.get("tuntas_count", state.get("done", 0))
        aktif = state.get("active", 0)
        maks = state.get("concurrent", n)
        rej = (state.get("rej_proxy", 0) + state.get("rej_pixel", 0)
               + state.get("rej_browser", 0)
               + state.get("rej_anticaptcha", 0))
        fail = state.get("loops_total", 0) - state.get("loops_ok", 0)
        try:
            import shopsocks_client as _sc_stat
            _cap_txt = (f" | Sisa cap fetch: "
                        f"{_sc_stat.sisa_cap_hari_ini()}/"
                        f"{_sc_stat.MAX_FETCH_PER_DAY}")
        except Exception:  # noqa: BLE001
            _cap_txt = ""
        return (
            f"Target: {n} profile x {per} putaran "
            f"({n * per} putaran) | Profile tuntas: "
            f"{tuntas}/{n} | Sedang terbuka: {aktif}/{maks} | "
            f"Putaran berhasil: "
            f"{state.get('loops_ok', 0)} | Putaran gagal: {fail} | "
            f"Percobaan ditolak: {rej} (proxy mati/kosong "
            f"{state.get('rej_proxy', 0)}, Pixelscan "
            f"{state.get('rej_pixel', 0)}, browser gagal "
            f"{state.get('rej_browser', 0)}, anti-captcha "
            f"{state.get('rej_anticaptcha', 0)}) | Total percobaan: "
            f"{state.get('attempts', 0)}" + _cap_txt)

    def _update_stats_label(self) -> None:
        state = getattr(self, "_run_stats", None)
        if state is None:
            return
        text = self._stats_text(state)
        try:
            self.after(0, lambda: self.stats_var.set(text))
        except Exception:
            pass

    def _tick_stats(self) -> None:
        if getattr(self, "_stats_ticking", False):
            self._update_stats_label()
            try:
                st = getattr(self, "_run_stats", None)
                if st is not None and st.get("run_id"):
                    now = time.monotonic()
                    if now - float(st.get("_snapshot_terakhir", 0)
                                   or 0) >= 60:
                        st["_snapshot_terakhir"] = now
                        _tulis_status_run(st, "berjalan")
            except Exception:
                pass
            self.after(1000, self._tick_stats)

    # ------------------------------------------------ pool proxy merah (.32)
    def _tampung_proxy_merah(self, cfg, proxy_url, meta, exit_ip,
                             alasan, log) -> None:
        """Build .32: tampung proxy yang dibuang Script 1 ke
        pool Script 2. Hanya bila fitur Script 2 aktif
        (cfg['script2_enabled']) dan BUKAN mode proxy tetap —
        proxy tetap milik pengguna tidak pernah ditampung
        (ia bukan proxy sekali-buang dari API). URL penuh
        hanya masuk file pool; log hanya menyebut label aman."""
        if not cfg.get("script2_enabled"):
            return
        if cfg.get("proxy_mode") == "fixed":
            return
        if not proxy_url:
            return
        try:
            with self._pool_lock:
                self._pool_merah = tambah_pool_merah(
                    self._pool_merah, url=proxy_url, meta=meta,
                    exit_ip=exit_ip, alasan=alasan)
                simpan_pool_merah(self._pool_merah)
                n = len(self._pool_merah)
            log(f"proxy merah ditampung untuk Script 2 "
                f"({alasan}) — pool sekarang {n} proxy.")
            try:
                self.after(0, self._refresh_pool_list)
            except Exception:
                pass
        except Exception:
            pass

    def _ambil_dari_pool(self):
        """Ambil (pop) proxy tertua dari pool Script 2 dan
        hapus dari file; None bila pool kosong."""
        with self._pool_lock:
            if not self._pool_merah:
                return None
            entri = self._pool_merah.pop()
            simpan_pool_merah(self._pool_merah)
            return entri

    def _ukuran_pool(self) -> int:
        with self._pool_lock:
            return len(self._pool_merah)

    def _refresh_pool_list(self) -> None:
        try:
            with self._pool_lock:
                items = list(self._pool_merah)
            self.pool_var.set(
                f"Pool proxy merah: {len(items)} proxy tertampung "
                "(file proxy_merah.json di folder aplikasi). "
                "Script 2 memproses yang tertua lebih dulu.")
            self.lst_pool.delete(0, "end")
            for e in items:
                self.lst_pool.insert("end", label_pool_merah(e))
        except Exception:
            pass

    def _kosongkan_pool(self) -> None:
        if not self._pool_merah:
            self._log("[Script 2] Pool sudah kosong.")
            return
        if not messagebox.askyesno(
                "Kosongkan Pool",
                f"Hapus {len(self._pool_merah)} proxy merah dari "
                "pool? Proxy ini tidak bisa dipulihkan."):
            return
        with self._pool_lock:
            self._pool_merah = []
            simpan_pool_merah(self._pool_merah)
        catat_audit("pool_dikosongkan")
        self._refresh_pool_list()
        self._log("[Script 2] Pool proxy merah dikosongkan.")

    def _sync_script2_state(self) -> None:
        """Aktif/nonaktif tab Script 2 mengikuti centang master:
        mati -> semua kontrol panel abu-abu & penampungan
        berhenti (worker Script 1 membaca cfg)."""
        aktif = bool(self.script2_enabled.get()) \
            if hasattr(self, "script2_enabled") else False
        berjalan = bool(getattr(self, "_run2_active", False))

        def apply():
            try:
                for w in getattr(self, "_s2_widgets", []):
                    try:
                        w.configure(
                            state="normal" if aktif else "disabled")
                    except Exception:
                        pass
                for w in getattr(self, "_s2_combos", []):
                    try:
                        w.configure(state="readonly" if aktif
                                    else "disabled")
                    except Exception:
                        pass
                try:
                    # Slot Script 2 kosong -> tombol tetap nonaktif.
                    self.btn_run2.configure(
                        state="normal" if (aktif and not berjalan
                                           and getattr(
                                               self, "macro_files2", []))
                        else "disabled")
                except Exception:
                    pass
                try:
                    self.btn_stop2.configure(
                        state="normal" if berjalan else "disabled")
                except Exception:
                    pass
            except Exception:
                pass

        try:
            self.after(0, apply)
        except Exception:
            apply()

    def _set_run2_state(self, running: bool) -> None:
        self._run2_active = running
        if running and not self._stats2_ticking:
            self._stats2_ticking = True
            try:
                self.after(300, self._tick_stats2)
            except Exception:
                pass
        elif not running:
            self._stats2_ticking = False
            self._update_stats2_label()
        self._sync_script2_state()

    def _update_stats2_label(self) -> None:
        state = getattr(self, "_run2_stats", None)
        if state is None:
            return
        text = self._stats_text(state)
        try:
            self.after(0, lambda: self.stats2_var.set(text))
        except Exception:
            pass

    def _tick_stats2(self) -> None:
        if getattr(self, "_stats2_ticking", False):
            self._update_stats2_label()
            try:
                st = getattr(self, "_run2_stats", None)
                if st is not None and st.get("run_id"):
                    now = time.monotonic()
                    if now - float(st.get("_snapshot_terakhir", 0)
                                   or 0) >= 60:
                        st["_snapshot_terakhir"] = now
                        _tulis_status_run(st, "berjalan")
            except Exception:
                pass
            try:
                self.after(1000, self._tick_stats2)
            except Exception:
                pass

    # --------------------------------------- daftar file Script 2 (.32)
    def _refresh_macro_list2(self) -> None:
        self.lst_macro2.delete(0, "end")
        for path in self.macro_files2:
            p = Path(path)
            self.lst_macro2.insert("end", f"{p.name}  ({p.parent})")
        self._sync_script2_state()

    def _attach_macro_file2(self, p: Path) -> bool:
        if p.suffix.lower() != ".json":
            self._log(f"[Script 2] File makro ditolak (di sini "
                      f"hanya .json): {p.name}")
            return False
        if not p.exists():
            self._log(f"[Script 2] File makro ditolak (tidak "
                      f"ditemukan): {p.name}")
            return False
        if str(p) in self.macro_files2:
            return False
        self.macro_files2.append(str(p))
        self._log(f"[Script 2] File makro ditambahkan: {p.name}.")
        return True

    def _add_macro_files2(self) -> None:
        chosen = filedialog.askopenfilenames(
            title="Pilih file makro Script 2 (.json)",
            filetypes=[("Makro Ui.Vision", "*.json")])
        added = 0
        for raw in self.tk.splitlist(chosen):
            if self._attach_macro_file2(Path(raw)):
                added += 1
        if added:
            self._refresh_macro_list2()

    def _add_macro_folder2(self) -> None:
        chosen = filedialog.askdirectory(
            title="Pilih folder berisi file makro Script 2 (.json)")
        if not chosen:
            return
        folder = Path(chosen)
        cands = sorted(folder.glob("*.json"),
                       key=lambda x: x.name.lower())
        names = [c.name for c in cands]

        def is_ref(ref: str, name: str) -> bool:
            return (ref == name or ref + ".json" == name
                    or (name.endswith(".json") and ref == name[:-5]))

        added = 0
        for p in cands:
            refs = self._script_includes(p)
            hits = sorted(r for r in refs
                          if any(is_ref(r, n) for n in names
                                 if n != p.name))
            if hits:
                self._log(f"[Script 2] File makro dilewati: "
                          f"{p.name} adalah file gabungan "
                          "(@include) — bagian-bagiannya yang "
                          "dimasukkan agar tidak jalan dua kali.")
                continue
            if self._attach_macro_file2(p):
                added += 1
        if added:
            self._refresh_macro_list2()

    def _remove_macro_files2(self) -> None:
        idxs = sorted(self.lst_macro2.curselection(), reverse=True)
        for i in idxs:
            removed = self.macro_files2.pop(i)
            self._log(f"[Script 2] File makro dilepas: "
                      f"{Path(removed).name}")
        if idxs:
            self._refresh_macro_list2()

    def _clear_macro_files2(self) -> None:
        if self.macro_files2:
            self.macro_files2 = []
            self._refresh_macro_list2()
            self._log("[Script 2] Semua file makro dilepas.")

    def _refresh_data_list2(self) -> None:
        import data_files as df

        self.lst_data2.delete(0, "end")
        for path in self.data_files2:
            p = Path(path)
            try:
                n = df.count_entries(p)
                label = f"{p.name} — {n} baris"
            except Exception as exc:
                label = f"{p.name} — (gagal dibaca: {exc})"
            self.lst_data2.insert("end", label)

    def _attach_data_file2(self, p: Path) -> bool:
        import data_files as df

        if p.suffix.lower() != ".txt":
            self._log(f"[Script 2] File data ditolak (di sini "
                      f"hanya .txt): {p.name}")
            return False
        if str(p) in self.data_files2:
            return False
        try:
            n = df.count_entries(p)
        except Exception as exc:
            self._log(f"[Script 2] File data ditolak (tidak "
                      f"terbaca): {exc}")
            return False
        self.data_files2.append(str(p))
        self._log(f"[Script 2] File data dilampirkan: {p.name} "
                  f"({n} baris).")
        return True

    def _add_data_files2(self) -> None:
        chosen = filedialog.askopenfilenames(
            title="Pilih file data Script 2 (.txt)",
            filetypes=[("File teks", "*.txt")])
        added = 0
        for raw in self.tk.splitlist(chosen):
            if self._attach_data_file2(Path(raw)):
                added += 1
        if added:
            self._refresh_data_list2()

    def _remove_data_files2(self) -> None:
        idxs = sorted(self.lst_data2.curselection(), reverse=True)
        for i in idxs:
            removed = self.data_files2.pop(i)
            self._log(f"[Script 2] File data dilepas: "
                      f"{Path(removed).name}")
        if idxs:
            self._refresh_data_list2()

    def _clear_data_files2(self) -> None:
        if self.data_files2:
            self.data_files2 = []
            self._refresh_data_list2()
            self._log("[Script 2] Semua file data dilepas.")

    # ------------------------------------------------- jalan Script 2
    def _collect2(self) -> dict:
        return {
            "proxy_mode": "pool",
            "concurrent_profiles": self._int_of(self.f_concurrent2)
                                   or 1,
            "target_profiles": self._int_of(self.f_target2) or 1,
            "macro_loops": self._int_of(self.f_loops2) or 1,
            "headless": bool(self.headless_mode2.get()),
            "grid_layout": bool(self.grid_layout2.get()),
            "pixelscan_check": bool(self.pixelscan_check2.get()),
            "human_random": bool(self.human_random2.get()),
            "mute_audio": bool(self.mute_audio2.get()),
            "warm_during_run": bool(self.warm_during_run2.get()),
            "persona_os": label_value(_OS_LABELS,
                                      self.persona_os2.get()),
            "persona_device": label_value(_DEVICE_LABELS,
                                          self.persona_device2.get()),
            "persona_res": label_value(_RES_LABELS,
                                       self.persona_res2.get()),
            "persona_lang": label_value(_LANG_LABELS,
                                        self.persona_lang2.get()),
            "macro_files": list(self.macro_files2),
            "data_files": list(self.data_files2),
            "use_saved_profile": bool(self.use_saved_profile2.get()),
            "save_profile": bool(self.save_profile2.get()),
            "profiles_dir": self.f_profiles_dir.var.get().strip(),
        }

    def _start_run2(self) -> None:
        if not self.script2_enabled.get():
            self._log("[Script 2] DITOLAK: fitur Script 2 belum "
                      "diaktifkan — centang 'Aktifkan Script 2' "
                      "di tab Script 2.")
            return
        if getattr(self, "_run2_active", False):
            self._log("[Script 2] Run Script 2 sedang berjalan.")
            return
        files = [Path(p) for p in self.macro_files2]
        if not files:
            self._log("[Script 2] DITOLAK: Slot Script 2 kosong \u2014 "
                      "masukkan file macro + data pusaka Ron ke "
                      "folder pusaka2/ (lihat pusaka2/README.txt).")
            messagebox.showwarning(
                "Slot Script 2 kosong",
                "Slot Script 2 kosong \u2014 masukkan file macro + "
                "data pusaka Ron ke folder pusaka2/ (lihat "
                "pusaka2/README.txt).")
            return
        hilang2 = [p for p in files if not p.exists()]
        if hilang2:
            self._log("[Script 2] DITOLAK: file makro tidak "
                      "ditemukan: "
                      + ", ".join(p.name for p in hilang2) + ".")
            return
        if self._ukuran_pool() <= 0:
            self._log("[Script 2] DITOLAK: pool proxy merah "
                      "kosong — jalankan Script 1 dulu sampai ada "
                      "proxy merah yang ditampung.")
            return
        missing = self._missing_run_modules()
        if missing:
            self._log_missing_modules(missing)
            return
        cfg = self._collect2()
        try:
            self._save_config(self._collect())
        except Exception:
            pass
        self._run2_stop = threading.Event()
        self._set_run2_state(True)
        threading.Thread(target=self._run_all2, args=(cfg,),
                         daemon=True).start()

    def _stop_run2(self) -> None:
        ev = getattr(self, "_run2_stop", None)
        if ev is not None and not ev.is_set():
            ev.set()
            catat_audit("run2_stop_requested")
            self._log("[Script 2] Perintah berhenti dikirim...")
            st = getattr(self, "_run2_stats", None)
            if st is not None:
                _tulis_status_run(
                    st, "dihentikan (menunggu worker berhenti)")

    def _run_all2(self, cfg) -> None:
        punya_sesi = getattr(self, "_sesi_log_path", None) is None
        if punya_sesi:
            self._mulai_sesi_log("script2")
        try:
            import uiv_runner as ur
            files = [Path(p) for p in cfg.get("macro_files", [])]
            parts = []
            for p in files:
                try:
                    parts.append(ur.load_script(p.parent, p.name))
                except Exception as exc:
                    self._log_threadsafe(
                        f"[Script 2] RUN GAGAL: makro {p.name} "
                        f"tidak terbaca: {exc}")
                    return
            combined = "\n".join(parts)
            sources: dict = {}
            seen_dirs = set()
            for p in files:
                if p.parent not in seen_dirs:
                    seen_dirs.add(p.parent)
                    sources.update(ur.build_data_sources(p.parent))
            sources.update(ur.build_data_sources(
                None, cfg.get("data_files", [])))
            n = int(cfg.get("concurrent_profiles") or 1)
            target = int(cfg.get("target_profiles") or n)
            catat_audit("run2_start", concurrent=n, target=target,
                        pool=self._ukuran_pool())
            names = " + ".join(p.name for p in files)
            self._log_threadsafe(
                f"[Script 2] Menjalankan: {n} browser sekaligus, "
                f"target {target} proxy merah dari pool, makro "
                f"[{names}] x{cfg.get('macro_loops', 1)} putaran "
                "per browser. Tanpa ambil proxy baru — kuota "
                "tidak berkurang.")
            if cfg.get("grid_layout") and sys.platform != "win32":
                self._log_threadsafe(
                    "[Script 2] Grid layout Windows-only — nonaktif "
                    "di Linux (jendela 1000x500 bertumpuk).")
            run_id = "run-" + datetime.now().strftime("%Y%m%d-%H%M%S")
            state = {"lock": threading.Lock(), "in_use": set(),
                     "loops_ok": 0, "loops_total": 0, "done": 0,
                     "attempts": 0, "rej_proxy": 0, "rej_pixel": 0,
                     "rej_browser": 0, "rej_anticaptcha": 0,
                     "n_profiles": target,
                     "concurrent": n, "target": target, "diambil": 0,
                     "tuntas_count": 0, "active": 0,
                     "loops_per": int(cfg.get("macro_loops") or 1),
                     "run_id": run_id, "run_kind": "script2",
                     "status": "berjalan", "exit_ips": [],
                     "browser_pids": set(), "captcha_ips": set()}
            self._run2_stats = state
            self._update_stats2_label()
            workers = [
                threading.Thread(target=self._run_worker2,
                                 args=(cfg, slot, n, combined,
                                       sources, state),
                                 daemon=True)
                for slot in range(1, n + 1)
            ]
            for w in workers:
                w.start()
            self._gabung_workers(workers, state, "script2",
                                 getattr(self, "_run2_stop", None))
            dihentikan2 = bool(
                getattr(self, "_run2_stop", None) is not None
                and self._run2_stop.is_set())
            tuntas2 = int(state.get("tuntas_count", 0))
            diproses2 = int(state.get("done", 0))
            if dihentikan2:
                status_akhir2 = "dihentikan"
            elif diproses2 > 0 and tuntas2 >= diproses2:
                status_akhir2 = "selesai"
            else:
                status_akhir2 = "tidak tuntas"
            catat_audit(
                "run2_finish",
                status=status_akhir2,
                tuntas=tuntas2,
                diproses=diproses2,
                attempts=int(state.get("attempts", 0)),
                rej_anticaptcha=int(state.get("rej_anticaptcha", 0)))
            if status_akhir2 == "dihentikan":
                self._log_threadsafe(
                    f"[Script 2] RUN DIHENTIKAN — {tuntas2} tuntas dari "
                    f"{diproses2} proxy merah yang diproses; "
                    f"sisa pool {self._ukuran_pool()} proxy.")
            elif status_akhir2 == "selesai":
                self._log_threadsafe(
                    f"[Script 2] RUN SELESAI — "
                    f"{tuntas2} tuntas dari "
                    f"{diproses2} proxy merah yang diproses; "
                    f"sisa pool {self._ukuran_pool()} proxy.")
            else:
                self._log_threadsafe(
                    f"[Script 2] RUN BERAKHIR TIDAK TUNTAS — {tuntas2} "
                    f"tuntas dari {diproses2} proxy merah yang "
                    f"diproses; sisa pool {self._ukuran_pool()} proxy. "
                    "Status ini BUKAN 'selesai'.")
            self._log_threadsafe("[Script 2] Statistik akhir — "
                                 + self._stats_text(state))
            self._rekam_akhir_run(state, cfg, status_akhir2)
            gagal_total = int(state.get("done", 0)) > 0 and int(
                state.get("tuntas_count", 0)) == 0
            try:
                self.after(0, lambda: self._notifikasi_selesai(
                    gagal_total))
            except Exception:
                pass
            try:
                self.after(0, self._refresh_pool_list)
            except Exception:
                pass
        except Exception as exc:
            self._log_threadsafe(f"[Script 2] RUN GAGAL: {exc}")
        finally:
            self._set_run2_state(False)
            if punya_sesi:
                self._akhiri_sesi_log()

    def _run_worker2(self, cfg, slot, total, combined, sources,
                     state) -> None:
        """Build .32: worker Script 2. Tiap slot memproses proxy
        merah dari pool SATU PER SATU sampai target tercapai
        atau pool habis. Proxy yang diproses TIDAK ditampung
        ulang: tuntas -> selesai; gagal -> dibuang permanen.
        Di dalam satu proxy berlaku putaran persona yang sama
        dengan Script 1 (maks 10 persona per IP, aturan mobile
        3x -> desktop) — hanya sumber proxynya dari pool."""
        import uiv_runner as ur
        # Build .34: import ini HILANG di .32 — worker Script 2
        # mati NameError pada proxy pertamanya (thread berhenti
        # diam-diam padahal entri pool sudah terambil). Worker
        # Script 1 mengimpornya di badannya sendiri, jadi hanya
        # Script 2 yang lumpuh.
        from watchdog import fetch_exit_ip_patient

        tag = f"[S2-P{slot}] "

        def log(msg: str) -> None:
            self._log_threadsafe(tag + msg)

        def sink(msg: str) -> None:
            self._log_threadsafe(
                msg if msg.startswith("[S2-") else tag + msg)

        stop_ev = getattr(self, "_run2_stop", None)

        def stopped() -> bool:
            return stop_ev is not None and stop_ev.is_set()

        loops_wanted = int(cfg.get("macro_loops") or 1)
        with state["lock"]:
            state["active"] = state.get("active", 0) + 1
        try:
            while True:
                if stopped():
                    log("dihentikan pengguna.")
                    break
                with state["lock"]:
                    if state["diambil"] >= state["target"]:
                        break
                    state["diambil"] += 1
                    idx = state["diambil"]
                entri = self._ambil_dari_pool()
                if entri is None:
                    log("pool proxy merah habis — slot berhenti.")
                    break
                proxy_url = entri.get("url")
                meta = entri.get("meta") or {}
                ip_tersimpan = entri.get("exit_ip") or ""
                log(f"proxy merah {idx}/{state['target']} "
                    f"({label_pool_merah(entri)}) — diproses "
                    "dengan Script 2.")
                ok_t = fail_t = 0
                pids_slot: set = set()
                tuntas = False
                held = set()
                lk_folder = None
                gagal_mobile = 0
                _profil_mulai = time.monotonic()
                _beralih_diumumkan = False
                try:
                    ip = fetch_exit_ip_patient(proxy_url)
                    if not ip:
                        self._bump(state, "rej_proxy")
                        log("proxy sudah mati — dibuang permanen "
                            "(tidak ditampung ulang).")
                        continue
                    if ip_tersimpan and ip != ip_tersimpan:
                        log(f"exit IP berubah {ip_tersimpan} -> "
                            f"{ip} (sesi residensial berputar) — "
                            "lanjut dengan IP sekarang.")
                    log(f"proxy siap, exit IP {ip}.")
                    kode = str(meta.get("country_code") or "US")

                    def undi_persona():
                        nonlocal _beralih_diumumkan
                        p = persona_efektif(cfg, slot, kode,
                                            gagal_mobile)
                        if (gagal_mobile >= 3
                                and not _beralih_diumumkan):
                            _beralih_diumumkan = True
                            log("persona mobile ditolak 3x — "
                                "undian persona beralih ke "
                                "desktop untuk sisa proxy ini.")
                        return p

                    persona = undi_persona()
                    with state["lock"]:
                        _snap = set(state["in_use"])
                    folder = None
                    for _pilih in range(5):
                        _f, _p = self._pick_warm_folder(
                            cfg, meta, ip, state, persona=persona,
                            slot=slot, kind="run", total=total)
                        if self._kunci_folder(_f, log) != "sibuk":
                            folder, persona = _f, _p
                            lk_folder = _f
                            break
                        log("folder profile baru saja dikunci "
                            "proses lain — memilih folder lain "
                            "dengan proxy yang sama.")
                    with state["lock"]:
                        held = set(state["in_use"]) - _snap
                    if folder is None:
                        log("tidak ada folder bebas setelah 5x "
                            "memilih — proxy ini dilewati dan "
                            "dibuang.")
                        continue
                    # Anti-captcha ALWAYS-ON (Tahap 2C §7a):
                    # gate SEBELUM exit IP dipakai (slot Script 2).
                    keputusan, _gate = _gate_ip(
                        folder.name, ip, "script2", log, stop_ev)
                    if keputusan == "ditolak":
                        self._bump(state, "rej_anticaptcha")
                        log(f"IP {ip} DITOLAK gate anti-captcha — "
                            "proxy merah ini dibuang (tidak dipakai): "
                            f"{_gate.get('reason', '')}")
                        continue
                    if keputusan == "dibatalkan":
                        log("Menunggu pacing dibatalkan pengguna — "
                            "slot ini berhenti.")
                        break
                    with state["lock"]:
                        state.setdefault("exit_ips", []).append(
                            (folder.name, ip,
                             (meta or {}).get("id")))
                    persona_gagal = 0
                    ip_gugur = False
                    while (persona_gagal < MAKS_PERSONA_PER_IP
                           and not tuntas):
                        if stopped():
                            break
                        # v8: anggaran waktu per profile (2 jam).
                        if time.monotonic() - _profil_mulai > 7200:
                            log("anggaran waktu profile (2 jam) "
                                "habis — slot ini ditutup.")
                            break
                        self._bump(state, "attempts")
                        log(f"persona {persona_gagal + 1}/"
                            f"{MAKS_PERSONA_PER_IP} pada proxy "
                            f"merah ini: OS={persona['os']}, "
                            f"resolusi={persona['res_label']}, "
                            f"bahasa={persona['locale']} "
                            f"(negara proxy {kode}).")
                        # Grid layout Windows-only (§9a).
                        use_grid = bool(cfg.get("grid_layout", True)) \
                            and not cfg.get("headless", False) \
                            and sys.platform == "win32"
                        pids_sebelum = _daftar_pid_browser(folder)
                        try:
                            res = ur.run_flow(
                                combined=combined, sources=sources,
                                proxy_url=proxy_url, exit_ip=ip,
                                loops=loops_wanted,
                                headless=bool(cfg.get("headless",
                                                      False)),
                                profile_dir=folder, log_sink=sink,
                                stop_event=stop_ev,
                                locale=persona["locale"],
                                persona=persona,
                                grid_slot=slot if use_grid else None,
                                grid_total=total, tag=f"S2-P{slot}",
                                human=bool(cfg.get("human_random",
                                                   True)),
                                mute_audio=bool(cfg.get("mute_audio",
                                                        True)),
                                warm_between=bool(
                                    cfg.get("warm_during_run", False)),
                                pixelscan=("strict"
                                           if cfg.get(
                                               "pixelscan_check", True)
                                           else "off"))
                        except Exception as exc:
                            pids_slot.update(_lacak_browser_baru(
                                state, pids_sebelum, folder))
                            self._bump(state, "rej_browser")
                            persona_gagal += 1
                            log(f"browser tidak terbuka: {exc} — "
                                "persona berikutnya, proxy sama.")
                            if persona_gagal < MAKS_PERSONA_PER_IP:
                                persona = undi_persona()
                            continue
                        pids_slot.update(_lacak_browser_baru(
                            state, pids_sebelum, folder))
                        if not isinstance(res, dict):
                            ok_l, fail_l = res
                            res = {"ok": ok_l, "fail": fail_l,
                                   "ended": "selesai"}
                        # Captcha dari runner (ended="captcha") ->
                        # probe YouTube (Ron 8 Des 2026): YT bisa
                        # dibuka -> IP dipertahankan (persona
                        # berikutnya di IP sama); YT tidak bisa
                        # dibuka -> rotation request + ganti IP.
                        # IP TIDAK di-FLAG di kedua cabang.
                        captcha_yt_ok = False
                        if res.get("ended") == "captcha":
                            self._bump(state, "rej_anticaptcha")
                            hasil_cap = _rekam_captcha(
                                folder.name, ip,
                                (meta or {}).get("id"),
                                ["ended=captcha (hasil runner)"],
                                log, proxy_url=proxy_url)
                            captcha_yt_ok = bool(
                                hasil_cap.get("yt_ok"))
                            if captcha_yt_ok:
                                with state["lock"]:
                                    state.setdefault(
                                        "captcha_yt_ok_ips",
                                        set()).add(ip)
                                log("CAPTCHA terdeteksi oleh runner "
                                    "tapi YouTube bisa dibuka — "
                                    "IP dipertahankan (tanpa "
                                    "FLAG); persona berikutnya di "
                                    "IP yang sama.")
                            else:
                                with state["lock"]:
                                    state.setdefault(
                                        "captcha_ips", set()).add(ip)
                                log("CAPTCHA terdeteksi oleh runner "
                                    "dan YT tidak bisa dibuka — "
                                    "rotation request dicatat "
                                    "(tanpa FLAG); ganti IP.")
                        try:
                            from profile_store import catat_verdict
                            if res.get("ended") == "pixelscan":
                                catat_verdict(
                                    cfg.get("profiles_dir", ""),
                                    folder, "merah")
                            elif res.get("pixelscan") == "hijau":
                                catat_verdict(
                                    cfg.get("profiles_dir", ""),
                                    folder, "hijau")
                        except Exception:
                            pass
                        ok_t += int(res.get("ok") or 0)
                        fail_t += int(res.get("fail") or 0)
                        kelas = klasifikasi_hasil_run(
                            res, dihentikan=bool(res.get("aborted"))
                            and stopped(), yt_ok=captcha_yt_ok)
                        if kelas == "berhenti":
                            break
                        if kelas == "tuntas":
                            if res.get("script_closed"):
                                log("script meminta menutup "
                                    "browser — dituruti; proxy ini "
                                    "dianggap tuntas.")
                            tuntas = True
                            break
                        if kelas == "ip_gagal":
                            self._bump(state, "rej_proxy")
                            log(f"run terputus "
                                f"({res.get('abort_reason')}) — "
                                "proxy mati di tengah sesi, dibuang "
                                "permanen.")
                            ip_gugur = True
                            break
                        persona_gagal += 1
                        _eff = res.get("persona_efektif") or persona
                        if _eff.get("mobile"):
                            gagal_mobile += 1
                        if res.get("ended") == "pixelscan":
                            self._bump(state, "rej_pixel")
                            log(f"persona ditolak gerbang "
                                f"Pixelscan ({res.get('pixelscan')}) "
                                f"— {persona_gagal}/"
                                f"{MAKS_PERSONA_PER_IP} di proxy "
                                "ini; coba persona berikutnya.")
                        elif res.get("ended") == "stuck":
                            self._bump(state, "rej_browser")
                            log(f"halaman stuck berulang "
                                f"({res.get('stuck_recoveries') or 0}x "
                                "pemulihan di tempat tidak menolong) "
                                f"— {persona_gagal}/"
                                f"{MAKS_PERSONA_PER_IP} di proxy "
                                "ini; coba persona berikutnya.")
                        else:
                            self._bump(state, "rej_browser")
                            log(f"browser tertutup tak terduga "
                                f"({res.get('browser_closed') or ''}) "
                                f"— {persona_gagal}/"
                                f"{MAKS_PERSONA_PER_IP} di proxy "
                                "ini; coba persona berikutnya.")
                        if persona_gagal < MAKS_PERSONA_PER_IP:
                            persona = undi_persona()
                    if not tuntas and not stopped():
                        log("proxy merah ini tidak tuntas di "
                            "Script 2 — dibuang permanen (tidak "
                            "ditampung ulang).")
                except Exception as exc:
                    # Build .34: kesalahan tak terduga pada SATU
                    # proxy tidak boleh membunuh thread worker
                    # diam-diam — catat dan lanjut ke proxy
                    # berikutnya dalam antrean slot ini.
                    log(f"kesalahan tak terduga saat memproses "
                        f"proxy ini: {exc} — slot lanjut ke "
                        "proxy berikutnya.")
                finally:
                    if held:
                        with state["lock"]:
                            state["in_use"] -= held
                    if lk_folder is not None:
                        self._lepas_folder(lk_folder)
                    with state["lock"]:
                        state["loops_ok"] += ok_t
                        state["loops_total"] += ok_t + fail_t
                        state["done"] += 1
                        if tuntas:
                            state["tuntas_count"] = (
                                state.get("tuntas_count", 0) + 1)
                    # B16: snapshot tiap proxy selesai + bunuh browser
                    # slot ini yang masih hidup (anti-zombie).
                    _tulis_status_run(state, "berjalan")
                    _bunuh_browser_tersisa(pids_slot, log)
                self._update_stats2_label()
        finally:
            with state["lock"]:
                state["active"] = max(0, state.get("active", 1) - 1)

    # ---------------------------------------------------- riwayat proxy
    def _on_tab_changed(self, event=None) -> None:
        try:
            sel = self._tabs.select()
            if sel == str(self.riwayat_frame):
                self._refresh_riwayat()
            elif sel == str(self.profil_frame):
                self._refresh_profil()
            elif sel == str(self.audit_frame):
                self._refresh_audit()
            elif sel == str(self.script2_frame):
                self._refresh_pool_list()
            elif sel == str(getattr(self, "anticaptcha_frame", None)):
                self._refresh_anticaptcha_tab()
        except Exception:
            pass

    # ------------------------------------------------ Script 4 (.37)
    # Status Script 4 (Ron 8 Des 13:02): tampilan status saja,
    # bukan pengaturan. Diperbarui dari baris log worker.
    def _s4_status_awal(self) -> None:
        """Status awal sebelum run: dari links-script4.txt."""
        try:
            import uiv_script4
            lst = uiv_script4.links_file_status()
            cst = uiv_script4.chain_sites_status()
            if lst["n_links"]:
                self._s4st.update(
                    aktif=None,
                    alasan=(f"{lst['n_links']} link terbaca, "
                            f"pool {cst['n_sites']} situs — "
                            "status AKTIF muncul saat bot jalan"))
            else:
                self._s4st.update(
                    aktif=False,
                    alasan=(f"links-script4.txt {lst['error']} "
                            f"di {lst['path']} — isi link "
                            "Adsterra di tab File Data Makro"))
        except Exception as exc:  # noqa: BLE001
            self._s4st.update(aktif=False,
                              alasan=f"cek awal gagal: {exc}")
        self._s4_status_refresh()

    def _s4_status_tick(self) -> None:
        self._s4_status_refresh()
        try:
            self.after(1000, self._s4_status_tick)
        except Exception:
            pass

    def _s4_status_refresh(self) -> None:
        st = getattr(self, "_s4st", None)
        if st is None:
            return
        if st["aktif"]:
            kepala, warna = "AKTIF", "#1e8449"
        elif st["aktif"] is False:
            kepala, warna = "TIDAK AKTIF", "#c0392b"
        else:
            kepala, warna = "BELUM JALAN", "#1a5276"
        teks = f"Script 4: {kepala} — {st['alasan']}"
        if st["kunjungan"]:
            teks += f"\nKunjungan terakhir: {st['kunjungan']}"
        teks += (f"\nHari ini: {st['impresi']} impresi, "
                 f"{st['klik']} klik CTA.")
        try:
            self.s4_status_var.set(teks)
            self.s4_status_label.configure(foreground=warna)
        except Exception:
            pass

    def _s4_status_from_log(self, msg: str) -> None:
        """Perbarui status Script 4 dari satu baris log worker."""
        st = getattr(self, "_s4st", None)
        if st is None:
            return
        berubah = False
        if "tab AKTIF" in msg:
            st["aktif"] = True
            st["alasan"] = ("tab berjalan di samping tab "
                            "YouTube")
            berubah = True
        elif "TIDAK AKTIF:" in msg and "[s4" in msg:
            st["aktif"] = False
            st["alasan"] = msg.split("TIDAK AKTIF:", 1)[1] \
                .strip()
            berubah = True
        if ("Script 4: hop" in msg
                or "mendarat di target via" in msg):
            jam = time.strftime("%H:%M:%S")
            host = ""
            m = re.search(r"https?://([^/\s]+)", msg)
            if m:
                host = m.group(1)
            jenis = ("mendarat" if "mendarat" in msg else "hop")
            st["kunjungan"] = f"{jam} {jenis} di {host}"
            berubah = True
        if berubah:
            # Hanya dict yang diubah dari thread pekerja;
            # tampilan disegarkan _s4_status_tick (thread utama).
            pass

    def _unduh_log(self) -> None:
        """Tombol Unduh Log (Ron 8 Des 13:04): satu zip
        diagnosis ke folder Log-Unduhan, lalu folder dibuka."""
        try:
            import log_bundle
            zpath = log_bundle.buat_zip_log()
        except Exception as exc:  # noqa: BLE001
            self._log(f"Unduh Log gagal: {exc}")
            return
        self._log(f"Log tersimpan: {zpath} — kirim file ini "
                  "ke UI Vision.")
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(zpath.parent))  # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(zpath.parent)])
            else:
                subprocess.Popen(["xdg-open", str(zpath.parent)])
        except Exception:
            pass
    # Koreksi Ron 7 Des 23:40: Script 4 makro biasa seperti
    # 1.agre/2.yt/3.click — TIDAK ada pengaturan khusus di UI
    # (tanpa spinbox kunjungan, tanpa saklar H8, tanpa tombol
    # Tes, tanpa blok status). Yang tersisa di sini hanya
    # penghitungan internal penanda kunjungan 4.refer ke
    # counter harian (untuk log + cap harian A11); impresi
    # terlihat di baris Log seperti script lain.
    def _s4_hitung_log(self, buf, log_id: str, log) -> None:
        """Hitung penanda Script 4 dari buffer log ke counter
        harian (idempotent per log_id — aman dipanggil berulang
        atas buffer yang sama yang sedang tumbuh)."""
        if not buf:
            return
        try:
            import uiv_script4
            hasil = uiv_script4.update_volume_count(
                "\n".join(buf), log_id=log_id)
            delta = hasil.get("_delta") or {}
            d_imp = int(delta.get("impressions") or 0)
            d_klik = int(delta.get("clicks") or 0)
            if d_imp or d_klik:
                log(f"Script 4: +{d_imp} impresi, +{d_klik} klik "
                    f"terhitung (total hari ini: "
                    f"{hasil.get('total_impressions', 0)} impresi, "
                    f"{hasil.get('total_clicks', 0)} klik).")
            st = getattr(self, "_s4st", None)
            if st is not None:
                st["impresi"] = int(
                    hasil.get("total_impressions") or 0)
                st["klik"] = int(hasil.get("total_clicks") or 0)
        except Exception as exc:
            log(f"Script 4: penghitungan impresi gagal: {exc}")

    def _refresh_riwayat(self) -> None:
        """Isi tab Riwayat Proxy dari proxy_usage.json (build .23):
        grafik batang 14 hari tercatat terakhir + rincian teks per
        hari (run / pemanasan / tes) + total keseluruhan."""
        data = baca_riwayat_proxy()
        lines = []
        total_all = 0
        for day in sorted(data.keys(), reverse=True)[:30]:
            d = data[day] or {}
            t = int(d.get("total", 0) or 0)
            total_all += t
            lines.append(
                f"{day} — total {t} proxy "
                f"(run {int(d.get('run', 0) or 0)}, "
                f"pemanasan {int(d.get('warm', 0) or 0)}, "
                f"tes {int(d.get('tes', 0) or 0)})")
        if not lines:
            lines.append(
                "Belum ada catatan. Riwayat mulai terekam otomatis "
                "sejak build .23 — setiap proxy yang berhasil "
                "diambil (run, pemanasan, tes) tercatat per hari "
                "di proxy_usage.json.")
        lines.append("")
        lines.append(f"Total semua hari: {total_all} proxy")
        try:
            self.riwayat_text.configure(state="normal")
            self.riwayat_text.delete("1.0", "end")
            self.riwayat_text.insert("1.0", "\n".join(lines))
            self.riwayat_text.configure(state="disabled")
        except Exception:
            pass
        try:
            cv = self.riwayat_canvas
            cv.delete("all")
            days = sorted(data.keys())[-14:]
            if not days:
                cv.create_text(
                    10, 10, anchor="nw",
                    text="Grafik muncul setelah ada catatan "
                         "pemakaian.")
                return
            width = max(cv.winfo_width(), 600)
            height = 190
            base = height - 28
            maks = max(int((data[d] or {}).get("total", 0) or 0)
                       for d in days) or 1
            bw = min(64, max(18, (width - 50) // max(len(days), 1)))
            x = 30
            cv.create_text(
                6, 6, anchor="nw",
                text="Proxy terpakai per hari (14 hari tercatat "
                     "terakhir)", font=("", 9, "bold"))
            for d in days:
                v = int((data[d] or {}).get("total", 0) or 0)
                h = int((base - 24) * v / maks)
                cv.create_rectangle(x, base - h, x + bw - 8, base,
                                    fill="#4a7fbc", outline="")
                cv.create_text(x + (bw - 8) / 2, base - h - 8,
                               text=str(v), font=("", 8, "bold"))
                cv.create_text(x + (bw - 8) / 2, base + 10,
                               text=f"{d[8:10]}/{d[5:7]}",
                               font=("", 7))
                x += bw
        except Exception:
            pass

    # ------------------------------------------- kelola profile (build .27)
    def _refresh_profil(self) -> None:
        """Muat daftar profile (thread: hitung ukuran bisa lama)."""
        _pdir_raw = Path(self.f_profiles_dir.var.get().strip())
        pdir = str(_pdir_raw if _pdir_raw.is_absolute()
                   else app_dir() / _pdir_raw)

        def kerja():
            try:
                from profile_store import daftar_profile
                rows = daftar_profile(Path(pdir))
            except Exception:
                rows = []
            try:
                self.after(0, lambda: self._profil_isi(rows))
            except Exception:
                pass

        threading.Thread(target=kerja, daemon=True).start()

    def _profil_isi(self, rows) -> None:
        tree = self.profil_tree
        for iid in tree.get_children():
            tree.delete(iid)
        self._profil_rows = {}
        for i, r in enumerate(rows):
            iid = f"p{i}"
            self._profil_rows[iid] = r
            ukuran = (f"{r['ukuran'] / 1048576:.1f} MB" if r["ada"]
                      else "(folder hilang)")
            vpixel = r.get("pixelscan_terakhir", "")
            tpixel = (r.get("pixelscan_waktu", "") or "")[:10]
            teks_pixel = (f"{vpixel} ({tpixel})" if vpixel
                          else "\u2014")
            tree.insert("", "end", iid=iid, values=(
                r["folder"].name, r["kunci"] or "\u2014",
                r.get("alias") or "\u2014", ukuran,
                r["uses"] or "\u2014",
                (r["last_used_at"] or "\u2014").replace("T", " "),
                "Terkunci" if r["fingerprint"] else "Belum",
                teks_pixel,
                "Terdaftar" if r["terdaftar"] else "Yatim"))

    def _hapus_profil_terpilih(self) -> None:
        sel = self.profil_tree.selection()
        if not sel:
            self._log("Kelola Profile: pilih dulu profile yang "
                      "mau dihapus.")
            return
        r = self._profil_rows.get(sel[0])
        if not r:
            return
        folder = r["folder"]
        mb = r["ukuran"] / 1048576
        if not messagebox.askyesno(
                "Hapus profile",
                f"Hapus permanen folder profile\n{folder}\n"
                f"({mb:.1f} MB)?\n\nCookie & data situs di "
                "dalamnya ikut hilang. Tidak bisa dibatalkan."):
            return
        from profile_store import hapus_profile
        hasil = hapus_profile(
            self._profiles_dir_path(), folder,
            r["kunci"])
        if hasil == "ok":
            self._log(f"Kelola Profile: {folder.name} dihapus "
                      f"({mb:.1f} MB dibebaskan).")
            catat_audit("profile_deleted", folder=folder.name)
        elif hasil == "terkunci":
            self._log("Kelola Profile: folder sedang terkunci "
                      "proses yang masih hidup \u2014 hapus "
                      "dibatalkan.")
            messagebox.showwarning(
                "Hapus profile",
                "Folder sedang dipakai proses yang masih hidup "
                "\u2014 hapus dibatalkan.")
        else:
            self._log("Kelola Profile: penghapusan gagal.")
        self._refresh_profil()

    # --------------------------------- nama samaran + pulihkan (.34)
    def _profil_terpilih(self):
        sel = self.profil_tree.selection()
        if not sel:
            self._log("Kelola Profile: pilih dulu profilenya.")
            return None
        return self._profil_rows.get(sel[0])

    def _beri_nama_samaran(self) -> None:
        """Build .34: beri nama samaran (tanda khusus) pada
        profile terpilih. Folder yatim yang diberi nama samaran
        DIDAFTARKAN ke indeks — profile lama hidup lagi."""
        r = self._profil_terpilih()
        if not r:
            return
        nama = simpledialog.askstring(
            "Nama Samaran",
            f"Nama samaran untuk profile {r['folder'].name}\n"
            "(tanda khusus — hanya profile bernama samaran yang "
            "dipulihkan tombol Pulihkan):",
            initialvalue=r.get("alias", "") or "")
        if nama is None:
            return
        from profile_store import set_alias
        hasil = set_alias(
            self._profiles_dir_path(),
            r["folder"], r["kunci"], nama)
        if hasil == "ok":
            pesan = (f"Kelola Profile: {r['folder'].name} diberi "
                     f"nama samaran '{nama.strip()}'.")
            if not r["terdaftar"]:
                pesan += (" Folder yatim ini sekarang TERDAFTAR "
                          "di indeks — bisa dipakai bot lagi.")
            self._log(pesan)
            catat_audit("profile_alias_set",
                        folder=r["folder"].name)
        else:
            self._log("Kelola Profile: pemberian nama samaran "
                      "gagal.")
        self._refresh_profil()

    def _hapus_nama_samaran(self) -> None:
        r = self._profil_terpilih()
        if not r:
            return
        from profile_store import set_alias
        set_alias(self._profiles_dir_path(),
                  r["folder"], r["kunci"], "")
        self._log(f"Kelola Profile: nama samaran "
                  f"{r['folder'].name} dihapus.")
        catat_audit("profile_alias_cleared",
                    folder=r["folder"].name)
        self._refresh_profil()

    def _pulihkan_beralias(self) -> None:
        """Build .34 (pilihan pengguna: pulihkan RINGAN): untuk
        SEMUA profile bernama samaran — bersihkan verdict
        Pixelscan terakhir, kunci fingerprint, dan kunci folder
        basi. Cookie & data browser TIDAK diubah. Profile yang
        sedang terkunci proses hidup dilewati."""
        from profile_store import daftar_beralias, pulihkan_ringan
        pdir = self._profiles_dir_path()
        rows = daftar_beralias(pdir)
        if not rows:
            self._log("Kelola Profile: belum ada profile bernama "
                      "samaran — beri nama samaran dulu pada "
                      "profile yang mau dipulihkan.")
            return
        daftar = "\n".join(f"- {r['alias']} ({r['folder'].name})"
                           for r in rows)
        if not messagebox.askyesno(
                "Pulihkan profile bernama samaran",
                f"Pulihkan {len(rows)} profile bernama samaran?\n\n"
                f"{daftar}\n\nYang dibersihkan per profile: "
                "verdict Pixelscan terakhir, kunci fingerprint "
                "(fingerprint baru digulung pada pemakaian "
                "berikutnya), dan kunci folder basi. Cookie & "
                "data browser TIDAK diubah."):
            return
        ok = terkunci = gagal = 0
        for r in rows:
            h = pulihkan_ringan(pdir, r["folder"], r["kunci"])
            if h["hasil"] == "ok":
                ok += 1
                bersih = [x for x, y in (
                    ("fingerprint", h["fp_dihapus"]),
                    ("kunci basi", h["kunci_basi_dibersihkan"]),
                    ("verdict", h["verdict_dibersihkan"])) if y]
                self._log(
                    f"Kelola Profile: {r['alias']} "
                    f"({r['folder'].name}) dipulihkan — "
                    + ("dibersihkan: " + ", ".join(bersih) + "."
                       if bersih else
                       "sudah bersih, tidak ada yang perlu "
                       "dibersihkan."))
            elif h["hasil"] == "terkunci":
                terkunci += 1
                self._log(
                    f"Kelola Profile: {r['alias']} "
                    f"({r['folder'].name}) DILEWATI — folder "
                    "sedang terkunci proses yang masih hidup.")
            else:
                gagal += 1
                self._log(
                    f"Kelola Profile: {r['alias']} "
                    f"({r['folder'].name}) GAGAL dipulihkan.")
        catat_audit("profile_restored", ok=ok,
                    terkunci=terkunci, gagal=gagal)
        self._log(f"Kelola Profile: pemulihan selesai — {ok} "
                  f"dipulihkan, {terkunci} terkunci, {gagal} "
                  "gagal.")
        self._refresh_profil()

    # ------------------------------------------------------- audit (build .27)
    def _refresh_audit(self) -> None:
        """Isi tab Audit dari audit_log.jsonl (200 event terakhir)."""
        lines: list[str] = []
        path = _audit_file()
        if path.exists():
            try:
                raw = path.read_text(
                    encoding="utf-8").splitlines()[-200:]
            except Exception:
                raw = []
            for ln in raw:
                try:
                    rec = json.loads(ln)
                except Exception:
                    continue
                sisa = "  ".join(
                    f"{k}={v}" for k, v in rec.items()
                    if k not in ("ts", "event"))
                lines.append(
                    f"{rec.get('ts', '?')}  {rec.get('event', '?')}"
                    f"  {sisa}".rstrip())
        teks = ("\n".join(lines) if lines else
                "(belum ada catatan audit \u2014 audit_log.jsonl "
                "mulai terisi sejak build .25)")
        self.audit_text.configure(state="normal")
        self.audit_text.delete("1.0", "end")
        self.audit_text.insert("1.0", teks)
        self.audit_text.configure(state="disabled")

    # --------------------------------------- Anti-Captcha (Tahap 2C §8)
    def _refresh_anticaptcha_tab(self) -> None:
        """Isi tab Anti-Captcha dari anticaptcha.get_status()."""
        try:
            import anticaptcha
        except Exception:
            return
        try:
            st = anticaptcha.get_status()
            flags = st.get("flagged_ips", []) or []
            pending = st.get("pending_rotation_requests", []) or []
            self.ac_status_var.set(
                "ALWAYS-ON — " + " | ".join(st.get("rules", [])[:3])
                + f" | IP ter-FLAG: {len(flags)}"
                + " | disposisi default IP baru ter-flag: "
                + f"{st.get('default_disposition', 'quarantine')}"
                + f" | rotation pending: {len(pending)}")
            for iid in self.ac_tree.get_children():
                self.ac_tree.delete(iid)
            for f in flags:
                self.ac_tree.insert("", "end", values=(
                    f.get("ip", "?"), f.get("city", "—") or "—",
                    (f.get("reason", "") or "")[:80],
                    str(f.get("detected_at", "") or "")[:10],
                    f.get("disposition", "?")))
            self.ac_rot_list.delete(0, "end")
            self._ac_rot_ids = []
            for r in st.get("rotation_requests", []) or []:
                self._ac_rot_ids.append(r.get("id", ""))
                self.ac_rot_list.insert(
                    "end",
                    f"{r.get('id', '?')} • {r.get('profile_id', '?')} • "
                    f"IP lama {r.get('old_ip', '?')} • "
                    f"{r.get('status', '?')} • {r.get('reason', '')[:60]}")
            # Pacing singkat untuk IP catatan FLAG lama (cooldown
            # captcha dihapus 8 Des 2026 — catatan tidak memblokir).
            ringkas = []
            for f in flags:
                ip = f.get("ip") or ""
                if not ip:
                    continue
                try:
                    info = anticaptcha.ip_status(ip)
                except Exception:
                    continue
                if info.get("status") in ("cooldown", "pacing"):
                    ringkas.append(f"{ip}: {info.get('detail', '')}")
            self.ac_pacing_var.set(
                "Pacing aktif: " + ("; ".join(ringkas)
                if ringkas else "tidak ada (catatan FLAG lama "
                "tidak memblokir — penentu probe YouTube)."))
        except Exception:
            pass

    def _ac_terapkan_disposisi(self) -> None:
        sel = self.ac_tree.selection()
        if not sel:
            self._log("Anti-Captcha: pilih dulu IP ter-FLAG di tabel.")
            return
        vals = self.ac_tree.item(sel[0], "values")
        ip = vals[0] if vals else ""
        disp = self.ac_disp_var.get().strip()
        try:
            import anticaptcha
            hasil = anticaptcha.set_disposition(
                ip, disp, by="UI (tab Anti-Captcha)")
        except Exception as exc:
            self._log(f"Anti-Captcha: ubah disposisi gagal: {exc}")
            return
        if hasil.get("ok"):
            self._log(f"Anti-Captcha: disposisi {ip} diubah "
                      f"{hasil.get('previous')} -> {disp} "
                      f"({hasil.get('label')}).")
            catat_audit("flag_disposition_changed", ip=ip,
                        disposition=disp)
        else:
            self._log(f"Anti-Captcha: ubah disposisi gagal: "
                      f"{hasil.get('error')}")
        self._refresh_anticaptcha_tab()

    def _ac_tandai_rotasi_selesai(self) -> None:
        sel = self.ac_rot_list.curselection()
        if not sel:
            self._log("Anti-Captcha: pilih dulu rotation request-nya.")
            return
        req_id = (self._ac_rot_ids[sel[0]]
                  if sel[0] < len(getattr(self, "_ac_rot_ids", []))
                  else "")
        if not req_id:
            return
        try:
            import anticaptcha
            hasil = anticaptcha.mark_rotation_done(req_id)
        except Exception as exc:
            self._log(f"Anti-Captcha: tandai selesai gagal: {exc}")
            return
        if hasil.get("ok"):
            self._log(f"Anti-Captcha: rotation request {req_id} "
                      "ditandai selesai.")
            catat_audit("rotation_request_done", req_id=req_id)
        else:
            self._log(f"Anti-Captcha: {hasil.get('error')}")
        self._refresh_anticaptcha_tab()

    def _profiles_dir_path(self) -> Path:
        """Folder simpan profile dari kolom UI; path relatif diartikan
        di bawah folder aplikasi (mis. 'profiles')."""
        raw = Path(self.f_profiles_dir.var.get().strip() or "profiles")
        return raw if raw.is_absolute() else app_dir() / raw

    def _sync_run_button(self) -> None:
        """Jalankan Bot nonaktif bila Slot Script 1 kosong (Tahap 2C
        §6c) — selain saat run sedang berjalan (diatur _set_run_state)."""
        try:
            kosong = not getattr(self, "macro_files", [])
            berjalan = bool(getattr(self, "_stats_ticking", False))
            self.btn_run.configure(
                state="disabled" if (kosong or berjalan) else "normal")
        except Exception:
            pass

    def _gabung_workers(self, workers, state, label="run",
                        stop_event=None,
                        deadline_s: float = 3 * 3600) -> bool:
        """Join semua worker dengan irisan 5 dtk (v8 berbatas).

        Progres dicatat tiap 30 dtk. Tenggat keras deadline_s:
        worker yang melewatinya diperlakukan seperti stop
        (tenggang 120 dtk lalu browser run dimatikan) — tidak
        lagi menunggu diam tanpa batas. Kembalikan True bila
        semua worker berhenti."""
        _mulai = time.monotonic()
        _log_terakhir = 0.0
        while True:
            hidup = [w for w in workers if w.is_alive()]
            if not hidup:
                return True
            for w in hidup:
                w.join(timeout=5)
            _berlalu = time.monotonic() - _mulai
            if _berlalu - _log_terakhir >= 30:
                _log_terakhir = _berlalu
                self._log_threadsafe(
                    f"[{label}] menunggu worker: {len(hidup)} "
                    f"hidup, berlalu {int(_berlalu)}s, tenggat "
                    f"{int(deadline_s)}s.")
            if stop_event is not None and stop_event.is_set():
                break
            if _berlalu >= deadline_s:
                self._log_threadsafe(
                    f"[{label}] tenggat gabung worker tercapai "
                    f"({int(deadline_s)}s) — menghentikan worker "
                    "yang menggantung.")
                break
        # Stop diminta tapi worker belum berhenti: tenggang 120 dtk.
        tenggat = time.monotonic() + 120
        while time.monotonic() < tenggat:
            hidup = [w for w in workers if w.is_alive()]
            if not hidup:
                return True
            for w in hidup:
                w.join(timeout=5)
        pids = set(state.get("browser_pids") or set())
        if pids:
            self._log_threadsafe(
                f"[{label}] Worker belum berhenti setelah 120 dtk — "
                "mematikan proses browser run ini yang masih hidup...")
            _bunuh_browser_tersisa(pids, self._log_threadsafe)
        for w in workers:
            w.join(timeout=30)
        hidup = [w for w in workers if w.is_alive()]
        if hidup:
            self._log_threadsafe(
                f"[{label}] PERINGATAN: {len(hidup)} worker masih hidup "
                "setelah kill (daemon — ikut mati saat aplikasi "
                "ditutup, tapi browser-nya sudah dimatikan).")
            return False
        return True

    def _rekam_akhir_run(self, state: dict, cfg: dict,
                         status_akhir: str) -> None:
        """Akhir run penuh (live): (a) pindai log sesi untuk captcha —
        IP terkait ditangani via probe YouTube (Ron 8 Des 2026:
        tanpa FLAG; rotasi hanya bila YT tidak bisa dibuka —
        di sini proxy URL per IP tidak tersedia, jadi IP yang
        belum ditangani selama run dicatat sebagai rotasi);
        (b) record_run_end per exit IP (pacing 5-15 mnt);
        (c) snapshot status akhir yang jujur (bukan 'selesai'
        palsu). Tidak pernah melempar."""
        try:
            import anticaptcha

            path = getattr(self, "_sesi_log_path", None)
            teks = ""
            if path is not None and Path(path).exists():
                teks = Path(path).read_text(encoding="utf-8",
                                            errors="replace")
            # Baris gate DITOLAK membawa alasan FLAG seed sebagai
            # kutipan (mengandung pola captcha) — itu BUKAN bukti
            # captcha di run ini, jadi disaring sebelum dipindai.
            baris = [ln for ln in teks.splitlines()
                     if "gate anti-captcha" not in ln.lower()
                     and "ditolak gate" not in ln.lower()]
            ketemu, bukti = anticaptcha.scan_log_for_captcha(
                "\n".join(baris))
            if ketemu:
                with state["lock"]:
                    # IP yang sudah ditangani selama run dilewati:
                    # captcha_ips (rotasi) + captcha_yt_ok_ips
                    # (dipertahankan karena YT bisa dibuka).
                    sudah = (set(state.get("captcha_ips", set()))
                             | set(state.get("captcha_yt_ok_ips",
                                             set())))
                    daftar = list(state.get("exit_ips", []))
                for profile_id, exit_ip, order in daftar:
                    if not exit_ip or exit_ip in sudah:
                        continue
                    _rekam_captcha(profile_id, exit_ip, order,
                                   bukti, self._log_threadsafe)
                    with state["lock"]:
                        state.setdefault("captcha_ips", set()).add(exit_ip)
                self._log_threadsafe(
                    "Anti-captcha: log run mengandung bukti captcha "
                    f"({'; '.join(bukti)}) — IP terkait dicatat "
                    "(tanpa FLAG; rotasi hanya bila YT tidak bisa "
                    "dibuka).")
        except Exception:
            pass
        try:
            import anticaptcha

            if cfg.get("proxy_mode") != "fixed":
                run_id = str(state.get("run_id", ""))
                for profile_id, exit_ip, _order in list(
                        state.get("exit_ips", [])):
                    if exit_ip:
                        anticaptcha.record_run_end(
                            profile_id, exit_ip, run_id)
        except Exception:
            pass
        try:
            _tulis_status_run(state, status_akhir)
        except Exception:
            pass

    # --------------------------------------------- uji persona (build .27)
    def _uji_persona(self, os_key: str) -> None:
        """Preset uji persona mobile SATU KLIK: 1 profile x 1
        putaran, gerbang Pixelscan ketat, persona dipaksa ke OS
        yang dipilih. Pengaturan lama dipulihkan otomatis di
        akhir run (lihat _run_all) dan verdict ditulis sebagai
        banner HASIL UJI PERSONA di log + audit."""
        if getattr(self, "_uji_persona_aktif", None):
            self._log("Uji persona: uji sebelumnya masih berjalan.")
            return
        if str(self.btn_run.cget("state")) == "disabled":
            self._log("Uji persona: ada proses yang sedang "
                      "berjalan \u2014 tunggu selesai dulu.")
            return
        label = next((lb for lb, v in _OS_LABELS if v == os_key),
                     os_key)
        pulihkan = {
            "target": self.f_target.var.get(),
            "concurrent": self.f_concurrent.var.get(),
            "loops": self.f_loops.var.get(),
            "pixelscan": bool(self.pixelscan_check.get()),
            "persona_os": self.persona_os.get(),
        }
        self._uji_persona_aktif = {"os": os_key, "label": label,
                                   "pulihkan": pulihkan}
        self.f_target.var.set("1")
        self.f_concurrent.var.set("1")
        self.f_loops.var.set("1")
        self.pixelscan_check.set(True)
        self.persona_os.set(label)
        self._log(f"=== UJI PERSONA {label} \u2014 preset 1 "
                  "profile x 1 putaran, gerbang Pixelscan KETAT. "
                  "Verdict tampil di akhir run; pengaturan lama "
                  "dipulihkan otomatis. ===")
        catat_audit("persona_test_start", os=os_key)
        stop_lama = getattr(self, "_run_stop", None)
        self._start_run()
        if getattr(self, "_run_stop", None) is stop_lama:
            # _start_run menolak (mis. belum ada file makro) \u2014
            # jangan biarkan status uji menggantung.
            self._pulihkan_uji_persona()
            self._log("Uji persona batal: run tidak jadi mulai "
                      "(lihat pesan penolakan di atas).")

    @staticmethod
    def _verdict_uji_persona(state: dict) -> str:
        tuntas = int(state.get("tuntas_count", 0))
        rej_p = int(state.get("rej_pixel", 0))
        if tuntas >= 1:
            return ("HIJAU \u2014 persona ini LOLOS gerbang "
                    f"Pixelscan pada uji ini (percobaan ditolak "
                    f"Pixelscan sebelumnya: {rej_p}).")
        if rej_p > 0:
            return ("MERAH \u2014 persona ini DITOLAK gerbang "
                    "Pixelscan (semua percobaan gagal di gerbang).")
        return ("TIDAK KONKLUSIF \u2014 run tidak mencapai "
                "verdict bersih "
                f"(ditolak proxy {state.get('rej_proxy', 0)}, "
                f"ditolak browser {state.get('rej_browser', 0)}).")

    def _pulihkan_uji_persona(self) -> None:
        uji = getattr(self, "_uji_persona_aktif", None)
        if not uji:
            return
        self._uji_persona_aktif = None
        p = uji["pulihkan"]

        def pulihkan_form():
            try:
                self.f_target.var.set(p["target"])
                self.f_concurrent.var.set(p["concurrent"])
                self.f_loops.var.set(p["loops"])
                self.pixelscan_check.set(p["pixelscan"])
                self.persona_os.set(p["persona_os"])
            except Exception:
                pass

        try:
            self.after(0, pulihkan_form)
        except Exception:
            pass

    def _run_all(self, cfg) -> None:
        self._mulai_sesi_log("run")
        try:
            import uiv_runner as ur
        except ImportError as exc:
            self._log_threadsafe(
                f"RUN GAGAL DIMULAI: modul '{exc.name}' belum "
                "terpasang. Jalankan install-dependensi.bat di "
                "folder aplikasi (satu kali), lalu buka lagi lewat "
                "jalankan-layar-awal.bat.")
            self._set_run_state(False)
            self._akhiri_sesi_log()
            return

        if getattr(self, "_sesi_log_path", None):
            self._log_threadsafe(
                f"Log run ini disimpan ke file: "
                f"{self._sesi_log_path}")
        try:
            files = [Path(p) for p in cfg.get("macro_files", [])]
            # Desain Ron 8 Des 00:08: Script 4 tab paralel —
            # runner membuka tab kedua dan menjalankan kunjungan
            # rantai selama bot run (input hanya
            # links-script4.txt). Makro 4.refer TIDAK di daftar
            # default; bila user menambahkannya manual, tab
            # nonaktif (anti-dobel di runner) dan makro jalan
            # seperti makro lain. Penghitungan impresi worker
            # aktif untuk kedua jalur.
            s4_makro = any(
                p.name.lower().startswith("4.refer") for p in files)
            try:
                import uiv_script4 as _s4m
                _s4_links, _ = _s4m.load_links_file()
                s4_tab_aktif = bool(_s4_links) and not s4_makro
            except Exception:
                s4_tab_aktif = False
            s4_in_flow = s4_makro or s4_tab_aktif
            parts = []
            for p in files:
                try:
                    parts.append(ur.load_script(p.parent, p.name))
                except Exception as exc:
                    self._log_threadsafe(
                        f"RUN GAGAL: makro {p.name} tidak terbaca: {exc}")
                    return
            # Semua file makro digabung berurutan (urutan daftar) dan
            # dijalankan sebagai satu alur per putaran.
            combined = "\n".join(parts)
            sources: dict = {}
            seen_dirs = set()
            for p in files:
                if p.parent not in seen_dirs:
                    seen_dirs.add(p.parent)
                    sources.update(ur.build_data_sources(p.parent))
            sources.update(ur.build_data_sources(
                None, cfg.get("data_files", [])))
            if not sources:
                self._log_threadsafe(
                    "PERINGATAN: tidak ada file data (.txt) ditemukan "
                    "di folder makro / lampiran — makro yang membaca "
                    "file data akan gagal.")
            n = int(cfg.get("concurrent_profiles") or 1)
            target = int(cfg.get("target_profiles") or n)
            catat_audit("run_start", concurrent=n, target=target,
                        loops=int(cfg.get("macro_loops") or 1),
                        mode=cfg.get("proxy_mode"))
            names = " + ".join(p.name for p in files)
            self._log_threadsafe(
                f"Menjalankan bot: {n} browser sekaligus, target "
                f"{target} profile, makro "
                f"[{names}] x{cfg.get('macro_loops', 1)} putaran "
                "per browser...")
            # v7: rekonsiliasi target vs cap fetch harian. Tiap
            # profile butuh >=1 fetch baru (batch awal hanya
            # menutup profile 1..n), jadi target di atas sisa cap
            # tidak akan tuntas hari ini — katakan di depan, bukan
            # biarkan run berakhir "TIDAK TUNTAS" tanpa penjelasan.
            # Angka cap tidak diubah (aturan Ron).
            try:
                import shopsocks_client as _sc_cap
                _sisa_cap = _sc_cap.sisa_cap_hari_ini()
                _cap_maks = _sc_cap.MAX_FETCH_PER_DAY
            except Exception:  # noqa: BLE001
                _sisa_cap = None
                _cap_maks = 150
            if _sisa_cap is not None:
                self._log_threadsafe(
                    f"Sisa cap fetch hari ini: {_sisa_cap}/"
                    f"{_cap_maks} (cap {_cap_maks} fetch/hari).")
                if target > _sisa_cap:
                    self._log_threadsafe(
                        f"PERINGATAN: target {target} profile "
                        f"melebihi sisa cap fetch hari ini "
                        f"({_sisa_cap}). Tiap profile butuh minimal "
                        "1 fetch baru, jadi target ini tidak akan "
                        "tuntas hari ini — run akan berhenti di "
                        "cap dan sisa target lanjut sesudah cap "
                        "reset besok. Turunkan target atau naikkan "
                        "cap bila ingin tuntas sehari.")
            if cfg.get("grid_layout") and sys.platform != "win32":
                self._log_threadsafe(
                    "Grid layout Windows-only \u2014 nonaktif di Linux "
                    "(jendela 1000x500 bertumpuk).")
            batch: list = []
            satu_negara = not cfg.get("country_random") \
                and len(cfg.get("countries") or []) == 1
            if cfg.get("proxy_mode") != "fixed" and n > 1 \
                    and not satu_negara:
                self._log_threadsafe(
                    "Beberapa negara dipilih — proxy diambil satu-satu "
                    "per profile dan negara diacak per sesi "
                    "(US/CA/GB tercampur, tidak diselesaikan satu "
                    "per satu). Mode massal hanya untuk 1 negara.")
            if cfg.get("proxy_mode") != "fixed" and n > 1 and satu_negara:
                batch = self._ambil_massal(n, cfg)
                if batch:
                    catat_proxy(len(batch), "run")
                    self._log_threadsafe(
                        f"Proxy massal: {len(batch)}/{n} IP didapat "
                        "dalam satu permintaan (qty = jumlah profile "
                        "yang dibuka sekaligus).")
                if len(batch) < n:
                    self._log_threadsafe(
                        "Kekurangan IP diambil satu-satu oleh worker "
                        "lewat antrean.")
            run_id = "run-" + datetime.now().strftime("%Y%m%d-%H%M%S")
            state = {"lock": threading.Lock(), "in_use": set(),
                     "loops_ok": 0, "loops_total": 0, "done": 0,
                     "batch": batch, "attempts": 0, "rej_proxy": 0,
                     "rej_pixel": 0, "rej_browser": 0,
                     "rej_anticaptcha": 0,
                     "n_profiles": target, "concurrent": n,
                     "target": target, "next_idx": 1,
                     "tuntas_count": 0, "active": 0,
                     "loops_per": int(cfg.get("macro_loops") or 1),
                     "run_id": run_id, "run_kind": "run",
                     "s4_in_flow": s4_in_flow,
                     "status": "berjalan", "exit_ips": [],
                     "browser_pids": set(), "captcha_ips": set()}
            self._run_stats = state
            self._update_stats_label()
            workers = [
                threading.Thread(target=self._run_worker,
                                 args=(cfg, slot, n, combined, sources,
                                       state),
                                 daemon=True)
                for slot in range(1, n + 1)
            ]
            for w in workers:
                w.start()
            self._gabung_workers(workers, state, "run",
                                 getattr(self, "_run_stop", None))
            dihentikan = bool(
                getattr(self, "_run_stop", None) is not None
                and self._run_stop.is_set())
            tuntas = int(state.get("tuntas_count", 0))
            if dihentikan:
                status_akhir = "dihentikan"
            elif tuntas >= target:
                status_akhir = "selesai"
            else:
                status_akhir = "tidak tuntas"
            catat_audit(
                "run_finish",
                status=status_akhir,
                tuntas=tuntas,
                target=target,
                attempts=int(state.get("attempts", 0)),
                rej_proxy=int(state.get("rej_proxy", 0)),
                rej_pixel=int(state.get("rej_pixel", 0)),
                rej_browser=int(state.get("rej_browser", 0)),
                rej_anticaptcha=int(state.get("rej_anticaptcha", 0)))
            if status_akhir == "dihentikan":
                self._log_threadsafe(
                    f"RUN DIHENTIKAN — {tuntas}/{target} profile "
                    f"tuntas ({state['done']} slot selesai diproses); "
                    f"total putaran berhasil {state['loops_ok']}/"
                    f"{state['loops_total']}.")
            elif status_akhir == "selesai":
                self._log_threadsafe(
                    f"RUN SELESAI — "
                    f"{tuntas}/{target} profile "
                    f"tuntas ({state['done']} slot selesai diproses); "
                    f"total putaran berhasil {state['loops_ok']}/"
                    f"{state['loops_total']}.")
            else:
                self._log_threadsafe(
                    f"RUN BERAKHIR TIDAK TUNTAS — {tuntas}/{target} "
                    f"profile tuntas ({state['done']} slot selesai "
                    f"diproses); total putaran berhasil "
                    f"{state['loops_ok']}/{state['loops_total']}. "
                    "Status ini BUKAN 'selesai'.")
            self._rekam_akhir_run(state, cfg, status_akhir)
            self._log_threadsafe("Statistik akhir \u2014 "
                                 + self._stats_text(state))
            uji = getattr(self, "_uji_persona_aktif", None)
            if uji:
                verdict = self._verdict_uji_persona(state)
                self._log_threadsafe(
                    f"=== HASIL UJI PERSONA {uji['label']}: "
                    f"{verdict} ===")
                catat_audit("persona_test_finish", os=uji["os"],
                            verdict=verdict.split(" ")[0])
                self._pulihkan_uji_persona()
            gagal_total = target > 0 and int(
                state.get("tuntas_count", 0)) == 0
            try:
                self.after(0, lambda: self._notifikasi_selesai(
                    gagal_total))
            except Exception:
                pass
        finally:
            self._set_run_state(False)
            self._pulihkan_uji_persona()
            self._akhiri_sesi_log()

    def _run_worker(self, cfg, slot, total, combined, sources,
                    state) -> None:
        import uiv_runner as ur

        tag = f"[P{slot}] "

        def log(msg: str) -> None:
            self._log_threadsafe(tag + msg)

        # Bila alur memuat 4.refer, baris log runner ditampung
        # per pemanggilan run_flow dan penanda kunjungan
        # dihitung ke counter harian (idempotent per log_id;
        # flush tengah jalan saat baris mendarat/klik muncul
        # supaya impresi cepat terlihat di Log).
        s4_ctx = {"buf": None, "lid": None, "attempt": 0}

        def sink(msg: str) -> None:
            # Baris dari uiv_runner sudah membawa [P<slot>] sendiri.
            self._log_threadsafe(
                msg if msg.startswith("[P") else tag + msg)
            self._s4_status_from_log(msg)
            buf = s4_ctx["buf"]
            if buf is not None:
                buf.append(msg)
                if ("mendarat di target via" in msg
                        or "klik CTA di destinasi" in msg):
                    self._s4_hitung_log(buf, s4_ctx["lid"], log)

        # Build .31 (keputusan pengguna 2026-10-29, menggantikan
        # skema .30): yang diganti DULU persona, BUKAN IP. Pada
        # satu IP dicoba sampai MAKS_PERSONA_PER_IP persona —
        # persona lokal dan gratis; bila semuanya tetap merah,
        # baru ganti IP. Total MAKS_IP IP per profile; kelimanya
        # gagal -> profile dimatikan dan sesi berlanjut dengan
        # profile lain. Kuota shopsocks5 hanya terbakar per IP
        # (1 unit/fetch), jadi satu profile maksimal 5 unit —
        # sama seperti cap .30, tetapi dengan sampai 50x
        # percobaan persona. (Konstanta di level modul, dipakai
        # juga Script 2 sejak build .32.)
        loops_wanted = int(cfg.get("macro_loops") or 1)
        stop_ev = getattr(self, "_run_stop", None)

        def stopped() -> bool:
            return stop_ev is not None and stop_ev.is_set()

        # Build .23: ANTREAN TARGET. Dulu worker berhenti
        # setelah SATU slot, dan "Target browser terbuka"
        # (target_profiles) tidak pernah dipakai jalur run —
        # dalam run berjam-jam slot yang selesai/menyerah tidak
        # pernah digantikan, jadi bot tampak berhenti membuka
        # profile dan harus di-Stop lalu Run manual. Sekarang
        # worker mengklaim slot berikutnya dari penghitung
        # bersama sampai target tercapai atau Berhenti ditekan.
        target = int(cfg.get("target_profiles") or total)
        with state["lock"]:
            state.setdefault("next_idx", 1)
            state.setdefault("tuntas_count", 0)
            state.setdefault("active", 0)
        try:
            from watchdog import fetch_exit_ip_patient

            while not stopped():
                with state["lock"]:
                    idx = state["next_idx"]
                    if idx > target:
                        break
                    state["next_idx"] = idx + 1
                    state["active"] = state.get("active", 0) + 1
                if target > total:
                    log(f"membuka profile ke-{idx} dari target "
                        f"{target}.")
                ok_total = fail_total = 0
                pids_slot: set = set()
                tuntas = False
                held = set()
                lk_folder = None
                # Build .31: gagal_mobile menghitung persona
                # mobile yang DITOLAK GERBANG dalam sesi profile
                # ini (lintas IP); >= 3 -> undian persona dipaksa
                # desktop (lihat persona_efektif).
                gagal_mobile = 0
                _profil_mulai = time.monotonic()
                _beralih_diumumkan = False
                mode_fixed = cfg.get("proxy_mode") == "fixed"
                maks_ip = 1 if mode_fixed else MAKS_IP
                try:
                    for putaran_ip in range(1, maks_ip + 1):
                        # v8: anggaran waktu per profile (2 jam).
                        if time.monotonic() - _profil_mulai > 7200:
                            log("anggaran waktu profile (2 jam) "
                                "habis — profile ini ditutup, "
                                "lanjut profile berikutnya.")
                            break
                        if held:
                            with state["lock"]:
                                state["in_use"] -= held
                            held = set()
                        if lk_folder is not None:
                            self._lepas_folder(lk_folder)
                            lk_folder = None
                        if stopped():
                            log("dihentikan pengguna.")
                            break
                        if putaran_ip > 1:
                            log(f"--- ganti IP ({putaran_ip}/{maks_ip}) "
                                "untuk profile ini (build .31) ---")
                        meta = None
                        if mode_fixed:
                            proxy_url = cfg["fixed_proxy_url"]
                        else:
                            item = None
                            if idx <= total:
                                with state["lock"]:
                                    if state.get("batch"):
                                        item = state["batch"].pop(0)
                            if item is not None:
                                proxy_url, meta, _detail = item
                            else:
                                country = self._pick_country(cfg)
                                proxies, raw = self._ambil_proxy(country, cfg)
                                if not proxies:
                                    self._bump(state, "rej_proxy")
                                    if _raw_cap_habis(raw):
                                        # v7: cap habis bukan IP gugur —
                                        # umumkan sekali per run supaya
                                        # user tahu sisa target memang
                                        # tidak bisa lanjut hari ini.
                                        umumkan = False
                                        with state["lock"]:
                                            if not state.get(
                                                    "cap_diumumkan"):
                                                state["cap_diumumkan"] = True
                                                umumkan = True
                                        if umumkan:
                                            log("CAP FETCH HARIAN HABIS — "
                                                "sisa target tidak bisa "
                                                "dilanjutkan hari ini "
                                                "(cap 150 fetch/hari, "
                                                "aturan Ron). Profile "
                                                "berikutnya akan gagal "
                                                "fetch sampai cap reset "
                                                "besok.")
                                        else:
                                            log("fetch ditolak: cap "
                                                "fetch harian habis.")
                                    else:
                                        log("IP gugur: API tidak "
                                            "mengembalikan proxy. "
                                            + _ringkasan_api(raw))
                                    continue
                                proxy_url = proxies[0].url()
                                catat_proxy(len(proxies), "run")
                                # B5: guard bentuk respons (meta={} bila
                                # rusak) — jangan bunuh thread worker.
                                meta, _peringatan_meta = _meta_dari_respons(raw)
                                if _peringatan_meta:
                                    log("PERINGATAN: " + _peringatan_meta)
                                log(f"negara sesi ini: {country} (diacak per "
                                    "IP, tidak diselesaikan berurutan).")
                        ip = fetch_exit_ip_patient(proxy_url)
                        if not ip:
                            self._bump(state, "rej_proxy")
                            log("IP gugur: proxy mati (exit IP tidak "
                                "terbaca) — ganti IP.")
                            self._tampung_proxy_merah(
                                cfg, proxy_url, meta, "", "mati", log)
                            continue
                        log(f"proxy siap, exit IP {ip} "
                            f"(IP {putaran_ip}/{maks_ip}).")
                        kode = str((meta or {}).get("country_code") or "")
                        if not kode:
                            kode = (cfg.get("countries") or ["US"])[0]

                        def undi_persona():
                            nonlocal _beralih_diumumkan
                            p = persona_efektif(cfg, slot, kode,
                                                gagal_mobile)
                            if (gagal_mobile >= 3
                                    and not _beralih_diumumkan):
                                _beralih_diumumkan = True
                                log("persona mobile ditolak 3x — "
                                    "undian persona beralih ke "
                                    "desktop untuk sisa sesi "
                                    "profile ini (build .31).")
                            return p

                        persona = undi_persona()
                        with state["lock"]:
                            _snap = set(state["in_use"])
                        # Build .26: folder yang baru saja dikunci
                        # proses lain TIDAK membuang proxy yang
                        # sudah terambil \u2014 pilih folder lain
                        # dengan proxy yang SAMA (maks 5x). Proxy
                        # baru hanya diambil bila kelima pilihan
                        # kalah perlombaan (praktis mustahil).
                        folder = None
                        for _pilih in range(5):
                            _f, _p = self._pick_warm_folder(
                                cfg, meta or {}, ip, state,
                                persona=persona, slot=slot,
                                kind="run", total=total)
                            if self._kunci_folder(_f, log) != "sibuk":
                                folder, persona = _f, _p
                                lk_folder = _f
                                break
                            log("folder profile baru saja dikunci "
                                "proses lain \u2014 memilih folder "
                                "lain dengan proxy yang sama.")
                        with state["lock"]:
                            held = set(state["in_use"]) - _snap
                        if folder is None:
                            log("tidak ada folder bebas setelah 5x "
                                "memilih \u2014 percobaan dilewati.")
                            continue
                        # Anti-captcha ALWAYS-ON (Tahap 2C §7a):
                        # gate SEBELUM exit IP dipakai.
                        keputusan, _gate = _gate_ip(
                            folder.name, ip, "script1", log, stop_ev)
                        if keputusan == "ditolak":
                            self._bump(state, "rej_anticaptcha")
                            log(f"IP {ip} DITOLAK gate anti-captcha — "
                                "proxy ini dilewati (tidak dipakai): "
                                f"{_gate.get('reason', '')}")
                            continue
                        if keputusan == "dibatalkan":
                            log("Menunggu pacing dibatalkan pengguna — "
                                "slot ini berhenti.")
                            break
                        with state["lock"]:
                            state.setdefault("exit_ips", []).append(
                                (folder.name, ip,
                                 (meta or {}).get("id")))
                        # Build .31: putaran persona pada IP ini —
                        # yang diganti persona dulu; IP hanya ganti
                        # setelah 10 persona gagal di IP ini.
                        persona_gagal = 0
                        ip_gugur = False
                        # Alasan penampungan pool bila putaran IP ini
                        # habis (build .33: "stuck" bila kegagalan
                        # terakhir adalah halaman stuck berulang).
                        alasan_buang = "pixelscan"
                        while (persona_gagal < MAKS_PERSONA_PER_IP
                               and not tuntas):
                            if stopped():
                                break
                            self._bump(state, "attempts")
                            log(f"persona {persona_gagal + 1}/"
                                f"{MAKS_PERSONA_PER_IP} pada IP "
                                f"{putaran_ip}/{maks_ip}: "
                                f"OS={persona['os']}, "
                                f"resolusi={persona['res_label']}, "
                                f"bahasa={persona['locale']} "
                                f"(negara proxy {kode}).")
                            # Grid layout Windows-only (§9a).
                            use_grid = bool(cfg.get("grid_layout", True)) \
                                and not cfg.get("headless", False) \
                                and sys.platform == "win32"
                            pids_sebelum = _daftar_pid_browser(folder)
                            if state.get("s4_in_flow"):
                                s4_ctx["attempt"] += 1
                                s4_ctx["buf"] = []
                                s4_ctx["lid"] = (
                                    f"ui-{state.get('run_id')}"
                                    f"-p{slot}"
                                    f"-a{s4_ctx['attempt']}")
                            try:
                                res = ur.run_flow(
                                    combined=combined, sources=sources,
                                    proxy_url=proxy_url, exit_ip=ip,
                                    loops=loops_wanted,
                                    headless=bool(cfg.get("headless", False)),
                                    profile_dir=folder, log_sink=sink,
                                    stop_event=stop_ev,
                                    locale=persona["locale"],
                                    persona=persona,
                                    grid_slot=slot if use_grid else None,
                                    grid_total=total, tag=f"P{slot}",
                                    human=bool(cfg.get("human_random", True)),
                                    mute_audio=bool(cfg.get("mute_audio", True)),
                                    warm_between=bool(
                                        cfg.get("warm_during_run", False)),
                                    pixelscan=("strict"
                                               if cfg.get("pixelscan_check", True)
                                               else "off"),
                                    # Ron 8 Des 00:08: Script 4
                                    # tab paralel selama run.
                                    s4_tab=True)
                            except Exception as exc:
                                pids_slot.update(_lacak_browser_baru(
                                    state, pids_sebelum, folder))
                                if s4_ctx["buf"] is not None:
                                    self._s4_hitung_log(
                                        s4_ctx["buf"],
                                        s4_ctx["lid"], log)
                                    s4_ctx["buf"] = None
                                self._bump(state, "rej_browser")
                                persona_gagal += 1
                                log(f"browser tidak terbuka: {exc} — "
                                    "persona berikutnya, IP sama.")
                                if persona_gagal < MAKS_PERSONA_PER_IP:
                                    persona = undi_persona()
                                continue
                            pids_slot.update(_lacak_browser_baru(
                                state, pids_sebelum, folder))
                            if s4_ctx["buf"] is not None:
                                self._s4_hitung_log(
                                    s4_ctx["buf"], s4_ctx["lid"],
                                    log)
                                s4_ctx["buf"] = None
                            if not isinstance(res, dict):  # kompatibilitas hasil lama
                                ok_l, fail_l = res
                                res = {"ok": ok_l, "fail": fail_l,
                                       "ended": "selesai"}
                            # Captcha dari runner (ended="captcha",
                            # Agen 2B) -> probe YouTube (Ron 8 Des
                            # 2026): YT bisa dibuka -> IP
                            # dipertahankan, klasifikasi memetakan
                            # ke "persona_gagal" (persona berikutnya
                            # di IP sama); YT tidak bisa dibuka ->
                            # rotation request + "ip_gagal" (ganti
                            # IP). IP TIDAK di-FLAG.
                            captcha_yt_ok = False
                            if res.get("ended") == "captcha":
                                self._bump(state, "rej_anticaptcha")
                                hasil_cap = _rekam_captcha(
                                    folder.name, ip,
                                    (meta or {}).get("id"),
                                    ["ended=captcha (hasil runner)"],
                                    log, proxy_url=proxy_url)
                                captcha_yt_ok = bool(
                                    hasil_cap.get("yt_ok"))
                                if captcha_yt_ok:
                                    with state["lock"]:
                                        state.setdefault(
                                            "captcha_yt_ok_ips",
                                            set()).add(ip)
                                    log("CAPTCHA terdeteksi oleh "
                                        "runner tapi YouTube bisa "
                                        "dibuka — IP dipertahankan "
                                        "(tanpa FLAG); persona "
                                        "berikutnya di IP yang "
                                        "sama.")
                                else:
                                    with state["lock"]:
                                        state.setdefault(
                                            "captcha_ips",
                                            set()).add(ip)
                                    log("CAPTCHA terdeteksi oleh "
                                        "runner dan YT tidak bisa "
                                        "dibuka — rotation request "
                                        "dicatat (tanpa FLAG); "
                                        "ganti IP.")
                            # Build .29: catat verdict gerbang terakhir
                            # profile ini (kolom di Kelola Profile).
                            try:
                                from profile_store import catat_verdict
                                if res.get("ended") == "pixelscan" \
                                        or res.get("pixelscan") == "merah":
                                    catat_verdict(
                                        cfg.get("profiles_dir", ""),
                                        folder, "merah")
                                elif res.get("pixelscan") == "hijau":
                                    catat_verdict(
                                        cfg.get("profiles_dir", ""),
                                        folder, "hijau")
                            except Exception:
                                pass
                            ok_total += int(res.get("ok") or 0)
                            fail_total += int(res.get("fail") or 0)
                            kelas = klasifikasi_hasil_run(
                                res, dihentikan=bool(res.get("aborted"))
                                and stopped(), yt_ok=captcha_yt_ok)
                            if kelas == "berhenti":
                                break
                            if kelas == "tuntas":
                                if res.get("script_closed"):
                                    log("script meminta menutup browser "
                                        "— dituruti; slot ini dianggap "
                                        "tuntas.")
                                tuntas = True
                                break
                            if kelas == "ip_gagal":
                                self._bump(state, "rej_proxy")
                                log(f"run terputus "
                                    f"({res.get('abort_reason')}) — IP "
                                    "ini gugur, ganti IP.")
                                ip_gugur = True
                                break
                            # kelas persona_gagal: persona berikutnya
                            # pada IP yang SAMA (build .31).
                            persona_gagal += 1
                            # v8: gagal_mobile dari persona
                            # EFEKTIF runner, bukan undian UI.
                            _eff = res.get("persona_efektif") or persona
                            if _eff.get("mobile"):
                                gagal_mobile += 1
                            if res.get("ended") == "pixelscan":
                                self._bump(state, "rej_pixel")
                                log(f"persona ditolak gerbang Pixelscan "
                                    f"({res.get('pixelscan')}) — "
                                    f"{persona_gagal}/"
                                    f"{MAKS_PERSONA_PER_IP} di IP ini; "
                                    "coba persona berikutnya, IP sama.")
                            elif res.get("ended") == "stuck":
                                self._bump(state, "rej_browser")
                                alasan_buang = "stuck"
                                log(f"halaman stuck berulang "
                                    f"({res.get('stuck_recoveries') or 0}x "
                                    "pemulihan di tempat tidak "
                                    "menolong) "
                                    f"— {persona_gagal}/"
                                    f"{MAKS_PERSONA_PER_IP} di IP ini; "
                                    "coba persona berikutnya, IP sama.")
                            else:  # browser tertutup tak terduga
                                self._bump(state, "rej_browser")
                                log(f"browser tertutup tak terduga "
                                    f"({res.get('browser_closed') or ''}) "
                                    f"— {persona_gagal}/"
                                    f"{MAKS_PERSONA_PER_IP} di IP ini; "
                                    "coba persona berikutnya, IP sama.")
                            if persona_gagal < MAKS_PERSONA_PER_IP:
                                persona = undi_persona()
                        # Akhir putaran persona pada IP ini.
                        if tuntas:
                            break
                        if stopped():
                            log("dihentikan pengguna.")
                            break
                        if ip_gugur:
                            self._tampung_proxy_merah(
                                cfg, proxy_url, meta, ip, "watchdog",
                                log)
                            continue
                        if persona_gagal >= MAKS_PERSONA_PER_IP:
                            self._tampung_proxy_merah(
                                cfg, proxy_url, meta, ip, alasan_buang,
                                log)
                        if (persona_gagal >= MAKS_PERSONA_PER_IP
                                and putaran_ip < maks_ip):
                            log(f"{MAKS_PERSONA_PER_IP} persona tetap "
                                f"merah di IP {ip} — ganti IP.")
                    if not tuntas and not stopped():
                        catat_audit("profile_give_up", slot=slot)
                        if mode_fixed:
                            log("profile dimatikan: proxy tetap gagal "
                                f"setelah {MAKS_PERSONA_PER_IP} persona "
                                "— sesi berlanjut dengan profile lain "
                                "(build .31).")
                        else:
                            log(f"profile dimatikan: {maks_ip} IP tetap "
                                f"gagal (tiap IP dicoba "
                                f"{MAKS_PERSONA_PER_IP} persona) — sesi "
                                "berlanjut dengan profile lain "
                                "(build .31).")
                finally:
                    if held:
                        with state["lock"]:
                            state["in_use"] -= held
                    if lk_folder is not None:
                        self._lepas_folder(lk_folder)
                        lk_folder = None
                    with state["lock"]:
                        state["loops_ok"] += ok_total
                        state["loops_total"] += ok_total + fail_total
                        state["done"] += 1
                        if tuntas:
                            state["tuntas_count"] = (
                                state.get("tuntas_count", 0) + 1)
                        state["active"] = max(
                            0, state.get("active", 1) - 1)
                    # B16: snapshot tiap slot selesai + bunuh browser
                    # slot ini yang masih hidup (anti-zombie).
                    _tulis_status_run(state, "berjalan")
                    _bunuh_browser_tersisa(pids_slot, log)
        except Exception as exc:  # laporkan, jangan jatuhkan UI
            log(f"RUN GAGAL: {exc}")

    def _test_fetch(self):
        cfg = self._submit()
        if cfg is None:
            return
        self.btn_test.configure(state="disabled")
        self.btn_salin_url.configure(state="disabled")
        self._log("Mengambil 1 proxy untuk tes...")
        threading.Thread(target=self._test_worker, args=(cfg,),
                         daemon=True).start()

    def _salin_url_fetch(self):
        """Build .28: ambil 1 proxy (fetch tes yang sama, biaya
        kuota sama) lalu salin URL LENGKAPNYA ke clipboard SAJA
        \u2014 untuk ditempel sebagai --proxy pada uji DNS
        cek_fingerprint.py. URL tidak pernah ditulis ke log
        maupun audit_log.jsonl."""
        cfg = self._submit()
        if cfg is None:
            return
        self.btn_test.configure(state="disabled")
        self.btn_salin_url.configure(state="disabled")
        self._log("Mengambil 1 proxy untuk menyalin URL-nya ke "
                  "clipboard (uji DNS)...")
        threading.Thread(target=self._test_worker, args=(cfg,),
                         kwargs={"salin": True}, daemon=True).start()

    def _salin_ke_clipboard(self, teks: str) -> None:
        try:
            self.clipboard_clear()
            self.clipboard_append(teks)
            self.update_idletasks()
        except Exception:
            pass

    def _test_worker(self, cfg: dict, salin: bool = False):
        try:
            if cfg["proxy_mode"] == "fixed":
                url = cfg["fixed_proxy_url"]
                detail = "proxy tetap dari kolom"
            else:
                used = self._pick_country(cfg)
                self._log_threadsafe(
                    f"Negara terpilih untuk tes ini: {used} ({NAME_OF[used]})")
                proxies, raw = self._ambil_proxy(used, cfg)
                self._log_threadsafe(_ringkasan_api(raw))
                if proxies:
                    catat_proxy(len(proxies), "tes")
                if not proxies:
                    raise RuntimeError(
                        "API menjawab tapi tidak ada proxy yang terbaca "
                        "parser — lihat struktur respons di atas.")
                p = proxies[0]
                url = p.url()
                detail = f"{p.host}:{p.port} [{used}]"
            from watchdog import fetch_exit_ip, fetch_exit_ip_patient

            ip = fetch_exit_ip_patient(url)
            if ip:
                self._log_threadsafe(
                    f"TES BERHASIL \u2014 proxy {detail} aktif, IP exit: {ip}")
                # 7d: tes BERHASIL -> penghitung tes naik.
                try:
                    import anticaptcha

                    anticaptcha.bump_usage("tes")
                except Exception:
                    pass
                if salin:
                    self.after(0, lambda u=url:
                               self._salin_ke_clipboard(u))
                    self._log_threadsafe(
                        "URL proxy LENGKAP sudah disalin ke "
                        "clipboard \u2014 tempel sebagai nilai "
                        "--proxy. URL tidak dicatat di log/audit "
                        "demi keamanan.")
                    self._log_threadsafe(
                        "Perintah uji DNS: python "
                        "cek_fingerprint.py --dns --dir \""
                        + str(cfg.get("profiles_dir", ""))
                        + "\\NAMA_FOLDER_PROFILE\" --proxy "
                        "(tempel-dari-clipboard) --exit-ip "
                        f"{ip}")
                    catat_audit("proxy_url_copied",
                                mode=cfg["proxy_mode"])
            else:
                if salin:
                    self._log_threadsafe(
                        "URL tidak disalin \u2014 proxy belum "
                        "terverifikasi aktif (cek IP exit gagal).")
                self._log_threadsafe(
                    f"Proxy didapat ({detail}) tapi cek IP exit gagal — "
                    "proxy mungkin belum hangat atau sudah habis.")
        except Exception as exc:  # noqa: BLE001
            self._log_threadsafe(f"TES GAGAL: {exc}")
        finally:
            def _nyalakan():
                try:
                    self.btn_test.configure(state="normal")
                    self.btn_salin_url.configure(state="normal")
                except Exception:
                    pass

            self.after(0, _nyalakan)

    # ------------------------------------------------------- hangatkan cookie
    def _warm_cookies(self):
        cfg = self._submit()
        if cfg is None:
            return
        missing = self._missing_run_modules(("camoufox", "playwright"))
        if missing:
            self._log_missing_modules(missing)
            return
        self.btn_warm.configure(state="disabled")
        self._log("Memanaskan cookies — membuka browser lewat proxy, "
                  "mengunjungi situs populer...")
        threading.Thread(target=self._warm_run, args=(cfg,),
                         daemon=True).start()

    def _warm_run(self, cfg: dict):
        """Orkestrasi pemanasan: 1 profile, atau N sekaligus bila ceklis
        paralel hidup (N = 'Browser dibuka sekaligus')."""
        n = 1
        if cfg.get("warm_parallel"):
            try:
                n = max(1, min(50, int(cfg.get("concurrent_profiles") or 1)))
            except (TypeError, ValueError):
                n = 1
        self._mulai_sesi_log("hangat")
        if getattr(self, "_sesi_log_path", None):
            self._log_threadsafe(
                f"Log pemanasan disimpan ke file: "
                f"{self._sesi_log_path}")
        try:
            if n <= 1:
                self._warm_worker(cfg)
                return
            self._log_threadsafe(
                f"Memanaskan {n} profile sekaligus "
                "(ceklist paralel hidup)...")
            batch = []
            satu_negara_w = not cfg.get("country_random") \
                and len(cfg.get("countries") or []) == 1
            if cfg.get("proxy_mode") != "fixed" and satu_negara_w:
                batch = self._ambil_massal(n, cfg)
                if batch:
                    catat_proxy(len(batch), "warm")
                if batch:
                    self._log_threadsafe(
                        f"Proxy massal: {len(batch)}/{n} IP didapat "
                        "dalam satu permintaan (qty = jumlah profile).")
            state = {"in_use": set(), "lock": threading.Lock(),
                     "done": 0, "cookies": 0, "batch": batch}
            threads = [
                threading.Thread(target=self._warm_worker,
                                 args=(cfg, i, n, state), daemon=True)
                for i in range(1, n + 1)
            ]
            for t in threads:
                t.start()
            self._gabung_workers(threads, state, "hangat")
            self._log_threadsafe(
                f"PEMANASAN PARALEL SELESAI — {state['done']}/{n} profile "
                f"berhasil dipanaskan, total {state['cookies']} cookie "
                "terkumpul di profile masing-masing.")
        finally:
            self._akhiri_sesi_log()
            self.after(0, lambda: self.btn_warm.configure(state="normal"))

    def _warm_worker(self, cfg: dict, slot: int = 1, total: int = 1,
                     state: dict | None = None):
        tag = f"[P{slot}] " if total > 1 else ""
        folder = None
        try:
            meta: dict = {}
            if cfg["proxy_mode"] == "fixed":
                url = cfg["fixed_proxy_url"]
                detail = "proxy tetap dari kolom"
            else:
                item = None
                if state is not None:
                    with state["lock"]:
                        if state.get("batch"):
                            item = state["batch"].pop(0)
                if item is not None:
                    url, raw_item, detail = item
                    meta = ({k: str(raw_item.get(k, "") or "") for k in
                             ("country_code", "country", "states",
                              "city", "zipcode")}
                            if isinstance(raw_item, dict) else {})
                else:
                    used = self._pick_country(cfg)
                    self._log_threadsafe(
                        f"{tag}Negara terpilih untuk pemanasan: {used} "
                        f"({NAME_OF[used]})")
                    proxies, raw = self._ambil_proxy(used, cfg)
                    if not proxies:
                        raise RuntimeError(
                            "API menjawab tapi tidak ada proxy yang "
                            "terbaca parser. " + _ringkasan_api(raw))
                    catat_proxy(len(proxies), "warm")
                    p = proxies[0]
                    url = p.url()
                    detail = f"{p.host}:{p.port} [{used}]"
                    # Metadata lokasi dari item respons (kunci profile)
                    try:
                        item0 = {}
                        if isinstance(raw, dict):
                            resp = raw.get("response") or []
                            if resp and isinstance(resp[0], dict):
                                item0 = resp[0]
                        meta = {k: str(item0.get(k, "") or "") for k in
                                ("country_code", "country", "states",
                                 "city", "zipcode")}
                    except Exception:  # noqa: BLE001
                        meta = {}
            from watchdog import fetch_exit_ip, fetch_exit_ip_patient

            ip = fetch_exit_ip_patient(url)
            if not ip:
                raise RuntimeError(
                    "Cek IP exit gagal — proxy belum aktif atau sudah habis, "
                    "pemanasan dibatalkan.")
            meta["exit_ip"] = ip
            self._log_threadsafe(
                f"{tag}Proxy {detail} aktif, IP exit: {ip} — "
                "mulai memanaskan...")
            kode_w = meta.get("country_code") or (
                cfg.get("countries") or ["US"])[0]
            persona = persona_for_slot(cfg, slot, kode_w)
            # Build .26: sama seperti jalur run \u2014 kunci yang
            # kalah perlombaan memilih folder lain dengan proxy
            # yang sama, bukan membuang proxy yang sudah terambil.
            for _pilih in range(5):
                _f, _p = self._pick_warm_folder(
                    cfg, meta, ip, state, persona=persona,
                    slot=slot, kind="warm", total=total)
                if self._kunci_folder(_f) != "sibuk":
                    folder, persona = _f, _p
                    break
                self._log_threadsafe(
                    f"{tag}folder profile baru saja dikunci proses "
                    "lain \u2014 memilih folder lain dengan proxy "
                    "yang sama.")
            if folder is None:
                raise RuntimeError(
                    "folder profile sedang dipakai proses lain "
                    "\u2014 pemanasan slot ini dilewati.")
            self._log_threadsafe(
                f"{tag}persona: OS={persona['os']}, "
                f"resolusi={persona['res_label']}, "
                f"bahasa={persona['locale']}.")
            # Grid layout Windows-only (§9a).
            use_grid = bool(cfg.get("grid_layout", True)) \
                and not cfg.get("headless", False) \
                and sys.platform == "win32"
            ok, cookies = self._warm_browser(
                url, ip, folder, bool(cfg.get("headless", False)),
                locale=persona["locale"], persona=persona,
                mute_audio=bool(cfg.get("mute_audio", True)),
                grid_slot=slot if use_grid else None,
                grid_total=total)
            if ok > 0:
                # 7d: pemanasan BERHASIL -> penghitung warm naik.
                # (catat_proxy "warm" di jalur fetch menghitung
                # proxy yang diambil; ini menghitung pemanasan
                # yang benar-benar jalan. V1-STUDY mencatat warm=0
                # selalu — jalur fetch SUDAH memanggil
                # catat_proxy(..., "warm"), jadi angka 0 itu
                # berarti pemanasan tidak pernah berhasil fetch,
                # bukan panggilannya yang hilang.)
                try:
                    import anticaptcha

                    anticaptcha.bump_usage("warm")
                except Exception:
                    pass
            if state is not None:
                with state["lock"]:
                    state["done"] += 1
                    state["cookies"] += cookies
            self._log_threadsafe(
                f"{tag}PEMANASAN SELESAI — {ok}/{len(WARM_SITES)} situs "
                f"dikunjungi, {cookies} cookie kini tersimpan di profil "
                f"'{folder.name}'.")
        except ImportError:
            self._log_threadsafe(
                f"{tag}PEMANASAN GAGAL: Camoufox belum terpasang di "
                "lingkungan ini. Pasang dulu: pip install "
                "\"camoufox[geoip]\" lalu python -m camoufox fetch")
        except Exception as exc:  # noqa: BLE001
            self._log_threadsafe(f"{tag}PEMANASAN GAGAL: {exc}")
        finally:
            if folder is not None:
                self._lepas_folder(folder)

    def _kunci_folder(self, folder, log=None) -> str:
        """Ambil kunci folder profile (build .25): mencegah folder
        yang sama dibuka dua proses sekaligus. Hasil acquire_lock
        profile_store: "ok" | "ok_basi" | "sibuk". Kegagalan
        subsistem kunci TIDAK menghentikan bot (fail-open) —
        kunci profile bawaan Firefox menjadi lapis terakhir."""
        try:
            from profile_store import acquire_lock
            st = acquire_lock(folder)
            if st == "ok_basi":
                msg = ("kunci basi sisa crash dibersihkan untuk "
                       f"profile {Path(folder).name}.")
                if log is not None:
                    log(msg)
                else:
                    self._log_threadsafe(msg)
                catat_audit("stale_lock_cleaned",
                            folder=Path(folder).name)
            return st
        except Exception:
            return "ok"

    def _lepas_folder(self, folder) -> None:
        try:
            from profile_store import release_lock
            release_lock(folder)
        except Exception:
            pass

    def _pick_warm_folder(self, cfg: dict, meta: dict, exit_ip: str,
                          state: dict | None = None,
                          persona: dict | None = None,
                          slot: int = 1, kind: str = "run",
                          total: int = 1):
        """Tentukan folder profile + persona efektif (build .14).

        Dua centang BEBAS (catatan pengguna):
        - use_saved_profile: boleh AMBIL dari profile tersimpan.
        - save_profile: boleh SIMPAN ke penyimpanan.
        Kombinasi: ambil+save = folder tersimpan dipakai langsung;
        ambil saja = dipakai dari SALINAN (asli tidak diubah);
        save saja = selalu profile BARU (tidak pernah pakai ulang);
        keduanya mati = folder sekali-pakai per slot.

        Persona profile tersimpan DIKUNCI dari sesi pertamanya —
        identitas (OS/resolusi/bahasa) yang berganti-ganti antar sesi
        pada profile yang sama adalah penyebab Pixelscan merah pada
        profile pakai-ulang (catatan pengguna), jadi pakai-ulang
        selalu memakai persona tersimpan, bukan undian baru.
        Mengembalikan (folder, persona_efektif).
        """
        persona = dict(persona or {})
        use_saved = bool(cfg.get("use_saved_profile", True))
        save = bool(cfg.get("save_profile", True))
        from profile_store import (find_or_register, fixed_key,
                                   location_key, locked_by_other,
                                   lookup)

        def temp_folder() -> Path:
            if kind == "warm":
                base = app_dir() / ("profile-hangat" if total <= 1
                                    else f"profile-hangat-{slot}")
            else:
                base = app_dir() / ("profile-run" if total <= 1
                                    else f"profile-run-{slot}")
            # Build .26: folder sementara pun sadar kunci \u2014 dua
            # instansi berbagi folder aplikasi yang sama; nama dasar
            # yang terkunci proses lain diganti varian bebas.
            cand = base
            n = 2
            while locked_by_other(cand):
                cand = app_dir() / f"{base.name}-{n}"
                n += 1
            return cand

        if not use_saved and not save:
            return temp_folder(), persona

        if cfg["proxy_mode"] == "fixed":
            key = fixed_key(exit_ip)
            meta_k = {"exit_ip": exit_ip, "mode": "fixed"}
        else:
            key = location_key(meta.get("country_code", ""),
                               meta.get("states", ""),
                               meta.get("city", ""),
                               meta.get("zipcode", ""))
            meta_k = dict(meta)
        _pdir_raw = Path(cfg["profiles_dir"])
        profiles_dir = (_pdir_raw if _pdir_raw.is_absolute()
                        else app_dir() / _pdir_raw)

        def pinned(entry: dict) -> dict:
            scr = entry.get("persona_screen") or ""
            screen = persona.get("screen")
            if "x" in scr:
                try:
                    screen = tuple(int(x) for x in scr.split("x"))
                except ValueError:
                    pass
            _mob = entry.get("persona_mobile") or persona.get("mobile")
            return {"os": entry.get("persona_os") or persona.get("os")
                    or "windows",
                    "screen": screen,
                    "locale": entry.get("persona_locale")
                    or persona.get("locale"),
                    "res_label": scr or persona.get("res_label"),
                    "mobile": _mob,
                    # v8: lengkapi dpr/device (iOS DPR 3.0, bukan
                    # jatuh ke 2.625) + persona tersimpan eksplisit.
                    "device": "mobile" if _mob else "desktop",
                    "dpr": (3.0 if _mob == "ios"
                            else 2.625 if _mob == "android" else None),
                    "acak": False,
                    "locale_ip": persona.get("locale_ip"),
                    "country_code": persona.get("country_code")}

        def pin_meta(pp: dict) -> dict:
            scr = ""
            if pp.get("screen"):
                scr = f"{pp['screen'][0]}x{pp['screen'][1]}"
            elif pp.get("res_label"):
                scr = str(pp["res_label"])
            return {**meta_k, "persona_os": pp.get("os") or "",
                    "persona_screen": scr,
                    "persona_locale": pp.get("locale") or "",
                    "persona_mobile": pp.get("mobile") or ""}

        found = lookup(profiles_dir, key) if use_saved else None
        if found is not None:
            folder0, entry = found
            eff = pinned(entry)
            self._log_threadsafe(
                f"Profile tersimpan untuk lokasi {key} ditemukan — "
                "persona dikunci dari sesi pertamanya "
                f"(OS={eff['os']}, resolusi={eff['res_label']}, "
                f"bahasa={eff['locale']}).")
            if save:
                if state is not None:
                    with state["lock"]:
                        if (folder0 not in state["in_use"]
                                and not locked_by_other(folder0)):
                            state["in_use"].add(folder0)
                            return folder0, eff
                        n = 2
                        # v8: pencarian folder bebas berbatas 50.
                        while n <= 50:
                            cand, _r = find_or_register(
                                profiles_dir, f"{key}_{n}",
                                pin_meta(eff))
                            if (cand not in state["in_use"]
                                    and not locked_by_other(cand)):
                                state["in_use"].add(cand)
                                return cand, eff
                            n += 1
                        self._log_threadsafe(
                            "Profile tersimpan: 50 varian folder "
                            "terkunci — memakai folder utama.")
                        return folder0, eff
                return folder0, eff
            # Ambil saja (tanpa simpan): pakai salinan, asli utuh.
            dest = app_dir() / (
                f"profile-pakai-{key}"
                + (f"-{slot}" if state is not None else ""))
            if locked_by_other(dest):
                # Build .26: salinan sedang dipakai instansi lain
                # \u2014 salin ke varian bebas, jangan menimpa.
                _n = 2
                while _n <= 50 and locked_by_other(
                        app_dir() / f"{dest.name}-{_n}"):
                    _n += 1
                dest = app_dir() / f"{dest.name}-{_n}"
            try:
                if dest.exists():
                    shutil.rmtree(dest, ignore_errors=True)
                shutil.copytree(folder0, dest)
                self._log_threadsafe(
                    f"Profile {key} dipakai dari salinan ({dest}) — "
                    "profile asli tidak diubah (centang Simpan mati).")
                return dest, eff
            except Exception as exc:  # noqa: BLE001
                self._log_threadsafe(
                    f"Menyalin profile {key} gagal ({exc}) — folder "
                    "tersimpan dipakai langsung.")
                return folder0, eff
        if not save:
            # Tidak ada yang bisa diambil dan penyimpanan mati:
            # jangan mendaftar apa pun.
            return temp_folder(), persona
        # Jalur simpan-baru: entri yang belum pernah ada.
        n = 1
        folder = None
        while n <= 50:
            k = key if n == 1 else f"{key}_{n}"
            if lookup(profiles_dir, k) is None:
                folder, _r = find_or_register(profiles_dir, k,
                                              pin_meta(persona))
                break
            n += 1
        if folder is None:
            # B12: 50 varian sudah ada — folder fallback (n=51)
            # TETAP didaftarkan via find_or_register supaya tidak
            # yatim tanpa registrasi.
            folder, _r = find_or_register(
                profiles_dir, f"{key}_{n}", pin_meta(persona))
            folder.mkdir(parents=True, exist_ok=True)
        if state is not None:
            with state["lock"]:
                m2 = 2
                # v8: batas 50 varian; sesudah itu pakai folder
                # terakhir apa adanya (dicatat di log run).
                while m2 <= 50 and (folder in state["in_use"]
                       or locked_by_other(folder)):
                    folder, _r = find_or_register(
                        profiles_dir, f"{key}_{m2}", pin_meta(persona))
                    m2 += 1
                state["in_use"].add(folder)
        self._log_threadsafe(
            f"Profile baru untuk lokasi {key} — disimpan di {folder}.")
        return folder, persona

    def _warm_browser(self, proxy_url: str, exit_ip: str,
                      profile_dir: Path,
                      headless: bool = False,
                      locale: str | None = None,
                      persona: dict | None = None,
                      grid_slot: int | None = None,
                      grid_total: int = 1,
                      mute_audio: bool = False) -> tuple[int, int]:
        """Buka Camoufox lewat relay lokal di folder profile yang diberikan,
        kunjungi situs pemanasan, kembalikan (situs_berhasil, jumlah_cookie).

        Seluruh hidup browser (buka -> jalan -> tutup) di thread pemanggil,
        sesuai syarat Playwright. Persona (OS/resolusi/bahasa) mengikuti
        pilihan panel Persona; grid menata jendela otomatis bila aktif.
        """
        import time

        import uiv_runner as ur
        from camoufox import DefaultAddons
        from camoufox.sync_api import Camoufox
        from socks_relay import SocksRelay

        relay = SocksRelay(proxy_url).start()
        ur.set_profile_muted(profile_dir, mute_audio)
        persona = persona or {}
        scr = persona.get("screen")
        mobile_w = persona.get("mobile")
        # Build .24: kunci fingerprint yang SAMA dengan jalur run
        # (identitas perangkat profile ini stabil antar sesi dan
        # antar pemanasan/run) + DNS dituntaskan di sisi proxy.
        fp_pin, fp_status = ur.muat_atau_buat_fingerprint(
            profile_dir, persona.get("os") or "windows", scr, mobile_w)
        kwargs = dict(
            headless=headless,
            proxy={"server": relay.local_url},
            geoip=exit_ip,
            os=persona.get("os") or "windows",
            # v8: humanize launch mati (satu lapisan jalur).
            humanize=False,
            exclude_addons=[DefaultAddons.UBO],
            persistent_context=True,
            user_data_dir=str(profile_dir),
            firefox_user_prefs=ur.prefs_browser_dasar(),
        )
        if fp_pin is not None:
            kwargs["fingerprint"] = fp_pin
        self._log_threadsafe(
            "  - fingerprint: "
            f"{ur.FP_STATUS_TEXT.get(fp_status, fp_status)}")
        if mobile_w:
            kwargs["config"] = {
                "navigator.userAgent": ur.MOBILE_UAS[mobile_w]}
            if not headless:
                kwargs["window"] = (412, 915)
        if scr:
            from camoufox.fingerprints import Screen
            kwargs["screen"] = Screen(min_width=int(scr[0]),
                                      max_width=int(scr[0]),
                                      min_height=int(scr[1]),
                                      max_height=int(scr[1]))
        # Grid layout Windows-only (§9a) — screen_size() di
        # uiv_runner juga sudah mengembalikan None di non-Windows.
        use_grid = grid_slot is not None and not headless \
            and not mobile_w and sys.platform == "win32"
        if use_grid:
            size = ur.screen_size()
            if size:
                _x, _y, gw, gh = ur.grid_cell(grid_slot, grid_total, *size)
                kwargs["window"] = (gw, gh)
            else:
                use_grid = False
        if not headless:
            # Ukuran sama untuk semua jendela -> membuka bertumpuk
            # (perilaku lama; dipakai bila Grid layout dimatikan).
            kwargs.setdefault("window", (1000, 500))
        if locale:
            kwargs["locale"] = locale
        manager = Camoufox(**kwargs)
        pids_sebelum = _daftar_pid_browser(profile_dir)
        ok = 0
        try:
            context = manager.__enter__()
            page = context.pages[0] if context.pages else context.new_page()
            if use_grid:
                ur.tile_browser_window(page, grid_slot, grid_total,
                                       self._log_threadsafe)
            for site in WARM_SITES:
                try:
                    page.goto(site, wait_until="domcontentloaded", timeout=45000)
                except Exception:  # noqa: BLE001
                    self._log_threadsafe(f"  - {site} tidak termuat, dilewati")
                    continue
                ok += 1
                _lbl = ur.accept_all_cookies(page)
                if _lbl:
                    self._log_threadsafe(
                        f"  - banner cookie diterima di {site}")
                for label in ([] if _lbl else CONSENT_LABELS):
                    try:
                        btn = page.get_by_text(label, exact=False).first
                        if btn.is_visible(timeout=600):
                            btn.click()
                            self._log_threadsafe(
                                f"  - banner cookie diterima di {site}")
                            break
                    except Exception:  # noqa: BLE001
                        pass
                # Tinggal sebentar seperti pengguna: gerak mouse + scroll.
                for _ in range(3):
                    try:
                        page.mouse.move(random.randint(120, 900),
                                        random.randint(120, 650))
                        page.mouse.wheel(0, random.randint(250, 600))
                    except Exception:  # noqa: BLE001
                        pass
                    time.sleep(3)
                self._log_threadsafe(f"  - hangat: {site}")
            cookies = len(context.cookies())
            return ok, cookies
        finally:
            try:
                manager.__exit__(None, None, None)
            except Exception:  # noqa: BLE001
                pass
            relay.stop()
            _bunuh_browser_tersisa(
                _daftar_pid_browser(profile_dir) - pids_sebelum,
                self._log_threadsafe)

    # ----------------------------------------------------------------- log
    def _log(self, text: str):
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log.configure(state="normal")
        self.log.insert("end", f"[{stamp}] {text}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    # ------------------------------------- sesi log ke file (build .29)
    def _mulai_sesi_log(self, awalan: str) -> None:
        """Mulai men-tee semua baris log ke file logs/<awalan>-
        <tanggal-jam>.txt di folder aplikasi. Dipakai run dan
        pemanasan; baris di luar sesi hanya tampil di jendela."""
        try:
            folder = app_dir() / "logs"
            folder.mkdir(exist_ok=True)
            nama = (f"{awalan}-"
                    f"{datetime.now().strftime('%Y%m%d-%H%M%S')}.txt")
            self._sesi_log_path = folder / nama
            self._sesi_log_lock = threading.Lock()
        except Exception:
            self._sesi_log_path = None

    def _akhiri_sesi_log(self) -> None:
        self._sesi_log_path = None

    def _tee_log(self, text: str) -> None:
        path = getattr(self, "_sesi_log_path", None)
        if not path:
            return
        try:
            with self._sesi_log_lock:
                with path.open("a", encoding="utf-8") as fh:
                    fh.write(text + "\n")
        except Exception:
            pass

    def _buka_folder_log(self) -> None:
        folder = app_dir() / "logs"
        try:
            folder.mkdir(exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(folder))  # noqa: S606
            else:
                import subprocess
                subprocess.Popen(["xdg-open", str(folder)])
        except Exception as exc:  # noqa: BLE001
            self._log(f"Buka folder log gagal: {exc} \u2014 "
                      f"foldernya: {folder}")

    def _notifikasi_selesai(self, gagal_total: bool) -> None:
        """Build .29: beri tahu pengguna run sudah selesai \u2014
        bunyi bell + kedip taskbar (Windows) sampai jendela
        dilihat. Dijalankan di main thread via after()."""
        if sys.platform != "win32":
            # Bell + kedip taskbar hanya Windows (Tahap 2C §9a):
            # di Linux cukup pesan log, tanpa bunyi.
            try:
                self._log("Run selesai. (Bell + kedip taskbar hanya "
                          "Windows \u2014 dilewati di Linux.)")
            except Exception:
                pass
            return
        try:
            self.bell()
            if gagal_total:
                self.bell()
        except Exception:
            pass
        if sys.platform == "win32":
            try:
                import ctypes

                class FLASHWINFO(ctypes.Structure):
                    _fields_ = [("cbSize", ctypes.c_uint),
                                ("hwnd", ctypes.c_void_p),
                                ("dwFlags", ctypes.c_uint),
                                ("uCount", ctypes.c_uint),
                                ("dwTimeout", ctypes.c_uint)]

                hwnd = ctypes.windll.user32.GetParent(
                    self.winfo_id())
                info = FLASHWINFO(
                    ctypes.sizeof(FLASHWINFO), hwnd,
                    0x00000003 | 0x0000000C, 5, 0)
                ctypes.windll.user32.FlashWindowEx(
                    ctypes.byref(info))
            except Exception:
                pass

    def _log_threadsafe(self, text: str):
        self._tee_log(text)
        # Log tidak boleh membunuh thread pekerja: bila after() gagal
        # (mis. dipanggil di luar mainloop), tulis langsung; bila itu
        # pun gagal, jatuhkan ke stdout.
        try:
            self.after(0, lambda: self._log(text))
        except Exception:  # noqa: BLE001
            try:
                self._log(text)
            except Exception:  # noqa: BLE001
                print(text)

    def _clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")


if __name__ == "__main__":
    LayarAwal().mainloop()

"""uiv_runner.py — menjalankan makro JavaScript Ui.Vision (API `uiv`)
di atas Camoufox + proxy shopsocks5, memakai QuickJS sebagai mesin JS
dan Playwright (sync) sebagai tangan browsernya.

Skrip makro pengguna TIDAK diubah di disk. Dua perilaku ditegakkan di
level runtime (bukan di file script):

1. Klik iklan sponsor/CTA DIEKSEKUSI APA ADANYA (perintah Ron
   2026-11-27: "3.click tuntas, jangan dinetralkan"). evaluate()
   yang mengeklik elemen iklan sponsor berjalan sungguhan — macro
   membuka tab pengiklan dan menjelajah situsnya seperti penonton
   biasa. V3 awal sempat menetralkan klik ini (B2:
   AD_CLICK_PATTERNS + intercept _evaluate mengembalikan 'none');
   Ron membatalkan netralisasi itu pada 27 Nov 2026 dan pola +
   intercept-nya DIHAPUS dari runner ini.

2. Tontonan video DIBATASI 50-80% durasi (perintah Ron 2026-11-27:
   "2.yt jangan ditonton penuh, cukup 50-80% aja").
   load_script() mengganti blok hitung watchSeconds pada naskah
   yang digabung: dari "video pendek ditonton penuh, video panjang
   dibatasi 11-15 menit" menjadi "tonton 50-80% dari durasi total,
   acak per video". File macro di disk tidak berubah; bila blok lama
   tidak ditemukan (macro sudah diubah pengguna), naskah jalan apa
   adanya dan run_flow mencatat peringatan di log.

3. Peluang klik sponsor 3.click DISEMPURNAKAN (perintah Ron
   2026-11-29: "klik sponsor itu... bisa sempurnain script 3.click
   itu nggak"). Diagnosis: jendela cek iklan cuma 4 detik (pre-roll
   sering telat nempel di proxy residential — 3 dari 4 run penuh
   27 Nov berakhir NO AD) dan macro tidak pernah cek iklan lagi
   setelah slot #1 kosong. load_script() kini juga menerapkan
   apply_adclick_boost(): jendela cek 4 -> 15 detik, plus cek
   iklan mid-roll tiap tick saat nonton video utama (handleAdSlot
   dipanggil bila iklan muncul). Klik sponsornya sendiri tidak
   diubah — begitu iklan muncul, klik + jelajah pengiklan sudah
   terbukti jalan (Laval 29 Nov, tes fokus Verb T 27 Nov).

4. Mancing iklan (perintah Ron 2026-11-29: "bikin script yang
   bisa mancing iklan nya keluar"). Tiap load halaman YouTube
   menjalankan lelang iklan baru — video yang sama bisa beriklan
   di load ke-2/ke-3 walau load pertama kosong. load_script()
   menerapkan apply_ad_lure(): bila slot iklan kosong, video
   di-reload (uiv.goto ke URL kanonis watch?v=<id target>, maks
   2x) lalu dipantau lagi. Batasnya: video/channel yang tidak
   dimonetisasi tidak akan beriklan di load mana pun.

5. 2.yt acak 1-3 video + tanpa pencarian suara (perintah Ron
   2026-11-29: "jangan pakem 3 video, jadi random aja 1-3 video
   orang lain dulu baru video di 3.click" + "dia nyari melalui
   suara, nah ilangin itu"). load_script() menerapkan
   apply_yt_random_count() (`totalVideos` 3 -> randomInt(1, 3))
   dan apply_yt_no_voice() (hapus tombol mic dari DOM sebelum
   search tiap video — bug nyata: build .35 mencatat makro pernah
   terklik pencarian suara, mitigasi saat itu hanya menolak izin
   mikrofon).

6. 3.click rata antar channel (perintah Ron 2026-11-29: "gw
   pengen agar view gak fokus ke akun akun tertentu. gw pengen
   bisa rata akun2 nya. tapi tetap random"). load_script()
   menerapkan apply_click_channel_balance(): pilih satu channel
   secara seragam dari peta `videomusic_channels.json` (dibangun
   sekali via oEmbed YouTube oleh `build_channel_map.py`), baru
   pilih satu video acak di dalam channel itu. URL yang tidak
   terpetakan di peta dilewati (dan dicatat di log).

7. Deteksi hasil pencarian 2.yt tahan DOM baru (3 Des 2026:
   iterasi 1-6 loop 3 Des SEMUA gagal 'Tidak menemukan video
   pada hasil pencarian.' padahal hasil tampil di layar).
   load_script() menerapkan apply_yt_search_fix(): selector
   durasi lama (`#text` + `.badge-shape-wiz__text`) tidak lagi
   cocok dengan varian DOM YouTube yang disajikan ke profil bot
   — durasi kini di `.ytBadgeShapeText` di dalam `badge-shape`.
   Pencarian durasi diganti pencarian berurutan yang mengambil
   elemen pertama yang teksnya tidak kosong (varian baru dulu,
   varian lama tetap didukung).

8. Ronde penyempurnaan 4 Des 2026 (mandat Ron 07:40 WIB:
   sempurnain terus script 1, 2, 3 — bug, human behavior,
   keyword, pemilihan video di script 3). load_script()
   kini juga menerapkan: gerak kursor standar v13-fix2b
   di 2.yt + 3.click (multi-segmen + overshoot + jeda
   ragu + tremor), tanpa teleport kursor di 3.click,
   perbaikan bug Tahap 2 3.click (matchedVideo), rotasi
   keyword niche tanpa pengulangan di 2.yt, hindari target
   3.click yang baru dipakai, pindai + lompat ke penanda
   jeda iklan (.ytp-ad-marker), dan jeda acak di 1.agre.
   Rincian + bukti: V3-BUILD.md §19.

Tidak ada solver captcha di sini:
bila halaman blokir Google (/sorry/) terdeteksi, run dihentikan
dengan ended="captcha" supaya pemanggil mem-probe YouTube
(Ron 8 Des 2026: IP tidak di-FLAG — dipertahankan bila YT bisa
dibuka, rotasi tanpa FLAG bila tidak) — captcha tidak pernah
dipecahkan.

Pakai:
    python3 uiv_runner.py --loops 6 \
        --data-dir /path/ke/file-data \
        --master flow_master_full.js.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

import quickjs  # noqa: E402

import anticaptcha  # noqa: E402
import atomic_json  # noqa: E402
import data_files  # noqa: E402
import shopsocks_client  # noqa: E402
import uiv_script4  # noqa: E402
import watchdog as watchdog_mod  # noqa: E402
from socks_relay import SocksRelay  # noqa: E402

UNDEFINED = "__UIV_UNDEFINED_9f3k__"
RUN_LOG = Path(__file__).resolve().parent / "uiv-run-log.txt"
RAW_SESSION = (Path(__file__).resolve().parent / "shopsocks_raw.json")
# 29 Nov 2026: pindah dari /tmp (tempfile.gettempdir()) ke folder
# bot-v3 — /tmp hilang saat VM restart, itu yang bikin fallback sesi
# mati 29 Nov 01:45. Ditulis fetch_proxy.py, dibaca di main() bila
# --proxy-url tidak diberikan.
PROFILE_DIR = Path(__file__).resolve().parent / "profile-uiv"
RUN_CAP_SECONDS = 90 * 60

# Deteksi halaman stuck (build .33, permintaan pengguna 2026-10-30):
# saat loop berjalan, bila heartbeat kemajuan driver lebih tua dari
# STUCK_THRESHOLD_S detik, halaman di-refresh dan script diulang
# dari awal loop — maks STUCK_MAX_RECOVERY kali per sesi. Tahap
# eskalasi (tab ditutup paksa) menunggu STUCK_ESCALATE_S detik
# setelah penandaan bila worker terjebak di satu panggilan.
STUCK_THRESHOLD_S = 240
# Perbaikan tekanan 12 browser (11 Des 2026 malam, sesudah
# R3): eskalasi lebih sabar. R3 membunuh sesi terlalu cepat —
# 26 stuck -> 24 loop gagal "browser tertutup"; panggilan
# protokol di bawah beban 12 browser sering lepas sendiri
# 60-180 dtk, tapi v4 memberi tahap 1 hanya 25 dtk sebelum
# tahap 2 dan 25 dtk lagi sebelum bunuh proses. Sekarang:
# tahap 1 menunggu 90 dtk (STUCK_ESCALATE_S) sesudah flag,
# tahap 2 menunggu ESCALATE_STAGE1_WAIT_S, bunuh proses
# (tahap 3) menunggu ESCALATE_STAGE2_WAIT_S lagi. Hang pada
# evaluate:sig (panggilan kita sendiri) dapat grace khusus
# SIG_HANG_GRACE_S tanpa tutup tab — protokol sibuk, bukan
# halaman mati.
STUCK_ESCALATE_S = 90
STUCK_MAX_RECOVERY = 3
ESCALATE_STAGE1_WAIT_S = 90
ESCALATE_STAGE2_WAIT_S = 150
SIG_HANG_GRACE_S = 120
# Panggilan protokol level window yang di bawah beban sering
# kembali sendiri dalam 60-180 dtk: beri tambahan jendela
# sebelum tahap 1 bila diagnosisnya panggilan ini.
ESCALATE_SLOW_OPS = ("resize", "goto", "evaluate:sig")
ESCALATE_SLOW_OP_GRACE_S = 60

# --- Tekanan protokol: sampling tanda tangan adaptif -------
# R3: evaluate:sig menggantung 8x — sampling tiap 4 dtk di
# 12 browser = 180 evaluate/mnt hanya untuk tanda tangan,
# ditambah pindai consent tiap 2,5 dtk (puluhan panggilan
# locator per pindai) dan polling find tiap 0,25 dtk.
# Interval sig kini adaptif: basis 12 dtk, melambat ke
# 30/45 dtk saat evaluate sig sendiri lambat (tanda
# protokol jenuh), dan sig dilewati bila evaluate makro
# baru saja sukses (jalur makro sudah memberi data segar).
SIG_BASE_INTERVAL_S = 12.0
SIG_SLOW_INTERVAL_S = 30.0
SIG_VERY_SLOW_INTERVAL_S = 45.0
SIG_SLOW_DURATION_S = 1.2
SIG_VERY_SLOW_DURATION_S = 2.5
CONSENT_RESCAN_S = 25.0


def _sig_interval_next(current: float, duration_s: float) -> float:
    """Interval sampling sig berikutnya dari durasi evaluate
    sig terakhir (murni, untuk tes). Lambat -> melambat;
    cepat -> pulih bertahap ke basis."""
    if duration_s >= SIG_VERY_SLOW_DURATION_S:
        return SIG_VERY_SLOW_INTERVAL_S
    if duration_s >= SIG_SLOW_DURATION_S:
        return max(current, SIG_SLOW_INTERVAL_S)
    if current > SIG_BASE_INTERVAL_S:
        return max(SIG_BASE_INTERVAL_S,
                   current - (current - SIG_BASE_INTERVAL_S) / 2)
    return SIG_BASE_INTERVAL_S


def _consent_scan_due(now: float, last_scan: float,
                      url: str, last_url: str) -> bool:
    """Pindai consent hanya bila URL berubah sejak pindai
    terakhir (banner consent muncul saat navigasi) atau
    sudah CONSENT_RESCAN_S sejak pindai terakhir."""
    if url != last_url:
        return True
    return (now - last_scan) >= CONSENT_RESCAN_S


def _escalation_wait(stage: int) -> float:
    """Jeda sesudah tahap eskalasi `stage` sebelum tahap
    berikutnya (murni, untuk tes)."""
    if stage <= 1:
        return ESCALATE_STAGE1_WAIT_S
    return ESCALATE_STAGE2_WAIT_S

# --- v8 (9 Des 2026, audit 3 isu PC): batas keras fase gerbang ---
# Satu cek Pixelscan maks 60 dtk; seluruh fase gerbang per profile
# maks 3 cek dan <=180 dtk. Sesudah batas: run LANJUT dengan
# peringatan tercatat (strict tidak lagi menggantung selamanya).
PIXELSCAN_CHECK_TIMEOUT_S = 60
PIXELSCAN_GATE_BUDGET_S = 180
PIXELSCAN_MAX_CHECKS = 3
PIXELSCAN_PROGRESS_LOG_S = 10
GATE_STALE_RECOVERY_S = 60
# Cap per-loop makro (di samping cap sesi 90 mnt): satu iterasi
# 1.agre+2.yt+3.click tidak boleh berjalan tanpa batas. Nilai
# 75 mnt: loop sah terukur 45-50 mnt di uji folder-fresh v8
# (video 2350 dtk ditonton 54% + video kedua + 3.click), jadi
# cap harus di atas durasi loop sah terpanjang yang wajar
# tetapi tetap di bawah cap sesi.
LOOP_CAP_SECONDS = 75 * 60
FIND_MAX_TIMEOUT_S = 120
ELEMENT_BOX_TIMEOUT_MS = 2000

# --- v8: parameter human behavior (satu blok bernama, audit) ---
# Prinsip ghost-cursor/WindMouse (RISET-GITHUB-V8.md): kontrol
# Bezier SATU sisi garis, timing Fitts's Law, overshoot hanya
# target jauh, tremor mereda ke ~0 dekat target, titik klik acak
# ber-padding di dalam elemen, hesitate sebelum klik.
# Humanize launch Camoufox TIDAK diaktifkan (keputusan v8):
# jalur UI.Vision tidak terjangkau humanize launcher, dan
# melapis humanize di atas kurva sendiri = jalur ganda.
HUMAN_OVERSHOOT_THRESHOLD_PX = 500
HUMAN_OVERSHOOT_PX = (4, 10)
HUMAN_OVERSHOOT_PROB = 0.5
HUMAN_TREMOR_MAX_PX = 3.0
HUMAN_CLICK_PADDING_FRAC = 0.18
HUMAN_HESITATE_S = (0.08, 0.45)
HUMAN_PRESS_S = (0.05, 0.16)
HUMAN_ACTION_GAP_S = (0.05, 0.30)
HUMAN_LONG_PAUSE_S = (1.5, 4.0)
HUMAN_LONG_PAUSE_PROB = 0.06
HUMAN_TYPE_CHAR_S = (0.035, 0.11)
HUMAN_TYPE_WORD_PAUSE_S = (0.08, 0.30)
HUMAN_TYPE_BURST_PAUSE_S = (0.25, 0.70)
HUMAN_TYPO_PROB = 0.08
HUMAN_SCROLL_TICK_PX = (60, 220)
HUMAN_SCROLL_TICK_GAP_S = (0.03, 0.12)
HUMAN_SCROLL_REVERSE_PROB = 0.12
HUMAN_DWELL_S = (0.3, 1.4)
HUMAN_FITTS_A_S = 0.12
HUMAN_FITTS_B_S = 0.18

# --- v8: geo fallback negara proxy -> (timezone, locale, lat, lon) ---
GEO_FALLBACK = {
    "US": ("America/New_York", "en-US", 39.8283, -98.5795),
    "CA": ("America/Toronto", "en-CA", 56.1304, -106.3468),
    "GB": ("Europe/London", "en-GB", 54.0, -2.5),
    "UK": ("Europe/London", "en-GB", 54.0, -2.5),
    "DE": ("Europe/Berlin", "de-DE", 51.1657, 10.4515),
    "TH": ("Asia/Bangkok", "th-TH", 15.87, 100.9925),
}
GEO_FALLBACK_DEFAULT = ("UTC", "en-US", 0.0, 0.0)


def geo_fallback_for(country_code=None, locale=None):
    """(timezone, locale, lat, lon) fallback dari negara proxy.

    Dipakai bila geoip Camoufox tidak tersedia / lookup gagal:
    run tidak gagal, geo tetap selaras negara proxy."""
    cc = str(country_code or "").strip().upper()
    if not cc and locale:
        parts = str(locale).replace("_", "-").split("-")
        if len(parts) > 1:
            cc = parts[-1].strip().upper()
    return GEO_FALLBACK.get(cc, GEO_FALLBACK_DEFAULT)


def human_fitts_duration_s(distance_px, target_width_px=40):
    """Durasi gerak mouse menurut Fitts's Law (detik)."""
    import math as _math
    w = max(float(target_width_px or 40), 4.0)
    d = max(float(distance_px or 0), 0.0)
    return HUMAN_FITTS_A_S + HUMAN_FITTS_B_S * _math.log2(d / w + 1.0)


def human_click_point(box, rng):
    """Titik klik acak di dalam elemen dengan padding tepi.

    box: dict x/y/width/height (bounding_box Playwright).
    Mengembalikan (x, y) int yang selalu di dalam elemen dan
    berjarak >= padding fraksi dari tepi."""
    x0 = float(box["x"]); y0 = float(box["y"])
    w = max(float(box["width"]), 1.0); h = max(float(box["height"]), 1.0)
    pad = HUMAN_CLICK_PADDING_FRAC
    fx = rng.uniform(pad, 1.0 - pad) if w > 4 else 0.5
    fy = rng.uniform(pad, 1.0 - pad) if h > 4 else 0.5
    return (int(round(x0 + w * fx)), int(round(y0 + h * fy)))


def human_mouse_path(sx, sy, tx, ty, rng, target_width_px=40):
    """Jalur mouse manusiawi: daftar (x, y, jeda_detik).

    Bezier kubik dengan kedua titik kontrol di SATU sisi garis
    start->target (ghost-cursor), profil kecepatan lonceng
    (akselerasi-deselerasi), tremor diskalakan jarak tersisa
    dan mereda ke ~0 di target, overshoot hanya bila jarak >
    HUMAN_OVERSHOOT_THRESHOLD_PX lalu koreksi melambat.
    Jumlah langkah + total durasi dari Fitts's Law."""
    import math as _math
    dx = tx - sx; dy = ty - sy
    dist = _math.hypot(dx, dy)
    dur = human_fitts_duration_s(dist, target_width_px)
    steps = max(4, min(60, int(dist / 8) + 6))
    # Normal garis; sisi dipilih SEKALI agar kurva tidak "wonky".
    if dist > 0:
        nx, ny = -dy / dist, dx / dist
    else:
        nx, ny = 0.0, 0.0
    side = rng.choice([-1, 1])
    spread = min(60.0, dist * 0.18) * side
    c1 = (sx + dx * rng.uniform(0.2, 0.4) + nx * spread * rng.uniform(0.4, 1.0),
          sy + dy * rng.uniform(0.2, 0.4) + ny * spread * rng.uniform(0.4, 1.0))
    c2 = (sx + dx * rng.uniform(0.6, 0.85) + nx * spread * rng.uniform(0.2, 0.8),
          sy + dy * rng.uniform(0.6, 0.85) + ny * spread * rng.uniform(0.2, 0.8))
    pts = []
    for i in range(1, steps + 1):
        t = i / steps
        # Easing lonceng kecepatan: smoothstep (turunan 0 di ujung).
        e = t * t * (3 - 2 * t)
        # Bezier kubik dievaluasi pada e agar kerapatan titik
        # mengikuti profil kecepatan.
        mt = 1 - e
        x = (mt**3 * sx + 3 * mt * mt * e * c1[0]
             + 3 * mt * e * e * c2[0] + e**3 * tx)
        y = (mt**3 * sy + 3 * mt * mt * e * c1[1]
             + 3 * mt * e * e * c2[1] + e**3 * ty)
        # Tremor mereda: amplitudo ~ jarak tersisa, ~0 di target.
        amp = HUMAN_TREMOR_MAX_PX * (1 - e)
        if amp > 0.15:
            x += rng.uniform(-amp, amp)
            y += rng.uniform(-amp, amp)
        pts.append((int(round(x)), int(round(y)), dur / steps))
    if dist > HUMAN_OVERSHOOT_THRESHOLD_PX \
            and rng.random() < HUMAN_OVERSHOOT_PROB:
        ox = tx + rng.randint(*HUMAN_OVERSHOOT_PX) * (1 if dx >= 0 else -1)
        oy = ty + rng.randint(2, 6) * (1 if dy >= 0 else -1)
        pts.append((int(ox), int(oy), rng.uniform(0.03, 0.07)))
        pts.append((int(tx), int(ty), rng.uniform(0.05, 0.12)))
    return pts


def _tab_url_blocked(url: str):
    """Alasan tab tidak boleh diadopsi makro, atau None bila boleh.

    v8 (isu 3): tab setting/preferences/lokasi tidak pernah
    menjadi tab script. Skema internal browser + host/path
    pengaturan Google diblokir; tab http(s) biasa boleh."""
    u = str(url or "").strip()
    if not u:
        return None
    low = u.lower()
    for scheme in ("about:", "chrome:", "moz-extension:",
                   "view-source:", "data:", "file:"):
        if low.startswith(scheme):
            return f"skema {scheme}"
    try:
        parsed = urlparse(u)
    except Exception:
        return "url tidak terbaca"
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()
    if host in ("myaccount.google.com", "consent.google.com",
                "maps.google.com", "accounts.google.com"):
        return f"host pengaturan {host}"
    if "google." in host and (
            path.startswith(("/settings", "/preferences", "/maps"))
            or "/site-settings" in path):
        return f"path pengaturan {path}"
    if path in ("/settings", "/preferences") and "google" in host:
        return f"path pengaturan {path}"
    return None

# Tontonan video 50-80% durasi (perintah Ron 2026-11-27): blok hitung
# watchSeconds di macro 2.yt diganti pada naskah yang DIGABUNG
# (load_script) — file macro di disk TIDAK diubah. Blok lama:
#   let watchSeconds;
#   if (actual <= 600) { watchSeconds = actual; }
#   else { watchSeconds = Math.min(actual, randomInt(11,15)*60+...); }
# diganti dengan 50-80% acak dari durasi total. Bila blok tidak
# ditemukan, naskah jalan apa adanya (macro mungkin sudah diubah
# pengguna) — run_flow mencatat peringatan di log.
_WATCH_BLOCK_RE = re.compile(
    r"let watchSeconds;\s*"
    r"if \(actual <= 600\) \{\s*watchSeconds = actual;\s*\} else \{\s*"
    r"watchSeconds = Math\.min\(actual, randomInt\(11, 15\) \* 60 "
    r"\+ randomInt\(0, 59\)\);\s*\}",
    re.DOTALL)
_WATCH_REPLACEMENT = (
    "let watchSeconds;\n"
    "  // V3 runtime (Ron 2026-11-27): tonton 50-80% durasi, "
    "bukan penuh.\n"
    "  watchSeconds = Math.max(1, Math.round(actual * "
    "(0.5 + Math.random() * 0.3)));")
# Penanda di naskah gabungan: ada = transform aktif untuk run ini.
WATCH_FRACTION_MARKER = "tonton 50-80% durasi"


def apply_watch_fraction(script: str) -> str:
    """Ganti blok watchSeconds -> tonton 50-80% durasi (runtime).

    Mengembalikan naskah baru. Bila blok lama tidak ditemukan,
    naskah dikembalikan apa adanya (tanpa error)."""
    return _WATCH_BLOCK_RE.sub(
        lambda _m: _WATCH_REPLACEMENT, script, count=1)


# Sempurnain 3.click (Ron 2026-11-29: "klik sponsor itu... bisa
# sempurnain script 3.click itu nggak"). Diagnosis dari kode pusaka
# + bukti live 27-29 Nov:
#   - jendela cek iklan cuma 4 detik (minWaitSeconds = 4 di
#     handleAdSlot): pre-roll sering telat nempel di proxy
#     residential, jadi 3 dari 4 run penuh 27 Nov berakhir NO AD.
#   - kalau slot #1 tidak ada iklan, macro langsung lanjut nonton
#     video utama dan TIDAK PERNAH cek iklan lagi — padahal mid-roll
#     muncul di tengah tontonan (terbukti di 2.yt attempt 4).
#   - begitu iklan muncul (Laval 29 Nov, tes fokus Verb T),
#     klik sponsor + jelajah pengiklan sudah TERBUKTI jalan — jadi
#     yang disempurnakan adalah PELUANG ketemu iklan, bukan kliknya.
# Transform runtime (file macro di disk TIDAK diubah), dua bagian:
#   1. jendela cek 4 -> 15 detik (slot #1 dan #2 sama-sama dapat).
#   2. di fase nonton video utama (180-300 dtk), tiap tick cek
#     getAdStatus(); bila iklan muncul -> handleAdSlot(3)
#     (klik sponsor + jelajah + resume + skip, seperti slot biasa).
# Tiap bagian hanya diterapkan bila jangkarnya muncul TEPAT SATU
# kali di naskah gabungan; bila tidak, bagian itu dilewati diam-diam
# (macro mungkin sudah diubah pengguna) dan log mencatatnya.
ADCLICK_WINDOW_MARKER = "jendela cek iklan 15 detik"
ADCLICK_WATCH_MARKER = "cek iklan mid-roll saat menonton"
_ADCLICK_WINDOW_OLD = "const minWaitSeconds = 4;"
_ADCLICK_WINDOW_NEW = (
    "const minWaitSeconds = 15;\n"
    "  // V3 runtime (Ron 2026-11-29): jendela cek iklan 15 detik "
    "(dulu 4) — pre-roll sering telat nempel di proxy residential.")
_ADCLICK_WATCH_ANCHOR = "if (watchTick % 5 === 1 || watchTick === 1) {"
_ADCLICK_WATCH_INJECTION = (
    "  // V3 runtime (Ron 2026-11-29): cek iklan mid-roll saat "
    "menonton — kalau iklan muncul di tengah video utama, tangani "
    "seperti slot iklan (klik sponsor), bukan dilewati.\n"
    "  try {\n"
    "    const wAd = getAdStatus();\n"
    "    if (wAd && wAd.isAd) {\n"
    "      uiv.log('Iklan terdeteksi saat menonton video utama — "
    "memproses slot iklan...', 'green');\n"
    "      handleAdSlot(3);\n"
    "    }\n"
    "  } catch (e) {}\n")


def apply_adclick_boost(script: str) -> str:
    """Sempurnakan peluang klik sponsor 3.click (runtime).

    Mengembalikan naskah baru. Idempotent (penerapan kedua no-op)
    dan no-op per bagian bila jangkarnya tidak unik."""
    out = script
    if (ADCLICK_WINDOW_MARKER not in out
            and out.count(_ADCLICK_WINDOW_OLD) == 1):
        out = out.replace(_ADCLICK_WINDOW_OLD, _ADCLICK_WINDOW_NEW, 1)
    if (ADCLICK_WATCH_MARKER not in out
            and out.count(_ADCLICK_WATCH_ANCHOR) == 1):
        out = out.replace(
            _ADCLICK_WATCH_ANCHOR,
            _ADCLICK_WATCH_INJECTION + _ADCLICK_WATCH_ANCHOR, 1)
    return out


# Mancing iklan (Ron 2026-11-29: "bikin script yang bisa mancing
# iklan nya keluar"). Mekanisme: tiap load halaman YouTube
# menjalankan lelang iklan BARU — jadi video yang sama bisa
# beriklan di load ke-2/ke-3 walau load pertama kosong. Bila
# handleAdSlot tidak menemukan iklan dalam jendela cek, video
# di-reload (uiv.goto ke URL kanonis watch?v=<id target>, bukan
# location.reload() — evaluate reload rawan "execution context
# destroyed" di Playwright) lalu dipantau lagi, maks 2 reload.
# Batas jujur: video/channel yang TIDAK dimonetisasi tidak akan
# beriklan di load mana pun — mancing tidak bisa memaksa iklan
# keluar dari video seperti itu; itu ranah retry video lain /
# target populer (langkah berikut, belum dibangun).
# Transform runtime (file macro di disk TIDAK diubah); hanya
# diterapkan bila jangkar blok no-ad muncul TEPAT SATU kali.
ADLURE_MARKER = "mancing iklan"
_ADLURE_OLD = (
    "  if (!adInfo.isAd) {\n"
    "    uiv.log(`Tidak terdeteksi Iklan pada slot #${adNum}.`, "
    "'blue');\n"
    "    return false;\n"
    "  }")
_ADLURE_NEW = (
    "  if (!adInfo.isAd) {\n"
    "    // V3 runtime (Ron 2026-11-29): mancing iklan — tiap load "
    "halaman menjalankan lelang iklan baru. Kalau slot ini kosong, "
    "reload video (maks 2x) lalu pantau lagi.\n"
    "    for (let lure = 1; lure <= 2 && !adInfo.isAd; lure++) {\n"
    "      uiv.log(`Tidak ada iklan — mancing ulang (reload "
    "${lure}/2)...`, 'blue');\n"
    "      uiv.goto('https://www.youtube.com/watch?v=' + "
    "targetVideoId);\n"
    "      pause(2500, 4000);\n"
    "      uiv.evaluate(`\n"
    "        const v = document.querySelector('video');\n"
    "        if (v && v.paused) v.play();\n"
    "      `);\n"
    "      pause(1000, 2000);\n"
    "      uiv.log(`Memantau kemunculan Iklan #${adNum} setelah "
    "reload...`, 'blue');\n"
    "      const lureStart = Date.now();\n"
    "      while ((Date.now() - lureStart) < (minWaitSeconds * "
    "1000)) {\n"
    "        adInfo = getAdStatus();\n"
    "        if (adInfo.isAd) break;\n"
    "        uiv.sleep(pollInterval);\n"
    "      }\n"
    "    }\n"
    "    if (!adInfo.isAd) {\n"
    "      uiv.log(`Tidak terdeteksi Iklan pada slot #${adNum} "
    "setelah mancing.`, 'blue');\n"
    "      return false;\n"
    "    }\n"
    "  }")


def apply_ad_lure(script: str) -> str:
    """Mancing iklan 3.click: reload video bila slot kosong (runtime).

    Mengembalikan naskah baru. Idempotent dan no-op bila jangkar
    tidak unik."""
    if ADLURE_MARKER in script:
        return script
    if script.count(_ADLURE_OLD) != 1:
        return script
    return script.replace(_ADLURE_OLD, _ADLURE_NEW, 1)


# Perbaikan pause video 3.click (Ron 2026-12-07: "beberapa kali
# video ke pause — mungkin bug?"). Bukti log iterasi: posisi video
# utama macet 0s sepanjang tontonan pada iterasi yang mengalami
# reload mancing iklan (korelasi 5/5 sampel: reload>=1 -> posisi 0;
# reload=0 -> posisi maju). Akar: reload menghilangkan aktivasi
# pengguna di dokumen -> Firefox menolak autoplay bersuara ->
# video diam di 0:00; resume makro lama (v.play() lewat evaluate)
# ikut ditolak karena tanpa aktivasi. Ditambah transisi autoplay
# membuang 180 dtk: klik JS pada ikon up-next tidak menavigasi dan
# video yang berhenti di target 50-80% tidak memicu auto-advance.
# Perbaikan (runtime, pusaka tidak diubah): resume = klik ASLI
# (mouse) di pemutar saat paused (aktivasi nyata -> play diterima),
# verifikasi posisi maju; transisi autoplay = klik Next ASLI segera
# + tunggu URL berubah (klik JS hanya fallback).
# v2 (verifikasi live 7 Des 16:10 WIB, iter-001-151548 re-run
# putaran 7): v1 SEBAGIAN — transisi 180 dtk -> 37-44 dtk dan
# autoplay-2/3 posisi maju, TAPI posisi video utama tetap 0s/257s
# sepanjang 220 dtk sesudah 2x reload tanpa iklan (autoplay-1 ikut
# 0s), klik Next asli 3/3 tidak menavigasi (kontrol auto-hide),
# dan blok play JS seksi 6 makro tidak tersentuh v1. Kontras:
# iter-002-160348 jalur iklan (klik Resume/Skip asli) posisi maju
# 1s->32s. v2 menutup tiga celah itu + log [resume] tiap aksi.
# v3 (verifikasi live 7 Des 17:05 WIB, iter-001-164532): v2
# LOLOS video utama (resume klik asli tombol play besar
# 0s->2s, posisi 3s->144s sesudah 2x reload tanpa iklan) dan
# autoplay (AP1 0s->96s, AP2 0s->47s), waktu transisi 23/22
# dtk (<30) — TAPI klik Next asli tidak pernah terjadi:
# lookup rect .ytp-next-button kosong 6/6 transisi (v1 x4 +
# v2 x2), selalu fallback JS yang menavigasi. v3 mengganti
# transisi: loop probe+wiggle (maks 6x) + diagnostik
# [transisi] (kandidat/rect/autohide/hit-test), klik asli
# hanya bila rect valid + hit lolos; fallback Shift+N asli
# -> klik asli Up-next non-iklan -> klik JS terakhir.
# v4 (verifikasi live 7 Des 17:56 WIB, iter-002-172636): v3
# LOLOS video utama + autoplay, transisi 22/23/31 dtk, TAPI
# klik Next asli 0/3 — probe 18/18 kandidat=1 rect0=0x0
# autohide=false; Shift+N yang menavigasi (JS 0x). v4:
# tangga pemunculan (hover dwell + klik asli tengah video
# aman + strip kontrol) + kandidat endscreen/aria-label +
# diagnostik gaya terhitung.
# v5 (verifikasi live 7 Des 18:44 WIB, iter-003-181605): v4
# LOLOS video utama (resume 0s->1s, Posisi 3s->232s habis
# sesudah 2x reload) + autoplay AP1 0->111 AP2 0->74 +
# transisi 18/19 dtk, TAPI klik Next asli 0/2 — probe 8/8
# disp=none rect0=0x0 offp=false; tangga v4 jalan penuh
# dan kontrol terbukti muncul (autohide true->false), jadi
# akar bukan autohide: YouTube menyembunyikan tombol Next
# itu sendiri (hipotesis: toggle autoplay OFF). v5: probe
# membaca atog + pw/ph; klik asli toggle autoplay bila
# off; klik asli Up-next sebelum Shift+N.
PLAYBACK_RESUME_MARKER = "resumePlaybackReal (fix pause 7 Des)"
_PB_HELPER_ANCHOR = "const b = uiv.browser;"
_PB_HELPER = (
    "const b = uiv.browser;\n"
    "\n"
    "// V3 runtime (Ron 2026-12-07): resumePlaybackReal (fix pause 7 Des).\n"
    "// Reload slot iklan menghilangkan aktivasi pengguna -> Firefox\n"
    "// menolak autoplay bersuara -> video diam di 0:00 dan v.play() JS\n"
    "// ikut ditolak. Resume yang benar: klik ASLI di pemutar saat\n"
    "// paused (bukan saat iklan tayang), lalu verifikasi posisi maju.\n"
    "// v2 (verifikasi live 7 Des 16:10, iter-001-151548): v1 belum\n"
    "// cukup — posisi video utama tetap 0s/257s sepanjang 220 dtk\n"
    "// sesudah 2x reload tanpa iklan, autoplay-1 ikut macet 0s,\n"
    "// sedangkan jalur iklan (klik Resume/Skip asli) posisi maju.\n"
    "// v2: klik tombol play besar/play-button (bukan hanya tengah\n"
    "// video), mouse-move dulu untuk memunculkan kontrol, deteksi\n"
    "// macet paused=false (nudge pause-play asli), log tiap aksi\n"
    "// supaya verifikasi berikutnya konklusif.\n"
    "let _pbLastT = -1;\n"
    "let _pbStallTicks = 0;\n"
    "let _pbApLastT = -1;\n"
    "let _pbApStallTicks = 0;\n"
    "const _pbReadState = () => {\n"
    "  const raw = uiv.evaluate(`\n"
    "    (() => {\n"
    "      const v = document.querySelector('video');\n"
    "      if (!v) return JSON.stringify({ paused: true, t: 0, ad: false, cx: 0, cy: 0, px: 0, py: 0, lx: 0, ly: 0 });\n"
    "      const player = document.querySelector('#movie_player, .html5-video-player');\n"
    "      const ad = player ? (player.classList.contains('ad-showing') || player.classList.contains('ad-interrupting')) : false;\n"
    "      const vr = v.getBoundingClientRect();\n"
    "      const pb = document.querySelector('.ytp-play-button');\n"
    "      const pr = pb ? pb.getBoundingClientRect() : null;\n"
    "      const lb = document.querySelector('.ytp-large-play-button');\n"
    "      const lr = lb ? lb.getBoundingClientRect() : null;\n"
    "      const vis = (r) => r && r.width >= 5 && r.height >= 5 && r.bottom > 0 && r.right > 0;\n"
    "      return JSON.stringify({\n"
    "        paused: Boolean(v.paused), t: Math.floor(v.currentTime || 0), ad: ad,\n"
    "        cx: Math.round(vr.left + vr.width / 2), cy: Math.round(vr.top + vr.height / 2),\n"
    "        px: vis(pr) ? Math.round(pr.left + pr.width / 2) : 0, py: vis(pr) ? Math.round(pr.top + pr.height / 2) : 0,\n"
    "        lx: vis(lr) ? Math.round(lr.left + lr.width / 2) : 0, ly: vis(lr) ? Math.round(lr.top + lr.height / 2) : 0\n"
    "      });\n"
    "    })()\n"
    "  `);\n"
    "  return raw ? JSON.parse(raw) : { paused: true, t: 0, ad: false, cx: 0, cy: 0, px: 0, py: 0, lx: 0, ly: 0 };\n"
    "};\n"
    "const resumePlaybackReal = (stallNudge) => {\n"
    "  for (let attempt = 0; attempt < 3; attempt++) {\n"
    "    const st = _pbReadState();\n"
    "    if (st.ad) { pause(1500, 2500); continue; }\n"
    "    if (!st.paused && !stallNudge) return true;\n"
    "    let tx = st.cx, ty = st.cy, what = 'tengah video';\n"
    "    if (st.paused && st.lx > 0) { tx = st.lx; ty = st.ly; what = 'tombol play besar'; }\n"
    "    else if (st.px > 0) { tx = st.px; ty = st.py; what = 'tombol play'; }\n"
    "    if (attempt === 2) { tx = st.cx; ty = st.cy; what = 'tengah video (percobaan akhir)'; }\n"
    "    if (!(tx > 0 && ty > 0)) { pause(1000, 1800); continue; }\n"
    "    b.mouse.move(tx, ty);\n"
    "    pause(400, 900);\n"
    "    b.click(tx, ty);\n"
    "    uiv.log(`[resume] klik asli ${what} (${tx},${ty}) percobaan ${attempt + 1} — paused=${st.paused} t=${st.t}s${stallNudge ? ' (nudge macet)' : ''}`, 'blue');\n"
    "    if (!st.paused && stallNudge) {\n"
    "      pause(900, 1400);\n"
    "      b.click(tx, ty);\n"
    "    }\n"
    "    pause(1500, 2500);\n"
    "    const after = _pbReadState();\n"
    "    if (after.t > st.t) {\n"
    "      uiv.log(`[resume] posisi maju ${st.t}s -> ${after.t}s`, 'green');\n"
    "      return true;\n"
    "    }\n"
    "    if (!after.paused) {\n"
    "      pause(1500, 2500);\n"
    "      const a2 = _pbReadState();\n"
    "      if (a2.t > st.t) {\n"
    "        uiv.log(`[resume] posisi maju ${st.t}s -> ${a2.t}s (cek kedua)`, 'green');\n"
    "        return true;\n"
    "      }\n"
    "    }\n"
    "  }\n"
    "  uiv.evaluate(`const v = document.querySelector('video'); if (v && v.paused) v.play();`);\n"
    "  uiv.log('[resume] GAGAL: posisi tidak maju sesudah klik asli (fallback JS dipakai)', 'orange');\n"
    "  return false;\n"
    "};")
_PB_MAIN_OLD = (
    "// Jika tidak sengaja terhenti/paused, lanjutkan pemutaran\n"
    "  if (status.paused) {\n"
    "    uiv.evaluate(`\n"
    "      const v = document.querySelector('video');\n"
    "      if (v && v.paused) v.play();\n"
    "    `);\n"
    "  }\n")
_PB_MAIN_NEW = (
    "// Jika tidak sengaja terhenti/paused, lanjutkan pemutaran\n"
    "  // (fix pause 7 Des v2: klik asli + deteksi macet posisi)\n"
    "  if (status.currentTime === _pbLastT && !status.ended) { _pbStallTicks++; } else { _pbStallTicks = 0; }\n"
    "  _pbLastT = status.currentTime;\n"
    "  if (status.paused) {\n"
    "    resumePlaybackReal(false);\n"
    "    _pbStallTicks = 0;\n"
    "  } else if (_pbStallTicks >= 2) {\n"
    "    uiv.log(`Posisi video utama macet di ${status.currentTime}s (paused=false) — nudge pause-play asli...`, 'orange');\n"
    "    resumePlaybackReal(true);\n"
    "    _pbStallTicks = 0;\n"
    "  }\n")
_PB_ENSURE_OLD = (
    "// Pastikan video auto-play baru mulai diputar\n"
    "  uiv.evaluate(`\n"
    "    const v = document.querySelector('video');\n"
    "    if (v && v.paused) v.play();\n"
    "  `);\n"
    "  pause(1000, 2000);")
_PB_ENSURE_NEW = (
    "// Pastikan video auto-play baru mulai diputar (fix pause 7 Des\n"
    "  // v2: klik asli di pemutar + verifikasi posisi maju)\n"
    "  _pbApLastT = -1;\n"
    "  _pbApStallTicks = 0;\n"
    "  resumePlaybackReal(false);\n"
    "  pause(1000, 2000);")
_PB_AP_OLD = (
    "if (apStatus.paused) {\n"
    "      uiv.evaluate(`\n"
    "        const v = document.querySelector('video');\n"
    "        if (v && v.paused) v.play();\n"
    "      `);\n"
    "    }\n")
_PB_AP_NEW = (
    "if (apStatus.currentTime === _pbApLastT && !apStatus.ended) { _pbApStallTicks++; } else { _pbApStallTicks = 0; }\n"
    "    _pbApLastT = apStatus.currentTime;\n"
    "    if (apStatus.paused) {\n"
    "      resumePlaybackReal(false);\n"
    "      _pbApStallTicks = 0;\n"
    "    } else if (_pbApStallTicks >= 2) {\n"
    "      uiv.log(`[Auto-play ${autoPlayCount}] Posisi macet di ${apStatus.currentTime}s (paused=false) — nudge pause-play asli...`, 'orange');\n"
    "      resumePlaybackReal(true);\n"
    "      _pbApStallTicks = 0;\n"
    "    }\n")
_PB_TRANS_OLD = (
    "  // Catat URL video saat ini untuk mendeteksi kapan URL berpindah ke video baru\n"
    "  const currentVideoUrl = uiv.evaluate(`location.href`) || '';\n"
    "\n"
    "  // Batas waktu tunggu transisi video baru maksimal 3 menit\n"
    "  const transitionStart = Date.now();\n"
    "  let videoSwitched = false;\n"
    "\n"
    "  while (Date.now() - transitionStart < 180000) {\n"
    "    const checkState = uiv.evaluate(`\n"
    "      (() => {\n"
    "        const v = document.querySelector('video');\n"
    "        const href = location.href;\n"
    "        const upNextBtn = document.querySelector('.ytp-upnext-autoplay-icon, .ytp-next-button');\n"
    "        if (v && v.ended && upNextBtn) {\n"
    "          upNextBtn.click();\n"
    "        }\n"
    "        return JSON.stringify({\n"
    "          href: href,\n"
    "          isEnded: v ? Boolean(v.ended) : false,\n"
    "          isPaused: v ? Boolean(v.paused) : false\n"
    "        });\n"
    "      })()\n"
    "    `);\n"
    "\n"
    "    const st = checkState ? JSON.parse(checkState) : { href: '' };\n"
    "    if (st.href && st.href !== currentVideoUrl && st.href.includes('watch?v=')) {\n"
    "      videoSwitched = true;\n"
    "      break;\n"
    "    }\n"
    "\n"
    "    uiv.sleep(2000);\n"
    "  }\n"
    "\n"
    "  if (!videoSwitched) {\n"
    "    uiv.log(`[Auto-play ${autoPlayCount}] Video tidak berpindah secara otomatis, mencoba mengeklik tombol Next Video...`, 'orange');\n"
    "    uiv.evaluate(`\n"
    "      const nextBtn = document.querySelector('.ytp-next-button');\n"
    "      if (nextBtn) nextBtn.click();\n"
    "    `);\n"
    "    pause(2500, 4500);\n"
    "  }")
_PB_TRANS_NEW = (
    "  // Transisi (fix pause 7 Des v5): v4 terbukti live 7 Des\n"
    "  // 18:16-18:36 (iter-003-181605) \u2014 video utama LOLOS\n"
    "  // (resume klik play besar 0s->1s, Posisi 3s->232s habis\n"
    "  // sesudah 2x reload tanpa iklan), autoplay maju AP1\n"
    "  // 0s->111s AP2 0s->74s, transisi 18/19 dtk, TAPI klik\n"
    "  // Next asli 0/2: probe 8/8 kandidat=1 rect0=0x0\n"
    "  // disp=none offp=false best=tidak ada. Tangga v4 jalan\n"
    "  // penuh (hover dwell pemutar, klik asli tengah video 2x\n"
    "  // di AP2, hover strip) dan kontrol terbukti muncul\n"
    "  // (autohide true->false, klik tengah mengubah paused),\n"
    "  // tetapi .ytp-next-button tetap display:none persisten\n"
    "  // dan endscreen tidak pernah muncul \u2014 akar bukan\n"
    "  // autohide; YouTube menyembunyikan tombol Next itu\n"
    "  // sendiri, hipotesis terkuat toggle autoplay OFF.\n"
    "  // v5: probe membaca state toggle autoplay (atog) +\n"
    "  // ukuran player (pw/ph); tangga menyalakan toggle\n"
    "  // dengan klik ASLI bila off lalu probe ulang (Next/\n"
    "  // endscreen muncul sesudah autoplay on); klik asli\n"
    "  // Up-next sidebar dipindah SEBELUM Shift+N (manusia\n"
    "  // klik thumbnail berikutnya bila tombol Next tidak\n"
    "  // ada); Shift+N -> JS terakhir tetap fallback.\n"
    "  const currentVideoUrl = uiv.evaluate(`location.href`) || '';\n"
    "  pause(2000, 5000);\n"
    "  const _pbWaitNav = (budgetMs) => {\n"
    "    const t0 = Date.now();\n"
    "    while (Date.now() - t0 < budgetMs) {\n"
    "      const hrefNow = uiv.evaluate(`location.href`) || '';\n"
    "      if (hrefNow && hrefNow !== currentVideoUrl && hrefNow.includes('watch?v=')) return true;\n"
    "      uiv.sleep(700);\n"
    "    }\n"
    "    return false;\n"
    "  };\n"
    "  const _pbProbeNext = () => {\n"
    "    const raw = uiv.evaluate(`\n"
    "      (() => {\n"
    "        const player = document.querySelector('#movie_player, .html5-video-player');\n"
    "        const v = document.querySelector('video');\n"
    "        const autohide = player ? player.classList.contains('ytp-autohide') : false;\n"
    "        const hideCtl = player ? player.classList.contains('ytp-hide-controls') : false;\n"
    "        const pr = player ? player.getBoundingClientRect() : null;\n"
    "        const btns = document.querySelectorAll('.ytp-next-button');\n"
    "        const first = btns[0] || null;\n"
    "        const fr = first ? first.getBoundingClientRect() : null;\n"
    "        const cs = first ? getComputedStyle(first) : null;\n"
    "        const sels = ['.ytp-next-button', '.ytp-autonav-endscreen-upnext-button', '.ytp-upnext-autoplay-icon', 'button[aria-label^=\"Next\"]', 'a[aria-label^=\"Next\"]', 'button[aria-label^=\"Berikutnya\"]', 'a[aria-label^=\"Berikutnya\"]'];\n"
    "        let best = null;\n"
    "        for (const sel of sels) {\n"
    "          if (best && best.hit) break;\n"
    "          const els = document.querySelectorAll(sel);\n"
    "          els.forEach((btn) => {\n"
    "            const r = btn.getBoundingClientRect();\n"
    "            if (r.width >= 5 && r.height >= 5 && r.bottom > 0 && r.right > 0) {\n"
    "              const cx = Math.round(r.left + r.width / 2);\n"
    "              const cy = Math.round(r.top + r.height / 2);\n"
    "              const hitEl = document.elementFromPoint(cx, cy);\n"
    "              const hit = hitEl === btn || (hitEl && btn.contains(hitEl));\n"
    "              const cand = { x: cx, y: cy, w: Math.round(r.width), h: Math.round(r.height), hit: Boolean(hit), src: sel };\n"
    "              if (!best || (cand.hit && !best.hit)) best = cand;\n"
    "            }\n"
    "          });\n"
    "        }\n"
    "        const togEl = document.querySelector('.ytp-autonav-toggle-button') || document.querySelector('[class*=\"autonav-toggle\"]');\n"
    "        let atog = 'tidak ada';\n"
    "        let tog = null;\n"
    "        if (togEl) {\n"
    "          let chk = togEl.getAttribute('aria-checked');\n"
    "          if (chk === null) { const inner = togEl.querySelector('[aria-checked]'); chk = inner ? inner.getAttribute('aria-checked') : null; }\n"
    "          atog = chk === null ? '?' : String(chk);\n"
    "          const tr = togEl.getBoundingClientRect();\n"
    "          if (tr.width >= 5 && tr.height >= 5 && tr.bottom > 0 && tr.right > 0) {\n"
    "            const tx = Math.round(tr.left + tr.width / 2);\n"
    "            const ty = Math.round(tr.top + tr.height / 2);\n"
    "            const thit = document.elementFromPoint(tx, ty);\n"
    "            tog = { x: tx, y: ty, hit: Boolean(thit === togEl || (thit && togEl.contains(thit))) };\n"
    "          }\n"
    "        }\n"
    "        let csafe = false;\n"
    "        if (pr && pr.width > 0) {\n"
    "          const ccx = Math.round(pr.left + pr.width / 2);\n"
    "          const ccy = Math.round(pr.top + pr.height / 2);\n"
    "          const chit = document.elementFromPoint(ccx, ccy);\n"
    "          csafe = Boolean(chit && !chit.closest('a') && !chit.closest('.ytp-ce-element') && !chit.closest('.ytp-endscreen-content') && !chit.closest('ytd-compact-video-renderer'));\n"
    "        }\n"
    "        return JSON.stringify({\n"
    "          n: btns.length, autohide: autohide, hideCtl: hideCtl,\n"
    "          ended: v ? Boolean(v.ended) : false, paused: v ? Boolean(v.paused) : false,\n"
    "          fw: fr ? Math.round(fr.width) : -1, fh: fr ? Math.round(fr.height) : -1,\n"
    "          disp: cs ? cs.display : '?', vis: cs ? cs.visibility : '?', op: cs ? cs.opacity : '?',\n"
    "          offp: first ? Boolean(first.offsetParent) : false,\n"
    "          atog: atog, tog: tog,\n"
    "          best: best, csafe: csafe,\n"
    "          pcx: pr ? Math.round(pr.left + pr.width / 2) : 0,\n"
    "          pcy: pr ? Math.round(pr.top + pr.height / 2) : 0,\n"
    "          pbot: pr ? Math.round(pr.bottom) : 0, pleft: pr ? Math.round(pr.left) : 0,\n"
    "          pw: pr ? Math.round(pr.width) : 0, ph: pr ? Math.round(pr.height) : 0\n"
    "        });\n"
    "      })()\n"
    "    `);\n"
    "    return raw ? JSON.parse(raw) : { n: 0, autohide: false, hideCtl: false, ended: false, paused: false, fw: -1, fh: -1, disp: '?', vis: '?', op: '?', offp: false, atog: 'tidak ada', tog: null, best: null, csafe: false, pcx: 0, pcy: 0, pbot: 0, pleft: 0, pw: 0, ph: 0 };\n"
    "  };\n"
    "  let videoSwitched = false;\n"
    "  let nextClicked = false;\n"
    "  let _pbAttempt = 0;\n"
    "  const _pbTryNext = () => {\n"
    "    _pbAttempt++;\n"
    "    const p = _pbProbeNext();\n"
    "    uiv.log(`[Auto-play ${autoPlayCount}] [transisi] probe ${_pbAttempt}: kandidat=${p.n} rect0=${p.fw}x${p.fh} disp=${p.disp} vis=${p.vis} op=${p.op} offp=${p.offp} atog=${p.atog} pw=${p.pw}x${p.ph} autohide=${p.autohide} hideCtl=${p.hideCtl} ended=${p.ended} paused=${p.paused} csafe=${p.csafe} best=${p.best ? p.best.w + 'x' + p.best.h + '@(' + p.best.x + ',' + p.best.y + ') hit=' + p.best.hit + ' src=' + p.best.src : 'tidak ada'}`, 'blue');\n"
    "    if (p.best && p.best.hit) {\n"
    "      b.mouse.move(p.best.x, p.best.y);\n"
    "      pause(250, 550);\n"
    "      b.click(p.best.x, p.best.y);\n"
    "      uiv.log(`[Auto-play ${autoPlayCount}] Klik Next asli di (${p.best.x},${p.best.y}) percobaan ${_pbAttempt} via ${p.best.src}...`, 'blue');\n"
    "      nextClicked = true;\n"
    "    }\n"
    "    return p;\n"
    "  };\n"
    "  let _pbP = _pbTryNext();\n"
    "  const _pbTryToggle = () => {\n"
    "    if (nextClicked || _pbP.atog !== 'false' || !_pbP.tog || !_pbP.tog.hit) return;\n"
    "    b.mouse.move(_pbP.tog.x, _pbP.tog.y);\n"
    "    pause(350, 700);\n"
    "    b.click(_pbP.tog.x, _pbP.tog.y);\n"
    "    uiv.log(`[Auto-play ${autoPlayCount}] [transisi] klik asli toggle autoplay di (${_pbP.tog.x},${_pbP.tog.y}) \u2014 atog=false, menyalakan autoplay supaya tombol Next/endscreen muncul...`, 'blue');\n"
    "    pause(1500, 2500);\n"
    "    _pbP = _pbTryNext();\n"
    "  };\n"
    "  if (!nextClicked && _pbP.pcx > 0) {\n"
    "    uiv.log(`[Auto-play ${autoPlayCount}] [transisi] hover dwell pemutar untuk memunculkan kontrol...`, 'blue');\n"
    "    b.mouse.move(_pbP.pcx + Math.round((Math.random() * 2 - 1) * 50), _pbP.pcy + Math.round((Math.random() * 2 - 1) * 30));\n"
    "    pause(450, 750);\n"
    "    b.mouse.move(_pbP.pcx - Math.round(Math.random() * 80), _pbP.pcy + Math.round(Math.random() * 40));\n"
    "    pause(450, 750);\n"
    "    b.mouse.move(_pbP.pleft + 60 + Math.round(Math.random() * 100), _pbP.pbot - 20 - Math.round(Math.random() * 16));\n"
    "    pause(750, 1150);\n"
    "    _pbP = _pbTryNext();\n"
    "  }\n"
    "  _pbTryToggle();\n"
    "  if (!nextClicked && _pbP.pcx > 0 && !_pbP.ended && _pbP.csafe) {\n"
    "    b.mouse.move(_pbP.pcx, _pbP.pcy);\n"
    "    pause(300, 600);\n"
    "    b.click(_pbP.pcx, _pbP.pcy);\n"
    "    uiv.log(`[Auto-play ${autoPlayCount}] [transisi] klik asli tengah video (${_pbP.pcx},${_pbP.pcy}) untuk pause + munculkan kontrol...`, 'blue');\n"
    "    pause(850, 1350);\n"
    "    _pbP = _pbTryNext();\n"
    "  }\n"
    "  if (!nextClicked && _pbP.pcx > 0) {\n"
    "    uiv.log(`[Auto-play ${autoPlayCount}] [transisi] hover dwell strip kontrol bawah...`, 'blue');\n"
    "    b.mouse.move(_pbP.pleft + 45 + Math.round(Math.random() * 60), _pbP.pbot - 22 - Math.round(Math.random() * 12));\n"
    "    pause(1000, 1500);\n"
    "    b.mouse.move(_pbP.pleft + 90 + Math.round(Math.random() * 60), _pbP.pbot - 18 - Math.round(Math.random() * 12));\n"
    "    pause(600, 1000);\n"
    "    _pbP = _pbTryNext();\n"
    "  }\n"
    "  _pbTryToggle();\n"
    "  if (!nextClicked && _pbP.pcx > 0 && !_pbP.ended && _pbP.csafe) {\n"
    "    b.mouse.move(_pbP.pcx, _pbP.pcy);\n"
    "    pause(300, 600);\n"
    "    b.click(_pbP.pcx, _pbP.pcy);\n"
    "    uiv.log(`[Auto-play ${autoPlayCount}] [transisi] klik asli tengah video (${_pbP.pcx},${_pbP.pcy}) putaran kedua untuk munculkan kontrol...`, 'blue');\n"
    "    pause(850, 1350);\n"
    "    _pbP = _pbTryNext();\n"
    "  }\n"
    "  if (nextClicked) videoSwitched = _pbWaitNav(10000);\n"
    "  if (!videoSwitched) {\n"
    "    const _pbUpNext = () => {\n"
    "      const raw = uiv.evaluate(`\n"
    "        (() => {\n"
    "          const items = document.querySelectorAll('ytd-compact-video-renderer, yt-lockup-view-model');\n"
    "          for (const it of items) {\n"
    "            if (it.querySelector('ytd-ad-slot-renderer')) continue;\n"
    "            let isAd = false;\n"
    "            it.querySelectorAll('badge-shape, .yt-badge-shape__text, ytd-badge-supported-renderer').forEach((bd) => {\n"
    "              if (/^(Ad|Iklan|Sponsored|Bersponsor)$/i.test((bd.textContent || '').trim())) isAd = true;\n"
    "            });\n"
    "            if (isAd) continue;\n"
    "            const a = it.querySelector('a[href*=\"/watch?v=\"]');\n"
    "            if (!a) continue;\n"
    "            const r = a.getBoundingClientRect();\n"
    "            if (r.width < 20 || r.height < 20 || r.bottom <= 0 || r.top >= innerHeight) continue;\n"
    "            const cx = Math.round(r.left + r.width / 2);\n"
    "            const cy = Math.round(r.top + r.height / 2);\n"
    "            const hitEl = document.elementFromPoint(cx, cy);\n"
    "            if (hitEl === a || (hitEl && a.contains(hitEl))) return JSON.stringify({ x: cx, y: cy });\n"
    "          }\n"
    "          return '';\n"
    "        })()\n"
    "      `);\n"
    "      return raw ? JSON.parse(raw) : null;\n"
    "    };\n"
    "    let up = _pbUpNext();\n"
    "    if (!up) {\n"
    "      b.mouse.wheel(0, 350);\n"
    "      pause(600, 1100);\n"
    "      up = _pbUpNext();\n"
    "    }\n"
    "    if (up) {\n"
    "      b.mouse.move(up.x, up.y);\n"
    "      pause(400, 800);\n"
    "      b.click(up.x, up.y);\n"
    "      uiv.log(`[Auto-play ${autoPlayCount}] [transisi] klik asli Up-next di (${up.x},${up.y})...`, 'blue');\n"
    "      videoSwitched = _pbWaitNav(6000);\n"
    "    } else {\n"
    "      uiv.log(`[Auto-play ${autoPlayCount}] [transisi] Up-next: tidak ada kandidat non-iklan yang terlihat.`, 'orange');\n"
    "    }\n"
    "  }\n"
    "  if (!videoSwitched) {\n"
    "    uiv.evaluate(`const ae = document.activeElement; if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA' || ae.isContentEditable)) ae.blur();`);\n"
    "    pause(300, 700);\n"
    "    b.type('${KEY_SHIFT+KEY_N}');\n"
    "    uiv.log(`[Auto-play ${autoPlayCount}] Fallback Shift+N (keypress asli)...`, 'orange');\n"
    "    videoSwitched = _pbWaitNav(6000);\n"
    "  }\n"
    "  if (!videoSwitched) {\n"
    "    uiv.log(`[Auto-play ${autoPlayCount}] Klik Next asli tidak menavigasi, mencoba klik JS...`, 'orange');\n"
    "    uiv.evaluate(`\n"
    "      const nextBtn = document.querySelector('.ytp-next-button');\n"
    "      if (nextBtn) nextBtn.click();\n"
    "    `);\n"
    "    pause(2500, 4500);\n"
    "  }\n")
_PB_START_OLD = (
    "uiv.evaluate(`\n"
    "  const v = document.querySelector('video');\n"
    "  if (v && v.paused) v.play();\n"
    "  const playBtn = document.querySelector('.ytp-play-button');\n"
    "  if (playBtn && (playBtn.getAttribute('data-title-no-tooltip') === 'Play' || playBtn.getAttribute('aria-label')?.includes('Play') || playBtn.getAttribute('aria-label')?.includes('Putar'))) {\n"
    "    playBtn.click();\n"
    "  }\n"
    "`);")
_PB_START_NEW = (
    "// (fix pause 7 Des v2: mulai tonton utama dengan klik asli —\n"
    "// blok JS lama v.play()+playBtn.click() ditolak autoplay\n"
    "// policy sesudah reload slot iklan; bukti live iter-001-\n"
    "// 151548 posisi 0s sepanjang 220 dtk)\n"
    "resumePlaybackReal(false);\n"
    "pause(800, 1500);")


def apply_playback_resume_fix(script: str) -> str:
    """3.click: resume klik-asli + transisi Next asli (runtime).

    Idempotent; no-op bila jangkar mana pun tidak unik (1.agre/2.yt
    tidak punya jangkar ini). File pusaka tidak diubah."""
    if PLAYBACK_RESUME_MARKER in script:
        return script
    for old in (_PB_HELPER_ANCHOR, _PB_MAIN_OLD, _PB_ENSURE_OLD,
                _PB_AP_OLD, _PB_TRANS_OLD):
        if script.count(old) != 1:
            return script
    out = script.replace(_PB_HELPER_ANCHOR, _PB_HELPER, 1)
    out = out.replace(_PB_MAIN_OLD, _PB_MAIN_NEW, 1)
    out = out.replace(_PB_ENSURE_OLD, _PB_ENSURE_NEW, 1)
    out = out.replace(_PB_AP_OLD, _PB_AP_NEW, 1)
    out = out.replace(_PB_TRANS_OLD, _PB_TRANS_NEW, 1)
    # Jangkar awal-tonton (seksi 6) independen: diterapkan hanya
    # bila unik, supaya perubahan makro di titik itu tidak
    # membatalkan seluruh fix.
    if out.count(_PB_START_OLD) == 1:
        out = out.replace(_PB_START_OLD, _PB_START_NEW, 1)
    return out


# 2.yt acak 1-3 video + hilangkan pencarian suara (Ron 2026-11-29
# 15:51: "di 2.yt itu jangan pakem 3 video, jadi random aja 1-3
# video orang lain dulu baru video di 3.click" + "kayaknya ada bug,
# dia nyari melalui suara, nah ilangin itu").
#   - Jumlah video: `const totalVideos = 3;` -> randomInt(1, 3).
#     randomInt sudah didefinisikan di awal 2.yt (satu IIFE yang
#     sama). Log akhir 'Semua 3 video...' ikut memakai totalVideos
#     supaya jujur. Urutan alur tidak berubah: 2.yt menonton
#     video-video orang lain dulu, baru 3.click jalan dengan
#     targetnya sendiri.
#   - Pencarian suara: BUG NYATA, bukan dugaan — komentar
#     prefs_browser_dasar() (build .35, laporan pengguna
#     31 Okt 2026) mencatat "pencarian suara YouTube yang terklik
#     makro"; mitigasi saat itu hanya menolak izin mikrofon
#     (permissions.default.microphone = 2) supaya popup izin tidak
#     menggantung — TOMBOLNYA tetap bisa terklik dan membuka dialog
#     suara sehingga pencarian macet. Perbaikan di sini: hapus
#     tombol mic dari DOM (id + aria-label voice/suara/voix/vocale,
#     semua locale) sebelum interaksi search tiap video. Bila tombol
#     tidak ada di DOM, klik apa pun — selector maupun koordinat
#     meleset — tidak bisa mengenainya. Transform runtime (file
#     macro di disk TIDAK diubah); no-op bila jangkar tidak unik.
YT_RANDOM_MARKER = "jumlah video 2.yt acak 1-3"
_YT_COUNT_OLD = "const totalVideos = 3;"
_YT_COUNT_NEW = (
    "const totalVideos = randomInt(1, 3);\n"
    "  // V3 runtime (Ron 2026-11-29): jumlah video 2.yt acak 1-3 "
    "(dulu pakem 3).")
_YT_ENDLOG_OLD = "uiv.log('Semua 3 video selesai diproses.', 'green');"
_YT_ENDLOG_NEW = (
    "uiv.log('Semua ' + totalVideos + ' video selesai diproses.', "
    "'green');")
YT_NO_VOICE_MARKER = "hilangkan tombol pencarian suara"
_YT_VOICE_ANCHOR = "const searchLocator = 'name=search_query';"
_YT_VOICE_INJECTION = (
    "  // V3 runtime (Ron 2026-11-29): hilangkan tombol pencarian "
    "suara — makro pernah terklik tombol mic sehingga dialog suara "
    "terbuka dan pencarian macet. Hapus dari DOM sebelum search.\n"
    "  uiv.evaluate(`document.querySelectorAll('#voice-search-button, "
    "button[aria-label*=\"voice\" i], button[aria-label*=\"suara\" i], "
    "button[aria-label*=\"voix\" i], button[aria-label*=\"vocale\" "
    "i]').forEach(function (e) { e.remove(); });`);\n")


def apply_yt_random_count(script: str) -> str:
    """2.yt: jumlah video acak 1-3, bukan pakem 3 (runtime).

    Mengembalikan naskah baru. Idempotent dan no-op bila jangkar
    tidak unik."""
    out = script
    if (YT_RANDOM_MARKER not in out
            and out.count(_YT_COUNT_OLD) == 1):
        out = out.replace(_YT_COUNT_OLD, _YT_COUNT_NEW, 1)
    if out.count(_YT_ENDLOG_OLD) == 1:
        out = out.replace(_YT_ENDLOG_OLD, _YT_ENDLOG_NEW, 1)
    return out


def apply_yt_no_voice(script: str) -> str:
    """2.yt: hapus tombol pencarian suara sebelum search (runtime).

    Mengembalikan naskah baru. Idempotent dan no-op bila jangkar
    tidak unik."""
    if YT_NO_VOICE_MARKER in script:
        return script
    if script.count(_YT_VOICE_ANCHOR) != 1:
        return script
    return script.replace(
        _YT_VOICE_ANCHOR,
        _YT_VOICE_INJECTION + _YT_VOICE_ANCHOR, 1)


# 3.click rata antar channel (Ron 2026-11-29 16:39: "gw pengen
# agar view gak fokus ke akun akun tertentu. gw pengen bisa rata
# akun2 nya. tapi tetap random").
#   Fakta ukur (29 Nov, via oEmbed YouTube): 174 URL videomusic.txt
#   -> 164 terpetakan ke HANYA 15 channel; Liora Sky - Topic
#   sendiri 31 video (17,8% tiap run bila acak flat), 4 channel
#   teratas 42%. Acak flat atas URL = channel yang videonya banyak
#   mendominasi. Perbaikan: pilih CHANNEL dulu secara seragam
#   (1/15), baru pilih satu video acak di dalam channel itu —
#   tiap channel 6,7% per run, video di dalamnya tetap acak.
#   10 URL tidak terpetakan (9 gagal oEmbed — kemungkinan video
#   sudah dihapus/privat — + 1 playlist tanpa video ID) TIDAK
#   diikutkan undian: bila dijadikan singleton, ke-10 URL mati itu
#   justru merebut 40% undian dan run gagal. Jumlah yang dilewati
#   dicatat di log tiap run. Bila videomusic.txt berubah, jalankan
#   ulang build_channel_map.py untuk me-regenerasi petanya.
#   Transform runtime (file macro di disk TIDAK diubah); no-op bila
#   peta tidak ada/tidak bisa dibaca atau jangkar tidak unik.
CHANNEL_MAP_FILE = Path(__file__).resolve().parent / \
    "videomusic_channels.json"
CLICK_BALANCE_MARKER = "pilih channel dulu baru video"
_CLICK_PICK_OLD = ("const randomTargetUrl = rawLinks[Math.floor("
                   "Math.random() * rawLinks.length)];")
_CLICK_PICK_NEW = ("const randomTargetUrl = __V3_POOL[Math.floor("
                   "Math.random() * __V3_POOL.length)];")
_CLICK_LOG_OLD = ("uiv.log(`Target terpilih: ${randomTargetUrl} "
                  "(ID: ${targetVideoId})`, 'green');")
_CLICK_LOG_NEW = ("uiv.log(`Target terpilih: ${randomTargetUrl} "
                  "(ID: ${targetVideoId}, channel: "
                  "${__V3_PICKED_CHANNEL})`, 'green');")


def _channel_map_literal() -> str | None:
    """Baca peta channel -> literal objek JS {videoId: channel}.

    None bila file tidak ada / rusak / kosong."""
    try:
        data = json.loads(CHANNEL_MAP_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or not data:
        return None
    simple = {}
    for vid, info in data.items():
        if isinstance(info, dict) and info.get("channel"):
            simple[vid] = info["channel"]
    if not simple:
        return None
    return json.dumps(simple, ensure_ascii=True, separators=(",", ":"))


def apply_click_channel_balance(script: str) -> str:
    """3.click: pilih channel seragam dulu, baru video acak (runtime).

    Mengembalikan naskah baru. Idempotent dan no-op bila peta
    channel tidak ada atau jangkar tidak unik."""
    if CLICK_BALANCE_MARKER in script:
        return script
    if script.count(_CLICK_PICK_OLD) != 1:
        return script
    literal = _channel_map_literal()
    if literal is None:
        return script
    recent = _read_target_history()
    # §20.7: hanya channel run TERAKHIR yang dikecualikan dari
    # undian (rotasi run-ke-run); histori 10 channel tetap
    # disimpan untuk diagnosis.
    recent_channels = _read_recent_channels()[:1]
    injection = (
        "const __V3_CHANNEL_MAP = " + literal + ";\n"
        "const __V3_RECENT_TARGETS = " + json.dumps(recent) + ";\n"
        "const __V3_RECENT_CHANNELS = "
        + json.dumps(recent_channels) + ";\n"
        "  // V3 runtime (Ron 2026-11-29): pilih channel dulu baru "
        "video — tiap channel peluangnya sama, video di dalamnya "
        "tetap acak. URL yang tidak terpetakan di peta dilewati.\n"
        "  // V3 runtime (Ron 2026-12-04): hindari target baru "
        "dipakai — video yang dipakai di run-run terakhir tidak "
        "ikut undian (target_history.json).\n"
        "  // V3 runtime (Ron 2026-12-04, §20): hindari channel "
        "yang baru dipakai — channel run terakhir tidak ikut "
        "undian bila masih ada channel lain.\n"
        "  const __V3_CHANNELS = {};\n"
        "  let __V3_SKIPPED = 0;\n"
        "  let __V3_RECENT_SKIPPED = 0;\n"
        "  rawLinks.forEach(function (u) { const id = "
        "extractVideoId(u); const ch = id && __V3_CHANNEL_MAP[id]; "
        "if (!ch) { __V3_SKIPPED++; return; } "
        "if (__V3_RECENT_TARGETS.indexOf(id) >= 0) "
        "{ __V3_RECENT_SKIPPED++; return; } "
        "(__V3_CHANNELS[ch] = __V3_CHANNELS[ch] || []).push(u); });\n"
        "  const __V3_CHANNEL_LIST = Object.keys(__V3_CHANNELS);\n"
        "  if (!__V3_CHANNEL_LIST.length) throw new Error('Peta "
        "channel 3.click kosong — jalankan build_channel_map.py');\n"
        "  let __V3_CH_SKIPPED = 0;\n"
        "  let __V3_CHANNEL_POOL = __V3_CHANNEL_LIST.filter("
        "function (c) { if (__V3_RECENT_CHANNELS.indexOf(c) >= 0) "
        "{ __V3_CH_SKIPPED++; return false; } return true; });\n"
        "  if (!__V3_CHANNEL_POOL.length) __V3_CHANNEL_POOL = "
        "__V3_CHANNEL_LIST;\n"
        "  const __V3_PICKED_CHANNEL = __V3_CHANNEL_POOL[Math.floor("
        "Math.random() * __V3_CHANNEL_POOL.length)];\n"
        "  const __V3_POOL = __V3_CHANNELS[__V3_PICKED_CHANNEL];\n"
        "  uiv.log(`Channel terpilih: ${__V3_PICKED_CHANNEL} "
        "(${__V3_POOL.length} video) — "
        "${__V3_CHANNEL_LIST.length} channel rata, ${__V3_SKIPPED} "
        "URL dilewati (tidak terpetakan), ${__V3_RECENT_SKIPPED} "
        "target baru dipakai dilewati, ${__V3_CH_SKIPPED} channel "
        "baru dipakai dilewati.`, 'blue');\n")
    out = script.replace(_CLICK_PICK_OLD,
                         injection + _CLICK_PICK_NEW, 1)
    if out.count(_CLICK_LOG_OLD) == 1:
        out = out.replace(_CLICK_LOG_OLD, _CLICK_LOG_NEW, 1)
    return out


# 2.yt: deteksi hasil pencarian tahan DOM baru (3 Des 2026 —
# iterasi 1-6 loop 3 Des SEMUA gagal 0/1 'Tidak menemukan video
# pada hasil pencarian.' padahal hasil tampil di layar).
#   Diagnosis live (profil profile-uiv, window 1000x500, ketik +
#   Enter, 3 Des 18:2x): findEligibleVideos() mengembalikan []
#   15x karena selector durasi lama tidak lagi cocok dengan DOM
#   YouTube yang disajikan ke sesi ini:
#     - 'ytd-thumbnail-overlay-time-status-renderer #text' — span
#       #text SUDAH TIDAK ADA; struktur barunya
#       <div class="...TimeStatus" hidden><span class="...Text">
#       (tanpa id #text).
#     - '.badge-shape-wiz__text' — kelas ini SUDAH TIDAK ADA;
#       durasi sekarang di <badge-shape><div class="ytBadgeShapeText">
#       (mis. "12:04"), dengan aria-label "12 minutes, 4 seconds".
#     - 'span.ytd-thumbnail-overlay-time-status-renderer' — span
#       itu sekarang bernama
#       .ytdThumbnailOverlayTimeStatusRendererText.
#   Akibatnya d=null -> seconds=null -> SEMUA 19 kartu dilewati,
#   walau judul (#video-title) + kartu (ytd-video-renderer) +
#   kontainer (ytd-search) masih dikenali. Profil sementara yang
#   segar masih mendapat varian DOM LAMA (diag: 19/19 eligible) —
#   YouTube menyajikan varian per sesi/kohort; profil bot yang
#   persisten terkunci di varian BARU, jadi kegagalan 6/6 identik.
#   Perbaikan: ganti querySelector durasi sekali-jalan dengan
#   pencarian berurutan yang mengambil elemen pertama yang teksnya
#   tidak kosong — mencakup varian BARU dulu, lalu varian LAMA
#   (kompatibel dua arah). querySelector dengan daftar selector
#   mengembalikan match pertama menurut URUTAN DOKUMEN, bukan
#   urutan selector — jadi span #text kosong bisa menutupi badge
#   berisi; pencarian berurutan + cek teks tidak kosong menutup
#   lubang itu.
#   Transform runtime (file macro di disk TIDAK diubah); no-op bila
#   jangkar tidak unik.
YT_SEARCH_FIX_MARKER = "deteksi hasil pencarian 2.yt (durasi badge-shape)"
_YT_DUR_OLD = ("const d=c.querySelector('ytd-thumbnail-overlay-time-"
               "status-renderer #text,.badge-shape-wiz__text,"
               "span.ytd-thumbnail-overlay-time-status-renderer,"
               ".ytLockupViewModelContentImage');")
_YT_DUR_NEW = (
    "  // V3 runtime (Ron 2026-12-03): deteksi hasil pencarian "
    "2.yt (durasi badge-shape) — DOM YouTube varian baru: span "
    "#text + .badge-shape-wiz__text hilang, durasi kini di "
    ".ytBadgeShapeText; ambil elemen pertama yang teksnya tidak "
    "kosong (varian lama tetap didukung).\n"
    "    const d=(function(){const sels=['ytd-thumbnail-overlay-"
    "time-status-renderer .ytBadgeShapeText','ytd-thumbnail-"
    "overlay-time-status-renderer #text','.badge-shape-wiz__text',"
    "'span.ytd-thumbnail-overlay-time-status-renderer','ytd-"
    "thumbnail-overlay-time-status-renderer "
    ".ytdThumbnailOverlayTimeStatusRendererText','.ytBadgeShapeText',"
    "'.ytLockupViewModelContentImage'];for(const s of sels){const "
    "el=c.querySelector(s);if(el){const tx=(el.textContent||'')."
    "trim();if(tx)return el;}}return null;})();")


def apply_yt_search_fix(script: str) -> str:
    """2.yt: deteksi durasi hasil pencarian tahan DOM baru (runtime).

    Mengembalikan naskah baru. Idempotent dan no-op bila jangkar
    tidak unik."""
    if YT_SEARCH_FIX_MARKER in script:
        return script
    if script.count(_YT_DUR_OLD) != 1:
        return script
    return script.replace(_YT_DUR_OLD, _YT_DUR_NEW, 1)


# ---------------------------------------------------------------------------
# §19 — Ronde penyempurnaan 4 Des 2026 (mandat Ron 07:40 WIB:
# "Di setiap run bot, sempurnain terus script 1, 2, 3 — dari bug,
# dari human behavior, dari pengembangan keyword, dari pemilihan
# video di script 3. Pokoknya sempurnain semua.")
# Semua transform runtime (file pusaka di disk TIDAK diubah);
# no-op bila jangkar tidak unik. Rincian + bukti: V3-BUILD.md §19.
# ---------------------------------------------------------------------------

# --- §19.2 Gerak kursor standar v13-fix2b (2.yt + 3.click) ---
# humanMouseMove lama di kedua script: satu kurva Bezier, satu bend,
# jitter ±2px, tanpa overshoot/settle, tanpa jeda ragu, tanpa
# waypoint — kaku (Ron: "mouse masih kaku", fix2 v13 sudah
# membuktikan standar ini live: overshoot + ragu terkonfirmasi).
# Versi baru: 2-3 segmen + waypoint acak, balistik -> koreksi ->
# settle, overshoot 15%, jeda ragu 25% antar segmen, tremor
# ±1-3px di akhir. Posisi kursor terakhir dilacak di
# __V3_MOUSE_X/__V3_MOUSE_Y (dipakai §19.3 supaya tidak ada
# lompatan/teleport). Tanda: "gerak kursor v13-fix2b".
MOUSE_V2_MARKER = "gerak kursor v13-fix2b"

_MOUSE_OLD_2YT = """const humanMouseMove = (x1, y1, x2, y2) => {
  const dx = x2 - x1, dy = y2 - y1;
  const steps = Math.max(25, Math.min(60, Math.round(Math.sqrt(dx * dx + dy * dy) / 3)));
  const bend = randomInt(-15, 15);
  for (let i = 1; i <= steps; i++) {
    const t = i / steps, eased = t * t * (3 - 2 * t);
    b.move(Math.round(x1 + dx * eased + randomInt(-2, 2)), Math.round(y1 + dy * eased + Math.sin(Math.PI * t) * bend + randomInt(-2, 2)));
    uiv.sleep(randomInt(12, 24));
  }
};"""

_MOUSE_OLD_3CLICK = """const humanMouseMove = (fromX, fromY, toX, toY) => {
  const dx = toX - fromX;
  const dy = toY - fromY;
  const distance = Math.sqrt(dx * dx + dy * dy);
  const steps = Math.max(25, Math.min(65, Math.round(distance / 2.8)));
  const bend = randomInt(-18, 18);

  for (let i = 1; i <= steps; i++) {
    const t = i / steps;
    const eased = t * t * (3 - 2 * t);
    const curve = Math.sin(Math.PI * t) * bend;
    const jitterX = randomInt(-2, 2);
    const jitterY = randomInt(-2, 2);
    b.move(Math.round(fromX + dx * eased + jitterX), Math.round(fromY + dy * eased + curve + jitterY));
    uiv.sleep(randomInt(12, 22));
  }
};"""

_MOUSE_V2_TEMPLATE = """let __V3_MOUSE_X = 500, __V3_MOUSE_Y = 300;
const humanMouseMove = (__PX__, __PY__, __QX__, __QY__) => {
  // V3 runtime (Ron 2026-12-04): gerak kursor v13-fix2b.
  // v8 (9 Des 2026, RISET-GITHUB-V8): kontrol Bezier SATU sisi
  // garis (ghost-cursor), langkah+durasi Fitts, tremor mereda
  // ke ~0 di target, overshoot HANYA jarak >500px.
  const __dx = __QX__ - __PX__, __dy = __QY__ - __PY__;
  const __dist = Math.sqrt(__dx * __dx + __dy * __dy);
  const __steps = Math.max(6, Math.min(60, Math.round(__dist / 8) + 6));
  const __durMs = Math.round((0.12 + 0.18 * Math.log2(__dist / 40 + 1)) * 1000);
  const __nx = __dist > 0 ? -__dy / __dist : 0;
  const __ny = __dist > 0 ? __dx / __dist : 0;
  const __side = Math.random() < 0.5 ? -1 : 1;
  const __spread = Math.min(60, __dist * 0.18) * __side;
  const __c1x = __PX__ + __dx * (0.2 + Math.random() * 0.2) + __nx * __spread * (0.4 + Math.random() * 0.6);
  const __c1y = __PY__ + __dy * (0.2 + Math.random() * 0.2) + __ny * __spread * (0.4 + Math.random() * 0.6);
  const __c2x = __PX__ + __dx * (0.6 + Math.random() * 0.25) + __nx * __spread * (0.2 + Math.random() * 0.6);
  const __c2y = __PY__ + __dy * (0.6 + Math.random() * 0.25) + __ny * __spread * (0.2 + Math.random() * 0.6);
  for (let __i = 1; __i <= __steps; __i++) {
    const __t = __i / __steps, __e = __t * __t * (3 - 2 * __t), __m = 1 - __e;
    let __x = __m*__m*__m*__PX__ + 3*__m*__m*__e*__c1x + 3*__m*__e*__e*__c2x + __e*__e*__e*__QX__;
    let __y = __m*__m*__m*__PY__ + 3*__m*__m*__e*__c1y + 3*__m*__e*__e*__c2y + __e*__e*__e*__QY__;
    const __amp = 3 * (1 - __e);
    if (__amp > 0.15) { __x += (Math.random() * 2 - 1) * __amp; __y += (Math.random() * 2 - 1) * __amp; }
    b.move(Math.round(__x), Math.round(__y));
    uiv.sleep(Math.max(8, Math.round(__durMs / __steps)));
  }
  if (__dist > 500 && Math.random() < 0.5) {
    b.move(__QX__ + randomInt(4, 10) * (__dx >= 0 ? 1 : -1), __QY__ + randomInt(2, 6) * (__dy >= 0 ? 1 : -1));
    uiv.sleep(randomInt(40, 90));
    b.move(__QX__, __QY__);
    uiv.sleep(randomInt(50, 120));
  }
  uiv.sleep(randomInt(30, 120));
  __V3_MOUSE_X = __QX__;
  __V3_MOUSE_Y = __QY__;
};"""


def _mouse_v2_new(px: str, py: str, qx: str, qy: str) -> str:
    """Teks humanMouseMove v2 dengan nama parameter script aslinya."""
    return (_MOUSE_V2_TEMPLATE.replace("__PX__", px)
            .replace("__PY__", py).replace("__QX__", qx)
            .replace("__QY__", qy))


def apply_mouse_human_v2(script: str) -> str:
    """2.yt + 3.click: gerak kursor standar v13-fix2b (runtime).

    Mengembalikan naskah baru. Idempotent dan no-op per script
    bila fungsi lamanya tidak ditemukan persis."""
    if MOUSE_V2_MARKER in script:
        return script
    out = script
    if out.count(_MOUSE_OLD_2YT) == 1:
        out = out.replace(_MOUSE_OLD_2YT,
                          _mouse_v2_new("x1", "y1", "x2", "y2"), 1)
    if out.count(_MOUSE_OLD_3CLICK) == 1:
        out = out.replace(_MOUSE_OLD_3CLICK,
                          _mouse_v2_new("fromX", "fromY", "toX", "toY"),
                          1)
    return out


# --- §19.3 Tanpa teleport kursor (3.click) ---
# 3.click memanggil b.mouse.move(acak) di 5 situs (sebelum scroll
# di exploreAdvertiserSite 2x, di watch loop, di autoplay, di
# scrollToTopSmooth) dan humanMouseMove(dari titik acak) di 2 situs
# (acceptWebsiteCookies, performSearch) — kursor MELOMPAT instan
# dari posisi terakhir ke titik acak sebelum meluncur: ciri bot.
# Perbaikan: semua situs itu kini bergerak dari posisi kursor
# terakhir (__V3_MOUSE_X/__V3_MOUSE_Y, dilacak §19.2) memakai
# humanMouseMove. Tanda: "kursor tanpa teleport".
NO_TELEPORT_MARKER = "kursor tanpa teleport"

_TELEPORT_MOVES = (
    ("b.mouse.move(randomInt(250, 750), randomInt(200, 500));",
     "randomInt(250, 750)", "randomInt(200, 500)"),
    ("b.mouse.move(randomInt(250, 750), randomInt(250, 500));",
     "randomInt(250, 750)", "randomInt(250, 500)"),
    ("b.mouse.move(randomInt(350, 650), randomInt(250, 450));",
     "randomInt(350, 650)", "randomInt(250, 450)"),
)


def _teleport_replacement(x_expr: str, y_expr: str) -> str:
    return (
        "(() => { const __nx = " + x_expr + ", __ny = " + y_expr
        + "; humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, __nx, __ny); "
        + "})(); // V3 runtime (Ron 2026-12-04): kursor tanpa "
        "teleport — gerak dari posisi terakhir, bukan lompat.")


def apply_click_no_teleport(script: str) -> str:
    """3.click: hilangkan lompatan kursor instan (runtime).

    Mengembalikan naskah baru. Idempotent; no-op per situs bila
    jangkarnya tidak ditemukan persis. Harus jalan SETELAH
    apply_mouse_human_v2 (pelacak __V3_MOUSE_X/Y)."""
    if NO_TELEPORT_MARKER in script:
        return script
    out = script
    for old, x_expr, y_expr in _TELEPORT_MOVES:
        # v8: batas iterasi keras (pengganti masa depan yang
        # memuat `old` tidak boleh berputar selamanya).
        for _ in range(50):
            if old not in out:
                break
            out = out.replace(old,
                              _teleport_replacement(x_expr, y_expr), 1)
    out = out.replace(
        "humanMouseMove(randomInt(200, 500), randomInt(200, 400), "
        "res.x, res.y);",
        "humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, res.x, res.y);")
    out = out.replace(
        "humanMouseMove(randomInt(200, 600), randomInt(150, 400), "
        "sTargetX, sTargetY);",
        "humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, sTargetX, "
        "sTargetY);")
    return out


# --- §19.1 Bug Tahap 2 3.click ---
# Di loop scroll Tahap 2 (judul + artis), bila video ketemu:
#   matchedVideo = checkTop2 || check;
# checkTop2 di titik itu adalah objek {found:false} — truthy —
# sehingga matchedVideo selalu = {found:false}, lalu blok sesudahnya
# throw 'tidak ditemukan' WALAU video sudah ketemu di scroll.
# Tahap 2 praktis tidak pernah bisa sukses. Perbaikan: pakai check.
# Tanda: "perbaiki matchedVideo Tahap 2 3.click".
CLICK_STAGE2_MARKER = "perbaiki matchedVideo Tahap 2 3.click"
_CLICK_STAGE2_OLD = "matchedVideo = checkTop2 || check;"
_CLICK_STAGE2_NEW = (
    "matchedVideo = check; // V3 runtime (Ron 2026-12-04): "
    "perbaiki matchedVideo Tahap 2 3.click — checkTop2 di sini "
    "objek {found:false} (truthy) sehingga target yang ketemu "
    "saat scroll Tahap 2 selalu dibuang lalu makro throw "
    "'tidak ditemukan'.\n"
    "        uiv.log('[3.click] Tahap 2-scroll: target ketemu "
    "saat scroll — fix §19.1 AKTIF (matchedVideo=check).', "
    "'green');")


def apply_click_stage2_fix(script: str) -> str:
    """3.click: perbaiki matchedVideo Tahap 2 (runtime).

    Mengembalikan naskah baru. Idempotent dan no-op bila jangkar
    tidak unik."""
    if CLICK_STAGE2_MARKER in script:
        return script
    if script.count(_CLICK_STAGE2_OLD) != 1:
        return script
    return script.replace(_CLICK_STAGE2_OLD, _CLICK_STAGE2_NEW, 1)


# --- §19.4 Rotasi keyword niche tanpa pengulangan (2.yt) ---
# Masalah: 2.yt memilih keyword acak flat dari keyword.txt (100rb)
# — keyword yang sama bisa muncul di run beruntun, niche tidak
# rata (niche besar mendominasi), dan keyword yang berulang gagal
# di search tetap diundi lagi. Perbaikan (runtime): tiap run,
# runner memilih SATU niche secara seragam dari CSV sumber
# (youtube-high-cpm-keywords-100k.csv: keyword,tail_type,niche,
# 20 niche), lalu menyuntikkan pool 150 keyword dari niche itu —
# di luar kata yang baru dipakai (histori 1000 terakhir) dan kata
# yang >=2x gagal. Macro memilih keyword BERBEDA dari pool tiap
# video dalam run (Set __V3_KW_USED); bila pool kosong, jatuh ke
# daftar penuh seperti dulu. Histori direkam main() sesudah run
# dari baris log 'Keyword: ...' (lihat _record_run_histories).
# Tanda: "rotasi keyword niche".
KW_ROTATION_MARKER = "rotasi keyword niche"
KEYWORD_CSV_CANDIDATES = (
    Path(__file__).resolve().parent.parent / "youtube-keywords"
    / "youtube-high-cpm-keywords-100k.csv",
    Path(__file__).resolve().parent
    / "youtube-high-cpm-keywords-100k.csv",
)
KEYWORD_HISTORY_FILE = (Path(__file__).resolve().parent
                        / "keyword_history.json")
TARGET_HISTORY_FILE = (Path(__file__).resolve().parent
                       / "target_history.json")
KEYWORD_POOL_SIZE = 150
KEYWORD_HISTORY_CAP = 1000
KEYWORD_FAIL_LIMIT = 2
TARGET_HISTORY_CAP = 50
TARGET_CHANNEL_CAP = 10
LAST_KEYWORD_ROTATION: dict = {}

_KW_PICK_OLD = ("const keyword = keywords[Math.floor(Math.random() "
                "* keywords.length)];")
_KW_PREPEND_ANCHOR = "let mouseX = 500, mouseY = 300;"


def _read_history(path: Path) -> dict:
    """Baca file histori {kunci: {...}}; rusak/tidak ada -> {}."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _read_target_history() -> list:
    """Daftar ID video 3.click yang baru dipakai (terbaru dulu)."""
    data = _read_history(TARGET_HISTORY_FILE)
    ids = data.get("ids", []) if isinstance(data, dict) else []
    return [i for i in ids if isinstance(i, str)][:TARGET_HISTORY_CAP]


def _read_recent_channels() -> list:
    """Channel 3.click yang baru dipakai (terbaru dulu, cap 10)."""
    data = _read_history(TARGET_HISTORY_FILE)
    chs = data.get("channels", []) if isinstance(data, dict) else []
    return [c for c in chs if isinstance(c, str)][:TARGET_CHANNEL_CAP]


def _keyword_rotation_pool():
    """Pilih niche seragam -> sample pool keyword.

    Return (niche, pool) atau None bila CSV tidak ada/rusak.
    Mengisi LAST_KEYWORD_ROTATION untuk laporan main()."""
    import csv

    csv_path = next((p for p in KEYWORD_CSV_CANDIDATES if p.exists()),
                    None)
    if csv_path is None:
        return None
    try:
        by_niche: dict = {}
        with csv_path.open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                kw = (row.get("keyword") or "").strip()
                niche = (row.get("niche") or "").strip()
                if kw and niche:
                    by_niche.setdefault(niche, []).append(kw)
    except Exception:
        return None
    if not by_niche:
        return None
    hist = _read_history(KEYWORD_HISTORY_FILE)
    recent = set(hist.keys())
    failed = {k for k, v in hist.items()
              if isinstance(v, dict)
              and v.get("fails", 0) >= KEYWORD_FAIL_LIMIT}
    niches = sorted(by_niche)
    niche = random.choice(niches)
    avail = [k for k in by_niche[niche]
             if k not in recent and k not in failed]
    pool = (random.sample(avail, min(KEYWORD_POOL_SIZE, len(avail)))
            if avail else [])
    if len(pool) < 50:
        rest = [k for n, ks in by_niche.items() if n != niche
                for k in ks
                if k not in recent and k not in failed
                and k not in pool]
        if rest:
            pool += random.sample(
                rest, min(50 - len(pool), len(rest)))
    LAST_KEYWORD_ROTATION.update({
        "niche": niche,
        "pool": len(pool),
        "recent": len(recent),
        "failed": len(failed),
        "niche_size": len(by_niche[niche]),
    })
    return niche, pool


def apply_keyword_rotation(script: str) -> str:
    """2.yt: rotasi keyword niche, tanpa pengulangan (runtime).

    Mengembalikan naskah baru. Idempotent; no-op bila CSV niche
    tidak ada atau jangkar tidak unik."""
    if KW_ROTATION_MARKER in script:
        return script
    if script.count(_KW_PICK_OLD) != 1:
        return script
    if script.count(_KW_PREPEND_ANCHOR) != 1:
        return script
    got = _keyword_rotation_pool()
    if got is None:
        return script
    niche, pool = got
    literal = json.dumps(pool, ensure_ascii=True)
    prepend = (
        "  // V3 runtime (Ron 2026-12-04): rotasi keyword niche — "
        f"niche \"{niche}\" (pool {len(pool)} kata; kata yang baru "
        "dipakai + kata yang >=2x gagal tidak ikut undian).\n"
        f"const __V3_KEYWORD_POOL = {literal};\n"
        "const __V3_KW_USED = new Set();\n")
    pick = (
        "const keyword = (() => {\n"
        "    const __src = (__V3_KEYWORD_POOL && "
        "__V3_KEYWORD_POOL.length) ? __V3_KEYWORD_POOL : keywords;\n"
        "    for (let __t = 0; __t < 60; __t++) {\n"
        "      const __k = __src[Math.floor(Math.random() "
        "* __src.length)];\n"
        "      if (!__V3_KW_USED.has(__k)) { __V3_KW_USED.add(__k); "
        "return __k; }\n"
        "    }\n"
        "    const __k2 = __src[Math.floor(Math.random() "
        "* __src.length)];\n"
        "    __V3_KW_USED.add(__k2);\n"
        "    return __k2;\n"
        "  })();")
    out = script.replace(_KW_PREPEND_ANCHOR,
                         prepend + _KW_PREPEND_ANCHOR, 1)
    return out.replace(_KW_PICK_OLD, pick, 1)


def _record_run_histories(log_text: str, ended: str) -> None:
    """Rekam keyword + target yang dipakai run ini ke file histori.

    Dipanggil main() sesudah run_flow, membaca potongan log run
    ini. Keyword TERAKHIR di run yang gagal di pencarian
    ('Tidak menemukan video pada hasil pencarian' di log)
    dihitung gagal (fails+1); >=2 gagal tidak ikut undian
    pool (§19.4). ended run_flow TIDAK dipakai: ended=
    'selesai' tetap muncul walau loop gagal (bukti: iterasi 2,
    4 Des 08:18 — fail=1 tapi ended='selesai' karena proxy
    mati di tengah pencarian video ke-2). Target 3.click
    direkam apa adanya (terbaru dulu, cap 50) untuk §19.5.
    Gagal baca/tulis histori tidak menggagalkan run —
    pemanggil menangkap pengecualian."""
    import re

    kws = re.findall(r"Keyword: (.+?)\s*$", log_text, re.M)
    tids = re.findall(r"Target terpilih: .*\(ID: ([A-Za-z0-9_-]{11})",
                      log_text)
    if kws:
        now = time.time()
        # Gagal dihitung HANYA bila pencarian keyword terakhir
        # memang tidak menemukan video — bukan bila run gagal
        # karena proxy mati / captcha / abort.
        search_failed = ("Tidak menemukan video pada hasil "
                         "pencarian" in log_text)
        last_kw = next((k.strip() for k in reversed(kws)
                        if k.strip()), None)

        def _upd_kw(d):
            for kw in dict.fromkeys(k.strip() for k in kws
                                    if k.strip()):
                ent = d.get(kw)
                if not isinstance(ent, dict):
                    ent = {"last": 0, "fails": 0}
                ent["last"] = now
                if search_failed and kw == last_kw:
                    ent["fails"] = ent.get("fails", 0) + 1
                d[kw] = ent
            if len(d) > KEYWORD_HISTORY_CAP:
                for old in sorted(
                        d, key=lambda k: d[k].get("last", 0)
                        )[:len(d) - KEYWORD_HISTORY_CAP]:
                    d.pop(old, None)
            return d

        atomic_json.locked_json_update(KEYWORD_HISTORY_FILE, {}, _upd_kw)
    if tids:
        def _upd_tg(d):
            lst = d.get("ids", []) if isinstance(d, dict) else []
            if not isinstance(lst, list):
                lst = []
            seen = set(lst)
            for tid in tids:
                if tid not in seen:
                    lst.insert(0, tid)
                    seen.add(tid)
            d["ids"] = lst[:TARGET_HISTORY_CAP]
            return d

        atomic_json.locked_json_update(
            TARGET_HISTORY_FILE, {"ids": []}, _upd_tg)
    # §20.7: rekam channel 3.click run ini (terbaru dulu, cap 10)
    # supaya run berikut bisa menghindari channel yang baru dipakai.
    chs = re.findall(r"Channel terpilih: (.+?) \(\d+ video\)",
                     log_text)
    if chs:
        def _upd_ch(d):
            lst = d.get("channels", []) if isinstance(d, dict) else []
            if not isinstance(lst, list):
                lst = []
            seen = set(lst)
            for ch in chs:
                if ch not in seen:
                    lst.insert(0, ch)
                    seen.add(ch)
            d["channels"] = lst[:TARGET_CHANNEL_CAP]
            return d

        atomic_json.locked_json_update(
            TARGET_HISTORY_FILE, {"ids": [], "channels": []}, _upd_ch)


# --- §19.5 Hindari target 3.click yang baru dipakai ---
# §17 sudah meratakan antar channel, tapi video yang SAMA masih
# bisa terpilih di run beruntun (acak di dalam channel). Perluasan
# apply_click_channel_balance di bawah: ID video yang dipakai di
# run-run terakhir (target_history.json, cap 50, direkam main())
# dikeluarkan dari undian channel — channel yang semua videonya
# baru dipakai ikut gugur dari daftar channel run ini. Bila semua
# channel gugur (tidak mungkin praktis: 164 video vs cap 50),
# throw yang sama seperti peta kosong menjaga run gagal jelas,
# bukan diam-diam memakai video lama. Tanda tambahan di injeksi:
# "hindari target baru dipakai".
TARGET_RECENCY_MARKER = "hindari target baru dipakai"


# --- §19.6 Penanda jeda iklan .ytp-ad-marker (3.click) ---
# Ide lama yang belum dibangun: lompat ke penanda jeda iklan
# supaya mid-roll terpicu. Selector .ytp-ad-marker (div di
# progress bar, posisi left:% = detik/durasi) DIVERIFIKASI dulu
# secara live oleh blok ini sendiri: tiap run mencatat jumlah
# penanda di log; lompat HANYA bila penanda ditemukan dan
# penanda pertama yang masih di depan berada >10 dtk dari posisi
# saat ini dan >30 dtk sebelum video habis. Video tanpa penanda
# (mis. video musik pendek <8 menit, yang memang tidak punya
# mid-roll) -> no-op, hanya log '0 ditemukan'. Tanda:
# "penanda jeda iklan 3.click".
# KOREKSI 4 Des (bukti live iterasi 3): uiv.evaluate TIDAK
# mengembalikan nilai di setup ini — baris log selalu
# "durasi undefineds" (fallback '{"times":[]}') dan watch loop
# pusaka sendiri selalu "[Posisi Video: 0s/0s]". Blok ini
# sekarang membaca DOM langsung (document.querySelector), bukan
# lewat uiv.evaluate. Seek baru bisa terpicu setelah perbaikan
# ini; verifikasi live ulang di iterasi loop berikut.
# KOREKSI §20 (4 Des, malam): koreksi di atas TIDAK PERNAH jalan
# — makro dieksekusi di QuickJS runner, 'document' tidak ada di
# sana (ReferenceError, ditelan catch diam-diam); buktinya baris
# log "N ditemukan" tidak pernah muncul di log iterasi mana pun
# (4 Des 16:12-16:45, watch loop 3.click jalan 241 dtk tanpa
# satu pun baris penanda). Blok ditulis ulang memakai
# uiv.evaluate (kode jalan di halaman) — yang kini MENGEMBALIKAN
# nilai berkat perbaikan _evaluate §20.1 (IIFE tidak lagi
# dibungkus sehingga nilainya hilang). Bila evaluate tetap
# mengembalikan undefined (fallback), blok mencatat "0 ditemukan"
# dan no-op seperti dulu.
AD_MARKER_MARKER = "penanda jeda iklan 3.click"
_AD_MARKER_ANCHOR = "let watchTick = 1;"
_AD_MARKER_CODE = """
  // V3 runtime (Ron 2026-12-04, ditulis ulang §20): penanda jeda iklan 3.click — pindai
  // .ytp-ad-marker di progress bar, lalu lompat ke 3 detik sebelum penanda pertama yang masih
  // di depan supaya mid-roll terpicu saat diputar. Bila video tidak punya penanda, no-op
  // (hanya log jumlah). Pindai jalan di halaman lewat uiv.evaluate (IIFE) — DOM tidak bisa
  // dibaca langsung dari makro karena makro jalan di QuickJS runner.
  try {
    const __raw = uiv.evaluate(`(() => { const __v = document.querySelector('video'); const __dur = __v && __v.duration ? Math.round(__v.duration) : 0; const __cur = __v ? Math.round(__v.currentTime || 0) : 0; const __times = Array.from(document.querySelectorAll('.ytp-ad-marker')).map(e => { const left = parseFloat((e.style && e.style.left) || ''); return (!isNaN(left) && __dur) ? Math.round(__dur * left / 100) : null; }).filter(t => t !== null); return JSON.stringify({dur: __dur, cur: __cur, times: __times}); })()`);
    const __m = __raw ? JSON.parse(__raw) : {dur: 0, cur: 0, times: []};
    uiv.log(`Penanda jeda iklan (.ytp-ad-marker): ${__m.times.length} ditemukan (durasi ${__m.dur}s, posisi ${__m.cur}s).`, 'blue');
    if (__m.times.length) {
      const __t0 = __m.times.find(t => t > __m.cur + 10);
      if (__t0 !== undefined && __t0 < __m.dur - 30) {
        uiv.evaluate(`(() => { const __v = document.querySelector('video'); if (__v) { __v.currentTime = ${__t0 - 3}; __v.play(); } })()`);
        uiv.log(`Lompat ke ${__t0 - 3}s (3 dtk sebelum jeda iklan ${__t0}s) supaya mid-roll terpicu.`, 'green');
      }
    }
  } catch (e) {}"""


def apply_ad_marker_seek(script: str) -> str:
    """3.click: pindai + lompat ke penanda jeda iklan (runtime).

    Mengembalikan naskah baru. Idempotent dan no-op bila jangkar
    tidak unik. Lompat hanya terjadi bila penanda terdeteksi live
    di video ini (lihat §19.6)."""
    if AD_MARKER_MARKER in script:
        return script
    if script.count(_AD_MARKER_ANCHOR) != 1:
        return script
    return script.replace(_AD_MARKER_ANCHOR,
                          _AD_MARKER_ANCHOR + _AD_MARKER_CODE, 1)


# --- §19.7 Jeda acak 1.agre ---
# 1.agre memakai jeda TETAP (5000/4000/3000/2000 ms) di titik
# tunggu halaman — pola waktu yang tetap adalah ciri bot. Ganti
# dengan rentang acak di sekitar nilai aslinya (1.agre tidak
# punya randomInt, jadi pakai Math.random inline). Tanda:
# "jeda acak 1.agre".
AGRE_JITTER_MARKER = "jeda acak 1.agre"
_AGRE_SLEEPS = (
    ("uiv.sleep(5000);",
     "uiv.sleep(4000 + Math.floor(Math.random() * 2500)); // V3 "
     "runtime (Ron 2026-12-04): jeda acak 1.agre — jeda tetap "
     "jadi pola waktu."),
    ("uiv.sleep(4000);",
     "uiv.sleep(3000 + Math.floor(Math.random() * 2000));"),
    ("uiv.sleep(3000);",
     "uiv.sleep(2200 + Math.floor(Math.random() * 1600));"),
    ("    if (isReady) break;\n    uiv.sleep(2000);",
     "    if (isReady) break;\n"
     "    uiv.sleep(1500 + Math.floor(Math.random() * 1000));"),
)


def apply_agre_jitter(script: str) -> str:
    """1.agre: jeda tetap -> rentang acak (runtime).

    Mengembalikan naskah baru. Idempotent dan no-op per jeda bila
    jangkarnya tidak unik."""
    if AGRE_JITTER_MARKER in script:
        return script
    out = script
    for old, new in _AGRE_SLEEPS:
        if out.count(old) == 1:
            out = out.replace(old, new, 1)
    return out


# ---------------------------------------------------------------------------
# Persona Android/mobile (Ron 2026-12-09: "perbaikin script 1 2 3 4
# untuk user android... kemarin gak jalan sama sekali").
# Bukti reproduksi 9 Des (uji-android/repro-log.txt): LOOP 1 GAGAL
# "Hasil pencarian YouTube tidak muncul". Akar masalah terverifikasi
# probe DOM (probe-stdout/probe2-stdout):
# - www.youtube.com me-redirect persona Android ke m.youtube.com.
# - Input name=search_query ADA tapi rect 0x0/tersembunyi sampai
#   tombol entry pencarian diketuk (aria-label "Search YouTube",
#   class search-bar-entry-point-button). Selector ikon makro
#   (aria-label "Search"/"Telusuri", #search-icon-legacy) tidak
#   cocok di layout mobile -> klik jatuh di (0,0) -> ketik tidak
#   masuk -> hasil tidak muncul.
# - Hasil pencarian mobile = ytm-search + kartu
#   ytm-video-with-context-renderer/ytm-media-item (bukan
#   ytd-search/ytd-video-renderer); URL hasil /results?sp=...&
#   search_query= (bukan /results?search_query=).
# - Watch page mobile: #movie_player ada, video autoplay; tombol
#   play kontrol aria-label "Play video"/"Pause video".
# Perbaikan runtime (pusaka tidak diubah): selector ganda
# desktop+mobile — di desktop selector mobile tidak ada sehingga
# perilaku desktop tidak berubah. Resize 1000x500 1.agre diabaikan
# driver untuk persona mobile (lihat _resize).
MOBILE_YT_MARKER = "dukungan YouTube mobile (persona Android)"
_MOBILE_YT_PATCHES = (
    # 2.yt: ikon/entry pencarian mobile
    ("const iconLocator = 'css=button.ytSearchboxComponentSearchButton,"
     "button#search-icon-legacy,button[aria-label=\"Search\"],"
     "button[aria-label=\"Telusuri\"]';",
     "const iconLocator = 'css=button.ytSearchboxComponentSearchButton,"
     "button#search-icon-legacy,button[aria-label=\"Search\"],"
     "button[aria-label=\"Telusuri\"],"
     "button[aria-label=\"Search YouTube\"],"
     "button.search-bar-entry-point-button,"
     "button.search-bar-text,"
     "button.topbar-button-search-button,"
     "button[aria-label=\"Telusuri YouTube\"]'; // V3 runtime "
     "(Ron 2026-12-09): dukungan YouTube mobile (persona Android)"),
    # 2.yt: wadah hasil mobile (ytm-search juga terlihat di mode
    # pencarian watch page — wajib URL /results agar tidak
    # lolos palsu)
    ("const results = uiv.$('css=ytd-search', { timeout: 30 });",
     "const results = uiv.$('css=ytd-search, ytm-search', "
     "{ timeout: 30 });\n"
     "  let locResults = uiv.evaluate('return location.href');\n"
     "  for (let w = 0; w < 10 && !locResults.includes('/results');"
     " w++) {\n"
     "    uiv.sleep(1000);\n"
     "    locResults = uiv.evaluate('return location.href');\n"
     "  }\n"
     "  if (!locResults.includes('/results')) {\n"
     "    throw new Error('Hasil pencarian YouTube tidak muncul.');\n"
     "  }"),
    # 2.yt: kartu hasil mobile
    ("for(const c of document.querySelectorAll('ytd-video-renderer,"
     "ytd-rich-item-renderer')){",
     "for(const c of document.querySelectorAll('ytd-video-renderer,"
     "ytd-rich-item-renderer,ytm-video-with-context-renderer,"
     "ytm-media-item,ytm-compact-video-renderer')){"),
    # 2.yt: judul kartu mobile
    ("const t=c.querySelector('#video-title')||c.querySelector"
     "('a.ytLockupMetadataViewModelTitle')||c.querySelector"
     "('a#video-title-link');",
     "const t=c.querySelector('#video-title')||c.querySelector"
     "('a.ytLockupMetadataViewModelTitle')||c.querySelector"
     "('a#video-title-link')||c.querySelector"
     "('.media-item-headline,h3,h4')||c.querySelector"
     "('a[href*=\"/watch?v=\"]');"),
    # 2.yt: badge durasi mobile (di depan daftar sels hasil
    # transform badge-shape)
    ("const sels=['ytd-thumbnail-overlay-time-status-renderer "
     ".ytBadgeShapeText',",
     "const sels=['ytm-thumbnail-overlay-time-status-renderer "
     ".ytBadgeShapeText','ytm-thumbnail-overlay-time-status-"
     "renderer','ytd-thumbnail-overlay-time-status-renderer "
     ".ytBadgeShapeText',"),
    # 2.yt: filter fokus tidak mengunci tinggi desktop 700
    ("const focused = list.filter(v => v.isFocused && v.y > 80 "
     "&& v.y < 700);",
     "const focused = list.filter(v => v.isFocused && v.y > 50);"),
    # 3.click: toggle pencarian mobile
    ("|| uiv.$('css=button#search-icon-legacy', "
     "{ required: false, timeout: 0 });",
     "|| uiv.getByRole('button', { name: 'Search YouTube', "
     "exact: true, timeout: 0, required: false })\n"
     "    || uiv.$('css=button.search-bar-entry-point-button,"
     "button.search-bar-text,"
     "button.topbar-button-search-button', "
     "{ required: false, timeout: 0 })\n"
     "    || uiv.$('css=button#search-icon-legacy', "
     "{ required: false, timeout: 0 });"),
    # 3.click: kesiapan hasil mobile
    ("const items = document.querySelectorAll('ytd-video-renderer, "
     "ytd-rich-item-renderer, yt-lockup-view-model, "
     "#contents ytd-item-section-renderer');\n"
     "      return items.length > 0 || "
     "location.href.includes('/results?search_query=');",
     "const items = document.querySelectorAll('ytd-video-renderer, "
     "ytd-rich-item-renderer, yt-lockup-view-model, "
     "#contents ytd-item-section-renderer, "
     "ytm-video-with-context-renderer, ytm-media-item');\n"
     "      return items.length > 0 || "
     "location.href.includes('/results?');"),
    # 3.click: kartu target mobile
    ("a.closest('ytd-video-renderer, ytd-rich-item-renderer, "
     "yt-lockup-view-model, ytd-playlist-renderer');",
     "a.closest('ytd-video-renderer, ytd-rich-item-renderer, "
     "yt-lockup-view-model, ytd-playlist-renderer, "
     "ytm-video-with-context-renderer, ytm-media-item, "
     "ytm-compact-video-renderer') || "
     "a.classList.contains('media-item-thumbnail-container');"),
    ("const cardSelectors = [\n"
     "      'ytd-video-renderer',\n"
     "      'ytd-rich-item-renderer',\n"
     "      'ytd-playlist-renderer',\n"
     "      'yt-lockup-view-model'\n"
     "    ];",
     "const cardSelectors = [\n"
     "      'ytd-video-renderer',\n"
     "      'ytd-rich-item-renderer',\n"
     "      'ytd-playlist-renderer',\n"
     "      'yt-lockup-view-model',\n"
     "      'ytm-video-with-context-renderer',\n"
     "      'ytm-media-item',\n"
     "      'ytm-compact-video-renderer'\n"
     "    ];"),
    # 3.click: lockup + CTA sponsor mobile
    ("'ytd-ad-avatar-lockup-card-renderer a',",
     "'ytd-ad-avatar-lockup-card-renderer a',\n"
     "        'ytm-ad-avatar-lockup-card-renderer',\n"
     "        'ytm-ad-avatar-lockup-card-renderer a',\n"
     "        'ytm-ad-avatar-lockup-card-renderer button',"),
    ("'a.ytp-title-link'\n      ];",
     "'a.ytp-title-link',\n"
     "        'button[aria-label=\"Visit advertiser\"]',\n"
     "        '.ytp-ad-player-overlay-layout a',\n"
     "        '.ytp-ad-player-overlay-layout button',\n"
     "        'a[href*=\"googleadservices.com\"]'\n"
     "      ];"),
    # 3.click: tombol skip mobile
    ("'.ytp-ad-text[id*=\\\"skip\\\"]'\n    ];",
     "'.ytp-ad-text[id*=\\\"skip\\\"]',\n"
     "      'button[aria-label=\"Skip ad\"]',\n"
     "      'button[aria-label=\"Skip Ad\"]',\n"
     "      '[aria-label*=\"Skip ad\" i]'\n"
     "    ];"),
    # resume playback: tombol play kontrol mobile
    ("const pb = document.querySelector('.ytp-play-button');",
     "const pb = document.querySelector('.ytp-play-button, "
     "button[aria-label=\"Play video\"], "
     "button[aria-label=\"Putar video\"]');"),
    # 2.yt: verifikasi ketikan + submit pencarian (9 Des: pencarian
    # video ke-2 dari halaman watch mobile tidak terkirim — input
    # kosong, mode pencarian tetap terbuka, makro berputar di
    # findEligibleVideos halaman watch). Ketik ulang bila kosong;
    # Enter ulang bila belum pindah ke /results.
    ("pause(500, 1000);\n"
     "  b.type('${KEY_ENTER}', { nav: true });",
     "pause(500, 1000);\n"
     "  const typedNow = uiv.evaluate('const i=document"
     ".querySelector(\"input[name=search_query]\"); "
     "return i ? i.value : \"\";');\n"
     "  if (!typedNow) {\n"
     "    const again = uiv.$(searchLocator, { timeout: 5 });\n"
     "    if (again && again.visible) {\n"
     "      b.click(again.x, again.y);\n"
     "      pause(500, 900);\n"
     "      b.type(keyword);\n"
     "      pause(500, 900);\n"
     "    }\n"
     "  }\n"
     "  b.type('${KEY_ENTER}', { nav: true });\n"
     "  let locAfterEnter = '';\n"
     "  for (let w = 0; w < 10; w++) {\n"
     "    uiv.sleep(1000);\n"
     "    locAfterEnter = uiv.evaluate('return location.href');\n"
     "    if (locAfterEnter.includes('/results')) break;\n"
     "  }\n"
     "  if (!locAfterEnter.includes('/results')) {\n"
     "    const stillSearch = uiv.evaluate('const i=document"
     ".querySelector(\"input[name=search_query]\"); const r=i?"
     "i.getBoundingClientRect():null; return !!(r && r.width>0 "
     "&& r.height>0);');\n"
     "    if (stillSearch) {\n"
     "      b.type('${KEY_ENTER}', { nav: true });\n"
     "      pause(1000, 2000);\n"
     "    }\n"
     "  }"),
    # 2.yt: kartu Shorts mobile bukan video tonton (href /shorts/
    # membuka pemutar Shorts → makro throw "Video tidak terbuka")
    ("if(seconds===null||seconds<=10||!t)continue;",
     "if(seconds===null||seconds<=10||!t)continue;\n"
     "    const href0=t.getAttribute('href')||'';\n"
     "    if(href0.includes('/shorts/'))continue;"),
    # 2.yt: tombol skip iklan mobile (aria-label)
    ("const selectors=['.ytp-skip-ad-button',",
     "const selectors=['button[aria-label=\"Skip ad\"]',"
     "'button[aria-label=\"Skip Ad\"]','[aria-label*=\"Skip ad\" i]',"
     "'.ytp-skip-ad-button',"),
    # 2.yt: durasi diukur SESUDAH iklan selesai + sanity vs durasi
    # kartu (9 Des: iklan bumper 6 dtk terbaca sebagai durasi video
    # di mobile → target tonton 4 dtk; desktop terbantu skip cepat,
    # mobile skip lambat/tidak ada).
    ("const playerDuration = uiv.evaluate('const v=document"
     ".querySelector(\"video\"); return v&&v.duration&&"
     "!isNaN(v.duration)?Math.round(v.duration):null;');\n"
     "  const actual = playerDuration || video.seconds || 300;",
     "for (let adWait = 0; adWait < 12; adWait++) {\n"
     "    const adNow = uiv.evaluate('const p=document.querySelector"
     "(\"#movie_player\")||document.querySelector"
     "(\".html5-video-player\"); const v=document.querySelector"
     "(\"video\"); return (!!p && "
     "(p.classList.contains(\"ad-showing\") || "
     "p.classList.contains(\"ad-interrupting\"))) && "
     "!(v && v.ended);');\n"
     "    if (!adNow) break;\n"
     "    const adRes = checkAndHandleAds(mouseX, mouseY);\n"
     "    mouseX = adRes.lastX; mouseY = adRes.lastY;\n"
     "    uiv.sleep(1500);\n"
     "  }\n"
     "  const playerDuration = uiv.evaluate('const v=document"
     ".querySelector(\"video\"); return v&&v.duration&&"
     "!isNaN(v.duration)?Math.round(v.duration):null;');\n"
     "  const actual = (playerDuration && (!video.seconds || "
     "Math.abs(playerDuration - video.seconds) <= 90))\n"
     "    ? playerDuration : (video.seconds || playerDuration || 300);"),
    # 1.agre: penanda siap mobile
    ("'css=ytd-rich-grid-renderer'\n  ];",
     "'css=ytd-rich-grid-renderer',\n"
     "    'css=ytm-app',\n"
     "    'css=button[aria-label=\"Search YouTube\"]',\n"
     "    'css=.mobile-topbar-header-endpoint'\n"
     "  ];"),
)


_MOBILE_YT_PATCH_NAMES = (
    "2.yt ikon pencarian mobile", "2.yt wadah hasil mobile",
    "2.yt kartu hasil mobile", "2.yt judul kartu mobile",
    "2.yt badge durasi mobile", "2.yt filter fokus mobile",
    "3.click toggle pencarian mobile", "3.click kesiapan hasil mobile",
    "3.click kartu target mobile", "3.click daftar kartu mobile",
    "3.click lockup sponsor mobile", "3.click CTA judul mobile",
    "3.click tombol skip mobile", "3.click tombol play mobile",
    "2.yt verifikasi ketikan mobile", "2.yt kartu Shorts mobile",
    "2.yt tombol skip mobile", "2.yt durasi sesudah iklan mobile",
    "1.agre penanda siap mobile",
)


def mobile_yt_patch_status(script: str):
    """Status per patch mobile: [(nama, terpasang)] (v8).

    Patch dianggap terpasang bila teks barunya ada di naskah;
    relevan bila jangkar lamanya ada/ada di naskah gabungan."""
    out = []
    for i, (old, new) in enumerate(_MOBILE_YT_PATCHES):
        name = (_MOBILE_YT_PATCH_NAMES[i]
                if i < len(_MOBILE_YT_PATCH_NAMES)
                else f"patch mobile {i + 1}")
        relevant = (old in script) or (new[:60] in script)
        if relevant:
            out.append((name, new[:60] in script))
    return out


def apply_mobile_yt_fix(script: str) -> str:
    """Dukungan YouTube mobile untuk persona Android/iOS (runtime).

    Selector ganda desktop+mobile; idempotent dan no-op per patch
    bila jangkarnya tidak unik. Di desktop selector mobile tidak
    pernah cocok, jadi alur desktop tidak berubah."""
    if MOBILE_YT_MARKER in script:
        return script
    out = script
    for old, new in _MOBILE_YT_PATCHES:
        if out.count(old) == 1:
            out = out.replace(old, new, 1)
    return out


# Toleransi watchdog proxy (Ron 2026-11-27, diagnosis 2 abort):
# cek exit IP tiap 15 dtk; run baru dianggap mati setelah
# PROXY_WATCHDOG_MAX_FAILS kegagalan BERUNTUN. Awalnya 4 (60 dtk)
# — dua run 27 Nov gugur di menit ~32 karena jalur exit proxy
# outage ~60 dtk+ (cek gagal 4x), padahal proxy-nya hidup lagi
# setelah run (cek manual 5/5 OK) dan screenshot kegagalan
# menunjukkan video ikut macet di 0:00 — jadi outage-nya nyata,
# tapi 60 dtk terlalu ketat untuk residential. 8 = 120 dtk.
PROXY_WATCHDOG_MAX_FAILS = 8


# Penanda URL halaman blokir Google (deteksi captcha, B2B/5):
# HANYA bukti URL ini yang dipakai — string "CAPTCHA_FOUND" di
# source macro SENGAJA tidak dipakai (false positive terbukti).
_BLOCKED_URL_MARKERS = ("/sorry/", "sorry/index")


def is_blocked_url(url: str) -> bool:
    """True bila URL adalah halaman blokir Google (/sorry/)."""
    u = (url or "").lower()
    return any(m in u for m in _BLOCKED_URL_MARKERS)


def stamp() -> str:
    return datetime.now().strftime("%H:%M:%S")


# ---------------------------------------------------------------------------
# Prelude JS: membangun objek `uiv` di atas fungsi datar __py_* dari Python
# ---------------------------------------------------------------------------

PRELUDE = r"""
const __parse = (s) => (s === "__UIV_UNDEFINED_9f3k__" ? undefined : JSON.parse(s));

const uiv = {
  log: (msg, color) => __py_log(String(msg)),
  sleep: (x) => {
    let ms;
    if (typeof x === 'string') {
      const m = x.trim().match(/^([\d.]+)\s*(ms|s|m)?$/);
      if (!m) throw new Error('format sleep tidak dikenal: ' + x);
      const v = parseFloat(m[1]);
      ms = m[2] === 's' ? v * 1000 : (m[2] === 'm' ? v * 60000 : v);
    } else {
      ms = Number(x);
    }
    __py_sleep(Math.round(ms));
  },
  setVar: (name, value) => __py_set_var(String(name), value),
  goto: (url) => __py_goto(String(url)),
  evaluate: (code) => __parse(__py_evaluate(String(code))),
  $: (selector, opts) => {
    opts = opts || {};
    const timeout = (opts.timeout !== undefined) ? Number(opts.timeout) : -1;
    return __parse(__py_find(String(selector), timeout));
  },
  getByRole: (role, opts) => {
    opts = opts || {};
    const r = __py_get_by_role(String(role), String(opts.name || ''),
      !!opts.exact, (opts.timeout !== undefined) ? Number(opts.timeout) : 10);
    return r ? __parse(r) : null;
  },
  offset: (el, dx, dy) => ({ x: Math.round(el.x + dx), y: Math.round(el.y + dy) }),
  window: {
    resize: (w, h) => __py_resize(Number(w), Number(h)),
  },
  tabs: {
    list: () => __parse(__py_tabs_list()),
    select: (target) => __py_tabs_select(JSON.stringify(target)),
    close: () => __py_tabs_close(),
  },
  csv: {
    list: () => __parse(__py_files_list()),
  },
  text: {
    read: (name) => __py_read_file(String(name)),
  },
  page: {
    click: (el) => __py_click_element(JSON.stringify(el)),
  },
  browser: {
    click: (a, b) => {
      if (typeof a === 'object' && a !== null) __py_click_xy(Number(a.x), Number(a.y));
      else __py_click_xy(Number(a), Number(b));
    },
    hover: (p) => __py_move(Number(p.x), Number(p.y)),
    move: (x, y) => __py_move(Number(x), Number(y)),
    type: (text, opts) => __py_type(String(text), !!(opts && opts.nav)),
    mouse: {
      wheel: (dx, dy) => __py_wheel(Number(dx), Number(dy)),
      move: (x, y) => __py_move(Number(x), Number(y)),
    },
  },
};
"""


# ---------------------------------------------------------------------------
# Driver Python: implementasi __py_* di atas Playwright sync
# ---------------------------------------------------------------------------

# §27 — satu sumber kebenaran untuk kelas error TRANSIEN "context
# hancur karena navigasi". Dipakai _evaluate (§26.1), _move/_wheel
# (§27), dan semua jalur page call lain yang terekspos ke macro.
# Error ini BUKAN bug macro: halaman sedang berpindah (redirect
# berantai, navigasi susulan), jadi ditelan sopan dengan nilai aman
# — BUKAN bunuh run (exception callable Python TIDAK PERNAH bisa
# ditangkap try/catch JS di binding quickjs ini; bukti eksperimen
# §26.1 — yang bisa menahan race ini hanya Python, di sini).
_TRANSIENT_CONTEXT_MARKERS = (
    "Execution context was destroyed",
    "Target page, context or browser has been closed",
    "Target closed",
    "Cannot find context with specified id",
    # Firefox/Playwright: evaluate yang gagal di tengah pergantian
    # konteks (navigasi/tab berpindah fokus) dilaporkan sebagai
    # "@debugger eval code:..." tanpa penanda Chromium di atas —
    # terbukti membunuh putaran tes paksa iklan macet 10 Des
    # 16:35 & 16:50 (evaluate tombol play saat iklan ter-pause).
    # Kelas transien yang sama: kembalikan undefined, bukan gagal.
    "@debugger eval code",
)


def _is_transient_context_error(exc: BaseException) -> bool:
    msg = str(exc)
    return any(m in msg for m in _TRANSIENT_CONTEXT_MARKERS)


# Perbaikan tahap 12-R3 (11 Des 2026 malam): kelas error JEMBATAN
# JS-Python di bawah beban paralel (12 browser) — panggilan
# protokol gagal sesaat (InternalError Firefox, Protocol error
# Juggler, koneksi putus) padahal halaman & konteks sehat.
# Diagnosis log tahap 12: kelima "InternalError: Python call
# failed" di run itu BUKAN kelas ini (semuanya stop watchdog
# proxy mati lewat sleep — penghentian yang disengaja), jadi
# retry di sini adalah pagar untuk kegagalan jembatan sesaat,
# bukan obat putaran gagal tahap 12. Error jembatan pada
# evaluate BACA di-retry terbatas; evaluate AKSI tidak pernah
# di-retry buta (klik bisa dobel) — dikembalikan UNDEFINED
# supaya makro lanjut membaca keadaan halaman.
_BRIDGE_TRANSIENT_MARKERS = (
    "InternalError",
    "Protocol error",
    "Connection closed",
    "Session closed",
    "Cannot find context with specified id",
    "Execution context was destroyed",
    "@debugger eval code",
    "Target page, context or browser has been closed",
)


def _is_bridge_transient_error(exc: BaseException) -> bool:
    msg = str(exc)
    return any(m in msg for m in _BRIDGE_TRANSIENT_MARKERS)


# Penanda evaluate AKSI: kode yang mengubah keadaan halaman
# (klik, navigasi, submit, mutasi DOM). Evaluate tanpa penanda
# ini dianggap BACA (query DOM -> nilai) dan aman di-retry:
# menjalankannya dua kali tidak mengubah apa-apa.
_EVALUATE_ACTION_MARKERS = (
    ".click(", "dispatchEvent", ".submit(", "requestSubmit",
    "location.href =", "location.href=", "location.assign",
    "location.replace", "history.back", "history.forward",
    "history.go(", "window.open(", ".focus(", ".blur(",
    "scrollTo(", "scrollBy(", "scrollIntoView",
    "setAttribute(", "removeAttribute(", "innerHTML =",
    "innerHTML=", "textContent =", "textContent=", ".value =",
    ".value=", ".checked =", ".checked=", ".remove()",
    "appendChild", "insertAdjacentHTML", "classList.",
    "window.close", ".play(", ".pause(",
)


def _evaluate_is_action(code: str) -> bool:
    return any(m in code for m in _EVALUATE_ACTION_MARKERS)


# Retry jembatan untuk evaluate BACA: total percobaan dan jeda
# antar percobaan (detik). Aksi: 1 percobaan (tanpa retry).
EVALUATE_BRIDGE_MAX_ATTEMPTS = 3
EVALUATE_BRIDGE_BACKOFF_S = (0.3, 0.7)


# ------------------------------------------------ Script 4 tab paralel
# Desain Ron 8 Des 00:08: Script 4 jadi SATU dengan bot — tab
# kedua di browser worker yang sama menjalankan kunjungan rantai
# terus-menerus selama bot run makro 1/2/3. Pengaturan khusus +
# random INTERNAL (tidak ada kontrol UI): rantai 3-7 hop (pool
# referrer-chain-sites.json via uiv_script4.load_chain_sites —
# Google sudah dihapus dari pool, keputusan Ron 8 Des 00:09),
# dwell hop 3-10 dtk + scroll/mouse acak, hop terakhir injeksi
# link + klik asli, poll href mendarat (stabil 3 bacaan, timeout
# ~30 dtk), browse landing berlapis, klik CTA bawaan 1-5% +
# penjaga CTR harian (pick_links_volume), jeda acak 20-90 dtk
# antar kunjungan. Input user satu-satunya: links-script4.txt.
#
# Kontroler adalah state machine Python di thread runner yang
# sama (Playwright sync tidak thread-safe lintas thread): langkah
# dijalankan di irisan sleep driver (_sleep_plain + loop tunggu
# _find/_get_by_role) lewat UivDriver._s4_pump(). Semua keputusan
# berbasis wall-clock; satu panggilan step() melakukan paling
# banyak satu aksi pemblokir (goto/klik).
_S4_CTA_SCAN_JS = """() => {var STRONG=['sign up','signup','register','claim','get started','verify','join','claim now'];var GENERIC=['continue','watch','play','learn more','confirm','submit','next','open','free','start','proceed','enter','access','get access','watch now','play now','click here'];var BAD=['close','cancel','back','menu','log in','sign in','login','accept','reject','cookie','cookies','privacy','setting','manage','download','install','previous','slide','carousel','page'];var els=Array.from(document.querySelectorAll('a, button, [role="button"]'));var vis=[];for(var i=0;i<els.length;i++){var el=els[i];var r=el.getBoundingClientRect();if(r.width<=0||r.height<=0)continue;var cs=getComputedStyle(el);if(cs.display==='none'||cs.visibility==='hidden')continue;var t=((el.innerText||el.getAttribute('aria-label')||'').trim());if(!t||t.length<2||t.length>40)continue;vis.push({tag:el.tagName,text:t,x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)});}var found=null;var tier='';for(var j=0;j<vis.length;j++){var lt=vis[j].text.toLowerCase();if(BAD.some(function(b){return lt.indexOf(b)>=0;}))continue;if(STRONG.some(function(g){return lt.indexOf(g)>=0;})){found=vis[j];tier='kuat';break;}}if(!found){for(var k=0;k<vis.length;k++){var lt2=vis[k].text.toLowerCase();if(BAD.some(function(b){return lt2.indexOf(b)>=0;}))continue;if(GENERIC.some(function(g){return lt2.indexOf(g)>=0;})){found=vis[k];tier='generik';break;}}}return JSON.stringify({found:found,tier:tier,total:vis.length,sample:vis.slice(0,3).map(function(v){return v.text;})});}"""

# Accept cookies: uiv_script4.accept_cookies (klik asli,
# Ron 8 Des 12:35) — JS lama el.click() dihapus.


def s4_pick_hop_site(sites, cur_host, excluded, is_first, rng,
                     search_used=0, max_search=None):
    """Undi situs hop berikutnya (berbobot; hop-1 pakai
    weight_hop1). Host sama dengan halaman sekarang dan situs
    terlarang sesi ini (captcha) dikeluarkan. None bila kosong.

    Audit 10 Des: batas keras search engine maks 1 dari 4 hop
    (desain Ron 8 Des) — situs kind=search dikeluarkan bila
    search_used sudah mencapai max_search rantai ini."""
    cands = []
    total = 0.0
    for s in sites or []:
        if s.get("host") == cur_host:
            continue
        if s.get("name") in (excluded or ()):
            continue
        if (max_search is not None and search_used >= max_search
                and s.get("kind") == "search"):
            continue
        if not s.get("links"):
            continue
        w = s.get("weight_hop1", s.get("weight", 1.0)) if is_first \
            else s.get("weight", 1.0)
        try:
            w = float(w)
        except (TypeError, ValueError):
            w = 1.0
        if w <= 0:
            w = 1.0
        cands.append((s, w))
        total += w
    if not cands:
        return None
    r = rng.random() * total
    for s, w in cands:
        r -= w
        if r <= 0:
            return s
    return cands[-1][0]


def s4_pick_hop_link(site, visit_used, session_used, recent, rng,
                     keyword=""):
    """Pilih deep link situs (anti-ulang kunjungan > sesi >
    recent, cermin pickChainLink makro)."""
    links = site.get("links") or []
    if not links:
        return None
    kw = keyword or site.get("name", "")
    from urllib.parse import quote
    fresh, not_used, not_in_visit = [], [], []
    recent = recent or ()
    for u in links:
        u = u.replace("{q}", quote(str(kw)))
        if u in visit_used:
            continue
        not_in_visit.append(u)
        if u in session_used:
            continue
        not_used.append(u)
        if u not in recent:
            fresh.append(u)
    pool = fresh or not_used or not_in_visit
    if not pool:
        pool = [u.replace("{q}", quote(str(kw))) for u in links]
    return rng.choice(pool)


# Anggaran dinding Script 4 (perbaikan tahap 8b, 11 Des 2026):
# satu hop (goto+wait+dwell) maks 30 dtk; state pendek lain
# maks 45 dtk. Hop/state yang melewati batas diputus sopan
# (lanjut hop/kunjungan berikut), tidak menggantung sesi.
S4_HOP_BUDGET_S = 30.0
S4_STATE_BUDGET_S = 45.0


class S4TabController:
    """State machine kunjungan Script 4 di tab kedua.

    step(now) dipanggil berkala dari irisan sleep driver; semua
    tenggat berbasis wall-clock. Kegagalan satu kunjungan tidak
    pernah melempar ke alur utama (driver._s4_pump menangkap dan
    menonaktifkan sesudah 3 kegagalan beruntun).
    """

    def __init__(self, page, log, rng=None, links=None,
                 chain_sites=None, registry=None, count_path=None,
                 recent=None, link_texts=None,
                 note_start=None, note_end=None):
        self.page = page
        self.log = log
        # Eskalasi v4: catat panggilan tab S4 yang sedang berjalan
        # ke driver (watchdog stuck membaca diagnosisnya).
        self._note_start_cb = note_start
        self._note_end_cb = note_end
        self.rng = rng or random.Random()
        # Ron 8 Des 00:10: teks link injeksi mengikuti bahasa
        # negara proxy sesi (bawaan Inggris).
        self.link_texts = list(link_texts) if link_texts else \
            list(uiv_script4.LINK_TEXTS_EN)
        self.links = list(links or [])
        self.sites = list(chain_sites or [])
        self.registry = registry or {}
        self.count_path = count_path
        self.recent = list(recent or [])
        self.enabled = bool(self.links and self.sites)
        self.state = "gap"
        self.next_at = 0.0          # kapan kunjungan berikut mulai
        self.deadline = 0.0         # tenggat state berjalan
        self.next_action = 0.0      # aksi mikro berikut (dwell/browse)
        self.last_read = 0.0        # baca href terakhir (poll)
        self.mx, self.my = 640, 360
        self.session_used: set = set()
        self.excluded_sites: set = set()
        # Ron 8 Des 12:35: URL yang banner cookies-nya sudah
        # di-accept (sekali per URL, tidak klik berulang).
        self._accepted_urls: set = set()
        self.visits_done = 0
        self.landings = 0
        self._cap_logged = False
        # Perbaikan tahap 8b: batasi panggilan Playwright tab S4
        # (evaluate/mouse tanpa timeout bisa menggantung menit
        # dan memblokir thread alur utama -> stuck -> konteks
        # mati). Timeout bawaan pendek membuat satu panggilan
        # gagal cepat dan state machine lanjut.
        try:
            page.set_default_timeout(5000)
        except Exception:
            pass
        try:
            page.set_default_navigation_timeout(8000)
        except Exception:
            pass
        # Anggaran dinding per hop (goto+wait+dwell) dan per
        # state non-browse: hop yang melewati batas diputus.
        self.hop_deadline_abs = 0.0
        self.state_entered = 0.0
        self._reset_visit()

    # -- util ---------------------------------------------------------------
    def _note(self, op, detail=""):
        if self._note_start_cb is not None:
            try:
                self._note_start_cb("s4", op, detail)
            except Exception:
                pass

    def _note_done(self):
        if self._note_end_cb is not None:
            try:
                self._note_end_cb()
            except Exception:
                pass

    def _reset_visit(self):
        self.link = None
        self.depth = 0
        self.hops_done = 0
        self.chain: list = []       # [(site, url)] yang mendarat
        self.visit_used: set = set()
        self.cur_site = None
        self.cur_url = ""
        self.cur_host = ""
        self.final_site = None
        self.final_url = ""
        self.attempt = 0
        self.injected = 0
        self.prev_href = ""
        self.stable = 0
        self.landed_href = ""
        self.dwell_total = 0
        self.settle_end = 0.0
        self.browse_end = 0.0
        self.browse_started = 0.0
        self.clicked = False
        self.cta = None
        self.hop_deadline_abs = 0.0

    def _href(self) -> str:
        try:
            return self.page.url or ""
        except Exception:
            return ""

    def _eval(self, js, fallback=None):
        self._note("evaluate")
        try:
            r = self.page.evaluate(js)
            return fallback if r is None else r
        except Exception:
            return fallback
        finally:
            self._note_done()

    def _blocked(self, href: str) -> bool:
        h = (href or "").lower()
        return is_blocked_url(href or "") or "captcha" in h

    def _end_visit(self, now, gap_s=None, failed=False):
        self.visits_done += 1
        self._reset_visit()
        self.state = "gap"
        # Efisiensi cadence tab (Ron 10 Des 09:36 + 09:38:
        # hemat proxy + maksimalkan impresi): kunjungan GAGAL
        # (tidak ada pendaratan) jeda 10-30 dtk; kunjungan
        # berhasil jeda 10-40 dtk (dari 20-90). Batas sel
        # jalur Windows dicatat di log eksperimen; parameter
        # fase direct VM tidak berubah.
        if gap_s is None:
            gap_s = (self.rng.uniform(10, 30) if failed
                     else self.rng.uniform(10, 40))
        self.next_at = now + gap_s

    def _mouse_to(self, x, y):
        self._note("mouse.move", f"({x}, {y})")
        steps = self.rng.randint(6, 12)
        sx, sy = self.mx, self.my
        for i in range(1, steps + 1):
            t = i / steps
            try:
                self.page.mouse.move(round(sx + (x - sx) * t),
                                     round(sy + (y - sy) * t))
            except Exception:
                break
            time.sleep(self.rng.uniform(0.01, 0.028))
        self.mx, self.my = x, y
        self._note_done()

    def _accept_cookies(self):
        """Klik accept cookies bila banner tampil (Ron 8 Des
        12:35): klik asli via mouse, sekali per URL, log
        "[s4] accept cookies diklik di <host>". Dipanggil
        sesudah hop mendarat, sebelum injeksi, dan sesudah
        mendarat di target (sebelum scan CTA supaya tombol
        accept tidak ikut terbaca sebagai CTA dan banner
        tidak menutupi link injeksi). Tidak pernah melempar.
        """
        try:
            href = self._href()
            if href and href in self._accepted_urls:
                return ""
            clicked = uiv_script4.accept_cookies(
                self.page,
                log=lambda m: self.log(
                    "Script 4: " + m.replace("[s4] ", "")),
                rng=self.rng, mouse_to=self._mouse_to)
            if clicked and href:
                self._accepted_urls.add(href)
            return clicked
        except Exception:
            return ""

    def _micro_action(self, now):
        """Gerak hidup acak selama dwell/browse: mouse ATAU scroll."""
        roll = self.rng.random()
        try:
            if roll < 0.5:
                self._mouse_to(self.rng.randint(150, 850),
                               self.rng.randint(120, 450))
            elif roll < 0.85:
                dy = self.rng.choice([-1, 1]) * self.rng.randint(120, 450)
                ticks = self.rng.randint(3, 6)
                for _ in range(ticks):
                    self.page.mouse.wheel(0, dy // ticks)
                    time.sleep(self.rng.uniform(0.02, 0.04))
        except Exception:
            pass
        self.next_action = now + self.rng.uniform(1.5, 4.0)

    # -- state machine --------------------------------------------------------
    def step(self, now=None):
        if not self.enabled:
            return self.state
        try:
            if self.page.is_closed():
                raise RuntimeError("tab Script 4 tertutup")
        except RuntimeError:
            raise
        except Exception:
            pass
        now = time.time() if now is None else now
        # Perbaikan tahap 8b: anggaran dinding per hop <=30 dtk.
        # Hop yang melewati batas (halaman menggantung sebagian:
        # href berubah tapi tak pernah stabil, dsb.) diputus:
        # navigasi tab S4 ke about:blank untuk memutus muatan
        # menggantung, lalu lanjut hop berikut / injeksi.
        if (self.state in ("hop_goto", "hop_wait", "hop_dwell",
                           "reinject_wait")
                and self.hop_deadline_abs
                and now > self.hop_deadline_abs):
            name = ((self.cur_site or self.final_site or {})
                    .get("name", "?"))
            self.log(f"Script 4: hop {name} melewati batas "
                     f"{int(S4_HOP_BUDGET_S)} dtk — diputus, "
                     "rantai lanjut tanpa membakar sesi.")
            self.hop_deadline_abs = 0.0
            try:
                self.page.goto("about:blank",
                               wait_until="commit", timeout=3000)
            except Exception:
                pass
            self.state = "hop_goto"
            self.state_entered = now
            return self.state
        # Batas per state untuk state pendek (bukan browse/
        # settle yang memang berdurasi panjang): state yang
        # tidak berpindah >45 dtk = kunjungan gagal, akhiri
        # kunjungan sopan, jangan gantung sesi.
        if (self.state not in ("gap", "browse", "settle")
                and self.state_entered
                and now - self.state_entered > S4_STATE_BUDGET_S):
            self.log(f"Script 4: state {self.state} melewati "
                     f"batas {int(S4_STATE_BUDGET_S)} dtk — "
                     "kunjungan diakhiri, tab lanjut kunjungan "
                     "berikut.")
            self._end_visit(now, failed=True)
            self.state_entered = now
            return self.state
        prev_state = self.state
        handler = getattr(self, "_st_" + self.state, None)
        if handler is not None:
            # Eskalasi v4: panggilan S4 yang menggantung terlihat
            # watchdog sebagai state + operasi spesifik di dalam
            # handler (goto/evaluate/klik menimpa catatan ini).
            self._note(f"step:{self.state}")
            try:
                handler(now)
            finally:
                self._note_done()
        if self.state != prev_state:
            self.state_entered = now
        return self.state

    def _st_gap(self, now):
        if now < self.next_at:
            return
        # Cap harian A11: tercapai -> diam, cek lagi 5 menit.
        try:
            _cap, _used, reached = uiv_script4.cap_status(
                count_path=self.count_path)
        except Exception:
            reached = False
        if reached:
            if not self._cap_logged:
                self.log("Script 4: cap impresi harian tercapai "
                         "— tab berhenti sampai besok.")
                self._cap_logged = True
            self.next_at = now + 300
            return
        picked = uiv_script4.pick_links_volume(
            self.links, rng=self.rng, visits=1,
            count_path=self.count_path, registry=self.registry)
        if not picked:
            # Audit 10 Des: jangan diam tanpa sebab — catat
            # (dibatasi sekali per 5 menit) bila tidak ada link
            # yang bisa dipilih (cap per link / registry).
            if now - getattr(self, "_nopick_logged_at", 0) >= 300:
                self._nopick_logged_at = now
                self.log("Script 4: tidak ada link yang bisa "
                         "dipilih saat ini (cap per link / "
                         "registry) — cek lagi 60 dtk.")
            self.next_at = now + 60
            return
        self.link = picked[0]
        # Cadence jalur tab Windows (persetujuan Ron 10 Des
        # 09:38 + penegasan 09:52 "persingkat rantai nya",
        # target 10.000 impresi dari 250 proxy/hari = >=40
        # impresi/proxy, laju >=27/jam): rantai 2-4 hop
        # berbobot condong 2-3 (dari 3-7), jeda antar
        # kunjungan 10-40 dtk (dari 20-90). Minimal 2 hop
        # web luar sebelum injeksi supaya rantai referrer
        # tetap masuk akal; dwell per hop tetap manusiawi.
        # Batas sel baru jalur Windows — dicatat di log
        # eksperimen; parameter fase direct VM tidak berubah.
        self.depth = self.rng.choices(
            [2, 3, 4], weights=[4, 4, 2])[0]
        # Batas keras search engine: maks 1 dari 4 hop.
        self.max_search = max(1, self.depth // 4)
        self.search_used = 0
        self.hops_done = 0
        self.chain = []
        self.visit_used = set()
        self.cur_host = ""
        self.log(f"Script 4: rantai: {self.depth} hop untuk "
                 f"{self.link.get('url', '')}")
        self.state = "hop_goto"

    def _st_hop_goto(self, now):
        if self.hops_done >= self.depth:
            self._to_inject(now)
            return
        site = s4_pick_hop_site(
            self.sites, self.cur_host, self.excluded_sites,
            self.hops_done == 0, self.rng,
            search_used=getattr(self, "search_used", 0),
            max_search=getattr(self, "max_search", None))
        if site is None:
            self.log("Script 4: rantai: tidak ada hop lagi di "
                     "pool — rantai berhenti.")
            self._to_inject(now)
            return
        url = s4_pick_hop_link(site, self.visit_used,
                               self.session_used, self.recent,
                               self.rng,
                               self.link.get("keyword", ""))
        if not url:
            self.hops_done += 1
            return
        self.cur_site = site
        self.cur_url = url
        self.hops_done += 1
        self.log(f"Script 4: hop {self.hops_done}/{self.depth}: "
                 f"{site['name']} — {url}")
        self._note("goto", url)
        try:
            # commit cukup: hop_wait mem-poll href stabil.
            # domcontentloaded di situs berat bisa menggantung
            # jauh melewati timeout Playwright saat mesin sibuk.
            self.page.goto(url, wait_until="commit",
                           timeout=8000)
        except Exception:
            pass  # hop_wait memutuskan mendarat/gagal dari href
        finally:
            self._note_done()
        self.prev_href = ""
        self.deadline = now + 20
        self.hop_started = now
        # Anggaran hop total (wait 20 + dwell maks 10).
        self.hop_deadline_abs = now + S4_HOP_BUDGET_S
        self.last_read = 0.0
        self.state = "hop_wait"

    def _st_hop_wait(self, now):
        if now - self.last_read < 0.7:
            return
        self.last_read = now
        href = self._href()
        if self._blocked(href):
            name = (self.cur_site or {}).get("name", "?")
            self.excluded_sites.add(name)
            self.log(f"Script 4: captcha di hop {name} — situs "
                     "dikecualikan sesi ini, kunjungan diakhiri "
                     "(alur utama tidak disentuh).")
            self._end_visit(now, gap_s=self.rng.uniform(10, 30))
            return
        check = (self.cur_site or {}).get("check", "")
        if href and check and check in href and href == self.prev_href:
            # Mendarat: accept cookies dulu (banner bisa
            # menutupi konten/link), lalu dwell baca hop.
            self._accept_cookies()
            self.chain.append((self.cur_site, self.cur_url))
            if self.cur_site.get("kind") == "search":
                self.search_used = getattr(
                    self, "search_used", 0) + 1
            self.session_used.add(self.cur_url)
            self.visit_used.add(self.cur_url)
            self.final_site = self.cur_site
            self.final_url = self.cur_url
            self.cur_host = self.cur_site.get("host", "")
            self.deadline = now + self.rng.uniform(3, 10)
            self.next_action = now + self.rng.uniform(0.4, 1.4)
            self.state = "hop_dwell"
            return
        self.prev_href = href or ""
        # Efisiensi: halaman masih kosong sesudah 7 dtk =
        # hop mati — gagalkan sekarang, jangan bakar sisa
        # tenggat 20 dtk (tab harus produktif selama browser
        # hidup; pendaratan normal terdeteksi <7 dtk).
        blank_dead = (now - getattr(self, "hop_started", now) >= 7
                      and href in ("", "about:blank"))
        if now >= self.deadline or blank_dead:
            self.log(f"Script 4: hop "
                     f"{(self.cur_site or {}).get('name', '?')} "
                     "GAGAL dimuat"
                     + (" (halaman kosong)" if blank_dead else "")
                     + " — dilewati, rantai lanjut.")
            self.hop_deadline_abs = 0.0
            self.state = "hop_goto"

    def _st_hop_dwell(self, now):
        if now >= self.next_action:
            self._micro_action(now)
        if now >= self.deadline:
            self.hop_deadline_abs = 0.0
            self.state = "hop_goto"

    def _to_inject(self, now):
        if not self.chain or self.final_site is None:
            self.log("Script 4: rantai GAGAL — tidak ada hop "
                     "yang mendarat. Link dilewati, TANPA "
                     "fallback ke sumber lain.")
            self._end_visit(now, failed=True)
            return
        href = self._href()
        if self.final_site.get("check", "") not in href:
            self.log(f"Script 4: halaman saat ini bukan "
                     f"{self.final_site['name']} — mendarat "
                     "ulang sekali.")
            self._note("goto", self.final_url)
            try:
                self.page.goto(self.final_url,
                               wait_until="commit",
                               timeout=8000)
            except Exception:
                pass
            finally:
                self._note_done()
            self.prev_href = ""
            self.deadline = now + 20
            self.hop_started = now
            self.hop_deadline_abs = now + S4_HOP_BUDGET_S
            self.last_read = 0.0
            self.state = "reinject_wait"
            return
        self.attempt = 0
        self.injected = 0
        self.state = "inject"

    def _st_reinject_wait(self, now):
        if now - self.last_read < 0.7:
            return
        self.last_read = now
        href = self._href()
        if self._blocked(href):
            name = (self.final_site or {}).get("name", "?")
            self.excluded_sites.add(name)
            self.log(f"Script 4: captcha saat mendarat ulang "
                     f"{name} — situs dikecualikan sesi ini, "
                     "kunjungan diakhiri.")
            self._end_visit(now, gap_s=self.rng.uniform(10, 30))
            return
        check = (self.final_site or {}).get("check", "")
        if href and check and check in href and href == self.prev_href:
            self._accept_cookies()
            self.attempt = 0
            self.injected = 0
            self.state = "inject"
            return
        self.prev_href = href or ""
        blank_dead = (now - getattr(self, "hop_started", now) >= 7
                      and href in ("", "about:blank"))
        if now >= self.deadline or blank_dead:
            self.log(f"Script 4: "
                     f"{(self.final_site or {}).get('name', '?')} "
                     "GAGAL dimuat ulang"
                     + (" (halaman kosong)" if blank_dead else "")
                     + " — link dilewati, TANPA "
                     "fallback ke sumber lain.")
            self._end_visit(now, failed=True)

    def _inject_js(self) -> str:
        # Ron 8 Des 00:10: gaya native — warisi tipografi halaman
        # (font/warna link bawaan), disisipkan ke alur konten
        # utama (article/main) supaya terlihat seperti link
        # editorial biasa, bukan tombol mencolok asing.
        text = self.rng.choice(self.link_texts)
        return ("() => { if (!document.body) return; const old = "
                "document.getElementById('v3-refer-link'); if (old) "
                "old.remove(); const a = document.createElement('a'); "
                "a.id = 'v3-refer-link'; a.href = "
                + json.dumps(self.link.get("url", ""))
                + "; a.target = '_self'; a.textContent = "
                + json.dumps(" " + text)
                + "; a.style.cssText = 'font:inherit;color:inherit;"
                "text-decoration:underline;cursor:pointer;'; "
                "(document.querySelector('article p, main p, "
                "article, main') || document.body)"
                ".appendChild(a); "
                "a.scrollIntoView({block: 'center'}); }")

    def _st_inject(self, now):
        # Banner cookies bisa menutupi link injeksi: accept
        # dulu sebelum menyisipkan/mengklik link.
        self._accept_cookies()
        if self.injected == 0:
            self._eval("() => { window.scrollTo({top: 0, "
                       "behavior: 'smooth'}); }")
        self._eval(self._inject_js())
        self.injected += 1
        self.deadline = now + self.rng.uniform(0.8, 1.5)
        self.state = "inject_wait"

    def _st_inject_wait(self, now):
        if now < self.deadline:
            return
        raw = self._eval(
            "() => { const el = document.getElementById("
            "'v3-refer-link'); if (!el) return ''; "
            "el.scrollIntoView({block: 'center', behavior: "
            "'instant'}); const r = "
            "el.getBoundingClientRect(); return JSON.stringify({"
            "x: Math.round(r.left + r.width / 2), y: Math.round("
            "r.top + r.height / 2), w: r.width, h: r.height, "
            "vh: window.innerHeight}); }",
            "")
        pt = None
        try:
            d = json.loads(raw) if raw else {}
            # Klik hanya bila titik di dalam viewport — halaman
            # yang menggeser layout (iklan lazy) bisa memindahkan
            # link sesudah scroll; titik di luar viewport = klik
            # meleset, jadi perlakukan seperti tidak terlihat.
            vh = int(d.get("vh") or 1080)
            if (d.get("w", 0) > 0 and d.get("h", 0) > 0
                    and 0 <= int(d["y"]) <= vh):
                pt = (int(d["x"]) + self.rng.randint(-8, 8),
                      int(d["y"]) + self.rng.randint(-4, 4))
        except Exception:
            pt = None
        if pt is None:
            if self.injected < 2:
                self.log(f"Script 4: link sisipan tidak ditemukan "
                         f"di {self.final_site['name']} — injeksi "
                         "ulang sekali.")
                self.state = "inject"
            else:
                self.log(f"Script 4: sumber "
                         f"{self.final_site['name']} GAGAL — link "
                         "sisipan tidak ditemukan/terlihat. Link "
                         "dilewati, TANPA fallback ke sumber lain.")
                self._end_visit(now, failed=True)
            return
        self._click_pt = pt
        self.state = "click"

    def _st_click(self, now):
        # Baca ulang rect sesaat sebelum klik: layout halaman
        # bisa bergeser (iklan lazy) antara inject_wait dan klik.
        raw = self._eval(
            "() => { const el = document.getElementById("
            "'v3-refer-link'); if (!el) return ''; "
            "el.scrollIntoView({block: 'center', behavior: "
            "'instant'}); const r = "
            "el.getBoundingClientRect(); return JSON.stringify({"
            "x: Math.round(r.left + r.width / 2), y: Math.round("
            "r.top + r.height / 2), w: r.width, h: r.height, "
            "vh: window.innerHeight}); }",
            "")
        try:
            d = json.loads(raw) if raw else {}
            vh = int(d.get("vh") or 1080)
            if (d.get("w", 0) > 0 and d.get("h", 0) > 0
                    and 0 <= int(d["y"]) <= vh):
                self._click_pt = (
                    int(d["x"]) + self.rng.randint(-8, 8),
                    int(d["y"]) + self.rng.randint(-4, 4))
        except Exception:
            pass
        x, y = self._click_pt
        self.log(f"Script 4: klik {self.final_site['name']} "
                 f"di ({x}, {y})")
        self._mouse_to(x, y)
        time.sleep(self.rng.uniform(0.12, 0.4))
        self._note("klik", f"({x}, {y})")
        try:
            self.page.mouse.click(x, y)
        except Exception:
            pass
        finally:
            self._note_done()
        self.prev_href = ""
        self.stable = 0
        self.landed_href = ""
        self.deadline = now + 30
        self.last_read = 0.0
        self.state = "poll"

    def _st_poll(self, now):
        if now - self.last_read < 0.7:
            return
        self.last_read = now
        href = self._href()
        if self._blocked(href):
            name = (self.final_site or {}).get("name", "?")
            self.excluded_sites.add(name)
            self.log(f"Script 4: captcha sesudah klik dari "
                     f"{name} — situs dikecualikan sesi ini, "
                     "kunjungan diakhiri.")
            self._end_visit(now, gap_s=self.rng.uniform(10, 30))
            return
        host = (self.final_site or {}).get("host", "")
        if href and host and host not in href:
            if href == self.prev_href:
                self.stable += 1
            else:
                self.stable = 0
                self.prev_href = href
            if self.stable >= 2:
                self.landed_href = href
                self.deadline = now + self.rng.uniform(1.5, 2.5)
                self.state = "confirm"
                return
        else:
            self.prev_href = ""
            self.stable = 0
        if now >= self.deadline:
            self.attempt += 1
            if self.attempt < 2:
                self.log(f"Script 4: klik dari "
                         f"{self.final_site['name']} tidak "
                         f"mendarat (masih di {href or '?'}), "
                         f"percobaan {self.attempt}/2.")
                self.injected = 0
                self.state = "inject"
            else:
                self.log(f"Script 4: klik dari "
                         f"{self.final_site['name']} tidak "
                         f"mendarat di target (masih di "
                         f"{href or '?'}). Lanjut ke link berikut.")
                self._end_visit(now, failed=True)

    def _st_confirm(self, now):
        if now < self.deadline:
            return
        href = self._href()
        if href and href != self.landed_href:
            self.log(f"Script 4: redirect susulan terdeteksi: "
                     f"{self.landed_href} -> {href}")
            self.landed_href = href
        now_href = self.landed_href
        link_host = self.link.get("host") or ""
        if link_host == "asiafilm.org" and now_href == self.link.get("url"):
            self.log("Script 4: PERINGATAN — mendarat di URL "
                     "shortlink itu sendiri (redirect belum "
                     "terlihat saat poll).")
        if link_host and link_host not in now_href:
            self.log(f"Script 4: target redirect ke host lain: "
                     f"{now_href} (host asal {link_host}).")
        names = " -> ".join(s["name"] for s, _u in self.chain)
        self.log(f"Script 4: mendarat di target via {names} "
                 f"— {now_href}")
        detail = " -> ".join(f"{s['name']}({u})"
                              for s, u in self.chain)
        self.log(f"Script 4: rantai kunjungan: {detail} "
                 "-> target")
        self.landings += 1
        # Mendarat di target: accept cookies sebelum
        # settle/browse/scan CTA (banner tidak menutupi CTA
        # dan tombol accept tidak terbaca sebagai CTA).
        self._accept_cookies()
        self.dwell_total = int(self.link.get("dwell")
                               or self.rng.randint(60, 180))
        if self.link.get("dwell_kind"):
            self.log(f"Script 4: profil dwell: "
                     f"{self.link['dwell_kind']} "
                     f"{self.dwell_total} dtk.")
        settle = self.rng.randint(10, 25) if self.dwell_total > 30 else 0
        self.browse_started = now
        self.settle_end = now + settle
        self.next_action = now + self.rng.uniform(0.5, 1.5)
        self.state = "settle" if settle > 0 else "cta"

    def _st_settle(self, now):
        if now >= self.next_action:
            self._micro_action(now)
        if now >= self.settle_end:
            self.state = "cta"

    def _st_cta(self, now):
        raw = self._eval(_S4_CTA_SCAN_JS, "")
        cta = None
        try:
            parsed = json.loads(raw) if raw else None
        except Exception:
            parsed = None
        if parsed:
            pick = parsed.get("found")
            pick_txt = (f" — pilihan: '{pick['text']}' "
                        f"({parsed.get('tier') or 'generik'})"
                        if pick else " — pilihan: -")
            sample = " | ".join(parsed.get("sample") or []) or "-"
            self.log(f"Script 4: CTA di destinasi: "
                     f"{parsed.get('total', 0)} elemen klik "
                     f"(contoh: {sample}).{pick_txt}")
            cta = pick
        if self.link.get("click_through") and cta:
            self.log(f"Script 4: klik CTA di destinasi: "
                     f"'{cta['text']}' ({cta['tag']}) di "
                     f"({cta['x']}, {cta['y']}).")
            self._mouse_to(int(cta["x"]), int(cta["y"]))
            time.sleep(self.rng.uniform(0.12, 0.4))
            self._note("klik-cta", f"({cta['x']}, {cta['y']})")
            try:
                self.page.mouse.click(int(cta["x"]), int(cta["y"]))
            except Exception:
                pass
            finally:
                self._note_done()
            self.clicked = True
            self.deadline = now + self.rng.uniform(3, 5)
            self.state = "cta_wait"
            return
        if self.link.get("click_through"):
            self.log("Script 4: kunjungan ini ditandai "
                     "klik-through, tapi tidak ada CTA yang masuk "
                     "akal di destinasi — hanya impresi.")
        self._to_browse(now)

    def _st_cta_wait(self, now):
        if now < self.deadline:
            return
        href = self._href()
        if href:
            self.log(f"Script 4: sesudah klik CTA: {href}")
        self._to_browse(now)

    def _to_browse(self, now):
        elapsed = now - self.browse_started
        remain = max(1.0, self.dwell_total - elapsed)
        total = max(remain, self.rng.uniform(10, 30)) \
            if self.clicked else remain
        self.browse_end = now + total
        self.next_action = now + self.rng.uniform(0.5, 1.5)
        self.log(f"Script 4: browsing di halaman target "
                 f"selama {int(total)} detik...")
        self.state = "browse"

    def _st_browse(self, now):
        if now >= self.next_action:
            self._micro_action(now)
        if now >= self.browse_end:
            self.log(f"Script 4: selesai browsing "
                     f"({int(now - self.browse_started)}s).")
            self._end_visit(now)


class UivDriver:
    def __init__(self, context, page, data_sources: dict, log_fp,
                 log_sink=None):
        self.context = context
        self.page = page
        self.data_sources = data_sources  # nama file -> Path
        self.log_fp = log_fp
        self.log_sink = log_sink  # callable(msg) opsional (mis. log UI)
        self.vars = {"!TIMEOUT_PAGELOAD": 60, "!TIMEOUT_WAIT": 30}
        self.abort = threading.Event()
        self.abort_reason = ""
        # B8: batas run 90 menit dihitung per SESI, bukan per loop.
        # session_started di-set SEKALI di awal run_flow dan TIDAK
        # PERNAH direset per loop — _guard() memakainya untuk
        # RUN_CAP_SECONDS. loop_started direset tiap loop (dan tiap
        # pemulihan stuck) — dipakai deteksi stuck / pengukuran
        # "sejak loop mulai". run_started dipertahankan sebagai
        # alias loop_started demi kompatibilitas pembaca lama.
        self.session_started = time.time()
        self.loop_started = time.time()
        self.run_started = self.loop_started
        # Deteksi captcha (tugas 5): True bila halaman blokir
        # Google (/sorry/) pernah terlihat di tab script.
        self.captcha_detected = False
        self.captcha_evidence = ""
        self.tag = ""            # identitas profile, mis. "P1"
        self.human = False       # human behavior acak (build .14)
        self.rng = random.Random()
        self._mx, self._my = 640, 360   # posisi mouse terakhir diketahui
        self._last_consent = 0.0  # sapuan terima-cookie terakhir
        self.script_closed = False      # script menutup browser sendiri
        self.closed_by_script = False   # tutup eksplisit script di loop ini
        self.warm_tab = None            # tab warming aktif (build .22)
        # Manajemen tab (build .36, perintah pengguna): bot
        # MENGIKUTI script — tab baru yang terbuka diikuti
        # sebagai tab aktif, perpindahan script dihormati,
        # runtime tidak pernah memaksa balik ke tab pertama.
        # tab_activity: id(page) -> terakhir kali page itu jadi
        # tab aktif driver (dasar penutup tab nganggur).
        # _tab_owned: id(page) buatan runtime (warming dsb) —
        # tidak pernah diikuti sebagai tab script.
        self.tab_activity: dict = {id(page): time.time()}
        self._tab_owned: set = set()
        # Script 4 tab paralel (Ron 8 Des 00:08): kontroler +
        # page tab kedua; diisi run_flow bila s4_tab aktif.
        # Tab S4 masuk _tab_owned (tidak pernah diikuti sebagai
        # tab script) dan tidak masuk tab_activity (penutup tab
        # nganggur tidak menyentuhnya).
        self.s4 = None
        self.s4_page = None
        self._s4_errors = 0
        # (tabs.close / evaluate window.close); di-reset tiap loop.
        # Deteksi stuck (build .33): heartbeat kemajuan terakhir,
        # penanda loop berjalan, dan status pemulihan stuck.
        self.last_progress = time.time()
        self.loop_active = False
        self.stuck_requested = False
        self.stuck_recoveries = 0
        # v8: heartbeat berbasis kemajuan nyata. last_progress
        # hanya maju bila tanda tangan kemajuan (URL + posisi
        # video + judul + scroll) berubah; panggilan binding
        # semata dicatat di _last_binding, bukan kemajuan.
        self._progress_sig = None
        self._last_binding = time.time()
        self._last_sig_sample = 0.0
        # Tekanan protokol (perbaikan 12 browser): interval
        # sig adaptif, cap waktu evaluate makro sukses
        # terakhir, URL pindai consent terakhir, dan penghitung
        # panggilan protokol per kategori (dilaporkan per loop
        # sebagai [proto] supaya tekanan terukur, bukan ditebak).
        self._sig_interval = SIG_BASE_INTERVAL_S
        self._last_macro_eval_ok = 0.0
        self._consent_url = None
        self.proto_calls = {"sig": 0, "consent": 0, "find": 0,
                            "evaluate": 0}
        # Eskalasi v4 (tahap 12-R3): panggilan Playwright terakhir
        # yang sedang berjalan / baru selesai — tab mana, operasi
        # apa, sejak kapan. Watchdog stuck membaca ini untuk
        # diagnosis sebelum memilih tindakan (tahap 12: eskalasi
        # v3 menutup tab utama buta; 18/19 worker tidak lepas
        # karena panggilan yang menggantung bukan panggilan
        # page-scoped tab utama). Diisi run_flow: direktori
        # profile sesi ini (untuk eskalasi terakhir v4).
        self._last_call = {"tab": "-", "op": "-", "detail": "",
                           "started": 0.0, "done": 0.0}
        self.profile_dir = None
        self._yt_page = page
        self._gate_last_progress = time.time()
        self._gate_timed_out = False

    # -- util ---------------------------------------------------------------
    def log(self, msg: str):
        shown = f"[{self.tag}] {msg}" if self.tag else msg
        line = f"[{stamp()}] {shown}"
        try:
            print(line, flush=True)
        except Exception:
            pass
        if self.log_sink is not None:
            self.log_sink(shown)
        if self.log_fp is not None:
            self.log_fp.write(line + "\n")
            self.log_fp.flush()

    def page_is_closed(self) -> bool:
        try:
            return bool(self.page.is_closed())
        except Exception:
            return False

    def mark_progress(self):
        """Catat aktivitas binding (v8: BUKAN kemajuan).

        Build lama memajukan heartbeat di tiap binding sehingga
        loop polling yang tidak pernah maju tidak pernah dianggap
        stuck. Sekarang mark_progress hanya mencatat panggilan
        terakhir; kemajuan nyata dicatat note_real_progress()
        dari tanda tangan halaman yang berubah."""
        self._last_binding = time.time()

    # -- diagnosis panggilan terakhir (eskalasi v4) -------------------------
    def note_call_start(self, tab: str, op: str, detail: str = ""):
        """Catat panggilan Playwright yang mulai berjalan.

        tab: "utama" | "s4". Dipanggil dari thread worker sebelum
        panggilan; note_call_end sesudahnya. Watchdog membaca
        salinannya lewat last_call_diag() — dict diganti utuh
        (bukan dimutasi) supaya bacaan lintas thread konsisten."""
        self._last_call = {"tab": tab, "op": op,
                           "detail": str(detail)[:120],
                           "started": time.time(), "done": 0.0}

    def note_call_end(self):
        c = self._last_call
        self._last_call = {**c, "done": time.time()}

    def last_call_diag(self, now=None) -> dict:
        """Diagnosis panggilan terakhir untuk watchdog/log."""
        now = time.time() if now is None else now
        c = dict(self._last_call)
        c["in_flight"] = bool(c["started"]) and not c["done"]
        c["age_s"] = (now - c["started"]) if c["started"] else 0.0
        return c

    def note_real_progress(self, sig=None):
        """Majukan heartbeat bila tanda tangan kemajuan berubah."""
        if sig is not None and sig == getattr(self, "_progress_sig", None):
            return False
        self._progress_sig = sig
        self.last_progress = time.time()
        return True

    def _sample_progress_signature(self, force=False):
        """Ambil tanda tangan kemajuan halaman (baca-saja, throttle).

        URL + currentTime/duration video + judul + scrollY.
        Berubah = halaman/script benar-benar maju. Dipanggil dari
        thread worker (binding/sleep), bukan thread watchdog.

        Tekanan protokol (perbaikan 12 browser): interval
        adaptif (basis 12 dtk, melambat saat evaluate sig
        sendiri lambat) dan sig dilewati bila evaluate makro
        baru saja sukses dalam interval ini — jalur makro
        sudah menyentuh protokol, sig tambahan hanya antre."""
        now = time.time()
        interval = getattr(self, "_sig_interval",
                           SIG_BASE_INTERVAL_S)
        if not force:
            if now - getattr(self, "_last_sig_sample", 0.0) \
                    < interval:
                return
            if now - getattr(self, "_last_macro_eval_ok", 0.0) \
                    < interval:
                return
        self._last_sig_sample = now
        self.note_call_start("utama", "evaluate:sig")
        _t0 = time.time()
        try:
            sig = self.page.evaluate("""() => {
              const v = document.querySelector('video');
              return [location.href, document.title || '',
                v ? Math.round(v.currentTime * 2) : -1,
                v ? Math.round(v.duration || 0) : -1,
                Math.round(window.scrollY || 0),
                document.readyState].join('|');
            }""")
        except Exception:
            self._sig_interval = _sig_interval_next(
                interval, SIG_VERY_SLOW_DURATION_S)
            return
        finally:
            self.note_call_end()
        self._sig_interval = _sig_interval_next(
            interval, time.time() - _t0)
        try:
            self.proto_calls["sig"] += 1
        except Exception:
            pass
        self.note_real_progress(str(sig))
        try:
            if "youtube.com" in (self.page.url or ""):
                self._yt_page = self.page
        except Exception:
            pass

    def _check_blocked_url(self) -> bool:
        """Cek apakah tab script sedang di halaman blokir Google
        (/sorry/). Bila ya: catat SEKALI (log memuat frasa
        "halaman blokir/captcha terdeteksi" yang dipindai
        anticaptcha.scan_log_for_captcha) dan kembalikan True.
        Frasa ini SENGAJA bukan "CAPTCHA TERDETEKSI": string itu
        kini hanya dicetak pemanggil sesudah probe YouTube gagal
        (vonis rotasi — pemicu rotasi di loop_continuous.sh).
        Tidak pernah melempar; tidak mendeteksi dari string
        "CAPTCHA_FOUND" di source macro."""
        if getattr(self, "captcha_detected", False):
            return True
        try:
            url = self.page.url or ""
        except Exception:
            return False
        if is_blocked_url(url):
            self.captcha_detected = True
            self.captcha_evidence = url
            self.log("Halaman blokir/captcha terdeteksi — "
                     f"Google /sorry/: {url}")
            return True
        return False

    def _guard(self):
        if self.abort.is_set():
            raise RuntimeError(f"Run dihentikan: {self.abort_reason}")
        # B8: cap sesi — session_started TIDAK PERNAH direset per
        # loop, jadi run 9 loop tidak bisa berjalan 9x90 menit.
        # getattr: driver sebagian (suite lama) yang tidak punya
        # session_started jatuh ke run_started.
        started = getattr(self, "session_started", self.run_started)
        if time.time() - started > RUN_CAP_SECONDS:
            raise RuntimeError("Batas waktu run (90 menit) tercapai")
        # v8: cap per-loop — satu iterasi makro berbatas keras
        # walau heartbeat-nya segar.
        loop_started = getattr(self, "loop_started", started)
        if getattr(self, "loop_active", False) and \
                time.time() - loop_started > LOOP_CAP_SECONDS:
            raise RuntimeError(
                f"Batas waktu per-loop ({LOOP_CAP_SECONDS // 60} "
                "menit) tercapai")
        # Deteksi captcha berkala (murah: page.url hanya atribut
        # lokal Playwright, tanpa traffic): begitu halaman blokir
        # terlihat, hentikan lewat pengecualian — run_flow
        # menangkapnya dan mengembalikan ended="captcha".
        if self._check_blocked_url():
            raise RuntimeError(
                "Halaman blokir/captcha terdeteksi — Google "
                f"/sorry/: {self.captcha_evidence}")

    # -- binding untuk QuickJS ----------------------------------------------
    def bind(self, ctx: quickjs.Context):
        import traceback

        def wrap(name, fn):
            def inner(*a):
                self.mark_progress()
                # v8: _guard di SEMUA binding (termasuk log/move/
                # wheel) agar cap sesi/per-loop + abort berlaku
                # di mana pun; tanda tangan kemajuan disampel
                # berkala dari thread worker ini.
                self._guard()
                self._sample_progress_signature()
                if self.loop_active:
                    # Build .36: ikuti tab baru yang dibuka
                    # script (klik target _blank dsb) — fokus
                    # mengikuti script, bukan tab pertama.
                    self._adopt_new_tab()
                if name not in ("log", "set_var", "sleep"):
                    # Tekanan protokol: pindai consent hanya
                    # saat URL berubah (banner muncul saat
                    # navigasi) atau tiap CONSENT_RESCAN_S —
                    # bukan tiap 2,5 dtk seperti sebelumnya
                    # (puluhan panggilan locator per pindai).
                    now = time.time()
                    try:
                        _url = self.page.url or ""
                    except Exception:
                        _url = ""
                    if _consent_scan_due(
                            now, self._last_consent, _url,
                            getattr(self, "_consent_url", None)):
                        _deep = _url != getattr(
                            self, "_consent_url", None)
                        self._last_consent = now
                        self._consent_url = _url
                        try:
                            self.proto_calls["consent"] += 1
                        except Exception:
                            pass
                        accept_all_cookies(self.page, self.log,
                                           deep=_deep)
                # Eskalasi v4: catat panggilan binding yang sedang
                # berjalan (tab utama) supaya watchdog stuck tahu
                # operasi apa yang menggantung.
                self.note_call_start("utama", name)
                try:
                    return fn(*a)
                except Exception:
                    self.log(f"  [runtime] {name} error: "
                             + traceback.format_exc(limit=2).strip()
                             .splitlines()[-1])
                    raise
                finally:
                    self.note_call_end()
            return inner

        ctx.add_callable("__py_log", wrap("log", lambda msg: self.log(f"  [uiv] {msg}")))
        ctx.add_callable("__py_sleep", wrap("sleep", self._sleep))
        ctx.add_callable("__py_set_var", wrap("set_var", lambda n, v: self.vars.__setitem__(n, v)))
        ctx.add_callable("__py_goto", wrap("goto", self._goto))
        ctx.add_callable("__py_evaluate", wrap("evaluate", self._evaluate))
        ctx.add_callable("__py_find", wrap("find", self._find))
        ctx.add_callable("__py_get_by_role", wrap("get_by_role", self._get_by_role))
        ctx.add_callable("__py_click_xy", wrap("click_xy", self._click_xy))
        ctx.add_callable("__py_click_element", wrap("click_element", self._click_element))
        ctx.add_callable("__py_move", wrap("move", self._move))
        ctx.add_callable("__py_wheel", wrap("wheel", self._wheel))
        ctx.add_callable("__py_type", wrap("type", self._type))
        ctx.add_callable("__py_resize", wrap("resize", self._resize))
        ctx.add_callable("__py_tabs_list", wrap("tabs_list", self._tabs_list))
        ctx.add_callable("__py_tabs_select", wrap("tabs_select", self._tabs_select))
        ctx.add_callable("__py_tabs_close", wrap("tabs_close", self._tabs_close))
        ctx.add_callable("__py_files_list", wrap("files_list", self._files_list))
        ctx.add_callable("__py_read_file", wrap("read_file", self._read_file))

    # -- operasi dasar --------------------------------------------------------
    def _sleep(self, ms: int):
        total = max(0, int(ms)) / 1000.0
        if self.human and total >= 3.0:
            # Jeda panjang makro (mis. menunggu iklan / menonton)
            # diisi gerakan hidup singkat agar profile terasa manusia.
            self._sleep_plain(total * 0.35)
            self._human_idle()
            self._sleep_plain(total * 0.55)
            return
        self._sleep_plain(total)

    def _s4_pump(self):
        """Jalankan satu langkah tab Script 4 (bila aktif).

        Dipanggil dari irisan sleep driver (~250ms) — state
        machine S4 berbasis wall-clock, jadi jeda panjang alur
        utama (menonton video dsb.) menjadi waktu jalan tab.
        Kegagalan S4 TIDAK PERNAH membunuh alur utama: dicatat,
        dan sesudah 3 kegagalan beruntun tab dinonaktifkan.
        """
        s4 = getattr(self, "s4", None)
        if s4 is None:
            return
        # Pump berjalan di thread alur utama: tandai heartbeat
        # sebelum/sesudah langkah supaya watchdog stuck tidak
        # menganggap jeda sah yang sedang menjalankan tab S4
        # sebagai script menggantung.
        self.mark_progress()
        _t0 = time.time()
        try:
            s4.step()
            if time.time() - _t0 > 20:
                self.log("  [s4-tab] langkah S4 lambat "
                         f"({time.time() - _t0:.0f}s) — dicatat, "
                         "alur utama lanjut.")
            self._s4_errors = 0
        except Exception as exc:
            # Audit 10 Des: tab Script 4 tertutup (ditutup
            # pengguna/popunder) bukan alasan mematikan S4
            # seumur sesi — buka ulang tab di samping tab
            # utama, maks 2 kali per sesi, semua terlog.
            if "tab Script 4 tertutup" in str(exc):
                reopened = getattr(self, "_s4_reopens", 0)
                if reopened < 2:
                    try:
                        page = open_tab_beside(self)
                        self.s4_page = page
                        s4.page = page
                        s4._end_visit(time.time(),
                                      gap_s=s4.rng.uniform(5, 15))
                        self._s4_reopens = reopened + 1
                        self._s4_errors = 0
                        self.log("  [s4-tab] tab Script 4 "
                                 "tertutup — dibuka ulang di "
                                 f"samping tab utama "
                                 f"({self._s4_reopens}/2).")
                        return
                    except Exception as exc2:
                        self.log("  [s4-tab] gagal membuka "
                                 f"ulang tab Script 4: {exc2}")
            self._s4_errors = getattr(self, "_s4_errors", 0) + 1
            self.log(f"  [s4-tab] langkah gagal "
                     f"({self._s4_errors}/3): {exc}")
            if self._s4_errors >= 3:
                self.log("  [s4-tab] TIDAK AKTIF: tab Script 4 "
                         "dinonaktifkan sesi ini (3 kegagalan "
                         f"beruntun, terakhir: {exc}) — alur "
                         "utama lanjut tanpa tab.")
                self.s4 = None
        finally:
            self.mark_progress()

    def _sleep_plain(self, seconds: float):
        # v8: tenggat dinding tunggal; kemajuan dinilai dari
        # tanda tangan halaman (video maju dsb), bukan dari
        # irisan sleep itu sendiri. Sleep pendek (<30 dtk)
        # dihitung kemajuan di awal agar jeda sah tidak stuck.
        total = max(0.0, float(seconds))
        if total <= 30:
            self.note_real_progress(
                f"sleep:{time.time():.0f}:{total:.1f}")
        deadline = time.time() + total
        while time.time() < deadline:
            self._guard()
            self.mark_progress()
            step = min(0.25, deadline - time.time())
            if step <= 0:
                break
            time.sleep(step)
            # Tab Script 4 berjalan di irisan jeda ini.
            self._s4_pump()
            self._sample_progress_signature()

    def _viewport_wh(self):
        try:
            vs = self.page.viewport_size
            if vs:
                return int(vs["width"]), int(vs["height"])
        except Exception:
            pass
        return (412, 805) if getattr(self, "mobile", False) else (1280, 720)

    def _human_move_to(self, tx, ty, target_width_px=40):
        """Gerakkan mouse mengikuti jalur manusiawi v8."""
        tx, ty = self._clamp_xy(int(tx), int(ty))
        path = human_mouse_path(self._mx, self._my, tx, ty,
                                self.rng, target_width_px)
        for (x, y, gap) in path:
            self.page.mouse.move(x, y)
            if gap > 0:
                time.sleep(gap)
        self._mx, self._my = tx, ty

    def _human_pause(self):
        """Jeda antar aksi acak; sesekali jeda panjang."""
        if self.rng.random() < HUMAN_LONG_PAUSE_PROB:
            time.sleep(self.rng.uniform(*HUMAN_LONG_PAUSE_S))
        else:
            time.sleep(self.rng.uniform(*HUMAN_ACTION_GAP_S))

    def _human_idle(self):
        """Gerakan hidup acak di tengah jeda (v8: dijepit viewport
        persona — koordinat desktop lama 1900x1000 tidak lagi
        dipakai untuk mobile)."""
        try:
            vw, vh = self._viewport_wh()
            roll = self.rng.random()
            if roll < 0.55:
                tx = max(5, min(vw - 5, self._mx + self.rng.randint(-320, 320)))
                ty = max(5, min(vh - 5, self._my + self.rng.randint(-200, 200)))
                self._human_move_to(tx, ty, target_width_px=120)
            elif roll < 0.85:
                self._human_scroll(self.rng.choice([-1, 1])
                                   * self.rng.randint(120, 420))
            time.sleep(self.rng.uniform(*HUMAN_DWELL_S))
        except Exception:
            pass

    def _human_scroll(self, dy):
        """Scroll wheel per tick: jarak+jeda acak, sesekali naik."""
        remaining = int(dy)
        direction = 1 if remaining >= 0 else -1
        remaining = abs(remaining)
        guard = 0
        while remaining > 0 and guard < 40:
            guard += 1
            tick = min(remaining, self.rng.randint(*HUMAN_SCROLL_TICK_PX))
            self.page.mouse.wheel(0, direction * tick)
            remaining -= tick
            if remaining > 0 and self.rng.random() < HUMAN_SCROLL_REVERSE_PROB:
                self.page.mouse.wheel(
                    0, -direction * self.rng.randint(20, 60))
            time.sleep(self.rng.uniform(*HUMAN_SCROLL_TICK_GAP_S))

    def _goto(self, url: str):
        self._guard()
        timeout = float(self.vars.get("!TIMEOUT_PAGELOAD", 60)) * 1000
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=timeout)
        except Exception as exc:  # pageload timeout ditoleransi seperti Ui.Vision
            self.log(f"  [goto] {url} — {type(exc).__name__} (dilanjutkan)")
        # Cek halaman blokir Google segera setelah navigasi
        # (pengalihan ke /sorry/ terjadi di sini, bukan di URL
        # yang diminta): _guard berikutnya akan menghentikan run
        # dengan ended="captcha".
        self._check_blocked_url()

    def _evaluate(self, code: str):
        self._guard()
        if "window.close" in code:
            # Perintah tutup eksplisit lewat evaluate; bila halaman
            # lalu tertutup, itu diniatkan script (bukan crash).
            self.closed_by_script = True
        s = code.strip()
        # §20.1 (Ron 2026-12-04): kode berbentuk IIFE — mis.
        # "(() => { ...; return {...}; })()" — adalah ekspresi
        # lengkap; JANGAN dibungkus "() => { ... }" karena nilai
        # kembalian IIFE-nya hilang (badan bungkus luar tanpa
        # return -> undefined). Bukti live: watch loop 3.click
        # selalu "[Posisi Video: 0s/0s]", autoplay selalu
        # "tidak berpindah" (deteksi ganti video call 18), dan
        # pindai penanda iklan §19.6 versi evaluate tidak pernah
        # dapat nilai. Playwright mengembalikan nilai ekspresi
        # IIFE bila dievaluasi langsung (terbukti diag live
        # /tmp/diag_evaluate.py, Camoufox about:blank:
        # IIFE langsung -> {'a': 42}, dibungkus -> None).
        _iife = s.rstrip(";").rstrip()
        is_iife = _iife.startswith("(") and _iife.endswith(")()")
        as_function = (not is_iife) and (
            re.search(r"(^|[;\n}])\s*return\b", code)
            or s.startswith(("const ", "let ", "var ", "if ", "for ",
                             "while ", "try "))
        )
        # §26.1 — exception dari callable Python TIDAK PERNAH bisa
        # ditangkap try/catch JS di binding ini (bukti eksperimen
        # quickjs 5 Des: ctx.eval melempar SystemError), jadi
        # satu-satunya tempat menahan race context-hancur adalah
        # DI SINI: kembalikan UNDEFINED (sentinel §20.1 'tidak ada
        # data') supaya makro lanjut, bukan run mati.
        # Perbaikan tahap 12-R3: kelas error diperluas ke error
        # JEMBATAN sesaat di bawah beban (InternalError/Protocol
        # error/koneksi putus). Evaluate BACA di-retry terbatas
        # (maks EVALUATE_BRIDGE_MAX_ATTEMPTS, jeda pendek) sebelum
        # menyerah ke UNDEFINED; evaluate AKSI tidak di-retry
        # (klik/navigasi bisa dobel) — langsung UNDEFINED, makro
        # membaca ulang keadaan halaman. Error non-jembatan
        # (mis. sintaks JS = bug makro) tetap melempar.
        action = _evaluate_is_action(code)
        max_attempts = 1 if action else EVALUATE_BRIDGE_MAX_ATTEMPTS
        attempt = 0
        while True:
            attempt += 1
            try:
                if as_function:
                    result = self.page.evaluate(
                        "() => {\n" + code + "\n}")
                else:
                    result = self.page.evaluate(code)
                break
            except Exception as exc:
                if not _is_bridge_transient_error(exc):
                    raise RuntimeError(
                        f"evaluate gagal: {exc}") from exc
                if attempt < max_attempts:
                    time.sleep(EVALUATE_BRIDGE_BACKOFF_S[
                        min(attempt - 1,
                            len(EVALUATE_BRIDGE_BACKOFF_S) - 1)])
                    continue
                kind = "aksi" if action else "baca"
                self.log(
                    f"  [evaluate] jembatan gagal sesaat "
                    f"({kind}, {attempt}x percobaan: "
                    f"{type(exc).__name__}) — kembalikan "
                    "undefined (bukan gagal run)")
                return UNDEFINED
        # Tekanan protokol: evaluate makro sukses = protokol
        # baru disentuh jalur makro; sampling sig sesudah ini
        # ditunda satu interval (lihat _sample_progress_signature).
        self._last_macro_eval_ok = time.time()
        try:
            self.proto_calls["evaluate"] += 1
        except Exception:
            pass
        if result is None:
            return UNDEFINED
        try:
            return json.dumps(result)
        except (TypeError, ValueError):
            # Hasil tidak bisa diserialisasi (mis. handle DOM) —
            # perilaku lama: undefined, bukan exception yang
            # menggagalkan makro.
            return UNDEFINED

    # -- pencarian elemen -----------------------------------------------------
    @staticmethod
    def _locator(page, selector: str):
        sel = selector.strip()
        if sel.startswith("css="):
            return page.locator(sel[4:])
        if sel.startswith("xpath="):
            return page.locator("xpath=" + sel[6:])
        if sel.startswith("id="):
            return page.locator("#" + sel[3:])
        if sel.startswith("name="):
            return page.locator(f'[name="{sel[5:]}"]')
        return page.locator(sel)

    def _element_json(self, loc, spec: dict) -> str:
        # v8: bounding_box berbatas waktu eksplisit agar satu
        # pass scan tidak menggantung tanpa tenggat.
        try:
            box = loc.bounding_box(timeout=ELEMENT_BOX_TIMEOUT_MS)
        except Exception:
            box = None
        if box is None:
            return json.dumps({"visible": False,
                               "rect": {"left": 0, "top": 0, "width": 0,
                                        "height": 0},
                               "x": 0, "y": 0, **spec})
        rect = {"left": round(box["x"]), "top": round(box["y"]),
                "width": round(box["width"]), "height": round(box["height"])}
        return json.dumps({
            "visible": True, "rect": rect,
            "x": round(box["x"] + box["width"] / 2),
            "y": round(box["y"] + box["height"] / 2), **spec})

    def _first_visible_index(self, selector: str):
        """Indeks kecocokan pertama yang TERLIHAT, atau None.

        Tekanan protokol (perbaikan 12 browser): untuk
        selector CSS, satu evaluate menggantikan count() +
        is_visible() per kecocokan (sampai 26 panggilan per
        polling). Selector xpath/id/name jatuh ke pindai
        locator lama. Tidak pernah melempar."""
        sel = selector.strip()
        css = None
        if sel.startswith("css="):
            css = sel[4:]
        elif not sel.startswith(("xpath=", "id=", "name=")) \
                and not sel.startswith("//"):
            css = sel
        if css:
            try:
                idx = self.page.evaluate(
                    """(css) => {
                      const els = document.querySelectorAll(css);
                      for (let i = 0; i < Math.min(els.length, 25); i++) {
                        const e = els[i];
                        const r = e.getBoundingClientRect();
                        const st = getComputedStyle(e);
                        if (r.width > 0 && r.height > 0
                            && st.display !== 'none'
                            && st.visibility !== 'hidden')
                          return i;
                      }
                      return -1;
                    }""", css)
                return int(idx) if idx is not None and int(idx) >= 0 else None
            except Exception:
                pass  # jatuh ke pindai locator
        try:
            base = self._locator(self.page, selector)
            n = base.count()
            for i in range(min(n, 25)):
                self.mark_progress()
                if base.nth(i).is_visible():
                    return i
        except Exception:
            pass
        return None

    def _find(self, selector: str, timeout_s: float) -> str:
        self._guard()
        if timeout_s is None or timeout_s < 0:
            timeout_s = float(self.vars.get("!TIMEOUT_WAIT", 30))
        # v8: timeout makro dijepit ke batas keras.
        timeout_s = min(float(timeout_s), FIND_MAX_TIMEOUT_S)
        deadline = time.time() + float(timeout_s)
        base = self._locator(self.page, selector)
        while True:
            try:
                # Persona mobile (9 Des): selector gabungan bisa
                # cocok dengan elemen tersembunyi lebih dulu
                # (searchbox desktop tersembunyi di m.youtube) —
                # .first buta membuat elemen terlihat tidak
                # pernah ketemu. Pindai kecocokan dan ambil yang
                # pertama TERLIHAT (satu evaluate untuk CSS).
                try:
                    self.proto_calls["find"] += 1
                except Exception:
                    pass
                idx = self._first_visible_index(selector)
                if idx is not None:
                    return self._element_json(
                        base.nth(idx), {"selector": selector,
                                        "__kind": "css"})
            except Exception:
                pass
            if time.time() >= deadline:
                return json.dumps({"visible": False,
                                   "rect": {"left": 0, "top": 0, "width": 0,
                                            "height": 0},
                                   "x": 0, "y": 0,
                                   "selector": selector, "__kind": "css"})
            # v8: menunggu elemen bukan kemajuan dengan sendirinya;
            # kemajuan dinilai dari tanda tangan halaman.
            self.mark_progress()
            time.sleep(0.5)
            self._s4_pump()
            self._sample_progress_signature()

    def _get_by_role(self, role: str, name: str, exact: bool,
                     timeout_s: float):
        self._guard()
        base = self.page.get_by_role(
            role, name=name, exact=exact) if name else \
            self.page.get_by_role(role)
        deadline = time.time() + min(float(timeout_s),
                                      FIND_MAX_TIMEOUT_S)
        while True:
            try:
                for i in range(min(base.count(), 25)):
                    self.mark_progress()
                    loc = base.nth(i)
                    if loc.is_visible():
                        return self._element_json(loc, {
                            "__kind": "role", "role": role,
                            "name": name, "exact": exact})
            except Exception:
                pass
            if time.time() >= deadline:
                return None
            self.mark_progress()
            time.sleep(0.5)
            self._s4_pump()
            self._sample_progress_signature()

    # -- input ----------------------------------------------------------------
    # Build .13: kursor OS TIDAK PERNAH disentuh. Semua gerakan mouse
    # makro murni event halaman (page.mouse) di dalam jendela profile
    # masing-masing; penunjuk Windows milik pengguna dibiarkan utuh.
    # (Fitur build .12 yang menggeser penunjuk OS dicabut total atas
    # permintaan pengguna.)

    def _clamp_xy(self, x: int, y: int):
        """Jepit koordinat ke viewport persona mobile.

        Makro memakai koordinat acak desktop (mis. x 400-800);
        di viewport ponsel 360px koordinat itu di luar layar.
        Desktop tidak diubah."""
        if getattr(self, "mobile", False):
            try:
                vs = self.page.viewport_size
                if vs:
                    x = min(max(int(x), 2), max(int(vs["width"]) - 3, 2))
                    y = min(max(int(y), 2), max(int(vs["height"]) - 3, 2))
            except Exception:
                pass
        return int(x), int(y)

    def _click_xy(self, x: int, y: int):
        self._guard()
        x, y = self._clamp_xy(x, y)
        if self.human:
            try:
                # v8: jalur Bezier satu sisi + Fitts + tremor
                # mereda; hesitate sebelum tekan; durasi tekan
                # acak terpisah.
                jx = x + self.rng.randint(-2, 2)
                jy = y + self.rng.randint(-2, 2)
                self._human_move_to(jx, jy)
                time.sleep(self.rng.uniform(*HUMAN_HESITATE_S))
                self.page.mouse.down()
                time.sleep(self.rng.uniform(*HUMAN_PRESS_S))
                self.page.mouse.up()
                self._human_pause()
                return
            except Exception:
                pass
        # §27 — klik polos (dan fallback bila gerakan manusia di
        # atas gagal): halaman yang sedang berpindah (context
        # hancur) = transien — klik tidak terjadi, macro lanjut
        # membaca halaman baru, bukan gagal run.
        try:
            self.page.mouse.click(x, y)
        except Exception as exc:
            if _is_transient_context_error(exc):
                self.log("  [click_xy] context hancur saat navigasi — "
                         "klik dilewati (bukan gagal run)")
                return
            raise

    def _click_element(self, spec_json: str):
        self._guard()
        spec = json.loads(spec_json)
        if spec.get("__kind") == "role":
            loc = self.page.get_by_role(
                spec["role"], name=spec.get("name") or None,
                exact=bool(spec.get("exact"))).first
        else:
            base = self._locator(self.page, spec.get("selector", ""))
            loc = base.first
            try:
                # Sama seperti _find: lewati kecocokan tersembunyi.
                for i in range(min(base.count(), 25)):
                    self.mark_progress()
                    cand = base.nth(i)
                    if cand.is_visible():
                        loc = cand
                        break
            except Exception:
                pass
        if self.human:
            try:
                box = loc.bounding_box(timeout=5000)
                if box:
                    # v8: titik klik acak ber-padding di dalam
                    # elemen (bukan selalu dekat tengah).
                    jx, jy = human_click_point(box, self.rng)
                    self._click_xy(jx, jy)
                    return
            except Exception:
                pass
        # §27 — klik elemen di halaman yang sedang berpindah
        # (context hancur) = transien: klik tidak terjadi, macro
        # lanjut, bukan gagal run. (Cabang manusia di atas sudah
        # memanggil _click_xy yang kini juga transient-safe.)
        try:
            loc.click(timeout=10000)
        except Exception as exc:
            if _is_transient_context_error(exc):
                self.log("  [click_element] context hancur saat navigasi — "
                         "klik dilewati (bukan gagal run)")
                return
            raise

    def _move(self, x: int, y: int):
        x, y = self._clamp_xy(x, y)
        try:
            if getattr(self, "human", False):
                self._human_move_to(int(x), int(y),
                                    target_width_px=80)
                return
            self.page.mouse.move(int(x), int(y))
        except Exception as exc:
            # §27 — race yang SAMA seperti _evaluate (§26.1), lewat
            # binding yang sama: halaman berpindah di tengah gerakan
            # mouse. Bukti live: hook S4 19:52:38 "Mouse.wheel:
            # Execution context was destroyed" saat browsing —
            # _move punya celah yang sama (tanpa try/except).
            # Context hancur = transien: gerakan dilewati, posisi
            # kursor lama dipertahankan, run lanjut.
            if _is_transient_context_error(exc):
                self.log("  [move] context hancur saat navigasi — "
                         "gerakan dilewati (bukan gagal run)")
                return
            raise
        self._mx, self._my = int(x), int(y)

    def _wheel(self, dx: int, dy: int):
        try:
            if getattr(self, "human", False) and int(dx) == 0 \
                    and abs(int(dy)) >= 40:
                self._human_scroll(int(dy))
                return
            self.page.mouse.wheel(int(dx), int(dy))
        except Exception as exc:
            # §27 — INI yang membunuh hook S4 19:52:38 (log
            # iter-001-191523.log baris 290: "Mouse.wheel:
            # Execution context was destroyed" saat browsing 30 dtk
            # di halaman target, sesudah 2 pendaratan). Halaman
            # target redirect susulan (rantai Smartlink) di tengah
            # scroll. Context hancur = transien: scroll dilewati,
            # run lanjut — bukan LOOP 1 GAGAL.
            if _is_transient_context_error(exc):
                self.log("  [wheel] context hancur saat navigasi — "
                         "scroll dilewati (bukan gagal run)")
                return
            raise

    def _focus_for_ctrl_a(self) -> bool:
        """Ctrl+A hanya aman bila fokus di kolom teks. Bila fokus
        masih di badan halaman, Ctrl+A memblokir SELURUH teks halaman
        (bug 'teks ngeblok' yang dilaporkan pengguna) — coba fokuskan
        kolom pencarian lebih dulu; gagal = Ctrl+A dilewati."""
        try:
            r = self.page.evaluate("""() => {
              const ae = document.activeElement;
              const editable = ae && (ae.tagName === 'INPUT' ||
                ae.tagName === 'TEXTAREA' || ae.isContentEditable);
              if (editable) return 'input';
              const sels = ['input#search', 'input[name="search_query"]',
                'input[type="search"]', '[role="search"] input',
                'input[placeholder*="earch"]'];
              for (const s of sels) {
                const el = document.querySelector(s);
                if (el) { const b = el.getBoundingClientRect();
                  if (b.width > 0 && b.height > 0) { el.focus(); return 'focused'; } }
              }
              return 'none';
            }""")
            return r in ("input", "focused")
        except Exception:
            return True  # jangan menghalangi alur karena penjaga gagal

    def _clear_stray_selection(self):
        try:
            self.page.evaluate("""() => {
              const s = window.getSelection && window.getSelection();
              if (!s || s.isCollapsed) return;
              const ae = document.activeElement;
              const editable = ae && (ae.tagName === 'INPUT' ||
                ae.tagName === 'TEXTAREA' || ae.isContentEditable);
              if (!editable) s.removeAllRanges();
            }""")
        except Exception:
            pass

    def _type(self, text: str, nav: bool):
        self._guard()
        try:
            kb = self.page.keyboard
            if text.startswith("${") and text.endswith("}"):
                # Token ala Ui.Vision: ${KEY_CTRL+KEY_A}, ${KEY_ENTER}, ...
                parts = [p[4:] if p.startswith("KEY_") else p
                         for p in text[2:-1].split("+")]
                mapped = "+".join(
                    {"CTRL": "Control", "BACKSPACE": "Backspace",
                     "ENTER": "Enter", "SPACE": "Space", "SHIFT": "Shift",
                     "ALT": "Alt"}.get(k, k) for k in parts)
                if mapped == "Control+A" and not self._focus_for_ctrl_a():
                    self.log("  [human] Ctrl+A dilewati — tidak ada kolom "
                             "teks yang fokus (mencegah teks halaman "
                             "terblok).")
                else:
                    kb.press(mapped)
            else:
                self._clear_stray_selection()
                if self.human and len(text) > 1:
                    self._human_type(kb, text)
                else:
                    kb.type(text)
        except Exception as exc:
            # §27 — ketik di halaman yang sedang berpindah (context
            # hancur, mis. kolom search reload saat mengetik) =
            # transien: ketikan hilang, macro lanjut membaca halaman
            # baru, bukan gagal run. _guard (captcha/abort/timeout)
            # di atas TIDAK dibungkus — tetap melempar.
            if _is_transient_context_error(exc):
                self.log("  [type] context hancur saat navigasi — "
                         "ketikan dilewati (bukan gagal run)")
                return
            raise
        if nav:
            try:
                self.page.wait_for_load_state(
                    "domcontentloaded", timeout=15000)
            except Exception:
                pass

    def _is_search_field_focused(self) -> bool:
        """True bila elemen fokus adalah field pencarian.

        JS hanya MEMBACA state; ketikan tetap lewat keyboard asli."""
        try:
            return bool(self.page.evaluate("""() => {
              const ae = document.activeElement;
              if (!ae) return false;
              const tag = (ae.tagName || '').toLowerCase();
              if (tag !== 'input' && tag !== 'textarea'
                  && !ae.isContentEditable) return false;
              const hay = ((ae.type || '') + ' ' + (ae.name || '')
                + ' ' + (ae.id || '') + ' '
                + (ae.getAttribute('placeholder') || '') + ' '
                + (ae.getAttribute('role') || '')).toLowerCase();
              return /search|telusuri|cari/.test(hay);
            }"""))
        except Exception:
            return False

    def _human_type(self, kb, text: str):
        """Ketik per karakter: ritme burst + jeda kata; typo+
        backspace sesekali HANYA di field pencarian dan selalu
        dikoreksi sebelum Enter (teks akhir persis `text`)."""
        typo_done = False
        typo_at = -1
        if len(text) >= 4 and self._is_search_field_focused() \
                and self.rng.random() < HUMAN_TYPO_PROB:
            typo_at = self.rng.randint(1, len(text) - 2)
        for i, ch in enumerate(text):
            if i == typo_at and not typo_done:
                typo_done = True
                wrong = self.rng.choice("abcdefghijklmnopqrstuvwxyz")
                if wrong != ch.lower():
                    kb.type(wrong)
                    time.sleep(self.rng.uniform(0.15, 0.4))
                    kb.press("Backspace")
                    time.sleep(self.rng.uniform(0.08, 0.25))
            kb.type(ch)
            if ch == " ":
                time.sleep(self.rng.uniform(*HUMAN_TYPE_WORD_PAUSE_S))
            elif self.rng.random() < 0.08:
                time.sleep(self.rng.uniform(*HUMAN_TYPE_BURST_PAUSE_S))
            else:
                time.sleep(self.rng.uniform(*HUMAN_TYPE_CHAR_S))

    def _resize(self, w: int, h: int):
        # Persona mobile: resize makro (1.agre 1000x500) merusak
        # viewport ponsel — layout mobile ter-stretch dan
        # emulasi DPR/touch tidak lagi selaras layar persona.
        # Abaikan; viewport tetap ukuran ponsel persona.
        if getattr(self, "mobile", False):
            self.log("  [resize] persona mobile — resize "
                     f"{w}x{h} diabaikan, viewport ponsel "
                     "dipertahankan")
            return
        try:
            self.page.set_viewport_size({"width": int(w), "height": int(h)})
        except Exception as exc:
            # §27 — resize di halaman yang sedang berpindah (context
            # hancur) = transien: ukuran viewport kosmetik, macro
            # lanjut, bukan gagal run.
            if _is_transient_context_error(exc):
                self.log("  [resize] context hancur saat navigasi — "
                         "resize dilewati (bukan gagal run)")
                return
            raise

    # -- tab --------------------------------------------------------------------
    def _macro_pages(self):
        """Page yang boleh dilihat/dipilih makro (v8 isu 3).

        Tab milik runtime (S4/warming) dan tab terblokir
        (setting/preferences/lokasi) tidak pernah masuk daftar
        makro, jadi 3.click tidak bisa memilih/menutupnya."""
        owned = getattr(self, "_tab_owned", set())
        out = []
        for pg in list(self.context.pages):
            if id(pg) in owned:
                continue
            try:
                url = pg.url or ""
            except Exception:
                url = ""
            if _tab_url_blocked(url):
                continue
            out.append(pg)
        return out

    def _tabs_list(self) -> str:
        out = []
        try:
            pages = self._macro_pages()
        except Exception as exc:
            # §27 — context hancur saat membaca daftar tab: kembalikan
            # daftar kosong (macro lanjut), bukan gagal run.
            if _is_transient_context_error(exc):
                self.log("  [tabs_list] context hancur — daftar tab kosong")
                return "[]"
            raise
        for i, p in enumerate(pages):
            try:
                title = p.title()
            except Exception:
                title = ""
            try:
                url = p.url
            except Exception:
                # §27 — tab mati di antara listing dan baca URL.
                url = ""
            out.append({"index": i, "url": url, "title": title})
        return json.dumps(out)

    def _adopt_new_tab(self):
        """Ikuti tab baru (build .36): page di context yang
        belum dikenal — bukan buatan runtime, bukan tab aktif
        sekarang — menjadi tab aktif driver, persis perilaku
        Ui.Vision setelah klik membuka tab baru. Yang diikuti
        selalu tab TERBARU; perpindahan eksplisit script
        (_tabs_select) sesudahnya tetap menang karena adopsi
        hanya menunjuk page yang belum pernah dikenal.
        Sekaligus memelihara tab_activity: cap waktu tab aktif
        diperbarui di setiap panggilan, entri tab mati dibuang.
        Tidak pernah melempar."""
        try:
            pages = list(self.context.pages)
        except Exception:
            return
        # getattr bertahan: driver sebagian (suite lama yang
        # membangun UivDriver tanpa __init__ penuh) tidak
        # punya peta tab — buat saat itu juga.
        activity = getattr(self, "tab_activity", None)
        if activity is None:
            activity = self.tab_activity = {}
        owned = getattr(self, "_tab_owned", ())
        now = time.time()
        alive = set()
        newest = None
        for pg in pages:
            alive.add(id(pg))
            if id(pg) in owned:
                continue
            if id(pg) not in activity:
                # Tab yang dibuka DARI tab runtime (mis. popunder
                # iklan di hop Script 4) bukan tab script utama —
                # jangan diikuti; tandai milik runtime. Tanpa ini
                # driver berpindah ke tab iklan dan alur utama
                # (pencarian 2.yt) membaca halaman yang salah.
                try:
                    opener = pg.opener()
                except Exception:
                    opener = None
                if opener is not None and id(opener) in owned:
                    try:
                        self._tab_owned.add(id(pg))
                    except Exception:
                        pass
                    activity[id(pg)] = now
                    continue
                # v8 (isu 3): tab setting/lokasi tidak diadopsi —
                # tutup, catat, pertahankan tab aktif sebelumnya.
                try:
                    _url = pg.url or ""
                except Exception:
                    _url = ""
                _blocked = _tab_url_blocked(_url)
                if _blocked:
                    try:
                        self._tab_owned.add(id(pg))
                    except Exception:
                        pass
                    self.log(f"  [tab] tab asing ditutup: {_url} "
                             f"({_blocked}) — tab utama "
                             "dipertahankan.")
                    try:
                        pg.close()
                    except Exception:
                        pass
                    continue
                activity[id(pg)] = now
                newest = pg
        for pid in list(activity):
            if pid not in alive:
                del activity[pid]
        if newest is not None and newest is not self.page:
            self.page = newest
            activity[id(newest)] = now
            try:
                newest.bring_to_front()
            except Exception:
                pass
            try:
                url = newest.url
            except Exception:
                url = ""
            self.log(f"  [tab] mengikuti tab baru: {url}")
        elif self.page is not None:
            activity[id(self.page)] = now

    def _tabs_select(self, target_json: str):
        self._guard()
        target = json.loads(target_json)
        try:
            pages = self._macro_pages()
        except Exception as exc:
            # §27 — context hancur saat membaca daftar tab: pindah
            # tab dilewati (macro lanjut di tab sekarang), bukan
            # gagal run.
            if _is_transient_context_error(exc):
                self.log("  [tabs_select] context hancur — pindah tab "
                         "dilewati (bukan gagal run)")
                return
            raise
        chosen = None
        if isinstance(target, (int, float)):
            idx = int(target)
            if 0 <= idx < len(pages):
                chosen = pages[idx]
        elif isinstance(target, dict) and "url" in target:
            for p in pages:
                try:
                    url = p.url
                except Exception:
                    # §27 — tab mati di tengah pencocokan URL.
                    continue
                if target["url"] in url:
                    chosen = p
                    break
        if chosen is not None:
            # v8: verifikasi tab terpilih bukan tab terblokir.
            try:
                _b = _tab_url_blocked(chosen.url or "")
            except Exception:
                _b = None
            if _b:
                self.log(f"  [tab] pilihan tab ditolak "
                         f"({_b}) — tetap di tab sekarang.")
                return
            self.page = chosen
            # Build .36: perpindahan pilihan script dicap
            # sebagai aktivitas tab itu (jam nganggurnya nol
            # lagi) dan dihormati — tidak ada paksa balik.
            _act = getattr(self, "tab_activity", None)
            if _act is None:
                _act = self.tab_activity = {}
            _act[id(chosen)] = time.time()
            try:
                chosen.bring_to_front()
            except Exception:
                pass

    def _tabs_close(self):
        try:
            pages_before = len(self.context.pages)
        except Exception as exc:
            # §27 — context hancur: anggap masih ada tab lain (jangan
            # tandai closed_by_script karena ini); penutup tab lalu
            # lanjut di bawah — halaman sudah hilang, run berakhir
            # lewat jalur biasa.
            if _is_transient_context_error(exc):
                pages_before = 1
            else:
                raise
        if pages_before <= 1:
            # Menutup tab terakhir = perintah tutup eksplisit script.
            self.closed_by_script = True
        # v8: tab milik runtime (S4) tidak pernah ditutup jalur makro.
        if id(self.page) in getattr(self, "_tab_owned", set()):
            self.log("  [tab] tabs.close ditolak — tab aktif "
                     "milik runtime (Script 4).")
            return
        try:
            self.page.close()
        except Exception:
            pass
        try:
            pages = list(self.context.pages)
        except Exception as exc:
            if _is_transient_context_error(exc):
                pages = []
            else:
                raise
        if not pages:
            self.closed_by_script = True
        if pages:
            # Build .36 + v8: fokus pindah ke tab makro yang
            # PALING TERAKHIR aktif (tab runtime/terblokir tidak
            # pernah dipilih).
            _act = getattr(self, "tab_activity", None)
            if _act is None:
                _act = self.tab_activity = {}
            try:
                macro_pages = self._macro_pages()
            except Exception:
                macro_pages = pages
            if macro_pages:
                self.page = max(
                    macro_pages, key=lambda p: _act.get(id(p), 0.0))
                _act[id(self.page)] = time.time()

    # -- file data ----------------------------------------------------------------
    def _files_list(self) -> str:
        return json.dumps(sorted(self.data_sources))

    def _read_file(self, name: str) -> str:
        for key, path in self.data_sources.items():
            if key.lower() == name.lower():
                return data_files.read_data_text(path)
        raise RuntimeError(f"file data tidak ditemukan: {name}")


# --- v8 (isu 3): penjaga wadah consent + identitas tab pengiklan ---
# Pusaka TIDAK diubah; transform runtime di bawah menambal jalur
# klik consent makro agar label generik hanya diklik di dalam
# wadah consent, dan tab pengiklan 3.click dikenali dari tab
# BARU http(s) sesudah klik sponsor (bukan fallback non-youtube
# yang bisa memilih tab S4/setting).
AGRE_CONSENT_MARKER = "consent bump diperiksa teksnya (v8)"
_AGRE_OLD_SELECTORS = """  const consentSelectors = [
    'xpath=//button[contains(., "Accept all") or contains(., "I agree") or contains(., "Agree") or contains(., "Setuju") or contains(., "Terima semua") or contains(., "SAYA SETUJU")]',
    'xpath=//form//button[contains(@aria-label, "Accept") or contains(@aria-label, "agree") or contains(@aria-label, "Setuju") or contains(@aria-label, "Terima")]',
    'css=ytd-consent-bump-v2-lightbox button',
    'xpath=//a[contains(., "Accept all") or contains(., "I agree") or contains(., "Setuju")]'
  ];"""
_AGRE_NEW_SELECTORS = """  const consentSelectors = [
    // V3 runtime v8: consent bump diperiksa teksnya (v8) — tombol
    // accept di DALAM wadah consent bump, bukan button pertama
    // dan bukan tombol "Agree" di mana pun di halaman.
    'xpath=//ytd-consent-bump-v2-lightbox//button[contains(., "Accept all") or contains(., "I agree") or contains(., "Setuju") or contains(., "Terima semua") or contains(., "SAYA SETUJU")]',
    'xpath=//ytd-consent-bump-v2-lightbox//button[contains(@aria-label, "Accept") or contains(@aria-label, "agree") or contains(@aria-label, "Setuju") or contains(@aria-label, "Terima")]',
    'xpath=//form[contains(@action, "consent")]//button[contains(., "Accept all") or contains(., "I agree") or contains(., "Setuju") or contains(., "Terima semua")]'
  ];"""


def apply_agre_consent_fix(script: str) -> str:
    """1.agre: selector consent hanya di wadah consent (runtime)."""
    if AGRE_CONSENT_MARKER in script:
        return script
    if script.count(_AGRE_OLD_SELECTORS) != 1:
        return script
    return script.replace(_AGRE_OLD_SELECTORS, _AGRE_NEW_SELECTORS, 1)

# --- v9 (Ron 2026-12-09): 9 perbaikan 1.agre ---
# Ron menyetujui 9 saran perbaikan Script 1: (1) resize mengikuti
# layar persona, (2) variasi pintu masuk, (3) bahasa consent per
# geo, (4) polling consent gabungan, (5) gerak mouse manusia
# sebelum klik consent, (6) cek siap kuat + muat ulang + throw,
# (7) deteksi blokir/captcha cepat, (8) pemanasan feed sesudah
# siap, (9) variasi Accept/Reject 85/15. Pusaka TIDAK diubah;
# transform ini jalan SESUDAH apply_agre_jitter +
# apply_mobile_yt_fix + apply_agre_consent_fix, jadi jangkarnya
# teks hasil ketiga transform itu. Semua-atau-tidak: bila satu
# jangkar saja tidak unik, naskah dikembalikan utuh (v9 tidak
# terpasang sebagian — variabel v9 saling bergantung).
AGRE_V9_MARKER = "1.agre v9 (Ron 2026-12-09)"

_AGRE_V9_OLD_MASUK = """  // 1. Atur ukuran browser/viewport ke lebar 1000px dan tinggi 500px
  uiv.window.resize(1000, 500);

  // Buka YouTube
  uiv.log('Membuka YouTube dan menunggu halaman termuat...', 'blue');
  uiv.goto('https://www.youtube.com');"""
_AGRE_V9_NEW_MASUK = """  // V3 runtime v9: 1.agre v9 (Ron 2026-12-09) — resize mengikuti
  // layar persona (75-98%), bukan 1000x500 tetap; pintu masuk
  // bervariasi antar sesi; deteksi blokir cepat sesudah goto.
  const __ri = (a, b) => Math.floor(Math.random() * (b - a + 1)) + a;
  let __scrW = 1920, __scrH = 1080;
  const __scrTxt = uiv.evaluate('return screen.width + "x" + screen.height;');
  if (__scrTxt && String(__scrTxt).includes('x')) {
    const __p = String(__scrTxt).split('x');
    __scrW = parseInt(__p[0], 10) || __scrW;
    __scrH = parseInt(__p[1], 10) || __scrH;
  }
  const __winW = Math.max(800, Math.round(__scrW * (0.75 + Math.random() * 0.23)));
  const __winH = Math.max(450, Math.round(__scrH * (0.75 + Math.random() * 0.23)));
  uiv.window.resize(__winW, __winH);
  uiv.log('1.agre v9: resize jendela ' + __winW + 'x' + __winH + ' dari layar persona ' + __scrW + 'x' + __scrH + '.', 'blue');
  const __cekBlokir = () => {
    const kode = "const t=(document.body&&document.body.innerText||'').toLowerCase();"
      + "const kata=['unusual traffic','not a robot','verify you are human','verify that you are human','our systems have detected'];"
      + "for(const k of kata){if(t.includes(k))return k;}"
      + "if(document.querySelector('iframe[src*=recaptcha],iframe[src*=captcha],.g-recaptcha'))return 'widget-captcha';"
      + "if(location.pathname.includes('/sorry/'))return 'sorry';"
      + "return '';";
    const tanda = uiv.evaluate(kode);
    if (tanda) {
      uiv.log('AGRE-BLOKIR-TERDETEKSI captchaFound=true penanda=' + tanda, 'red');
      throw new Error('1.agre: penanda blokir ditemukan (' + tanda + ')');
    }
  };
  const __rMasuk = Math.random();
  let __ytUrl = 'https://www.youtube.com';
  let __jalurMasuk = 'langsung-www';
  if (__rMasuk >= 0.8) {
    __jalurMasuk = 'blank-dulu';
    uiv.goto('about:blank');
    uiv.sleep(1000 + Math.floor(Math.random() * 2000));
  } else if (__rMasuk >= 0.6) {
    __ytUrl = 'https://youtube.com';
    __jalurMasuk = 'tanpa-www';
  }
  uiv.log('Membuka YouTube dan menunggu halaman termuat... (jalur: ' + __jalurMasuk + ')', 'blue');
  uiv.goto(__ytUrl);"""

_AGRE_V9_OLD_BLOKIR = """  // 2. Deteksi dialog consent / persetujuan Google & YouTube dengan waktu tunggu lebih lama"""
_AGRE_V9_NEW_BLOKIR = """  // V3 runtime v9: deteksi blokir/captcha sesudah goto — berhenti
  // cepat; runner menangani captcha di levelnya (probe YouTube).
  __cekBlokir();

  // 2. Deteksi dialog consent / persetujuan Google & YouTube dengan waktu tunggu lebih lama"""

_AGRE_V9_NEW_SELECTORS = """  const consentSelectors = [
    // V3 runtime v9: consent bump diperiksa teksnya (v8) + bahasa
    // consent per geo (FR/DE/ES/NL/IT/PT) — tetap di DALAM wadah
    // consent bump / form consent.
    'xpath=//ytd-consent-bump-v2-lightbox//button[contains(., "Accept all") or contains(., "I agree") or contains(., "Setuju") or contains(., "Terima semua") or contains(., "SAYA SETUJU") or contains(., "Tout accepter") or contains(., "Alle akzeptieren") or contains(., "Aceptar todo") or contains(., "Alles accepteren") or contains(., "Accetta tutto") or contains(., "Aceitar tudo")]',
    'xpath=//ytd-consent-bump-v2-lightbox//button[contains(@aria-label, "Accept") or contains(@aria-label, "agree") or contains(@aria-label, "Setuju") or contains(@aria-label, "Terima") or contains(@aria-label, "accepter") or contains(@aria-label, "akzeptieren") or contains(@aria-label, "Aceptar") or contains(@aria-label, "accepteren") or contains(@aria-label, "Accetta") or contains(@aria-label, "Aceitar")]',
    'xpath=//form[contains(@action, "consent")]//button[contains(., "Accept all") or contains(., "I agree") or contains(., "Setuju") or contains(., "Terima semua") or contains(., "Tout accepter") or contains(., "Alle akzeptieren") or contains(., "Aceptar todo") or contains(., "Alles accepteren") or contains(., "Accetta tutto") or contains(., "Aceitar tudo")]'
  ];
  // V3 runtime v9: tombol Reject per geo (variasi 85/15).
  const rejectSelectors = [
    'xpath=//ytd-consent-bump-v2-lightbox//button[contains(., "Reject all") or contains(., "Tolak semua") or contains(., "Tout refuser") or contains(., "Alle ablehnen") or contains(., "Rechazar todo") or contains(., "Alles afwijzen") or contains(., "Rifiuta tutto") or contains(., "Rejeitar tudo")]',
    'xpath=//form[contains(@action, "consent")]//button[contains(., "Reject all") or contains(., "Tolak semua") or contains(., "Tout refuser") or contains(., "Alle ablehnen") or contains(., "Rechazar todo") or contains(., "Alles afwijzen") or contains(., "Rifiuta tutto") or contains(., "Rejeitar tudo")]'
  ];"""

_AGRE_V9_OLD_CARI = """  let consentBtn = null;
  for (const sel of consentSelectors) {
    const el = uiv.$(sel, { required: false, timeout: 5 });
    if (el && el.visible) {
      consentBtn = el;
      break;
    }
  }"""
_AGRE_V9_NEW_CARI = """  // V3 runtime v9: polling consent gabungan (timeout ~1 dtk per
  // selector, batas total ~20 dtk) + variasi Accept/Reject 85/15;
  // Reject tidak ditemukan -> fallback Accept.
  const __pilihReject = Math.random() < 0.15;
  let __consentChoice = __pilihReject ? 'reject' : 'accept';
  const __pollConsent = (selectors, batasMs) => {
    const mulai = Date.now();
    while (Date.now() - mulai < batasMs) {
      for (const sel of selectors) {
        const el = uiv.$(sel, { required: false, timeout: 1 });
        if (el && el.visible) return el;
      }
    }
    return null;
  };
  let consentBtn = null;
  if (__pilihReject) {
    consentBtn = __pollConsent(rejectSelectors, 8000);
    if (!consentBtn) {
      __consentChoice = 'accept (fallback dari reject)';
      consentBtn = __pollConsent(consentSelectors, 12000);
    }
  } else {
    consentBtn = __pollConsent(consentSelectors, 20000);
  }
  uiv.log('1.agre v9: pilihan consent=' + __consentChoice + ', tombol ' + (consentBtn ? 'ditemukan' : 'tidak ditemukan') + '.', 'blue');"""

_AGRE_V9_OLD_HOVER = """    // Hover dulu dengan jeda natural
    uiv.browser.hover(targetPoint);"""
_AGRE_V9_NEW_HOVER = """    // V3 runtime v9: gerak mouse manusia bertahap (8-14 titik,
    // kurva sinus + jitter) menuju tombol sebelum hover+klik.
    let __vpW = 1000, __vpH = 600;
    const __vpTxt = uiv.evaluate('return innerWidth + "x" + innerHeight;');
    if (__vpTxt && String(__vpTxt).includes('x')) {
      const __vp = String(__vpTxt).split('x');
      __vpW = parseInt(__vp[0], 10) || __vpW;
      __vpH = parseInt(__vp[1], 10) || __vpH;
    }
    const __mx1 = __ri(Math.round(__vpW * 0.15), Math.round(__vpW * 0.6));
    const __my1 = __ri(Math.round(__vpH * 0.1), Math.round(__vpH * 0.45));
    const __langkah = __ri(8, 14);
    const __bend = __ri(-18, 18);
    for (let __i = 1; __i <= __langkah; __i++) {
      const __t = __i / __langkah;
      const __e = __t * __t * (3 - 2 * __t);
      uiv.browser.move(
        Math.round(__mx1 + (targetPoint.x - __mx1) * __e + __ri(-2, 2)),
        Math.round(__my1 + (targetPoint.y - __my1) * __e + Math.sin(Math.PI * __t) * __bend + __ri(-2, 2)));
      uiv.sleep(__ri(14, 30));
    }
    // Hover dulu dengan jeda natural
    uiv.browser.hover(targetPoint);"""

_AGRE_V9_OLD_LOGKLIK = """    uiv.log('Tombol persetujuan diklik dengan perilaku manusia.', 'green');"""
_AGRE_V9_NEW_LOGKLIK = """    uiv.log('Tombol persetujuan diklik dengan perilaku manusia (pilihan: ' + __consentChoice + ').', 'green');"""

_AGRE_V9_OLD_SIAP = """  // 3. Menunggu YouTube benar-benar terbuka sempurna (logo, search box, atau feed video)
  uiv.log('Menunggu YouTube termuat sempurna...', 'blue');
  const readySelectors = [
    'id=logo',
    'css=ytd-topbar-logo-renderer',
    'css=input#search',
    'css=ytd-rich-grid-renderer',
    'css=ytm-app',
    'css=button[aria-label="Search YouTube"]',
    'css=.mobile-topbar-header-endpoint'
  ];

  let isReady = false;
  for (let i = 0; i < 6; i++) {
    for (const sel of readySelectors) {
      const el = uiv.$(sel, { required: false, timeout: 5 });
      if (el) {
        isReady = true;
        break;
      }
    }
    if (isReady) break;
    uiv.sleep(1500 + Math.floor(Math.random() * 1000));
  }

  // Jeda stabilisasi akhir
  uiv.sleep(2200 + Math.floor(Math.random() * 1600));

  if (isReady) {
    uiv.log('YouTube berhasil dimuat sempurna dan siap digunakan.', 'green');
  } else {
    uiv.log('Halaman YouTube telah selesai menunggu batas waktu dan siap.', 'orange');
  }
})();"""
_AGRE_V9_NEW_SIAP = """  // 3. V3 runtime v9: cek siap kuat — search box terlihat DAN
  // tidak ada overlay consent; batas ~30 dtk; gagal -> muat ulang
  // sekali; tetap gagal -> throw (runner menandai putaran gagal).
  uiv.log('Menunggu YouTube termuat sempurna...', 'blue');
  const __searchVisible = () => {
    const sels = ['css=input#search', 'css=input[name="search_query"]',
      'css=ytm-app', 'css=button[aria-label="Search YouTube"]',
      'css=.mobile-topbar-header-endpoint'];
    for (const s of sels) {
      const e = uiv.$(s, { required: false, timeout: 1 });
      if (e && e.visible) return true;
    }
    return false;
  };
  const __overlayVisible = () => {
    const o = uiv.$('css=ytd-consent-bump-v2-lightbox', { required: false, timeout: 1 });
    return !!(o && o.visible);
  };
  const __tungguSiap = (batasMs) => {
    const mulai = Date.now();
    while (Date.now() - mulai < batasMs) {
      if (__searchVisible() && !__overlayVisible()) return true;
      uiv.sleep(600 + Math.floor(Math.random() * 500));
    }
    return __searchVisible() && !__overlayVisible();
  };
  let isReady = __tungguSiap(30000);
  if (!isReady) {
    uiv.log('1.agre v9: YouTube belum siap, muat ulang sekali...', 'orange');
    uiv.goto(__ytUrl);
    uiv.sleep(2500 + Math.floor(Math.random() * 1500));
    __cekBlokir();
    isReady = __tungguSiap(30000);
  }
  if (!isReady) {
    throw new Error('1.agre: YouTube tidak siap sesudah muat ulang (search box tidak terlihat / overlay consent)');
  }
  // Jeda stabilisasi akhir
  uiv.sleep(2200 + Math.floor(Math.random() * 1600));
  uiv.log('YouTube berhasil dimuat sempurna dan siap digunakan.', 'green');
  // V3 runtime v9: pemanasan feed sesudah siap (~60% sesi):
  // 1-3 scroll halus ke bawah + jeda baca 2-6 dtk, sebagian
  // kembali ke atas sebagian.
  if (Math.random() < 0.6) {
    const __scrollHalus = (delta) => {
      const ticks = __ri(10, 18);
      for (let i = 1; i <= ticks; i++) {
        const amount = Math.round(delta / ticks * Math.sin(i / ticks * Math.PI) * 1.57);
        if (amount) uiv.browser.mouse.wheel(0, amount);
        uiv.sleep(__ri(18, 36));
      }
    };
    const __nScroll = __ri(1, 3);
    let __totalScroll = 0;
    for (let s = 0; s < __nScroll; s++) {
      const d = __ri(250, 550);
      __scrollHalus(d);
      __totalScroll += d;
      uiv.sleep(__ri(700, 1800));
    }
    uiv.sleep(__ri(2000, 6000));
    if (Math.random() < 0.5) __scrollHalus(-Math.round(__totalScroll * (0.4 + Math.random() * 0.4)));
    uiv.log('1.agre v9: pemanasan feed ' + __nScroll + ' scroll selesai.', 'blue');
  } else {
    uiv.log('1.agre v9: tanpa pemanasan feed sesi ini.', 'blue');
  }
})();"""


def apply_agre_v9_fix(script: str) -> str:
    """1.agre v9: 9 perbaikan Ron 2026-12-09 (runtime).

    Semua-atau-tidak: bila marker sudah ada atau satu jangkar
    saja tidak unik, naskah dikembalikan utuh."""
    if AGRE_V9_MARKER in script:
        return script
    pairs = (
        (_AGRE_V9_OLD_MASUK, _AGRE_V9_NEW_MASUK),
        (_AGRE_V9_OLD_BLOKIR, _AGRE_V9_NEW_BLOKIR),
        (_AGRE_NEW_SELECTORS, _AGRE_V9_NEW_SELECTORS),
        (_AGRE_V9_OLD_CARI, _AGRE_V9_NEW_CARI),
        (_AGRE_V9_OLD_HOVER, _AGRE_V9_NEW_HOVER),
        (_AGRE_V9_OLD_LOGKLIK, _AGRE_V9_NEW_LOGKLIK),
        (_AGRE_V9_OLD_SIAP, _AGRE_V9_NEW_SIAP),
    )
    for old, _new in pairs:
        if script.count(old) != 1:
            return script
    out = script
    for old, new in pairs:
        out = out.replace(old, new, 1)
    return out



# 2.yt v9 (Ron 2026-12-09 23:47: "Nah sekarang script 2 bre.
# Uji coba lewat rdp nya" — sesudah 1.agre v9 selesai).
# Kelemahan 2.yt yang tersisa sesudah perbaikan lama (tonton
# 50-80%, acak 1-3 video, rotasi keyword niche, mouse v13-fix2b,
# badge-shape, mobile):
#   - pilihan video seragam acak di antara yang fokus + klik
#     judul langsung tanpa hover/preview (manusia bias hasil
#     atas, hover thumbnail dulu, sering klik thumbnail);
#   - tidak ada batas durasi: video 3 jam = tonton 1,5-2,4 jam
#     (50-80%) — satu putaran bisa habis untuk satu video;
#   - hasil kosong / video gagal terbuka / video tidak tersedia
#     = throw, satu putaran terbuang (manusia coba keyword lain);
#   - video tidak tersedia/age-gate tidak terdeteksi: makro
#     "menonton" halaman error selama target penuh;
#   - tonton diukur jam dinding, bukan posisi video: buffering/
#     pause/iklan menggerus fraksi tonton sebenarnya;
#   - mulai putar via JS v.play() (jalur utama bukan klik asli)
#     dan video macet di tengah tidak dipulihkan;
#   - selama nonton tidak ada interaksi player sama sekali
#     (pause/seek/volume/komentar/deskripsi) — pasif total;
#   - pencarian selalu Enter, tidak pernah klik saran
#     autocomplete; jelajah hasil selalu scroll 2-4x dulu.
# Transform runtime (file pusaka TIDAK diubah); semua-atau-tidak
# seperti apply_agre_v9_fix: marker ada / satu jangkar saja tidak
# unik -> naskah utuh. Aturan Ron tetap: tonton 50-80%, perilaku
# manusia asli, JS bukan jalur utama.
YT_V9_MARKER = "2.yt v9 (Ron 2026-12-09)"

_YT_V9_OLD_DURASI = """    if(seconds===null||seconds<=10||!t)continue;
    const href0=t.getAttribute('href')||'';
    if(href0.includes('/shorts/'))continue;"""
_YT_V9_NEW_DURASI = """    // V3 runtime v9: 2.yt v9 (Ron 2026-12-09) — video layak
    // 30 dtk s/d 60 mnt (di bawah 30 = mirip Shorts; di atas
    // 60 mnt = tonton 50-80% menghabiskan putaran).
    if(seconds===null||seconds<30||seconds>3600||!t)continue;
    const href0=t.getAttribute('href')||'';
    if(href0.includes('/shorts/'))continue;"""

_YT_V9_OLD_PUSH = """      out.push({
        title:t.textContent.trim(),
        href:t.getAttribute('href')||'',
        duration:text,
        seconds,
        isFocused:(r.top>=60&&r.bottom<=vh-40)||(r.top<vh*.4&&r.bottom>vh*.6),
        x:Math.round(tr.left+Math.min(tr.width*.4,200)),
        y:Math.round(tr.top+tr.height/2),
        cardTop:Math.round(r.top)
      });"""
_YT_V9_NEW_PUSH = """      // V3 runtime v9: koordinat thumbnail untuk hover preview
      // + klik thumbnail (manusia lebih sering klik thumbnail).
      const th=c.querySelector('a#thumbnail,ytd-thumbnail a,.ytLockupViewModelContentImage,.media-item-thumbnail-container,ytm-media-item-thumbnail,img');
      let tx=null,ty=null;
      if(th){const thr=th.getBoundingClientRect();if(thr.width>0&&thr.height>0){tx=Math.round(thr.left+thr.width*(0.3+Math.random()*0.4));ty=Math.round(thr.top+thr.height*(0.35+Math.random()*0.3));}}
      out.push({
        title:t.textContent.trim(),
        href:t.getAttribute('href')||'',
        duration:text,
        seconds,
        isFocused:(r.top>=60&&r.bottom<=vh-40)||(r.top<vh*.4&&r.bottom>vh*.6),
        x:Math.round(tr.left+Math.min(tr.width*.4,200)),
        y:Math.round(tr.top+tr.height/2),
        thumbX:tx,
        thumbY:ty,
        cardTop:Math.round(r.top)
      });"""

_YT_V9_OLD_MOUSE = "let mouseX = 500, mouseY = 300;"
_YT_V9_NEW_MOUSE = ("let mouseX = 500, mouseY = 300;\n"
                    "let __ytRetries = 0; // V3 runtime v9: retry "
                    "keyword lain maks 2x per slot video")

_YT_V9_OLD_ENTER = """  b.type('${KEY_ENTER}', { nav: true });
  let locAfterEnter = '';"""
_YT_V9_NEW_ENTER = """  // V3 runtime v9: 35% klik saran pencarian (autocomplete)
  // dengan mouse asli — manusia sering memilih saran; sisanya
  // Enter seperti biasa. Klik saran juga menuju /results.
  let __saranDiklik = false;
  if (Math.random() < 0.35) {
    pause(600, 1200);
    const __sugTxt = uiv.evaluate('const sels=[".ytSearchboxComponentSuggestionsContainer [role=option]","ytd-searchbox [role=option]","[role=listbox] [role=option]",".sbsb_a","ytm-searchbox [role=option]"]; let opts=[]; for(const s of sels){opts=Array.from(document.querySelectorAll(s)).filter(function(e){const r=e.getBoundingClientRect(); return r.width>0&&r.height>0;}); if(opts.length)break;} if(!opts.length)return ""; const i=Math.floor(Math.random()*Math.min(5,opts.length)); const e=opts[i]; const r=e.getBoundingClientRect(); return JSON.stringify({x:Math.round(r.left+r.width*(0.25+Math.random()*0.5)),y:Math.round(r.top+r.height/2),text:(e.textContent||"").trim().slice(0,80)});');
    let __sug = null; try { __sug = JSON.parse(__sugTxt || 'null'); } catch (e) { __sug = null; }
    if (__sug && __sug.x) {
      humanMouseMove(mouseX, mouseY, __sug.x, __sug.y);
      mouseX = __sug.x; mouseY = __sug.y;
      pause(250, 500);
      b.click(__sug.x, __sug.y);
      __saranDiklik = true;
      uiv.log('2.yt v9: klik saran pencarian: ' + __sug.text, 'blue');
      pause(800, 1400);
    }
  }
  if (!__saranDiklik) b.type('${KEY_ENTER}', { nav: true });
  let locAfterEnter = '';"""

_YT_V9_OLD_RESULTS = """  if (!locResults.includes('/results')) {
    throw new Error('Hasil pencarian YouTube tidak muncul.');
  }
  if (!results.visible) throw new Error('Hasil pencarian YouTube tidak muncul.');"""
_YT_V9_NEW_RESULTS = """  if (!locResults.includes('/results') || !results.visible) {
    // V3 runtime v9: hasil tidak muncul -> coba keyword lain
    // (maks 2x) sebelum menyerah, seperti manusia.
    if (__ytRetries < 2) { __ytRetries++; uiv.log('2.yt v9: hasil pencarian tidak muncul, coba keyword lain (retry ' + __ytRetries + '/2).', 'orange'); videoIndex--; continue; }
    throw new Error('Hasil pencarian YouTube tidak muncul.');
  }"""

_YT_V9_OLD_SCROLL = """  let approx = 0;
  for (let s = 0, n = randomInt(2, 4); s < n; s++) {
    const direction = approx <= 250 ? 1 : (Math.random() < 0.7 ? 1 : -1);
    const delta = randomInt(200, 450) * direction;
    humanSmoothScroll(delta);
    approx = Math.max(0, approx + delta);
    pause(600, 1400);
  }"""
_YT_V9_NEW_SCROLL = """  // V3 runtime v9: variasi jelajah hasil — 30% langsung pilih
  // dari layar pertama (manusia sering klik hasil teratas tanpa
  // scroll); 70% scroll 2-4x seperti biasa, 25% di antaranya
  // scroll kembali ke atas sebagian.
  let approx = 0;
  if (Math.random() < 0.7) {
    for (let s = 0, n = randomInt(2, 4); s < n; s++) {
      const direction = approx <= 250 ? 1 : (Math.random() < 0.7 ? 1 : -1);
      const delta = randomInt(200, 450) * direction;
      humanSmoothScroll(delta);
      approx = Math.max(0, approx + delta);
      pause(600, 1400);
    }
    if (approx > 300 && Math.random() < 0.25) {
      humanSmoothScroll(-Math.round(approx * (0.4 + Math.random() * 0.4)));
      pause(600, 1200);
      uiv.log('2.yt v9: scroll kembali ke atas sebagian.', 'blue');
    }
  } else {
    uiv.log('2.yt v9: langsung memilih dari hasil layar pertama (tanpa scroll awal).', 'blue');
  }"""

_YT_V9_OLD_PICK = """  let video = null;
  for (let attempt = 1; attempt <= 15; attempt++) {
    const list = findEligibleVideos();
    const focused = list.filter(v => v.isFocused && v.y > 50);
    if (focused.length) {
      video = focused[Math.floor(Math.random() * focused.length)];
      break;
    }
    if (list.length) {
      const candidate = list[0];"""
_YT_V9_NEW_PICK = """  // V3 runtime v9: pilih video berbobot posisi (bias hasil
  // atas, tetap acak) — manusia jarang memilih hasil terbawah;
  // peringkat pilihan dicatat di log.
  const __pickWeighted = (arr) => {
    const sorted = arr.slice().sort((a, b) => a.cardTop - b.cardTop);
    let total = 0;
    const weights = sorted.map((v, i) => { const w = 1 / (1 + i * 0.8); total += w; return w; });
    let r = Math.random() * total;
    for (let i = 0; i < sorted.length; i++) { r -= weights[i]; if (r <= 0) { sorted[i].__rank = i + 1; return sorted[i]; } }
    sorted[sorted.length - 1].__rank = sorted.length;
    return sorted[sorted.length - 1];
  };
  let video = null;
  let __ytAlt = null;
  for (let attempt = 1; attempt <= 15; attempt++) {
    const list = findEligibleVideos();
    const focused = list.filter(v => v.isFocused && v.y > 50);
    if (focused.length) {
      video = __pickWeighted(focused);
      const others = focused.filter(v => v.title !== video.title);
      __ytAlt = others.length ? others[Math.floor(Math.random() * others.length)] : null;
      break;
    }
    if (list.length) {
      const candidate = __pickWeighted(list.slice().sort((a, b) => a.cardTop - b.cardTop).slice(0, 8));"""

_YT_V9_OLD_FRESH = """      const fresh = findEligibleVideos().find(v => v.title === candidate.title);
      if (fresh) {
        video = fresh;"""
_YT_V9_NEW_FRESH = """      const fresh = findEligibleVideos().find(v => v.title === candidate.title);
      if (fresh) {
        fresh.__rank = candidate.__rank;
        video = fresh;"""

_YT_V9_OLD_NOVIDEO = ("  if (!video) throw new Error('Tidak "
                       "menemukan video pada hasil pencarian.');")
_YT_V9_NEW_NOVIDEO = """  if (!video) {
    // V3 runtime v9: tidak ada video layak -> keyword lain dulu.
    if (__ytRetries < 2) { __ytRetries++; uiv.log('2.yt v9: tidak ada video layak, coba keyword lain (retry ' + __ytRetries + '/2).', 'orange'); videoIndex--; continue; }
    throw new Error('Tidak menemukan video pada hasil pencarian.');
  }"""

_YT_V9_OLD_OPEN = """  uiv.log(`Membuka video: ${video.title}`, 'blue');
  humanMouseMove(mouseX, mouseY, video.x, video.y);
  pause(300, 600);

  const opened = openVideoItem(video);"""
_YT_V9_NEW_OPEN = """  uiv.log(`Membuka video: ${video.title}`, 'blue');
  uiv.log('2.yt v9: pilihan peringkat ' + (video.__rank || '?') + ' dari hasil fokus, durasi ' + video.duration + '.', 'blue');
  // V3 runtime v9: hover kandidat lain sebentar (30%) —
  // manusia membandingkan sebelum memilih.
  if (__ytAlt && __ytAlt.thumbX && Math.random() < 0.3) {
    humanMouseMove(mouseX, mouseY, __ytAlt.thumbX, __ytAlt.thumbY);
    mouseX = __ytAlt.thumbX; mouseY = __ytAlt.thumbY;
    pause(700, 1500);
    uiv.log('2.yt v9: hover kandidat lain sebentar sebelum memilih.', 'blue');
  }
  // Hover thumbnail pilihan (preview YouTube jalan) lalu klik
  // thumbnail 60% / judul 40%, titik klik diacak di elemen.
  if (video.thumbX) {
    humanMouseMove(mouseX, mouseY, video.thumbX, video.thumbY);
    mouseX = video.thumbX; mouseY = video.thumbY;
    pause(900, 2200);
  } else {
    humanMouseMove(mouseX, mouseY, video.x, video.y);
    mouseX = video.x; mouseY = video.y;
    pause(400, 800);
  }
  let __klikTarget = 'judul';
  if (video.thumbX && Math.random() < 0.6) {
    __klikTarget = 'thumbnail';
    video.x = video.thumbX + randomInt(-12, 12);
    video.y = video.thumbY + randomInt(-8, 8);
  } else {
    video.x = video.x + randomInt(-15, 15);
    video.y = video.y + randomInt(-3, 3);
  }
  humanMouseMove(mouseX, mouseY, video.x, video.y);
  mouseX = video.x; mouseY = video.y;
  pause(250, 600);
  uiv.log('2.yt v9: klik ' + __klikTarget + ' video pilihan.', 'blue');

  const opened = openVideoItem(video);"""

_YT_V9_OLD_OPENFAIL = """  if (!opened || !currentUrl.includes('/watch?v=')) {
    throw new Error(`Video tidak terbuka; URL: ${currentUrl}`);
  }"""
_YT_V9_NEW_OPENFAIL = """  if (!opened || !currentUrl.includes('/watch?v=')) {
    // V3 runtime v9: video gagal terbuka -> coba video lain.
    if (__ytRetries < 2) { __ytRetries++; uiv.log('2.yt v9: video gagal terbuka, coba video lain (retry ' + __ytRetries + '/2).', 'orange'); videoIndex--; continue; }
    throw new Error(`Video tidak terbuka; URL: ${currentUrl}`);
  }"""

_YT_V9_OLD_ACTUAL = """  const actual = (playerDuration && (!video.seconds || Math.abs(playerDuration - video.seconds) <= 90))
    ? playerDuration : (video.seconds || playerDuration || 300);"""
_YT_V9_NEW_ACTUAL = """  const actual = (playerDuration && (!video.seconds || Math.abs(playerDuration - video.seconds) <= 90))
    ? playerDuration : (video.seconds || playerDuration || 300);
  // V3 runtime v9: verifikasi video benar-benar bisa diputar
  // (tidak tersedia / age-gate / error) — dulu makro menonton
  // halaman error selama target penuh. Tidak bisa -> video lain.
  const __unavail = uiv.evaluate('const v=document.querySelector("video"); const t=(document.body&&document.body.innerText||"").toLowerCase(); const kata=["video unavailable","this video is unavailable","video tidak tersedia","sign in to confirm your age","masuk untuk mengonfirmasi usia","this video is private","video ini bersifat pribadi","this video has been removed"]; for(const k of kata){if(t.includes(k))return k;} if(document.querySelector(".ytp-error"))return "ytp-error"; if(v&&v.error)return "video-error-"+v.error.code; if(!v)return "tanpa-elemen-video"; return "";');
  if (__unavail) {
    if (__ytRetries < 2) { __ytRetries++; uiv.log('2.yt v9: video tidak bisa diputar (' + __unavail + '), coba video lain (retry ' + __ytRetries + '/2).', 'orange'); videoIndex--; continue; }
    throw new Error('Video tidak bisa diputar: ' + __unavail);
  }
  __ytRetries = 0;"""

_YT_V9_OLD_WATCH = """  uiv.evaluate('const v=document.querySelector("video"); if(v&&v.paused)v.play(); return true;');
  const started = Date.now(), watchMs = watchSeconds * 1000;

  while (Date.now() - started < watchMs) {
    if (uiv.evaluate('const v=document.querySelector("video"); return v?v.ended:false;')) break;
    const adResult = checkAndHandleAds(mouseX, mouseY);
    mouseX = adResult.lastX;
    mouseY = adResult.lastY;
    dismissMusicOrOfferDialog();

    const elapsed = Math.round((Date.now() - started) / 1000);
    uiv.log(`Menonton ${videoIndex}/${totalVideos}: ${elapsed}s/${watchSeconds}s`, 'blue');

    const chunk = Math.min(randomInt(6000, 10000), watchMs - (Date.now() - started));
    if (chunk > 0) uiv.sleep(chunk);

    if (Math.random() < 0.25) {
      const wx = randomInt(200, 800), wy = randomInt(200, 600);
      humanMouseMove(mouseX, mouseY, wx, wy);
      mouseX = wx;
      mouseY = wy;
    }
  }

  uiv.log(`Selesai video ${videoIndex}.`, 'green');"""
_YT_V9_NEW_WATCH = """  // V3 runtime v9: tonton berbasis posisi video (currentTime
  // maksimum yang dicapai di luar iklan), bukan jam dinding —
  // buffering/pause/iklan tidak lagi menggerus fraksi tonton
  // 50-80%. Mulai putar dengan klik player asli; interaksi
  // manusiawi terjadwal per fraksi progres; video macet
  // dipulihkan dengan klik asli (maks 2x, lalu akhiri awal).
  const __playerCenter = () => {
    // Ketahanan (10 Des, tes PC v10): evaluate bisa melempar
    // InternalError saat konteks halaman berpindah — jangan
    // bunuh putaran; anggap pusat player tidak ditemukan.
    let txt = '';
    try {
      txt = uiv.evaluate('const p=document.querySelector("#movie_player")||document.querySelector("video"); if(!p)return ""; const r=p.getBoundingClientRect(); return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2),w:Math.round(r.width),h:Math.round(r.height)});');
    } catch (e) { txt = ''; }
    try { return JSON.parse(txt || 'null'); } catch (e) { return null; }
  };
  const __klikPlayer = (intent) => {
    // Cek ulang state TEPAT sebelum klik: video bisa mulai
    // sendiri selama mouse bergerak — klik buta akan mem-pause
    // video yang baru jalan (race terbukti di tes Windows).
    const now = __stateVideo();
    if (intent === 'play' && now.ok && !now.paused && !now.ad) return true;
    if (intent === 'pause' && now.ok && now.paused) return true;
    const c = __playerCenter();
    if (!c) return false;
    const px = c.x + randomInt(-Math.max(2, Math.round(c.w * 0.08)), Math.max(2, Math.round(c.w * 0.08)));
    const py = c.y + randomInt(-Math.max(2, Math.round(c.h * 0.08)), Math.max(2, Math.round(c.h * 0.08)));
    humanMouseMove(mouseX, mouseY, px, py);
    pause(200, 450);
    b.click(px, py);
    mouseX = px; mouseY = py;
    return true;
  };
  const __klikTombolPlay = () => {
    // Ketahanan (10 Des): evaluate bisa melempar saat halaman
    // berpindah konteks (InternalError di runner Windows) —
    // jangan bunuh putaran; anggap tombol tidak ditemukan.
    let txt = '';
    try {
      txt = uiv.evaluate('(() => { const sels=[".ytp-large-play-button",".ytp-play-button","button[aria-label=\"Play video\"]","button[aria-label=\"Putar video\"]"]; for(const s of sels){const e=document.querySelector(s); if(e){const r=e.getBoundingClientRect(); if(r.width>0&&r.height>0) return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)});}} return ""; })()');
    } catch (e) { txt = ''; }
    let btn = null; try { btn = JSON.parse(txt || 'null'); } catch (e) { btn = null; }
    if (!btn) return false;
    humanMouseMove(mouseX, mouseY, btn.x, btn.y);
    pause(200, 450);
    b.click(btn.x, btn.y);
    mouseX = btn.x; mouseY = btn.y;
    return true;
  };
  const __stateVideo = () => {
    let txt = '';
    try {
      txt = uiv.evaluate('(() => { const v=document.querySelector("video"); const p=document.querySelector("#movie_player")||document.querySelector(".html5-video-player"); if(!v)return JSON.stringify({ok:false}); return JSON.stringify({ok:true,t:v.currentTime||0,paused:!!v.paused,ended:!!v.ended,ad:!!p&&(p.classList.contains("ad-showing")||p.classList.contains("ad-interrupting"))}); })()');
    } catch (e) { txt = ''; }
    try { return JSON.parse(txt || '{"ok":false}'); } catch (e) { return { ok: false }; }
  };
  let __st = __stateVideo();
  if (__st.ok && __st.paused && !__st.ad) {
    if (__klikPlayer('play')) { uiv.log('2.yt v9: mulai putar dengan klik player asli.', 'blue'); pause(1200, 1800); }
    __st = __stateVideo();
    if (__st.ok && __st.paused && __st.t <= 0.05 && !__st.ad) {
      if (__klikTombolPlay()) { uiv.log('2.yt v9: klik tombol play player.', 'blue'); pause(1200, 1800); }
    }
  }
  if (Math.random() < 0.5) {
    // Ketahanan (10 Des, tes PC v10): evaluate ukuran viewport
    // bisa melempar InternalError saat konteks berpindah.
    let __vp = '';
    try { __vp = uiv.evaluate('return innerWidth + "x" + innerHeight;'); } catch (e) { __vp = ''; }
    let __vw = 1280, __vh = 800;
    if (__vp && String(__vp).includes('x')) { const __pp = String(__vp).split('x'); __vw = parseInt(__pp[0], 10) || __vw; __vh = parseInt(__pp[1], 10) || __vh; }
    const __parkX = Math.random() < 0.5 ? randomInt(20, 90) : randomInt(__vw - 90, __vw - 20);
    const __parkY = randomInt(Math.round(__vh * 0.3), Math.round(__vh * 0.7));
    humanMouseMove(mouseX, mouseY, __parkX, __parkY);
    mouseX = __parkX; mouseY = __parkY;
    uiv.log('2.yt v9: mouse diparkir ke tepi layar.', 'blue');
  }
  const __planPause = Math.random() < 0.35 ? (0.25 + Math.random() * 0.35) : -1;
  const __planSeek = Math.random() < 0.25 ? (0.4 + Math.random() * 0.3) : -1;
  const __planMute = Math.random() < 0.2 ? (0.2 + Math.random() * 0.3) : -1;
  const __planKomen = Math.random() < 0.25 ? (0.3 + Math.random() * 0.3) : -1;
  const __planDesc = Math.random() < 0.2 ? (0.15 + Math.random() * 0.25) : -1;
  let __donePause = false, __doneSeek = false, __doneMute = false, __doneKomen = false, __doneDesc = false;
  let __muted = false, __muteUntil = 0;
  const watchMs = watchSeconds * 1000;
  const started = Date.now();
  const __wallCapMs = watchMs * 2 + 180000;
  let __maxT = 0, __lastT = -1, __stallTicks = 0, __stallFix = 0, __lastLog = 0;
  while (Date.now() - started < __wallCapMs) {
    __st = __stateVideo();
    if (!__st.ok) { uiv.sleep(2000); continue; }
    if (__st.ended) break;
    const adResult = checkAndHandleAds(mouseX, mouseY);
    mouseX = adResult.lastX;
    mouseY = adResult.lastY;
    dismissMusicOrOfferDialog();
    if (!__st.ad && __st.t > __maxT) __maxT = __st.t;
    if (__maxT >= watchSeconds) break;
    const __frac = watchSeconds > 0 ? (__maxT / watchSeconds) : 1;
    if (!__doneDesc && __planDesc >= 0 && __frac >= __planDesc && !__st.ad) {
      __doneDesc = true;
      let __descTxt = '';
      try { __descTxt = uiv.evaluate('const sels=["#description-inline-expander #expand","tp-yt-paper-button#expand","ytd-text-inline-expander #expand","#expand"]; for(const s of sels){const e=document.querySelector(s); if(e){const r=e.getBoundingClientRect(); if(r.width>0&&r.height>0&&r.top>0&&r.top<innerHeight) return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)});}} return "";'); } catch (e) { __descTxt = ''; }
      let __desc = null; try { __desc = JSON.parse(__descTxt || 'null'); } catch (e) { __desc = null; }
      if (__desc) { humanMouseMove(mouseX, mouseY, __desc.x, __desc.y); pause(250, 500); b.click(__desc.x, __desc.y); mouseX = __desc.x; mouseY = __desc.y; uiv.log('2.yt v9: membuka deskripsi video.', 'blue'); pause(2500, 5000); }
    }
    if (!__donePause && __planPause >= 0 && __frac >= __planPause && !__st.ad) {
      __donePause = true;
      if (__klikPlayer('pause')) {
        const __pd = randomInt(3000, 12000);
        uiv.log('2.yt v9: jeda pause manusiawi ' + Math.round(__pd / 1000) + ' dtk.', 'blue');
        uiv.sleep(__pd);
        __klikPlayer('play');
        pause(600, 1100);
      }
    }
    if (!__doneSeek && __planSeek >= 0 && __frac >= __planSeek && !__st.ad) {
      __doneSeek = true;
      if (__klikPlayer('pause')) {
        pause(500, 900);
        const __nSeek = randomInt(1, 3);
        for (let __si = 0; __si < __nSeek; __si++) { b.type('j'); uiv.sleep(randomInt(250, 500)); }
        uiv.log('2.yt v9: seek mundur ' + (__nSeek * 10) + ' dtk (tombol j).', 'blue');
        pause(400, 800);
        __klikPlayer('play');
        pause(600, 1100);
      }
    }
    if (!__doneMute && __planMute >= 0 && __frac >= __planMute && !__st.ad) {
      __doneMute = true;
      b.type('m');
      __muted = true;
      __muteUntil = Date.now() + randomInt(20000, 60000);
      uiv.log('2.yt v9: mute sementara (tombol m).', 'blue');
    }
    if (__muted && Date.now() > __muteUntil) {
      b.type('m');
      __muted = false;
      uiv.log('2.yt v9: unmute (tombol m).', 'blue');
    }
    if (!__doneKomen && __planKomen >= 0 && __frac >= __planKomen && !__st.ad) {
      __doneKomen = true;
      uiv.log('2.yt v9: scroll ke komentar sebentar sambil video jalan.', 'blue');
      humanSmoothScroll(randomInt(500, 900));
      pause(2000, 4000);
      humanSmoothScroll(randomInt(250, 500));
      uiv.sleep(randomInt(4000, 10000));
      humanSmoothScroll(-randomInt(700, 1300));
      pause(800, 1500);
      uiv.evaluate('window.scrollTo({top:0,behavior:"smooth"});');
      pause(600, 1000);
    }
    if (!__st.ad) {
      if (__st.t <= __lastT + 0.05) { __stallTicks++; } else { __stallTicks = 0; }
      __lastT = __st.t;
      if (__stallTicks >= 5) {
        __stallTicks = 0;
        if (__st.paused) {
          __stallFix++;
          if (__stallFix > 2) { uiv.log('2.yt v9: video macet (pause tak terpulihkan), akhiri video lebih awal.', 'orange'); break; }
          uiv.log('2.yt v9: video berhenti tanpa sebab, klik player untuk lanjut.', 'orange');
          if (!__klikPlayer('play')) __klikTombolPlay();
          pause(800, 1400);
        } else if (__stallFix >= 3) {
          uiv.log('2.yt v9: video buffering terlalu lama, akhiri video lebih awal.', 'orange');
          break;
        } else {
          __stallFix++;
          uiv.log('2.yt v9: video buffering, menunggu...', 'blue');
        }
      }
    }
    if (Date.now() - __lastLog >= 30000) {
      __lastLog = Date.now();
      uiv.log(`Menonton ${videoIndex}/${totalVideos}: posisi ${Math.round(__maxT)}s/${watchSeconds}s`, 'blue');
    }
    if (Math.random() < 0.15) {
      const wx = randomInt(200, 800), wy = randomInt(200, 600);
      humanMouseMove(mouseX, mouseY, wx, wy);
      mouseX = wx;
      mouseY = wy;
    }
    uiv.sleep(randomInt(3000, 6000));
  }
  if (__muted) { b.type('m'); __muted = false; }
  uiv.log('2.yt v9: tonton selesai posisi ' + Math.round(__maxT) + 's dari ' + actual + 's (' + Math.round(__maxT / actual * 100) + '%).', 'green');
  uiv.log(`Selesai video ${videoIndex}.`, 'green');"""


def apply_yt_v9_fix(script: str) -> str:
    """2.yt v9: perbaikan Ron 2026-12-09 (runtime).

    Semua-atau-tidak: bila marker sudah ada atau satu jangkar
    saja tidak unik, naskah dikembalikan utuh."""
    if YT_V9_MARKER in script:
        return script
    pairs = (
        (_YT_V9_OLD_DURASI, _YT_V9_NEW_DURASI),
        (_YT_V9_OLD_PUSH, _YT_V9_NEW_PUSH),
        (_YT_V9_OLD_MOUSE, _YT_V9_NEW_MOUSE),
        (_YT_V9_OLD_ENTER, _YT_V9_NEW_ENTER),
        (_YT_V9_OLD_RESULTS, _YT_V9_NEW_RESULTS),
        (_YT_V9_OLD_SCROLL, _YT_V9_NEW_SCROLL),
        (_YT_V9_OLD_PICK, _YT_V9_NEW_PICK),
        (_YT_V9_OLD_FRESH, _YT_V9_NEW_FRESH),
        (_YT_V9_OLD_NOVIDEO, _YT_V9_NEW_NOVIDEO),
        (_YT_V9_OLD_OPEN, _YT_V9_NEW_OPEN),
        (_YT_V9_OLD_OPENFAIL, _YT_V9_NEW_OPENFAIL),
        (_YT_V9_OLD_ACTUAL, _YT_V9_NEW_ACTUAL),
        (_YT_V9_OLD_WATCH, _YT_V9_NEW_WATCH),
    )
    for old, _new in pairs:
        if script.count(old) != 1:
            return script
    out = script
    for old, new in pairs:
        out = out.replace(old, new, 1)
    return out


# ---------------------------------------------------------------------------
# 2.yt v10 (perbaikan 12 browser, 11 Des 2026 malam): diagnosis
# W03/CA tahap 12-R3 — pencarian kosong 15x + retry keyword 14x,
# 5 putaran gagal, di EMPAT niche berbeda (Mortgage & Housing,
# Retirement & Wealth, Marketing, Tax & Accounting). Bukan niche
# tipis: hasil CA di bawah beban dirender lambat; jalur "layar
# pertama tanpa scroll" memindai sebelum kartu ber-badge durasi
# termuat, findEligibleVideos kosong, retry keyword mengulang
# pola yang sama. Perbaikan: (1) di percobaan 5 & 10 loop pilih,
# scroll untuk memicu lazy-load + tunggu settle (poll jumlah
# badge durasi maks ~8 dtk) sebelum menyerah; (2) log diagnostik
# hasil (kartu total / berdurasi / layak) sekali per pencarian
# kosong; (3) retry keyword kedua lintas niche (undian dari
# daftar keyword penuh) — niche yang hasilnya tipis di geo itu
# diganti lebih cepat, aturan rotasi niche Ron tidak berubah.
YT_V10_MARKER = "2.yt v10 settle hasil"
_YT_V10_OLD_PICK = """  for (let attempt = 1; attempt <= 15; attempt++) {
    const list = findEligibleVideos();"""
_YT_V10_NEW_PICK = """  for (let attempt = 1; attempt <= 15; attempt++) {
    // V3 runtime v10: 2.yt v10 settle hasil — hasil geo lambat
    // (bukti W03/CA R3) dipindai sebelum kartu berdurasi termuat.
    // Di percobaan 5 & 10: scroll memicu lazy-load lalu tunggu
    // badge durasi muncul (poll maks ~8 dtk), catat diagnostik.
    if (attempt === 5 || attempt === 10) {
      humanSmoothScroll(randomInt(500, 800));
      pause(700, 1200);
      let __diag = '';
      for (let __poll = 0; __poll < 10; __poll++) {
        __diag = uiv.evaluate('const cards=document.querySelectorAll("ytd-video-renderer, ytd-rich-item-renderer, yt-lockup-view-model, ytm-video-with-context-renderer, ytm-rich-item-renderer"); let berdurasi=0; cards.forEach(function(c){ if(c.querySelector("ytd-thumbnail-overlay-time-status-renderer, .ytBadgeShapeText, .badge-shape-wiz__text, .ytm-badge")) berdurasi++; }); return JSON.stringify({kartu: cards.length, berdurasi: berdurasi});') || '';
        let __d = null; try { __d = JSON.parse(__diag || 'null'); } catch (e) { __d = null; }
        if (__d && __d.berdurasi > 0) break;
        pause(600, 900);
      }
      let __d2 = null; try { __d2 = JSON.parse(__diag || 'null'); } catch (e) { __d2 = null; }
      uiv.log('2.yt v10: settle hasil (percobaan ' + attempt + '): ' + (__d2 ? (__d2.kartu + ' kartu, ' + __d2.berdurasi + ' berdurasi') : 'diagnostik tidak terbaca') + '.', 'blue');
    }
    const list = findEligibleVideos();"""
_YT_V10_OLD_NOVIDEO = """  if (!video) {
    // V3 runtime v9: tidak ada video layak -> keyword lain dulu.
    if (__ytRetries < 2) { __ytRetries++; uiv.log('2.yt v9: tidak ada video layak, coba keyword lain (retry ' + __ytRetries + '/2).', 'orange'); videoIndex--; continue; }
    throw new Error('Tidak menemukan video pada hasil pencarian.');
  }"""
_YT_V10_NEW_NOVIDEO = """  if (!video) {
    // V3 runtime v9: tidak ada video layak -> keyword lain dulu.
    // V3 runtime v10: retry kedua lintas niche — hasil niche ini
    // tipis di geo sekarang, undi keyword dari daftar penuh.
    if (__ytRetries < 2) { __ytRetries++; if (__ytRetries >= 2) { __ytCrossNiche = true; uiv.log('2.yt v10: retry lintas niche — keyword berikutnya dari daftar penuh.', 'orange'); } uiv.log('2.yt v9: tidak ada video layak, coba keyword lain (retry ' + __ytRetries + '/2).', 'orange'); videoIndex--; continue; }
    throw new Error('Tidak menemukan video pada hasil pencarian.');
  }"""
# Jangkar sumber keyword hasil rotasi (teks JS persis sesudah
# apply_keyword_rotation):
_YT_V10_OLD_KWSRC = ("    const __src = (__V3_KEYWORD_POOL && "
                     "__V3_KEYWORD_POOL.length) ? __V3_KEYWORD_POOL : keywords;")
_YT_V10_NEW_KWSRC = ("    const __src = (typeof __ytCrossNiche !== 'undefined' && __ytCrossNiche) "
                     "? keywords : ((__V3_KEYWORD_POOL && "
                     "__V3_KEYWORD_POOL.length) ? __V3_KEYWORD_POOL : keywords); // v10 lintas niche")
_YT_V10_OLD_RESET = "  __ytRetries = 0;"
_YT_V10_NEW_RESET = "  __ytRetries = 0;\n  __ytCrossNiche = false; // V3 runtime v10: video ketemu, kembali ke pool niche"
_YT_V10_OLD_DECL = "let __ytRetries = 0; // V3 runtime v9: retry "
_YT_V10_NEW_DECL = "let __ytRetries = 0; let __ytCrossNiche = false; // V3 runtime v9: retry "


def apply_yt_v10_fix(script: str) -> str:
    """2.yt v10: settle hasil + retry lintas niche (runtime).

    Berjalan sesudah apply_yt_v9_fix + apply_keyword_rotation.
    Semua-atau-tidak seperti v9: satu jangkar tidak unik ->
    naskah utuh dikembalikan."""
    if YT_V10_MARKER in script:
        return script
    pairs = (
        (_YT_V10_OLD_PICK, _YT_V10_NEW_PICK),
        (_YT_V10_OLD_NOVIDEO, _YT_V10_NEW_NOVIDEO),
        (_YT_V10_OLD_KWSRC, _YT_V10_NEW_KWSRC),
        (_YT_V10_OLD_RESET, _YT_V10_NEW_RESET),
        (_YT_V10_OLD_DECL, _YT_V10_NEW_DECL),
    )
    for old, _new in pairs:
        if script.count(old) != 1:
            return script
    out = script
    for old, new in pairs:
        out = out.replace(old, new, 1)
    return out



CLICK_CONSENT_MARKER = "penjaga wadah consent 3.click (v8)"
_CLICK_CONSENT_OLD = """    const allCandidates = Array.from(document.querySelectorAll('button, a[role=\\"button\\"], [role=\\"button\\"], input[type=\\"button\\"], input[type=\\"submit\\"]')).filter(isVisible);
    for (const el of allCandidates) {
      const txt = (el.innerText || el.textContent || el.getAttribute('value') || el.getAttribute('aria-label') || '').toLowerCase().trim();
      if (!txt || txt.length > 50) continue;
      if (cookieKeywords.some(w => txt === w || txt.startsWith(w) || txt.includes(w))) {"""
_CLICK_CONSENT_NEW = """    // V3 runtime v8: penjaga wadah consent 3.click (v8) — label
    // generik (ok/agree/accept/consent) hanya di dalam wadah
    // consent; label lokasi/setting tidak pernah diklik.
    const __badWords = ['location', 'lokasi', 'setting', 'preferen', 'manage', 'reject', 'decline', 'tolak', 'permission', 'izin'];
    const __inConsent = (el) => {
      let n = el;
      for (let i = 0; i < 6 && n; i++) {
        const cls = ((n.id || '') + ' ' + (typeof n.className === 'string' ? n.className : '')).toLowerCase();
        if (/cookie|consent|gdpr|onetrust|cookiebot|trustarc|cmp/.test(cls)) return true;
        n = n.parentElement;
      }
      return false;
    };
    const allCandidates = Array.from(document.querySelectorAll('button, a[role=\\"button\\"], [role=\\"button\\"], input[type=\\"button\\"], input[type=\\"submit\\"]')).filter(isVisible);
    for (const el of allCandidates) {
      const txt = (el.innerText || el.textContent || el.getAttribute('value') || el.getAttribute('aria-label') || '').toLowerCase().trim();
      if (!txt || txt.length > 50) continue;
      if (__badWords.some(w => txt.includes(w))) continue;
      const __cookieish = txt.includes('cookie') || __inConsent(el);
      if (!__cookieish) continue;
      if (cookieKeywords.some(w => txt === w || txt.startsWith(w) || txt.includes(w))) {"""


def apply_click_consent_fix(script: str) -> str:
    """3.click: acceptWebsiteCookies berpenjaga wadah (runtime)."""
    if CLICK_CONSENT_MARKER in script:
        return script
    if script.count(_CLICK_CONSENT_OLD) != 1:
        return script
    return script.replace(_CLICK_CONSENT_OLD, _CLICK_CONSENT_NEW, 1)


CLICK_TAB_MARKER = "tab pengiklan dari tab baru http (v8)"
_CLICK_TAB_OLD = """  const openedTab = afterClickTabs.find(t => !preClickTabIds.has(t.index))
    || afterClickTabs.find(t => !t.url.includes('youtube.com') && !t.url.includes('127.0.0.1') && !t.url.includes('localhost'));"""
_CLICK_TAB_NEW = """  // V3 runtime v8: tab pengiklan dari tab baru http (v8) — hanya
  // tab yang BENAR-BENAR baru sesudah klik sponsor dan ber-URL
  // http(s) bukan youtube; tanpa tab seperti itu klik sponsor
  // dianggap tidak membuka tab (jangan memilih tab lain).
  const openedTab = afterClickTabs.find(t => !preClickTabIds.has(t.index)
    && /^https?:[/][/]/.test(t.url || '')
    && !t.url.includes('youtube.com')
    && !t.url.includes('127.0.0.1') && !t.url.includes('localhost'));"""


def apply_click_tab_fix(script: str) -> str:
    """3.click: identitas tab pengiklan dari tab baru (runtime)."""
    if CLICK_TAB_MARKER in script:
        return script
    if script.count(_CLICK_TAB_OLD) != 1:
        return script
    return script.replace(_CLICK_TAB_OLD, _CLICK_TAB_NEW, 1)



# ---------------------------------------------------------------------------
# 3.click v9 (Ron 2026-12-10: "lanjut perbaikan script 3 di rdp")
# Temuan sesudah perbaikan lama (jendela iklan 15 dtk, mancing
# reload, resume v5, consent guard v8, tab pengiklan v8, rata
# channel, kursor v13-fix2b):
#   - klik sponsor masih klik JS el.click() lewat evaluate —
#     klik TERPENTING di script ini justru sintetis, tanpa gerak
#     mouse/hover sama sekali;
#   - skip diklik seketika terdeteksi (poll 1 dtk) dari titik
#     awal acak (teleport) — manusia bereaksi 0,4-1,6 dtk;
#   - tunggu skip hanya 30 dtk: iklan unskippable 60 dtk & pod
#     2 iklan ditinggal di tengah jalan;
#   - jelajah tab pengiklan hanya scroll/mouse di halaman
#     landing, tidak pernah membuka halaman kedua, lama tinggal
#     seragam 65-180 dtk;
#   - popunder dari klik sponsor tidak dibersihkan;
#   - pencarian target tanpa klik saran & tanpa typo (2.yt v9
#     sudah punya), target tidak ketemu = throw membuang putaran
#     (metadata gagal juga throw), titik klik kartu rumus tetap
#     + focus() JS sintetis;
#   - video utama macet sesudah nudge resume v5 tidak punya
#     eskalasi (reload halaman sekali).
# Perbaikan (runtime, pusaka tidak diubah): klik sponsor asli
# (koordinat + gerak melengkung + hover + klik mouse, retry 1x
# bila CTA telat render), reaksi skip manusiawi, tunggu iklan
# 150 dtk sadar-pod, jelajah pengiklan maks 2 klik tautan
# internal aman (tanpa submit/install/deposit/beli), bersih
# popunder, klik saran pencarian 30% + typo 8%, Tahap 3 cari
# nama artis saja, retry target lain maks 2x bila metadata
# gagal, klik kartu acak thumbnail/judul + hover, eskalasi
# reload sekali bila posisi macet melewati nudge. Klik sponsor
# tetap SUNGGUHAN (aturan Ron 27 Nov). Semua-atau-tidak seperti
# v9 lain: satu jangkar tidak unik -> naskah utuh dikembalikan.
CLICK_V9_MARKER = "3.click v9 (Ron 2026-12-10)"
_CLICK_V9_OLD_SPONSOR = '  const clickResult = uiv.evaluate(`\n    (() => {\n      const isVisible = (el) => {\n        if (!el) return false;\n        const r = el.getBoundingClientRect();\n        return r.width > 5 && r.height > 5 && r.bottom >= 0 && r.top <= window.innerHeight;\n      };\n      const isInsideChromeControls = (el) => {\n        if (!el) return false;\n        return Boolean(el.closest(\'.ytp-chrome-bottom, .ytp-chrome-controls, .ytp-volume-area, .ytp-left-controls, .ytp-right-controls, .ytp-volume-panel, .ytp-mute-button\'));\n      };\n\n      // 1. Selector statis untuk ad-avatar-lockup-card (id diawali ad-avatar-lockup-card:...)\n      const lockupSelectors = [\n        \'[id^="ad-avatar-lockup-card"]\',\n        \'ytd-ad-avatar-lockup-card-renderer\',\n        \'ytd-ad-avatar-lockup-card-renderer a\',\n        \'ytm-ad-avatar-lockup-card-renderer\',\n        \'ytm-ad-avatar-lockup-card-renderer a\',\n        \'ytm-ad-avatar-lockup-card-renderer button\',\n        \'ytd-ad-avatar-lockup-card-renderer button\',\n        \'[id^="ad-avatar-lockup-card"] a\',\n        \'[id^="ad-avatar-lockup-card"] button\'\n      ];\n\n      for (const sel of lockupSelectors) {\n        const els = Array.from(document.querySelectorAll(sel)).filter(el => isVisible(el) && !isInsideChromeControls(el));\n        if (els.length > 0) {\n          const clickable = els[0].querySelector(\'a, button\') || els[0].closest(\'a, button\') || els[0];\n          clickable.click();\n          return \'clicked_lockup_\' + sel;\n        }\n      }\n\n      // XPath statis fallback untuk mencocokkan id yang diawali ad-avatar-lockup-card\n      const staticXpath = "//*[starts-with(@id, \'ad-avatar-lockup-card\')]";\n      try {\n        const xRes = document.evaluate(staticXpath, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;\n        if (xRes && isVisible(xRes) && !isInsideChromeControls(xRes)) {\n          const target = xRes.querySelector(\'a, button\') || xRes.closest(\'a, button\') || xRes;\n          target.click();\n          return \'clicked_starts_with_lockup_xpath\';\n        }\n      } catch (e) {}\n\n      // 2. Selektor resmi tombol CTA / tautan pengiklan di player YouTube\n      const ctaSelectors = [\n        \'.ytp-ad-button-link\',\n        \'button.ytp-ad-visit-advertiser-button\',\n        \'.ytp-ad-visit-advertiser-button\',\n        \'.ytp-ad-action-interstitial-cta-button button\',\n        \'.ytp-ad-action-interstitial-cta-button\',\n        \'.ytp-ad-player-overlay-flyout-cta button\',\n        \'.ytp-ad-player-overlay-flyout-cta a\',\n        \'.ytp-flyout-cta\',\n        \'.ytp-ad-overlay-cta-button\',\n        \'.ytp-ad-player-overlay-instream-info a\',\n        \'a.ytp-title-link\',\n        \'button[aria-label="Visit advertiser"]\',\n        \'.ytp-ad-player-overlay-layout a\',\n        \'.ytp-ad-player-overlay-layout button\',\n        \'a[href*="googleadservices.com"]\'\n      ];\n\n      for (const sel of ctaSelectors) {\n        const els = Array.from(document.querySelectorAll(sel)).filter(el => isVisible(el) && !isInsideChromeControls(el));\n        if (els.length > 0) {\n          els[0].click();\n          return \'clicked_selector_\' + sel;\n        }\n      }\n\n      return \'none\';\n    })()\n  `);\n\n  uiv.log(`Hasil klik sponsor iklan: ${clickResult}`, \'blue\');'
_CLICK_V9_NEW_SPONSOR = '  // V3 runtime v9: 3.click v9 (Ron 2026-12-10) — klik sponsor\n  // ASLI: evaluate hanya mencari koordinat target sponsor, kliknya\n  // klik mouse sungguhan sesudah gerak melengkung + hover membaca\n  // iklan (dulu klik JS el.click() tanpa gerak mouse sama sekali).\n  let clickResult = \'none\';\n  for (let __spTry = 0; __spTry < 2 && clickResult === \'none\'; __spTry++) {\n    if (__spTry > 0) pause(1500, 2500);\n    const __spRaw = uiv.evaluate(`\n    (() => {\n      const isVisible = (el) => {\n        if (!el) return false;\n        const r = el.getBoundingClientRect();\n        return r.width > 5 && r.height > 5 && r.bottom >= 0 && r.top <= window.innerHeight;\n      };\n      const isInsideChromeControls = (el) => {\n        if (!el) return false;\n        return Boolean(el.closest(\'.ytp-chrome-bottom, .ytp-chrome-controls, .ytp-volume-area, .ytp-left-controls, .ytp-right-controls, .ytp-volume-panel, .ytp-mute-button\'));\n      };\n      const pointOf = (el) => {\n        const r = el.getBoundingClientRect();\n        return {\n          x: Math.round(r.left + r.width * (0.3 + Math.random() * 0.4)),\n          y: Math.round(r.top + r.height * (0.35 + Math.random() * 0.3))\n        };\n      };\n      const lockupSelectors = [\n        \'[id^="ad-avatar-lockup-card"]\',\n        \'ytd-ad-avatar-lockup-card-renderer\',\n        \'ytd-ad-avatar-lockup-card-renderer a\',\n        \'ytm-ad-avatar-lockup-card-renderer\',\n        \'ytm-ad-avatar-lockup-card-renderer a\',\n        \'ytm-ad-avatar-lockup-card-renderer button\',\n        \'ytd-ad-avatar-lockup-card-renderer button\',\n        \'[id^="ad-avatar-lockup-card"] a\',\n        \'[id^="ad-avatar-lockup-card"] button\'\n      ];\n      for (const sel of lockupSelectors) {\n        const els = Array.from(document.querySelectorAll(sel)).filter(el => isVisible(el) && !isInsideChromeControls(el));\n        if (els.length > 0) {\n          const clickable = els[0].querySelector(\'a, button\') || els[0].closest(\'a, button\') || els[0];\n          const p = pointOf(clickable);\n          return JSON.stringify({ found: true, x: p.x, y: p.y, how: \'clicked_lockup_\' + sel });\n        }\n      }\n      const staticXpath = "//*[starts-with(@id, \'ad-avatar-lockup-card\')]";\n      try {\n        const xRes = document.evaluate(staticXpath, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;\n        if (xRes && isVisible(xRes) && !isInsideChromeControls(xRes)) {\n          const target = xRes.querySelector(\'a, button\') || xRes.closest(\'a, button\') || xRes;\n          const p = pointOf(target);\n          return JSON.stringify({ found: true, x: p.x, y: p.y, how: \'clicked_starts_with_lockup_xpath\' });\n        }\n      } catch (e) {}\n      const ctaSelectors = [\n        \'.ytp-ad-button-link\',\n        \'button.ytp-ad-visit-advertiser-button\',\n        \'.ytp-ad-visit-advertiser-button\',\n        \'.ytp-ad-action-interstitial-cta-button button\',\n        \'.ytp-ad-action-interstitial-cta-button\',\n        \'.ytp-ad-player-overlay-flyout-cta button\',\n        \'.ytp-ad-player-overlay-flyout-cta a\',\n        \'.ytp-flyout-cta\',\n        \'.ytp-ad-overlay-cta-button\',\n        \'.ytp-ad-player-overlay-instream-info a\',\n        \'a.ytp-title-link\',\n        \'button[aria-label="Visit advertiser"]\',\n        \'.ytp-ad-player-overlay-layout a\',\n        \'.ytp-ad-player-overlay-layout button\',\n        \'a[href*="googleadservices.com"]\'\n      ];\n      for (const sel of ctaSelectors) {\n        const els = Array.from(document.querySelectorAll(sel)).filter(el => isVisible(el) && !isInsideChromeControls(el));\n        if (els.length > 0) {\n          const p = pointOf(els[0]);\n          return JSON.stringify({ found: true, x: p.x, y: p.y, how: \'clicked_selector_\' + sel });\n        }\n      }\n      return JSON.stringify({ found: false });\n    })()\n  `);\n    let __sp = null;\n    try { __sp = __spRaw ? JSON.parse(__spRaw) : null; } catch (e) {}\n    if (__sp && __sp.found) {\n      humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, __sp.x, __sp.y);\n      pause(300, 800);\n      b.click(__sp.x, __sp.y);\n      clickResult = __sp.how;\n    }\n  }\n\n  uiv.log(`Hasil klik sponsor iklan: ${clickResult}`, \'blue\');'
_CLICK_V9_OLD_SKIPFN = "const tryClickSkipAd = () => {\n  const currentAd = getAdStatus();\n  if (currentAd.skipBtnCoord) {\n    uiv.log(`Tombol Lewati Iklan terdeteksi! Mengklik pada (${currentAd.skipBtnCoord.x}, ${currentAd.skipBtnCoord.y})...`, 'green');\n    humanMouseMove(randomInt(200, 500), randomInt(200, 400), currentAd.skipBtnCoord.x, currentAd.skipBtnCoord.y);\n    pause(200, 400);\n    b.click(currentAd.skipBtnCoord.x, currentAd.skipBtnCoord.y);\n    pause(1000, 1500);\n    return true;\n  }\n  return false;\n};"
_CLICK_V9_NEW_SKIPFN = "const tryClickSkipAd = () => {\n  const currentAd = getAdStatus();\n  if (currentAd.skipBtnCoord) {\n    // V3 runtime v9: reaksi manusia sebelum skip — 75% jeda reaksi\n    // 0,4-1,6 dtk, 25% menonton iklan sedikit lebih lama (3-8 dtk);\n    // gerak dari posisi kursor terakhir, titik klik diacak ±6px.\n    if (Math.random() < 0.25) pause(3000, 8000);\n    else pause(400, 1600);\n    const __sx = currentAd.skipBtnCoord.x + randomInt(-6, 6);\n    const __sy = currentAd.skipBtnCoord.y + randomInt(-4, 4);\n    uiv.log(`Tombol Lewati Iklan terdeteksi! Mengklik pada (${__sx}, ${__sy})...`, 'green');\n    humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, __sx, __sy);\n    pause(200, 400);\n    b.click(__sx, __sy);\n    pause(1000, 1500);\n    return true;\n  }\n  return false;\n};"
_CLICK_V9_OLD_SKIPLOOP = "  const skipDeadline = Date.now() + 30000;\n  let hasSkipped = false;\n\n  while (Date.now() < skipDeadline) {\n    if (tryClickSkipAd()) {\n      hasSkipped = true;\n      uiv.log('Tombol SkipAds berhasil diklik!', 'green');\n      break;\n    }\n    const currentStatus = getAdStatus();\n    if (!currentStatus.isAd) {\n      hasSkipped = true;\n      uiv.log('Iklan telah selesai diputar.', 'green');\n      break;\n    }\n    uiv.sleep(1000);\n  }"
_CLICK_V9_NEW_SKIPLOOP = "  // V3 runtime v9: tunggu iklan sampai benar-benar selesai —\n  // iklan unskippable panjang & pod 2 iklan ditangani (batas 150\n  // dtk; dulu 30 dtk lalu menyerah walau iklan masih jalan).\n  const skipDeadline = Date.now() + 150000;\n  let hasSkipped = false;\n  let __skipTick = 0;\n\n  while (Date.now() < skipDeadline) {\n    const currentStatus = getAdStatus();\n    if (!currentStatus.isAd) {\n      hasSkipped = true;\n      uiv.log('Iklan telah selesai diputar.', 'green');\n      break;\n    }\n    if (currentStatus.skipBtnCoord && tryClickSkipAd()) {\n      hasSkipped = true;\n      uiv.log('Tombol SkipAds berhasil diklik!', 'green');\n      pause(1200, 2000);\n      const __afterSkip = getAdStatus();\n      if (!__afterSkip.isAd) break;\n      uiv.log('Masih ada iklan berikutnya (pod) — lanjut menunggu...', 'blue');\n      continue;\n    }\n    __skipTick++;\n    if (__skipTick % 14 === 0) {\n      humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, randomInt(300, 700), randomInt(220, 460));\n    }\n    uiv.sleep(700);\n  }"
_CLICK_V9_OLD_EXPLORE = "const exploreAdvertiserSite = () => {\n  const staySeconds = randomInt(65, 180);\n  uiv.log(`Memulai interaksi di website pengiklan selama ${staySeconds} detik (~${(staySeconds / 60).toFixed(1)} menit)...`, 'green');\n\n  const startTime = Date.now();\n  const deadline = startTime + (staySeconds * 1000);\n  let round = 1;\n\n  while (Date.now() < deadline) {\n    const elapsed = Math.round((Date.now() - startTime) / 1000);\n    const remaining = Math.max(0, staySeconds - elapsed);\n\n    if (round % 4 === 1 || round === 1) {\n      uiv.log(`Aktivitas situs pengiklan: berjalan ${elapsed}s / total ${staySeconds}s (sisa ${remaining}s)...`, 'blue');\n    }\n\n    const actionRoll = Math.random();\n    if (actionRoll < 0.45) {\n      // Scroll ke bawah secara bertahap\n      const scrollAmt = randomInt(250, 600);\n      (() => { const __nx = randomInt(250, 750), __ny = randomInt(250, 500); humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, __nx, __ny); })(); // V3 runtime (Ron 2026-12-04): kursor tanpa teleport — gerak dari posisi terakhir, bukan lompat.\n      humanSmoothScroll(scrollAmt);\n    } else if (actionRoll < 0.70) {\n      // Scroll sedikit ke atas\n      const scrollUpAmt = -randomInt(180, 400);\n      (() => { const __nx = randomInt(250, 750), __ny = randomInt(250, 500); humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, __nx, __ny); })(); // V3 runtime (Ron 2026-12-04): kursor tanpa teleport — gerak dari posisi terakhir, bukan lompat.\n      humanSmoothScroll(scrollUpAmt);\n    } else if (actionRoll < 0.88) {\n      // Gerakan kursor santai melihat konten\n      const fromX = randomInt(200, 600);\n      const fromY = randomInt(200, 500);\n      const toX = randomInt(200, 800);\n      const toY = randomInt(180, 550);\n      humanMouseMove(fromX, fromY, toX, toY);\n    } else {\n      // Jeda membaca artikel / produk pengiklan\n      pause(2000, 4500);\n    }\n\n    round++;\n    pause(1500, 3500);\n  }\n\n  uiv.log(`Selesai mengunjungi website pengiklan selama ${Math.round((Date.now() - startTime) / 1000)}s.`, 'green');\n};"
_CLICK_V9_NEW_EXPLORE = 'const exploreAdvertiserSite = () => {\n  // V3 runtime v9: jelajah pengiklan lebih dalam & bervariasi —\n  // lama tinggal menyebar (70% 40-120 dtk, 30% 120-240 dtk),\n  // maks 2 klik tautan internal aman (halaman kedua/ketiga),\n  // berhenti di depan form: tautan checkout/login/deposit/\n  // download/install tidak pernah diklik.\n  const staySeconds = Math.random() < 0.7 ? randomInt(40, 120) : randomInt(120, 240);\n  uiv.log(`Memulai interaksi di website pengiklan selama ${staySeconds} detik (~${(staySeconds / 60).toFixed(1)} menit)...`, \'green\');\n\n  const startTime = Date.now();\n  const deadline = startTime + (staySeconds * 1000);\n  let round = 1;\n  let pageClicks = 0;\n\n  const dwellRead = (minMs, maxMs) => {\n    const until = Date.now() + randomInt(minMs, maxMs);\n    while (Date.now() < until && Date.now() < deadline) {\n      const r = Math.random();\n      if (r < 0.5) {\n        humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, randomInt(250, 750), randomInt(200, 500));\n        humanSmoothScroll(randomInt(200, 500));\n      } else if (r < 0.75) {\n        humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, randomInt(200, 800), randomInt(180, 550));\n      } else {\n        pause(2000, 4500);\n      }\n      pause(1200, 2800);\n    }\n  };\n\n  while (Date.now() < deadline) {\n    const elapsed = Math.round((Date.now() - startTime) / 1000);\n    const remaining = Math.max(0, staySeconds - elapsed);\n\n    if (round % 4 === 1 || round === 1) {\n      uiv.log(`Aktivitas situs pengiklan: berjalan ${elapsed}s / total ${staySeconds}s (sisa ${remaining}s)...`, \'blue\');\n    }\n\n    const actionRoll = Math.random();\n    if (actionRoll < 0.18 && pageClicks < 2 && remaining > 25) {\n      const __linkRaw = uiv.evaluate(`\n        (() => {\n          const bad = /(checkout|cart|login|signin|sign-in|signup|sign-up|register|deposit|download|install|buy|order|payment|subscribe|account|password|mailto:|tel:|javascript:)/i;\n          const links = Array.from(document.querySelectorAll(\'a[href]\')).filter(a => {\n            try {\n              const u = new URL(a.href);\n              if (u.origin !== location.origin) return false;\n              if (bad.test(u.pathname + u.search)) return false;\n              if (a.closest(\'form\')) return false;\n              const r = a.getBoundingClientRect();\n              if (r.width < 8 || r.height < 8 || r.bottom < 0 || r.top > window.innerHeight) return false;\n              const txt = (a.textContent || \'\').trim();\n              return txt.length >= 3;\n            } catch (e) { return false; }\n          });\n          if (!links.length) return JSON.stringify({ found: false });\n          const a = links[Math.floor(Math.random() * links.length)];\n          const r = a.getBoundingClientRect();\n          return JSON.stringify({ found: true, x: Math.round(r.left + r.width * (0.3 + Math.random() * 0.4)), y: Math.round(r.top + r.height * (0.35 + Math.random() * 0.3)), text: (a.textContent || \'\').trim().slice(0, 60) });\n        })()\n      `);\n      let __lk = null;\n      try { __lk = __linkRaw ? JSON.parse(__linkRaw) : null; } catch (e) {}\n      if (__lk && __lk.found) {\n        humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, __lk.x, __lk.y);\n        pause(300, 700);\n        b.click(__lk.x, __lk.y);\n        pageClicks++;\n        uiv.log(`Membuka halaman pengiklan berikutnya: "${__lk.text}" (klik halaman ${pageClicks}/2)`, \'blue\');\n        pause(2000, 3500);\n        dwellRead(8000, 25000);\n        if (Math.random() < 0.5 && Date.now() < deadline) {\n          uiv.evaluate(`history.back()`);\n          uiv.log(\'Kembali ke halaman pengiklan sebelumnya.\', \'blue\');\n          pause(1500, 3000);\n        }\n      } else {\n        pause(1500, 3000);\n      }\n    } else if (actionRoll < 0.55) {\n      (() => { const __nx = randomInt(250, 750), __ny = randomInt(250, 500); humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, __nx, __ny); })(); // V3 runtime (Ron 2026-12-04): kursor tanpa teleport — gerak dari posisi terakhir, bukan lompat.\n      humanSmoothScroll(randomInt(250, 600));\n    } else if (actionRoll < 0.75) {\n      (() => { const __nx = randomInt(250, 750), __ny = randomInt(250, 500); humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, __nx, __ny); })(); // V3 runtime (Ron 2026-12-04): kursor tanpa teleport — gerak dari posisi terakhir, bukan lompat.\n      humanSmoothScroll(-randomInt(180, 400));\n    } else if (actionRoll < 0.9) {\n      humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, randomInt(200, 800), randomInt(180, 550));\n    } else {\n      pause(2000, 4500);\n    }\n\n    round++;\n    pause(1500, 3500);\n  }\n\n  if (Math.random() < 0.3) {\n    humanSmoothScroll(-randomInt(400, 900));\n    pause(800, 1600);\n  }\n\n  uiv.log(`Selesai mengunjungi website pengiklan selama ${Math.round((Date.now() - startTime) / 1000)}s (${pageClicks} halaman tambahan dibuka).`, \'green\');\n};'
_CLICK_V9_OLD_CARDCARD = 'uiv.evaluate(`\n  const a = document.querySelector(\'a[href*="${targetVideoId}"]\');\n  if (a) {\n    const clickTarget = a.querySelector(\'#video-title\') || a;\n    clickTarget.focus();\n  }\n`);\n\nhumanMouseMove(curMouseX, curMouseY, matchedVideo.x, matchedVideo.y);\npause(300, 600);\nb.click(matchedVideo.x, matchedVideo.y);'
_CLICK_V9_NEW_CARDCARD = '// V3 runtime v9: klik kartu target dengan titik acak di dalam\n// kartu (60% thumbnail, 40% judul) + hover membaca judul dulu;\n// focus() JS sintetis dibuang.\nconst __cardPtRaw = uiv.evaluate(`\n  (() => {\n    const a = document.querySelector(\'a[href*="${targetVideoId}"]\');\n    if (!a) return JSON.stringify({ found: false });\n    const card = a.closest(\'ytd-video-renderer, ytd-rich-item-renderer, yt-lockup-view-model, ytd-compact-video-renderer\') || a;\n    const thumb = card.querySelector(\'a#thumbnail, ytd-thumbnail, .ytLockupViewModelContentImage, img\');\n    const title = card.querySelector(\'#video-title\') || a;\n    const pick = (el) => {\n      if (!el) return null;\n      const r = el.getBoundingClientRect();\n      if (r.width < 5 || r.height < 5) return null;\n      return { x: Math.round(r.left + r.width * (0.25 + Math.random() * 0.5)), y: Math.round(r.top + r.height * (0.3 + Math.random() * 0.4)) };\n    };\n    const tp = pick(thumb);\n    const jp = pick(title);\n    const useThumb = tp && (Math.random() < 0.6 || !jp);\n    const p = useThumb ? tp : (jp || tp);\n    if (!p) return JSON.stringify({ found: false });\n    return JSON.stringify({ found: true, x: p.x, y: p.y, via: useThumb ? \'thumbnail\' : \'judul\' });\n  })()\n`);\nlet __cardPt = null;\ntry { __cardPt = __cardPtRaw ? JSON.parse(__cardPtRaw) : null; } catch (e) {}\nconst __clickX = (__cardPt && __cardPt.found) ? __cardPt.x : matchedVideo.x;\nconst __clickY = (__cardPt && __cardPt.found) ? __cardPt.y : matchedVideo.y;\nuiv.log(`Klik kartu target via ${__cardPt && __cardPt.found ? __cardPt.via : \'koordinat kartu\'} pada (${__clickX}, ${__clickY})`, \'blue\');\n\nhumanMouseMove(curMouseX, curMouseY, __clickX, __clickY);\npause(300, 900);\nb.click(__clickX, __clickY);'
_CLICK_V9_OLD_TYPING = "  for (let i = 0; i < chars.length; i++) {\n    const c = chars[i];\n    if (c === ' ') {\n      b.type('${KEY_SPACE}');\n    } else {\n      b.type(c);\n    }\n    uiv.sleep(Math.max(20, delayPerChar + randomInt(-10, 15)));\n  }"
_CLICK_V9_NEW_TYPING = "  let __typoCount = 0;\n  for (let i = 0; i < chars.length; i++) {\n    const c = chars[i];\n    // V3 runtime v9: typo sesekali (8%, maks 2) lalu backspace —\n    // pola ketik manusia, diperbaiki sebelum Enter.\n    if (c !== ' ' && __typoCount < 2 && Math.random() < 0.08) {\n      b.type('abcdefghijklmnopqrstuvwxyz'[Math.floor(Math.random() * 26)]);\n      uiv.sleep(randomInt(120, 320));\n      b.type('${KEY_BACKSPACE}');\n      __typoCount++;\n      uiv.sleep(randomInt(80, 200));\n    }\n    if (c === ' ') {\n      b.type('${KEY_SPACE}');\n    } else {\n      b.type(c);\n    }\n    uiv.sleep(Math.max(20, delayPerChar + randomInt(-10, 15)));\n  }"
_CLICK_V9_OLD_SUGGEST = "  pause(400, 700);\n  b.type('${KEY_ENTER}', { nav: true });"
_CLICK_V9_NEW_SUGGEST = '  pause(400, 700);\n  // V3 runtime v9: 30% klik saran pencarian (autocomplete) yang\n  // cocok dengan query, seperti manusia; sisanya Enter.\n  let __saranDiklik = false;\n  if (Math.random() < 0.3) {\n    const __saranRaw = uiv.evaluate(`\n      (() => {\n        const items = Array.from(document.querySelectorAll(\'.sbsb_a, .ytSearchboxComponentSuggestionsContainer [role="option"], [role="listbox"] [role="option"]\'));\n        const q = ${JSON.stringify(searchQuery)}.toLowerCase();\n        for (const it of items) {\n          const txt = (it.textContent || \'\').trim().toLowerCase();\n          if (!txt) continue;\n          if (txt.startsWith(q.slice(0, Math.min(12, q.length))) || q.startsWith(txt.slice(0, 12))) {\n            const r = it.getBoundingClientRect();\n            if (r.width > 5 && r.height > 5) {\n              return JSON.stringify({ found: true, x: Math.round(r.left + r.width * (0.2 + Math.random() * 0.5)), y: Math.round(r.top + r.height / 2), text: txt.slice(0, 60) });\n            }\n          }\n        }\n        return JSON.stringify({ found: false });\n      })()\n    `);\n    let __sr = null;\n    try { __sr = __saranRaw ? JSON.parse(__saranRaw) : null; } catch (e) {}\n    if (__sr && __sr.found) {\n      humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, __sr.x, __sr.y);\n      pause(200, 500);\n      b.click(__sr.x, __sr.y);\n      __saranDiklik = true;\n      uiv.log(`klik saran pencarian: "${__sr.text}"`, \'blue\');\n      pause(600, 1200);\n    }\n  }\n  if (!__saranDiklik) b.type(\'${KEY_ENTER}\', { nav: true });'
_CLICK_V9_OLD_TAHAP3 = 'if (!matchedVideo || !matchedVideo.found) {\n  throw new Error(`Video target "${metadata.title}" (ID: ${targetVideoId}) tidak ditemukan baik dengan judul saja maupun judul + penyanyi.`);\n}'
_CLICK_V9_NEW_TAHAP3 = 'if (!matchedVideo || !matchedVideo.found) {\n  // V3 runtime v9: Tahap 3 — manusia menyempitkan pencarian:\n  // cari nama artis/channel saja, lalu cari kartunya lagi,\n  // sebelum menyerah (dulu langsung throw membuang putaran).\n  if (metadata.author) {\n    uiv.log(`Tahap 3: mencari dengan nama artis saja ("${metadata.author}")...`, \'blue\');\n    performSearch(metadata.author);\n    for (let loop3 = 1; loop3 <= 12; loop3++) {\n      const check3 = findExactVideoCard();\n      if (check3.found) {\n        matchedVideo = check3;\n        uiv.log(`SUKSES! Ditemukan di Tahap 3: "${check3.title}" pada (${check3.x}, ${check3.y})`, \'green\');\n        break;\n      }\n      humanMouseMove(curMouseX, curMouseY, randomInt(250, 750), randomInt(200, 500));\n      humanSmoothScroll(randomInt(300, 550));\n      pause(900, 1600);\n    }\n  }\n}\n\nif (!matchedVideo || !matchedVideo.found) {\n  throw new Error(`Video target "${metadata.title}" (ID: ${targetVideoId}) tidak ditemukan baik dengan judul saja, judul + penyanyi, maupun nama artis saja.`);\n}'
_CLICK_V9_OLD_PICK = 'const randomTargetUrl = __V3_POOL[Math.floor(Math.random() * __V3_POOL.length)];'
_CLICK_V9_NEW_PICK = 'let randomTargetUrl = __V3_POOL[Math.floor(Math.random() * __V3_POOL.length)]; // V3 runtime v9: let (retry target lain)'
_CLICK_V9_OLD_VID = 'const targetVideoId = extractVideoId(randomTargetUrl);'
_CLICK_V9_NEW_VID = 'let targetVideoId = extractVideoId(randomTargetUrl); // V3 runtime v9: let (retry target lain)'
_CLICK_V9_OLD_META = 'const metadata = rawMeta ? JSON.parse(rawMeta) : { title: null, author: null };'
_CLICK_V9_NEW_META = 'let metadata = rawMeta ? JSON.parse(rawMeta) : { title: null, author: null }; // V3 runtime v9: let (retry target lain)'
_CLICK_V9_OLD_METATHROW = "if (!metadata.title) throw new Error('Gagal mengekstrak judul video YouTube secara background.');"
_CLICK_V9_NEW_METATHROW = "if (!metadata.title) {\n  // V3 runtime v9: metadata gagal (video dihapus/privat) bukan\n  // akhir putaran — coba maks 2 target lain dari pool channel\n  // yang sama sebelum menyerah.\n  const __poolRetry = (typeof __V3_POOL !== 'undefined' && __V3_POOL && __V3_POOL.length) ? __V3_POOL : rawLinks;\n  const __triedIds = new Set([targetVideoId]);\n  for (let __retry = 0; __retry < 2 && !metadata.title; __retry++) {\n    const __cands = __poolRetry.filter(u => { const id = extractVideoId(u); return id && !__triedIds.has(id); });\n    if (!__cands.length) break;\n    const __newUrl = __cands[Math.floor(Math.random() * __cands.length)];\n    const __newId = extractVideoId(__newUrl);\n    __triedIds.add(__newId);\n    uiv.log(`Metadata target gagal — mencoba target lain: ${__newUrl} (ID: ${__newId})`, 'orange');\n    const __metaCode = `\n      let result = { title: null, author: null };\n      try {\n        const xhr = new XMLHttpRequest();\n        xhr.open('GET', 'https://www.youtube.com/oembed?url=' + encodeURIComponent(${JSON.stringify(__newUrl)}) + '&format=json', false);\n        xhr.send(null);\n        if (xhr.status === 200) {\n          const data = JSON.parse(xhr.responseText);\n          if (data) {\n            if (data.title) result.title = data.title;\n            if (data.author_name) result.author = data.author_name.replace(/\\s*-\\s*Topic$/i, '').trim();\n          }\n        }\n      } catch (e) {}\n      return JSON.stringify(result);\n    `;\n    const __raw2 = uiv.evaluate(__metaCode);\n    const __meta2 = __raw2 ? JSON.parse(__raw2) : { title: null, author: null };\n    if (__meta2.title) {\n      randomTargetUrl = __newUrl;\n      targetVideoId = __newId;\n      metadata = __meta2;\n      uiv.log(`Target pengganti terpilih: ${randomTargetUrl} (ID: ${targetVideoId})`, 'green');\n    }\n  }\n}\nif (!metadata.title) throw new Error('Gagal mengekstrak judul video YouTube secara background (sudah mencoba target pengganti).');"
_CLICK_V9_OLD_POPUNDER = "  if (openedTab) {\n    uiv.log(`Tab pengiklan aktif (#${openedTab.index}: ${openedTab.title || openedTab.url})`, 'green');\n    uiv.tabs.select(openedTab.index);"
_CLICK_V9_NEW_POPUNDER = "  if (openedTab) {\n    uiv.log(`Tab pengiklan aktif (#${openedTab.index}: ${openedTab.title || openedTab.url})`, 'green');\n    // V3 runtime v9: bersihkan popunder — tab BARU lain selain\n    // tab pengiklan ditutup (tab lama, termasuk tab Script 4,\n    // tidak disentuh karena indeksnya ada di preClickTabIds).\n    try {\n      const __extras = afterClickTabs.filter(t => !preClickTabIds.has(t.index) && t.index !== openedTab.index);\n      for (const __ex of __extras.slice(0, 3)) {\n        uiv.log(`Menutup tab popunder (#${__ex.index}: ${__ex.url || ''})`, 'blue');\n        uiv.tabs.select(__ex.index);\n        pause(300, 600);\n        uiv.tabs.close();\n        pause(400, 700);\n      }\n    } catch (e) {}\n    uiv.tabs.select(openedTab.index);"
_CLICK_V9_OLD_TABPOLL = "  // LANGKAH 2: Tab berpindah ke pengiklan dan menjelajah selama 1 - 3 menit\n  uiv.log('2. Tab berpindah ke website pengiklan secara otomatis...', 'blue');\n  pause(2500, 3500);\n\n  // Periksa apakah tab pengiklan baru terbuka\n  const afterClickTabs = uiv.tabs.list();\n  // V3 runtime v8: tab pengiklan dari tab baru http (v8) — hanya\n  // tab yang BENAR-BENAR baru sesudah klik sponsor dan ber-URL\n  // http(s) bukan youtube; tanpa tab seperti itu klik sponsor\n  // dianggap tidak membuka tab (jangan memilih tab lain).\n  const openedTab = afterClickTabs.find(t => !preClickTabIds.has(t.index)\n    && /^https?:[/][/]/.test(t.url || '')\n    && !t.url.includes('youtube.com')\n    && !t.url.includes('127.0.0.1') && !t.url.includes('localhost'));"
_CLICK_V9_NEW_TABPOLL = "  // LANGKAH 2: Tab berpindah ke pengiklan dan menjelajah selama 1 - 3 menit\n  uiv.log('2. Tab berpindah ke website pengiklan secara otomatis...', 'blue');\n  pause(2500, 3500);\n\n  // V3 runtime v9: tab pengiklan bisa telat muncul (rantai\n  // redirect iklan lewat proxy lambat) — poll maks ~12 dtk\n  // sebelum menyerah (dulu sekali cek sesudah 2,5-3,5 dtk,\n  // tab yang telat = jelajah pengiklan hilang diam-diam).\n  let afterClickTabs = uiv.tabs.list();\n  let openedTab = null;\n  for (let __tabTry = 0; __tabTry < 7 && !openedTab; __tabTry++) {\n    if (__tabTry > 0) {\n      pause(1200, 1800);\n      afterClickTabs = uiv.tabs.list();\n    }\n    openedTab = afterClickTabs.find(t => !preClickTabIds.has(t.index)\n      && /^https?:[/][/]/.test(t.url || '')\n      && !t.url.includes('youtube.com')\n      && !t.url.includes('127.0.0.1') && !t.url.includes('localhost'));\n    if (openedTab && __tabTry > 0) {\n      uiv.log(`Tab pengiklan muncul sesudah menunggu (cek ke-${__tabTry + 1}).`, 'blue');\n    }\n  }\n  if (!openedTab) {\n    uiv.log('Tab pengiklan tidak terbuka sesudah klik sponsor (sudah ditunggu ~12 dtk) — lanjut tanpa jelajah pengiklan.', 'orange');\n  }"
_CLICK_V9_OLD_ESCALATE = "  if (status.currentTime === _pbLastT && !status.ended) { _pbStallTicks++; } else { _pbStallTicks = 0; }\n  _pbLastT = status.currentTime;\n  if (status.paused) {\n    resumePlaybackReal(false);\n    _pbStallTicks = 0;\n  } else if (_pbStallTicks >= 2) {\n    uiv.log(`Posisi video utama macet di ${status.currentTime}s (paused=false) — nudge pause-play asli...`, 'orange');\n    resumePlaybackReal(true);\n    _pbStallTicks = 0;\n  }"
_CLICK_V9_NEW_ESCALATE = "  var __v9Stall = (typeof __v9Stall !== 'undefined' && __v9Stall) ? __v9Stall : { total: 0, reloaded: false };\n  if (status.currentTime === _pbLastT && !status.ended) { _pbStallTicks++; __v9Stall.total++; } else { _pbStallTicks = 0; __v9Stall.total = 0; }\n  _pbLastT = status.currentTime;\n  if (__v9Stall.total >= 6 && !__v9Stall.reloaded) {\n    // V3 runtime v9: eskalasi macet — nudge resume v5 gagal\n    // berulang, muat ulang halaman watch sekali (lelang iklan\n    // baru tidak dikejar di sini; ini murni pemulihan putar).\n    __v9Stall.reloaded = true;\n    __v9Stall.total = 0;\n    _pbStallTicks = 0;\n    uiv.log(`Posisi video utama tetap macet di ${status.currentTime}s sesudah nudge — memuat ulang halaman video sekali...`, 'orange');\n    uiv.goto('https://www.youtube.com/watch?v=' + targetVideoId);\n    pause(2500, 4000);\n    resumePlaybackReal(false);\n  } else if (status.paused) {\n    resumePlaybackReal(false);\n    _pbStallTicks = 0;\n  } else if (_pbStallTicks >= 2) {\n    uiv.log(`Posisi video utama macet di ${status.currentTime}s (paused=false) — nudge pause-play asli...`, 'orange');\n    resumePlaybackReal(true);\n    _pbStallTicks = 0;\n  }"


def apply_click_v9_fix(script: str) -> str:
    """3.click v9: perbaikan Ron 2026-12-10 (runtime).

    Semua-atau-tidak: bila marker sudah ada atau satu jangkar
    saja tidak unik, naskah dikembalikan utuh."""
    if CLICK_V9_MARKER in script:
        return script
    pairs = (
        (_CLICK_V9_OLD_SPONSOR, _CLICK_V9_NEW_SPONSOR),
        (_CLICK_V9_OLD_SKIPFN, _CLICK_V9_NEW_SKIPFN),
        (_CLICK_V9_OLD_SKIPLOOP, _CLICK_V9_NEW_SKIPLOOP),
        (_CLICK_V9_OLD_EXPLORE, _CLICK_V9_NEW_EXPLORE),
        (_CLICK_V9_OLD_CARDCARD, _CLICK_V9_NEW_CARDCARD),
        (_CLICK_V9_OLD_TYPING, _CLICK_V9_NEW_TYPING),
        (_CLICK_V9_OLD_SUGGEST, _CLICK_V9_NEW_SUGGEST),
        (_CLICK_V9_OLD_TAHAP3, _CLICK_V9_NEW_TAHAP3),
        (_CLICK_V9_OLD_PICK, _CLICK_V9_NEW_PICK),
        (_CLICK_V9_OLD_VID, _CLICK_V9_NEW_VID),
        (_CLICK_V9_OLD_META, _CLICK_V9_NEW_META),
        (_CLICK_V9_OLD_METATHROW, _CLICK_V9_NEW_METATHROW),
        (_CLICK_V9_OLD_POPUNDER, _CLICK_V9_NEW_POPUNDER),
        (_CLICK_V9_OLD_TABPOLL, _CLICK_V9_NEW_TABPOLL),
        (_CLICK_V9_OLD_ESCALATE, _CLICK_V9_NEW_ESCALATE),
    )
    for old, _new in pairs:
        if script.count(old) != 1:
            return script
    out = script
    for old, new in pairs:
        out = out.replace(old, new, 1)
    return out


# ---------------------------------------------------------------------------
# Iklan macet v10 (bug tes PC Ron 10 Des 2026 malam)
# Bukti: uji-pc-ron/RINGKASAN-UJI-PC-RON.md — video 2 di 2.yt
# macet 17 menit: iklan pod 3:01 ter-pause di 0:02, loop tonton
# mengulang "Iklan sedang tayang, belum bisa dilewati" tanpa
# pemulihan; 3.click tidak tercapai. Akar masalah: deteksi
# macet di loop tonton 2.yt v9 hanya berjalan saat !ad —
# selama iklan tampil posisi iklan tidak dipantau sama sekali,
# dan checkAndHandleAds hanya menunggu skip/selesai. Iklan yang
# ter-pause (autoplay ditolak sesudah navigasi klik kartu /
# tab tidak fokus) tidak pernah di-resume.
# Perbaikan (runtime, pusaka tidak diubah): pantau posisi
# iklan di loop tonton 2.yt — tidak maju >=75 dtk saat iklan
# tampil -> pemulihan bertingkat: (1) klik tombol play asli
# YouTube (.ytp-large-play-button / .ytp-play-button; tombol
# k bila tombol tidak ditemukan) — klik tengah player
# DILARANG saat iklan karena membuka situs pengiklan;
# (2) muat ulang halaman sekali; (3) akhiri video secara
# eksplisit, lanjut video berikutnya. Iklan tampil terus
# >420 dtk juga diakhiri (pod patologis). Jalur yang sama di
# loop tunggu skip 3.click v9: posisi iklan macet >=40 dtk ->
# klik tombol play asli (maks 2x) di dalam batas 150 dtk yang
# sudah ada. Semua kejadian dicatat terstruktur
# "IKLAN-MACET-RESUME ...". Semua-atau-tidak per makro: satu
# jangkar tidak unik -> naskah utuh dikembalikan.
AD_STALL_MARKER = "IKLAN-MACET-RESUME"
_AD_STALL_YT_OLD_VARS = (
    "  let __maxT = 0, __lastT = -1, __stallTicks = 0, "
    "__stallFix = 0, __lastLog = 0;")
_AD_STALL_YT_NEW_VARS = (
    "  let __maxT = 0, __lastT = -1, __stallTicks = 0, "
    "__stallFix = 0, __lastLog = 0;\n"
    "  // V3 runtime v10: pemantauan posisi iklan (bug tes PC\n"
    "  // Ron 10 Des 2026: iklan pod ter-pause 0:02 selama 17\n"
    "  // menit, tidak pernah di-resume).\n"
    "  let __adSince = 0, __adLastT = -1, __adStallSince = 0, "
    "__adFix = 0, __adLastLog = 0;")
_AD_STALL_YT_OLD_MAXT = (
    "    if (!__st.ad && __st.t > __maxT) __maxT = __st.t;")
_AD_STALL_YT_NEW_MAXT = """    if (!__st.ad && __st.t > __maxT) __maxT = __st.t;
    // V3 runtime v10: pantau posisi iklan selama iklan tampil.
    // Posisi tidak maju >=75 dtk -> pemulihan bertingkat:
    // (1) klik tombol play asli YouTube (tombol k bila tombol
    // tidak ditemukan) — klik tengah player DILARANG saat
    // iklan karena membuka situs pengiklan; tombol play
    // YouTube hanya me-resume putar. (2) muat ulang halaman
    // sekali. (3) akhiri video, lanjut video berikutnya.
    // Pod: posisi mundur >1 dtk = iklan berikutnya mulai,
    // dihitung sebagai kemajuan (bukan macet).
    if (__st.ad) {
      const __nowAd = Date.now();
      if (__adSince === 0) { __adSince = __nowAd; __adLastT = __st.t; __adStallSince = __nowAd; }
      if (__st.t > __adLastT + 0.3 || __st.t < __adLastT - 1) { __adLastT = __st.t; __adStallSince = __nowAd; }
      if (__nowAd - __adLastLog >= 30000) { __adLastLog = __nowAd; uiv.log('IKLAN-PANTAU t=' + __st.t.toFixed(1) + 's paused=' + __st.paused + ' macet=' + Math.round((__nowAd - __adStallSince) / 1000) + 's tampil=' + Math.round((__nowAd - __adSince) / 1000) + 's', 'blue'); }
      if (__nowAd - __adSince >= 420000) {
        uiv.log('IKLAN-MACET-RESUME tingkat=3 metode=batas-iklan-420dtk posisi=' + __st.t.toFixed(1) + 's — iklan tampil terus terlalu lama, akhiri video.', 'orange');
        break;
      }
      if (__nowAd - __adStallSince >= 75000) {
        __adFix++;
        if (__adFix === 1) {
          uiv.log('IKLAN-MACET-RESUME tingkat=1 posisi=' + __st.t.toFixed(1) + 's paused=' + __st.paused + ' — klik tombol play asli.', 'orange');
          try { if (!__klikTombolPlay()) { b.type('k'); uiv.log('IKLAN-MACET-RESUME tingkat=1 metode=tombol-k (tombol play tidak ditemukan).', 'orange'); } } catch (e) { uiv.log('IKLAN-MACET-RESUME tingkat=1 metode=gagal-input (klik/ketik melempar error; lanjut ke tingkat berikut bila tetap macet).', 'orange'); }
          pause(1500, 2500);
          __adStallSince = Date.now(); __adLastT = __st.t;
        } else if (__adFix === 2) {
          uiv.log('IKLAN-MACET-RESUME tingkat=2 posisi=' + __st.t.toFixed(1) + 's — muat ulang halaman sekali.', 'orange');
          try { uiv.evaluate('location.reload()'); } catch (e) {}
          pause(3000, 5000);
          for (let __rw = 0; __rw < 8; __rw++) { const __rs = __stateVideo(); if (__rs.ok) break; uiv.sleep(2000); }
          const __rs2 = __stateVideo();
          if (__rs2.ok && __rs2.paused) { try { if (!__klikTombolPlay()) b.type('k'); } catch (e) {} pause(1200, 2000); }
          __adStallSince = Date.now(); __adLastT = __st.t;
        } else {
          uiv.log('IKLAN-MACET-RESUME tingkat=3 posisi=' + __st.t.toFixed(1) + 's — iklan tetap macet sesudah resume+reload, akhiri video.', 'orange');
          break;
        }
      }
    } else { __adSince = 0; __adFix = 0; __adLastT = -1; __adStallSince = 0; }"""
_AD_STALL_CLICK_OLD_VARS = (
    "  let hasSkipped = false;\n  let __skipTick = 0;")
_AD_STALL_CLICK_NEW_VARS = (
    "  let hasSkipped = false;\n  let __skipTick = 0;\n"
    "  // V3 runtime v10: pemantauan posisi iklan di loop\n"
    "  // tunggu skip (bug tes PC Ron 10 Des 2026).\n"
    "  let __adStallT = -1, __adStallSince = Date.now(), "
    "__adResumeTry = 0;")
_AD_STALL_CLICK_OLD_TICK = (
    "    __skipTick++;\n    if (__skipTick % 14 === 0) {")
_AD_STALL_CLICK_NEW_TICK = """    // V3 runtime v10: iklan ter-pause di loop tunggu skip
    // tidak pernah di-resume — posisi macet >=40 dtk -> klik
    // tombol play asli YouTube (maks 2x; klik tengah player
    // dilarang saat iklan, membuka situs pengiklan).
    if (__skipTick % 7 === 0) {
      let __adPos = null;
      try { __adPos = JSON.parse(uiv.evaluate('(() => { const v=document.querySelector("video"); if(!v) return JSON.stringify({ok:false}); return JSON.stringify({ok:true,t:v.currentTime||0,paused:!!v.paused}); })()') || '{"ok":false}'); } catch (e) { __adPos = null; }
      if (__adPos && __adPos.ok) {
        if (__adPos.t > __adStallT + 0.3 || __adPos.t < __adStallT - 1) { __adStallT = __adPos.t; __adStallSince = Date.now(); }
        else if (Date.now() - __adStallSince >= 40000 && __adResumeTry < 2) {
          __adResumeTry++;
          uiv.log('IKLAN-MACET-RESUME (3.click) posisi=' + __adPos.t.toFixed(1) + 's paused=' + __adPos.paused + ' percobaan=' + __adResumeTry + ' — klik tombol play asli.', 'orange');
          let __pb = null;
          try { __pb = JSON.parse(uiv.evaluate('(() => { const sels=[".ytp-large-play-button",".ytp-play-button"]; for(const s of sels){const e=document.querySelector(s); if(e){const r=e.getBoundingClientRect(); if(r.width>0&&r.height>0) return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)});}} return ""; })()') || 'null'); } catch (e) { __pb = null; }
          if (__pb) { humanMouseMove(__V3_MOUSE_X, __V3_MOUSE_Y, __pb.x, __pb.y); pause(200, 450); b.click(__pb.x, __pb.y); }
          else { b.type('k'); }
          pause(1200, 2000);
          __adStallSince = Date.now(); __adStallT = __adPos.t;
        }
      }
    }
    __skipTick++;
    if (__skipTick % 14 === 0) {"""


def apply_ad_stall_fix(script: str) -> str:
    """Iklan macet v10: pemulihan iklan ter-pause (runtime).

    Semua-atau-tidak per makro: makro 2.yt memerlukan kedua
    jangkar yt unik; makro 3.click memerlukan kedua jangkar
    click unik; makro lain (jangkar tidak ada) tidak diubah.
    Bila marker sudah ada, naskah dikembalikan utuh."""
    if AD_STALL_MARKER in script:
        return script
    yt_pairs = ((_AD_STALL_YT_OLD_VARS, _AD_STALL_YT_NEW_VARS),
                (_AD_STALL_YT_OLD_MAXT, _AD_STALL_YT_NEW_MAXT))
    click_pairs = ((_AD_STALL_CLICK_OLD_VARS,
                    _AD_STALL_CLICK_NEW_VARS),
                   (_AD_STALL_CLICK_OLD_TICK,
                    _AD_STALL_CLICK_NEW_TICK))
    yt_hits = [script.count(old) for old, _ in yt_pairs]
    click_hits = [script.count(old) for old, _ in click_pairs]
    if all(h == 1 for h in yt_hits):
        out = script
        for old, new in yt_pairs:
            out = out.replace(old, new, 1)
        return out
    if all(h == 1 for h in click_hits):
        out = script
        for old, new in click_pairs:
            out = out.replace(old, new, 1)
        return out
    return script


# ---------------------------------------------------------------------------
# Penggabungan @include
# ---------------------------------------------------------------------------

def load_script(data_dir: Path, filename: str, depth: int = 0,
                volume=False, s4_h8=None) -> str:
    """Baca field Script dari file makro; perluas // @include secara rekursif.

    B11: ekspansi HANYA bila direktif ada di awal baris (setelah
    whitespace opsional) — baris yang strip-nya diawali
    "// @include". Direktif di dalam string literal JS (mis.
    `"// @include x"`) atau di tengah baris TIDAK diekspansi.
    Perilaku rekursif + batas depth 5 dipertahankan.

    `volume`: False (bawaan) -> Script 4 mode normal 1-3 link;
    True -> mode volume 10-15 kunjungan/sesi; int N -> sesi volume
    N kunjungan (dijepit 1..15). Diteruskan ke apply_refer_links
    DAN ke pemanggilan rekursif @include (penting: injeksi link
    terjadi di pemanggilan dalam untuk 4.refer.js.json).

    `s4_h8`: saklar H8 click-through chain dari UI (koreksi Ron
    7 Des 16:12) — False mematikan klik chain, True/None tarif
    bawaan. Diteruskan ke apply_refer_links + rekursi @include."""
    if depth > 5:
        raise RuntimeError("@include terlalu dalam")
    target = None
    for p in data_dir.iterdir():
        base = p.name.lower()
        if base in (filename.lower(), filename.lower() + ".json"):
            target = p
            break
    if target is None:
        raise RuntimeError(f"makro tidak ditemukan: {filename}")
    script = json.loads(target.read_text(encoding="utf-8"))["Script"]

    out_lines = []
    for line in script.splitlines(keepends=True):
        m = re.match(r"//\s*@include\s+(\S+)", line.lstrip())
        if m:
            included = load_script(data_dir, m.group(1).strip(),
                                   depth + 1, volume=volume,
                                   s4_h8=s4_h8)
            out_lines.append(
                f"\n// ===== @include {m.group(1).strip()} =====\n"
                f"{included}\n")
        else:
            out_lines.append(line)
    # Ron 2026-11-27: tonton video 50-80% durasi — transform runtime
    # (file macro di disk tidak diubah; no-op bila blok tidak ada).
    # Ron 2026-11-29: sempurnain peluang klik sponsor 3.click —
    # transform runtime yang sama (jendela cek 15 dtk + cek mid-roll
    # saat nonton; no-op per bagian bila jangkarnya tidak unik).
    # Ron 2026-11-29: mancing iklan — reload video bila slot kosong
    # (lelang iklan baru tiap load); no-op bila jangkar tidak unik.
    # Ron 2026-11-29: 2.yt acak 1-3 video + hilangkan tombol
    # pencarian suara; no-op bila jangkar tidak unik.
    # Ron 2026-11-29: 3.click rata antar channel — pilih channel
    # dulu (seragam), baru video acak di dalamnya; no-op bila peta
    # channel tidak ada atau jangkar tidak unik.
    # Ron 2026-12-03: 2.yt deteksi hasil pencarian tahan DOM baru
    # (durasi badge-shape) — selector durasi lama tidak lagi cocok
    # dengan varian DOM YouTube yang disajikan ke profil bot;
    # no-op bila jangkar tidak unik.
    # Ron 2026-12-04 (§19): gerak kursor v13-fix2b + tanpa
    # teleport (2.yt/3.click), perbaikan bug Tahap 2 3.click,
    # rotasi keyword niche (2.yt), pindai + lompat ke penanda
    # jeda iklan (3.click), jeda acak 1.agre; no-op bila jangkar
    # tidak unik (keyword: juga no-op bila CSV niche tidak ada).
    # Ron 2026-12-04 (§20): log Tahap 2-scroll 3.click, pindai
    # penanda iklan ditulis ulang di atas uiv.evaluate, hindari
    # channel yang baru dipakai (3.click).
    # Ron 2026-12-05 (§21 / Script 4, koreksi ke-3): suntik daftar link
    # + pool sumber referrer ke 4.refer (standalone); no-op untuk
    # 1.agre/2.yt/3.click (jangkar tidak ada) — lihat uiv_script4.py.
    # Ron 2026-12-10 (bug tes PC): pemulihan iklan ter-pause —
    # posisi iklan dipantau di loop tonton 2.yt + loop tunggu
    # skip 3.click (IKLAN-MACET-RESUME); no-op bila jangkar
    # v9 tidak unik.
    combined = apply_ad_stall_fix(apply_click_v9_fix(apply_click_tab_fix(apply_click_consent_fix(
        apply_agre_v9_fix(apply_agre_consent_fix(apply_yt_v10_fix(apply_yt_v9_fix(apply_mobile_yt_fix(
        apply_playback_resume_fix(
        apply_agre_jitter(
        apply_ad_marker_seek(
        apply_keyword_rotation(apply_click_stage2_fix(
            apply_click_no_teleport(apply_mouse_human_v2(
                apply_yt_search_fix(apply_click_channel_balance(
                    apply_yt_no_voice(
                        apply_yt_random_count(
                            apply_ad_lure(
                                apply_adclick_boost(
                                    apply_watch_fraction(
                                        "".join(out_lines))))))))))))))))))))))))
    # Ron 2026-12-05 (§22 / Script 4 mode volume): tanpa flag,
    # apply_refer_links memakai mode normal 1-3 link; dengan flag
    # --script4-volume, picking volume 10-15 + dwell berlapis +
    # klik-through (lihat uiv_script4.pick_links_volume). No-op
    # untuk 1.agre/2.yt/3.click (jangkar tidak ada).
    return uiv_script4.apply_refer_links(combined, volume=volume,
                                         h8=s4_h8)


# ---------------------------------------------------------------------------
# Watchdog proxy: matikan run bila exit IP berubah/mati
# ---------------------------------------------------------------------------

_CONSENT_STRONG = ("accept all", "allow all", "accept all cookies",
                    "accept cookies", "terima semua", "izinkan semua",
                    "alle akzeptieren", "tout accepter", "aceptar todo",
                    "accetta tutti")
_CONSENT_WEAK = ("accept", "i agree", "agree", "allow", "got it",
                 "setuju", "mengerti")
_CONSENT_BAD = ("reject", "decline", "manage", "setting", "customi",
                "preferen", "tolak", "pengaturan", "necessary only",
                "essential only", "more options", "show purposes",
                # v8 (isu 3): elemen lokasi/setting tidak pernah
                # diklik jalur consent.
                "location", "lokasi", "precise", "site settings",
                "permission", "izin lokasi", "preferences")
_CONSENT_SELECTORS = ("#onetrust-accept-btn-handler",
                      "#CybotCookiebotDialogBodyLevelButtonLevelOptin"
                      "AllowAll",
                      ".fc-button.fc-cta-consent")

_JS_CONSENT = r"""([strong, weak, bad]) => {
  const inConsent = (el) => {
    let n = el;
    for (let i = 0; i < 6 && n; i++) {
      let cls = '';
      try { cls = ((n.id || '') + ' ' +
        (typeof n.className === 'string' ? n.className : ''))
        .toLowerCase(); } catch (e) {}
      if (/cookie|consent|gdpr|onetrust|cookiebot|trustarc|cmp/
          .test(cls)) return true;
      n = n.parentElement;
    }
    return false;
  };
  const seen = new Set(); const els = [];
  const collect = (root) => {
    try {
      root.querySelectorAll(
        'button, a, [role="button"], input[type="button"], ' +
        'input[type="submit"]').forEach((el) => {
          if (!seen.has(el)) { seen.add(el); els.push(el); }
          if (el.shadowRoot) collect(el.shadowRoot);
        });
    } catch (e) {}
  };
  collect(document);
  const textOf = (el) => ((el.innerText || el.value ||
    el.getAttribute('aria-label') || '') + '')
    .trim().replace(/\s+/g, ' ');
  for (const pass of [0, 1]) {
    for (const el of els) {
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) continue;
      const t = textOf(el);
      if (!t || t.length > 40) continue;
      const low = t.toLowerCase();
      if (bad.some((b) => low.includes(b))) continue;
      // v8: label kuat pun hanya di wadah consent atau bila
      // teksnya menyebut cookie (bukan "allow" di mana pun).
      if (pass === 0 && strong.some((w) => low.includes(w))
          && (inConsent(el) || low.includes('cookie'))) {
        el.click(); return t;
      }
      if (pass === 1 && weak.includes(low) && inConsent(el)) {
        el.click(); return t;
      }
    }
  }
  return '';
}"""


def accept_all_cookies(page, log=None, deep=True) -> str:
    """Klik tombol TERIMA SEMUA COOKIE di halaman (termasuk iframe
    & shadow DOM & CMP populer seperti OneTrust/Cookiebot).
    Label kuat ('Accept all', 'Terima semua', ...) diklik di mana
    pun; label umum ('Accept', 'Setuju') hanya di dalam wadah
    consent agar tidak salah klik tombol lain. Tombol
    tolak/pengaturan tidak pernah diklik. Mengembalikan label yang
    diklik, '' bila tidak ada. Tidak pernah melempar.

    Tekanan protokol (perbaikan 12 browser): satu evaluate
    frame utama dulu (1 panggilan) — pindai locator per
    selector (count+is_visible tiap selector) hanya bila
    deep=True (URL baru berubah / pemanggil eksplisit).
    Pindai ulang berkala tanpa navigasi cukup evaluate."""
    def click_result(label: str) -> str:
        if label and log is not None:
            try:
                log(f"  [cookie] tombol '{label}' diklik — semua "
                    "cookie diterima")
            except Exception:
                pass
        return label or ""

    # Jalur murah dulu: satu evaluate di frame utama.
    try:
        got = page.evaluate(
            _JS_CONSENT,
            [list(_CONSENT_STRONG), list(_CONSENT_WEAK),
             list(_CONSENT_BAD)])
        if got:
            return click_result(str(got))
    except Exception:
        pass
    if not deep:
        return ""
    try:
        for sel in _CONSENT_SELECTORS:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible(timeout=400):
                    loc.click(timeout=1500)
                    return click_result(sel)
            except Exception:
                continue
    except Exception:
        pass
    targets = []
    try:
        targets = list(page.frames[1:])
    except Exception:
        pass
    for tgt in targets:
        try:
            got = tgt.evaluate(
                _JS_CONSENT,
                [list(_CONSENT_STRONG), list(_CONSENT_WEAK),
                 list(_CONSENT_BAD)])
            if got:
                return click_result(str(got))
        except Exception:
            continue
    return ""


def proxy_watchdog(driver: UivDriver, proxy_url: str, expected_ip: str):
    fails = 0
    while not driver.abort.is_set():
        time.sleep(15)
        # §20.6: detak heartbeat tiap siklus — guard bisa membedakan
        # "loop hidup tapi iterasi macet" (detak basi, stage run)
        # dari "loop mati" (proses hilang + detak basi). getattr
        # defensif: heartbeat tidak boleh mematikan watchdog bila
        # driver tidak punya last_progress (mis. driver palsu di
        # tes — thread watchdog mati diam-diam bila ini throw).
        _last = getattr(driver, "last_progress", None)
        _write_heartbeat(
            HEARTBEAT_FILE, stage="run",
            runner_pid=os.getpid(), exit_ip=expected_ip,
            last_progress_age_s=(
                round(time.time() - _last, 1)
                if _last else None))
        ip = watchdog_mod.fetch_exit_ip(proxy_url)
        if ip != expected_ip:
            fails += 1
            if fails >= PROXY_WATCHDOG_MAX_FAILS:  # 120 detik berturut-turut baru dianggap mati
                driver.abort_reason = (
                    f"proxy berubah/mati (exit sekarang: {ip}, "
                    f"seharusnya: {expected_ip})")
                driver.log(f"  [watchdog] {driver.abort_reason} — "
                           "run dihentikan.")
                driver.abort.set()
                return
        else:
            fails = 0


# --- Retry launch Camoufox (perbaikan tahap 8b, 11 Des 2026) ---
# Tahap 8b: launch_persistent_context timeout 180 dtk (proses
# Camoufox hidup tapi gBrowser tidak terisi) terjadi 3x dan
# membunuh sesi (rc=3). Launch gagal kini dicoba ulang di dalam
# runner: proses yatim profile dibunuh, lock basi dibersihkan,
# jeda acak, lalu launch lagi — sesi tidak mati karena satu
# timeout launch.
LAUNCH_MAX_ATTEMPTS = 3

# Perbaikan tahap 12-R3 (11 Des 2026 malam): antrean launch
# lintas proses + timeout launch lebih pendek. Bukti tahap 12:
# 11x timeout 180 dtk berpola KASKADE — stagger harness 2 mnt
# lebih pendek dari waktu launch di bawah beban (launch bersih
# median 89 dtk, jalur-timeout 272-308 dtk), jadi launch
# menumpuk 2-3 bersamaan dan saling memperlambat. Launch yang
# bersih saat <=4 browser hidup hanya 22-26 dtk. Perbaikan:
# maks 2 launch Camoufox bersamaan di seluruh slot (gerbang
# file lintas proses; harness mengeset UIV_LAUNCH_GATE_DIR),
# dan timeout launch_persistent_context 90 dtk (dari bawaan
# Playwright 180 dtk) — launch yang macet gagal lebih cepat,
# retry yang sudah ada mengambil alih dalam antrean yang
# lebih sepi. Tanpa env gerbang (run VM tunggal) perilaku
# lama utuh.
LAUNCH_TIMEOUT_MS = 90_000
# Perbaikan 12 browser: gerbang 3 bersamaan (dari 2) —
# gerbang 2 di R3 membuat antrean panjang (33x gerbang
# terpicu) sementara launch bersih hanya 22-26 dtk; 3
# bersamaan + stagger harness 4 mnt menjaga slot akhir
# tidak masuk serentak ke kontensi puncak.
LAUNCH_GATE_MAX_DEFAULT = 3
LAUNCH_GATE_STALE_S = 240     # token lebih tua dari ini boleh dicuri
LAUNCH_GATE_MAX_WAIT_S = 900  # sesudah ini jalan tanpa gerbang


class LaunchGate:
    """Semaphore lintas proses berbasis file token O_EXCL.

    Direktori gerbang memuat maks N token launch-<i>.lock;
    proses yang memegang token boleh launch. Token basi
    (umur > LAUNCH_GATE_STALE_S — pemegangnya mati di tengah
    launch) dicuri supaya antrean tidak macet selamanya.
    Fail-open: menunggu > LAUNCH_GATE_MAX_WAIT_S -> launch
    jalan tanpa token (dicatat), antrean tidak pernah
    mengunci sesi selamanya."""

    def __init__(self, gate_dir, max_concurrent, log=None,
                 stale_s=LAUNCH_GATE_STALE_S,
                 max_wait_s=LAUNCH_GATE_MAX_WAIT_S,
                 poll_s=1.5, sleep_fn=time.sleep, rng=None):
        self.gate_dir = Path(gate_dir)
        self.max_concurrent = max(1, int(max_concurrent))
        self.log = log
        self.stale_s = stale_s
        self.max_wait_s = max_wait_s
        self.poll_s = poll_s
        self.sleep_fn = sleep_fn
        self.rng = rng or random
        self._token = None

    def _try_acquire(self) -> bool:
        try:
            self.gate_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            return True  # direktori tak bisa dibuat: fail-open
        for i in range(self.max_concurrent):
            token = self.gate_dir / f"launch-{i}.lock"
            try:
                fd = os.open(token, os.O_CREAT | os.O_EXCL
                             | os.O_WRONLY)
            except FileExistsError:
                # Token basi (pemegang mati) boleh dicuri.
                try:
                    age = time.time() - token.stat().st_mtime
                except Exception:
                    age = 0
                if age > self.stale_s:
                    try:
                        token.unlink()
                    except Exception:
                        pass
                    try:
                        fd = os.open(token, os.O_CREAT | os.O_EXCL
                                     | os.O_WRONLY)
                    except Exception:
                        continue
                else:
                    continue
            except Exception:
                return True  # fail-open
            try:
                os.write(fd, f"{os.getpid()} {time.time():.0f}"
                         .encode())
            except Exception:
                pass
            os.close(fd)
            self._token = token
            return True
        return False

    def acquire(self) -> bool:
        """Tunggu giliran launch. True bila token diperoleh
        (atau fail-open); tidak pernah melempar."""
        started = time.time()
        waited = False
        while True:
            if self._try_acquire():
                if waited and self.log:
                    self.log(
                        "  [launch] giliran launch diperoleh "
                        f"sesudah {time.time() - started:.0f}s "
                        f"antre (maks {self.max_concurrent} "
                        "launch bersamaan).")
                return True
            if not waited:
                waited = True
                if self.log:
                    self.log(
                        "  [launch] antrean launch: menunggu "
                        f"giliran (maks {self.max_concurrent} "
                        "launch bersamaan di semua slot).")
            if time.time() - started >= self.max_wait_s:
                if self.log:
                    self.log(
                        "  [launch] antrean launch melewati "
                        f"{int(self.max_wait_s)}s — launch "
                        "jalan tanpa gerbang (fail-open).")
                return True
            self.sleep_fn(self.poll_s
                          + self.rng.uniform(0, 0.7))

    def release(self):
        if self._token is not None:
            try:
                self._token.unlink()
            except Exception:
                pass
            self._token = None


def _launch_gate_from_env(log=None):
    """Gerbang launch dari env harness; None bila tidak diset
    (run tunggal/VM — perilaku lama)."""
    gate_dir = os.environ.get("UIV_LAUNCH_GATE_DIR", "").strip()
    if not gate_dir:
        return None
    try:
        max_n = int(os.environ.get("UIV_LAUNCH_GATE_MAX",
                                   LAUNCH_GATE_MAX_DEFAULT))
    except Exception:
        max_n = LAUNCH_GATE_MAX_DEFAULT
    return LaunchGate(gate_dir, max_n, log=log)


def _kill_orphan_profile_processes(profile_dir, log=None) -> int:
    """Bunuh proses browser yatim yang memakai profile_dir
    (sisa launch timeout). Mengembalikan jumlah proses dibunuh.
    Tidak pernah melempar."""
    killed = 0
    target = str(profile_dir)
    try:
        import psutil  # type: ignore
        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                cmd = " ".join(proc.info.get("cmdline") or [])
                name = (proc.info.get("name") or "").lower()
                if target in cmd and ("firefox" in name
                                      or "camoufox" in name
                                      or "firefox" in cmd.lower()):
                    proc.kill()
                    killed += 1
            except Exception:
                continue
        if killed and log:
            log(f"  [launch] {killed} proses yatim profile "
                "dibunuh sebelum retry launch.")
        return killed
    except Exception:
        pass
    try:
        if sys.platform == "win32":
            ps = (
                "Get-CimInstance Win32_Process | Where-Object { "
                "$_.CommandLine -like '*" + target.replace("'", "''")
                + "*' -and ($_.Name -like '*firefox*' -or "
                "$_.Name -like '*camoufox*') } | ForEach-Object { "
                "Stop-Process -Id $_.ProcessId -Force "
                "-ErrorAction SilentlyContinue; $_.ProcessId }")
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True, text=True, timeout=30)
            killed = len([ln for ln in out.stdout.splitlines()
                          if ln.strip().isdigit()])
        else:
            for pid_dir in Path("/proc").glob("[0-9]*"):
                try:
                    cmd = (pid_dir / "cmdline").read_bytes() \
                        .replace(b"\x00", b" ").decode(
                            "utf-8", "ignore")
                except Exception:
                    continue
                if target in cmd and "firefox" in cmd.lower():
                    try:
                        os.kill(int(pid_dir.name), 9)
                        killed += 1
                    except Exception:
                        pass
    except Exception:
        pass
    if killed and log:
        log(f"  [launch] {killed} proses yatim profile "
            "dibunuh sebelum retry launch.")
    return killed


def _clear_stale_profile_locks(profile_dir) -> None:
    """Hapus lock profile Firefox yang basi sesudah proses
    yatim dibunuh (.parentlock / lock) agar launch berikut
    tidak ditolak 'profile in use'. Tidak pernah melempar."""
    try:
        base = Path(profile_dir)
        for name in (".parentlock", "lock"):
            p = base / name
            try:
                if p.is_symlink() or p.exists():
                    p.unlink()
            except Exception:
                pass
    except Exception:
        pass


def launch_camoufox_with_retry(cam_kwargs, profile_dir, log,
                               max_attempts=LAUNCH_MAX_ATTEMPTS,
                               sleep_fn=time.sleep,
                               camoufox_cls=None,
                               geo_fallback=None,
                               rng=None,
                               gate=None):
    """Launch Camoufox dengan retry (perbaikan tahap 8b) di
    dalam antrean launch lintas slot (tahap 12-R3).

    Kegagalan launch (timeout gBrowser dsb.) dicoba ulang maks
    max_attempts kali: manager parsial ditutup, proses yatim
    profile dibunuh, lock basi dibersihkan, jeda acak 5-12 dtk.
    Error geoip ditangani geo_fallback (callable tanpa argumen
    yang mengubah cam_kwargs di tempat) lalu launch dicoba lagi
    tanpa memakan jatah kegagalan. Bila gate diberikan (harness
    multi-slot), tiap percobaan launch memegang satu token
    antrean selama __enter__ berjalan — maks 2 launch bersamaan
    di semua slot; token dilepas di antara percobaan supaya
    slot lain jalan selama pembersihan proses yatim.
    Mengembalikan (mgr, context); melempar exception terakhir
    bila semua percobaan gagal.
    """
    if camoufox_cls is None:
        from camoufox.sync_api import Camoufox as camoufox_cls  # noqa
    rng = rng or random
    if gate is None:
        gate = _launch_gate_from_env(log)
    failures = 0
    geo_done = False
    last_exc = None
    while True:
        mgr = None
        if gate is not None:
            gate.acquire()
        try:
            mgr = camoufox_cls(**cam_kwargs)
            context = mgr.__enter__()
            if gate is not None:
                gate.release()
            if failures:
                log(f"  [launch] launch Camoufox berhasil pada "
                    f"percobaan ke-{failures + 1}.")
            return mgr, context
        except Exception as exc:
            if gate is not None:
                gate.release()
            last_exc = exc
            msg = str(exc).lower()
            if (not geo_done and geo_fallback is not None
                    and ("geoip" in msg or "invalidip" in msg
                         or "invalid ip" in msg)):
                geo_done = True
                try:
                    if mgr is not None:
                        mgr.__exit__(None, None, None)
                except Exception:
                    pass
                geo_fallback()
                continue
            failures += 1
            try:
                if mgr is not None:
                    mgr.__exit__(None, None, None)
            except Exception:
                pass
            if failures >= max_attempts:
                log(f"  [launch] launch Camoufox gagal "
                    f"{failures}x — menyerah: {exc}")
                raise last_exc
            log(f"  [launch] launch Camoufox gagal "
                f"(percobaan {failures}/{max_attempts}): {exc} "
                "— bersihkan proses yatim lalu coba lagi.")
            _kill_orphan_profile_processes(profile_dir, log)
            _clear_stale_profile_locks(profile_dir)
            # Retry launch di bawah beban: jeda lebih panjang
            # pada percobaan berikutnya supaya retry tidak
            # langsung menabrak kontensi yang sama.
            sleep_fn(rng.uniform(5, 12) if failures <= 1
                     else rng.uniform(20, 40))


def _keeper_pages(driver: UivDriver) -> list:
    """Tab hidup selain tab utama yang menjaga konteks tetap
    terbuka (tab Script 4, tab warming). Menutup tab terakhir
    di jendela Firefox menutup konteks persistent-nya — itulah
    akar 9x 'konteks mati' di tahap 8b-R2: eskalasi v2 menutup
    tab utama DAN tab Script 4, nol halaman tersisa."""
    keepers = []
    for attr in ("s4_page", "warm_tab"):
        pg = getattr(driver, attr, None)
        if pg is None or pg is driver.page:
            continue
        try:
            if pg.is_closed():
                continue
        except Exception:
            continue
        keepers.append(pg)
    return keepers


# Jeda antar tahap eskalasi (detik) — diperpanjang pada
# perbaikan tekanan 12 browser: jeda sesudah tahap 1 =
# ESCALATE_STAGE1_WAIT_S (90 dtk), sesudah tahap 2 =
# ESCALATE_STAGE2_WAIT_S (150 dtk) sebelum bunuh proses.
# R3 membuktikan 25 dtk terlalu pendek: panggilan protokol
# di bawah beban lepas sendiri 60-180 dtk, dan membunuh
# proses mengubah hang yang akan pulih jadi kematian sesi.
ESCALATE_STAGE_S = ESCALATE_STAGE1_WAIT_S


def _format_stuck_diag(diag: dict) -> str:
    status = ("masih berjalan" if diag.get("in_flight")
              else "sudah selesai")
    detail = f" {diag['detail']}" if diag.get("detail") else ""
    return (f"panggilan terakhir: tab={diag.get('tab', '-')} "
            f"op={diag.get('op', '-')}{detail} "
            f"umur={diag.get('age_s', 0):.0f}s ({status})")


def _escalate_stuck(driver: UivDriver, stage: int = 1,
                    diag: dict | None = None) -> None:
    """Eskalasi stuck v4 (tahap 12-R3): berbasis DIAGNOSIS
    panggilan terakhir yang menggantung, bukan tutup-tab buta.

    Bukti tahap 12 (19 stuck): eskalasi v3 menutup tab utama
    dan worker tidak lepas di 18/19 kasus — panggilan yang
    menggantung kebanyakan level window/Juggler (resize awal
    loop 8x, goto YouTube, klik tab S4 3x), dan menutup page
    tidak menginterupsi panggilan protokol yang antre. Satu
    pelepasan bersih terjadi 13 dtk sesudah tutup tab utama.
    v3 last_resort (tutup tab penjaga) hanya menunda pelepasan
    2-9 menit dan konteks tetap mati 9/10.

    v4 bertahap, tiap tahap hanya menyentuh pemilik panggilan
    yang menggantung menurut diagnosis driver.last_call_diag():
    - Tahap 1: panggilan S4 -> navigasi ulang tab S4 ke
      about:blank (tab penjaga TIDAK ditutup; navigasi memutus
      muatan/evaluate yang menggantung). Panggilan utama ->
      tutup tab utama (v3), tab S4 menjaga konteks.
    - Tahap 2: S4 masih menggantung -> tutup tab S4 saja (tab
      utama menjaga konteks; worker membuka ulang tab S4 lewat
      jalur reopen _s4_pump). Utama masih menggantung ->
      panggilan level window hanya putus oleh kematian proses:
      bunuh proses browser profile ini.
    - Tahap 3: bunuh proses browser profile (bila belum) —
      sesi berakhir cepat dan di-relaunch harness (proxy
      dipakai lagi bila probe OK), bukan diam menit-menit
      menunggu panggilan yang tidak akan kembali.

    Membuka tab baru dari thread watchdog tetap DILARANG
    (deadlock Playwright sync, pelajaran v1); semua tindakan
    di sini tutup/navigasi/bunuh proses. Tidak pernah
    melempar."""
    if diag is None:
        try:
            diag = driver.last_call_diag()
        except Exception:
            diag = {"tab": "-", "op": "-", "detail": "",
                    "age_s": 0.0, "in_flight": False}
    s4_pg = getattr(driver, "s4_page", None)
    s4_alive = False
    if s4_pg is not None and s4_pg is not driver.page:
        try:
            s4_alive = not s4_pg.is_closed()
        except Exception:
            s4_alive = False
    hang_tab = diag.get("tab") if diag.get("in_flight") else "-"

    if stage == 1 and hang_tab == "s4" and s4_alive:
        try:
            s4_pg.goto("about:blank", wait_until="commit",
                       timeout=3000)
        except Exception:
            pass
        driver.log("  [stuck] eskalasi v4 tahap 1: panggilan "
                   "tab Script 4 yang menggantung — tab S4 "
                   "dinavigasi ulang ke about:blank untuk "
                   "memutusnya (tab penjaga tidak ditutup).")
        return
    if stage == 1:
        keepers = _keeper_pages(driver)
        try:
            driver.page.close()
        except Exception:
            pass
        if keepers:
            driver.log("  [stuck] eskalasi v4 tahap 1: tab "
                       "utama ditutup untuk memutus panggilan "
                       "menggantung; tab Script 4 dibiarkan "
                       "hidup menjaga konteks — pemulihan "
                       "membuka tab utama baru di konteks yang "
                       "sama.")
        else:
            driver.log("  [stuck] eskalasi v4 tahap 1: tab "
                       "utama ditutup untuk memutus panggilan "
                       "menggantung (tidak ada tab penjaga); "
                       "pemulihan membuka tab baru secepatnya "
                       "di konteks yang sama.")
        return
    if stage == 2 and hang_tab == "s4" and s4_alive:
        try:
            s4_pg.close()
        except Exception:
            pass
        driver.log("  [stuck] eskalasi v4 tahap 2: navigasi "
                   "ulang tidak melepas panggilan S4 — tab "
                   "Script 4 ditutup saja (tab utama menjaga "
                   "konteks); worker membuka ulang tab S4 "
                   "sesudah lepas.")
        return
    # Tahap 2 (panggilan utama level window) / tahap 3:
    # hanya kematian proses browser yang memutus panggilan
    # protokol yang menggantung (bukti tahap 12: tutup kedua
    # tab pun tidak melepas worker selama 2-9 menit).
    profile_dir = getattr(driver, "profile_dir", None)
    killed = 0
    if profile_dir:
        killed = _kill_orphan_profile_processes(
            profile_dir, driver.log)
        _clear_stale_profile_locks(profile_dir)
    driver.log(f"  [stuck] eskalasi v4 tahap {stage}: worker "
               "tetap tidak lepas — proses browser profile "
               f"dibunuh ({killed} proses) supaya sesi berakhir "
               "cepat dan di-relaunch harness, bukan diam "
               "menunggu panggilan yang menggantung.")


def stuck_watchdog(driver: UivDriver, threshold_s: float,
                   escalate_s: float = STUCK_ESCALATE_S):
    """Build .33 (permintaan pengguna 2026-10-30): halaman/script
    tidak maju lebih dari threshold_s detik SAAT LOOP BERJALAN ->
    minta refresh + mulai ulang script. Tahap 1 hanya menandai
    driver.stuck_requested; run_flow yang me-refresh dari thread
    worker sendiri dan mengulang script dari awal loop. Bila
    worker terjebak di dalam satu panggilan yang menggantung
    (heartbeat tidak juga bergerak), tahap 2 setelah escalate_s
    menutup tab utama dari thread ini agar panggilan itu putus —
    run_flow lalu membuka tab baru untuk pemulihannya. Jeda yang
    disengaja script tidak pernah memicu ini: tik _sleep_plain
    terus memajukan heartbeat."""
    flagged_at = None
    stage = 0               # tahap eskalasi v4 terakhir dijalankan
    stage_at = None         # kapan tahap itu dijalankan
    diag = None             # diagnosis saat flag (tab/op panggilan)
    grace_until = 0.0       # grace hang panggilan lambat/sig
    grace_logged = False
    while not driver.abort.is_set():
        time.sleep(10)
        try:
            if not getattr(driver, "loop_active", False):
                flagged_at = None
                stage = 0
                stage_at = None
                diag = None
                grace_until = 0.0
                grace_logged = False
                continue
            if not driver.stuck_requested:
                flagged_at = None
                stage = 0
                stage_at = None
                diag = None
                grace_until = 0.0
                grace_logged = False
                age = time.time() - driver.last_progress
                if age >= threshold_s:
                    driver.stuck_requested = True
                    flagged_at = time.time()
                    # Eskalasi v4: diagnosis dulu — panggilan apa
                    # yang terakhir berjalan, di tab mana. Dicatat
                    # sekarang (worker mungkin lepas sendiri dan
                    # catatan panggilan berubah).
                    try:
                        diag = driver.last_call_diag()
                    except Exception:
                        diag = None
                    driver.log(
                        f"  [stuck] halaman/script tidak maju "
                        f"selama {int(age)} detik (batas "
                        f"{int(threshold_s)}) — refresh + mulai "
                        "ulang script dari awal loop.")
                    if diag is not None:
                        driver.log(
                            "  [stuck] diagnosis: "
                            + _format_stuck_diag(diag) + ".")
                continue
            # Kemajuan bisa pulih sendiri sesudah flag (panggilan
            # lambat akhirnya kembali): jangan eskalasi bila
            # heartbeat sudah segar lagi.
            if time.time() - driver.last_progress < threshold_s:
                driver.stuck_requested = False
                flagged_at = None
                stage = 0
                stage_at = None
                diag = None
                grace_until = 0.0
                grace_logged = False
                driver.log(
                    "  [stuck] kemajuan terdeteksi lagi — "
                    "pemulihan dibatalkan, script lanjut.")
                continue
            # Grace panggilan lambat (perbaikan 12 browser):
            # hang pada evaluate:sig = protokol sibuk oleh
            # panggilan kita sendiri — tunggu SIG_HANG_GRACE_S
            # tanpa tutup tab. Panggilan level window lain
            # (resize/goto) dapat tambahan
            # ESCALATE_SLOW_OP_GRACE_S: di bawah beban mereka
            # sering kembali sendiri dalam 60-180 dtk.
            if stage == 0 and flagged_at and diag is not None \
                    and diag.get("in_flight") \
                    and diag.get("op") in ESCALATE_SLOW_OPS:
                _grace = (SIG_HANG_GRACE_S
                          if diag.get("op") == "evaluate:sig"
                          else ESCALATE_SLOW_OP_GRACE_S)
                grace_until = max(
                    grace_until, flagged_at + escalate_s + _grace)
                if not grace_logged:
                    grace_logged = True
                    driver.log(
                        "  [stuck] panggilan lambat "
                        f"({diag.get('op')}) — grace "
                        f"{_grace:.0f} dtk sebelum eskalasi; "
                        "panggilan protokol di bawah beban "
                        "sering lepas sendiri.")
            if stage == 0 and flagged_at \
                    and time.time() - flagged_at >= escalate_s \
                    and time.time() >= grace_until:
                stage = 1
                stage_at = time.time()
                driver.log(
                    "  [stuck] script belum lepas juga — "
                    "eskalasi v4 tahap 1 (berbasis diagnosis): "
                    "putus panggilan menggantung di tab "
                    "pemiliknya.")
                _escalate_stuck(driver, stage=1, diag=diag)
            elif 1 <= stage < 3 and stage_at \
                    and time.time() - stage_at >= _escalation_wait(stage):
                # Tahap berikutnya v4: S4 -> tutup tab S4 saja;
                # utama level window -> bunuh proses browser
                # (tahap 12: tutup tab tidak menginterupsi
                # panggilan Juggler yang antre, 18/19 gagal).
                stage += 1
                stage_at = time.time()
                driver.log(
                    f"  [stuck] worker tetap tidak lepas — "
                    f"eskalasi v4 tahap {stage}.")
                _escalate_stuck(driver, stage=stage, diag=diag)
        except Exception:
            pass


def _recover_stuck_page(driver: UivDriver) -> str:
    """Segarkan halaman setelah stuck (build .33), dipanggil dari
    thread worker (run_flow): reload bila halaman masih hidup;
    tab baru di konteks yang sama bila halaman tertutup / reload
    gagal. Mengembalikan uraian cara pemulihan; awalan
    "gagal total" berarti konteks browser tidak bisa dipakai
    lagi dan pemanggil harus menyerahkan sesi."""
    try:
        if driver.page_is_closed():
            raise RuntimeError("halaman sudah tertutup")
        driver.page.reload(wait_until="domcontentloaded",
                           timeout=60000)
        return "halaman di-refresh (reload)"
    except Exception:
        pass
    last_exc = None
    for _try in range(5):
        try:
            # Bila konteks masih punya halaman hidup (mis. tab
            # S4 yang gagal ditutup), pakai halaman baru tetap
            # lebih bersih; new_page di thread worker aman.
            driver.page = driver.context.new_page()
            # Bukti v3: konteks selamat (tab penjaga hidup)
            # dan urutan tab sesudah pemulihan — tab utama
            # baru mendarat di ujung, bersebelahan dengan tab
            # Script 4 penjaga.
            try:
                pages = list(driver.context.pages)
                s4_pg = getattr(driver, "s4_page", None)
                if s4_pg is not None and s4_pg in pages \
                        and driver.page in pages:
                    i_main = pages.index(driver.page)
                    i_s4 = pages.index(s4_pg)
                    driver.log(
                        "  [stuck] konteks selamat: tab utama "
                        f"baru #{i_main}, tab Script 4 "
                        f"#{i_s4} "
                        f"({'bersebelahan' if abs(i_main - i_s4) == 1 else 'tidak bersebelahan'}).")
            except Exception:
                pass
            return "tab baru dibuka menggantikan halaman yang stuck"
        except Exception as exc:
            last_exc = exc
            # Perbaikan tahap 8b: konteks sesaat sibuk sesudah
            # eskalasi (browser menutup tab lama) — beri jeda
            # dan coba lagi beberapa kali sebelum menyerahkan
            # sesi (tahap 8b: 15x konteks dinyatakan mati oleh
            # satu percobaan new_page yang gagal).
            time.sleep(2)
    return (f"gagal total: konteks browser tidak bisa dipakai "
            f"lagi ({last_exc})")


def build_data_sources(data_dir, extra_files=()) -> dict:
    """Sumber file data: semua file terdukung di data_dir, ditimpa /
    ditambah file lampiran (extra_files) yang namanya sama."""
    sources: dict[str, Path] = {}
    if data_dir:
        d = Path(data_dir)
        if d.exists():
            for p in d.iterdir():
                if data_files.is_supported(p):
                    sources[p.name] = p
    for entry in extra_files or ():
        p = Path(entry)
        if p.exists() and data_files.is_supported(p):
            sources[p.name] = p
    return sources


# ---------------------------------------------------------------------------
# Persona, grid layout, dan cek Pixelscan (build .13)
# ---------------------------------------------------------------------------

# Persona mobile (build .36, perintah Ron 8 Des 2026): fingerprint
# mobile dibangun SELARAS — UA, platform, touch, layar, dan
# matchMedia semuanya menunjuk perangkat ponsel yang sama.
# Build .14 dulu menempelkan UA Chrome Android / Safari iOS di
# atas fingerprint Firefox Windows (platform Win32, touch 0):
# belang, dan Pixelscan nyaris selalu menandainya merah. Sekarang:
# Android memakai UA Firefox Android asli (mesin Gecko yang sama
# dengan Camoufox, jadi konsisten sampai level fitur), iPhone
# memakai UA FxiOS (Firefox iOS). Versi rv mengikuti versi mesin
# Camoufox yang terpasang supaya UA tidak mengklaim versi yang
# fiturnya tidak ada.
MOBILE_UAS = {
    "android": "Mozilla/5.0 (Android 14; Mobile; rv:146.0) "
               "Gecko/146.0 Firefox/146.0",
    "ios": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
           "AppleWebKit/605.1.15 (KHTML, like Gecko) FxiOS/128.0 "
           "Mobile/15E148 Safari/605.1.15",
}


def build_mobile_fingerprint(kind: str, screen=None, dpr=None):
    """Fingerprint Camoufox untuk persona mobile yang selaras.

    Basis di-generate fpgen (linux untuk Android, macos untuk
    iOS) lalu field navigator/window/screen/matchMedia ditulis
    ulang ke nilai ponsel: UA Firefox mobile, platform ponsel,
    maxTouchPoints 5, pointer coarse, hover none, orientasi
    portrait, devicePixelRatio ponsel. Mengembalikan dict
    fingerprint siap pakai Camoufox(fingerprint=...), atau None
    bila generasi gagal.
    """
    try:
        from camoufox.fingerprints import Screen, generate_fingerprint
        w, h = (int(screen[0]), int(screen[1])) if screen else (412, 915)
        base_os = "linux" if kind == "android" else "macos"
        fp = generate_fingerprint(
            os=base_os,
            screen=Screen(min_width=w, max_width=w,
                          min_height=h, max_height=h))
        if not isinstance(fp, dict):
            return None
        dpr = float(dpr or (2.625 if kind == "android" else 3.0))
        nav = fp.setdefault("navigator", {})
        nav["userAgent"] = MOBILE_UAS[kind]
        nav["maxTouchPoints"] = 5
        nav["hardwareConcurrency"] = 8
        if kind == "android":
            nav["platform"] = "Linux armv8l"
            nav["appVersion"] = "5.0 (Android)"
            nav["oscpu"] = "Linux armv8l"
            fp["platformInfo"] = "Android 14; Mobile; rv:146.0"
        else:
            nav["platform"] = "iPhone"
            nav["appVersion"] = ("5.0 (iPhone; CPU iPhone OS 17_5 "
                                 "like Mac OS X)")
            nav["oscpu"] = "CPU iPhone OS 17_5 like Mac OS X"
            fp["platformInfo"] = ("iPhone; CPU iPhone OS 17_5 "
                                  "like Mac OS X")
        scr = fp.setdefault("screen", {})
        scr.update({"width": w, "height": h, "availWidth": w,
                    "availHeight": h, "availLeft": 0, "availTop": 0,
                    "colorDepth": 24, "pixelDepth": 24})
        win = fp.setdefault("window", {})
        win.update({"innerWidth": w, "innerHeight": max(h - 110, 200),
                    "outerWidth": w, "outerHeight": h,
                    "devicePixelRatio": dpr, "screenX": 0,
                    "screenY": 0})
        mm = fp.setdefault("matchMedia", {})
        mm["screenQuery"] = {"width": w, "height": h}
        css = mm.setdefault("mediaCss", {})
        css.update({"pointer": "coarse", "any-pointer": "coarse",
                    "hover": "none", "any-hover": "none",
                    "orientation": "portrait",
                    "device-screen": f"{w} x {h}"})
        return fp
    except Exception:
        return None


def browser_label(persona: dict) -> str:
    """Nama browser yang akan dibaca panel dari persona ini."""
    mobile = (persona or {}).get("mobile")
    if mobile == "android":
        return "Firefox Android"
    if mobile == "ios":
        return "Firefox iOS (FxiOS)"
    return "Firefox " + str((persona or {}).get("os") or "windows")


PERSONA_FILENAME = "persona.json"


def _tulis_persona_json(profile_dir, p: dict) -> None:
    try:
        pdir = Path(profile_dir)
        pdir.mkdir(parents=True, exist_ok=True)
        fpath = pdir / PERSONA_FILENAME
        tmp = fpath.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({
            "os": p.get("os"), "mobile": p.get("mobile"),
            "device": p.get("device"), "dpr": p.get("dpr"),
            "res_label": p.get("res_label"),
            "screen": ([int(p["screen"][0]), int(p["screen"][1])]
                       if p.get("screen") else None)}),
            encoding="utf-8")
        tmp.replace(fpath)
    except Exception:
        pass


def persona_beku(profile_dir, persona: dict):
    """Tentukan persona efektif sesi ini (v8).

    Persona "acak" memakai persona.json tersimpan bila ada.
    Persona hasil PERBAIKAN Pixelscan (kunci "_repair") tidak
    pernah ditimpa simpanan dan tidak ditulis di sini —
    pembekuan hanya untuk persona yang LOLOS gerbang (lihat
    bekukan_persona_lolos). Undian segar juga belum ditulis
    sampai lolos gerbang. Mengembalikan (persona_final,
    dipakai_ulang). Tidak pernah melempar."""
    try:
        p = dict(persona or {})
        if p.get("_repair"):
            return p, False
        fpath = Path(profile_dir) / PERSONA_FILENAME
        if p.get("acak") and fpath.exists():
            try:
                saved = json.loads(fpath.read_text(encoding="utf-8"))
            except Exception:
                saved = None
            if isinstance(saved, dict) and saved.get("os"):
                for k in ("os", "mobile", "device", "dpr",
                          "res_label"):
                    if k in saved:
                        p[k] = saved[k]
                if saved.get("screen"):
                    p["screen"] = tuple(saved["screen"])
                return p, True
        return p, False
    except Exception:
        return dict(persona or {}), False


def bekukan_persona_lolos(profile_dir, persona: dict) -> None:
    """Bekukan persona ke profile SESUDAH lolos gerbang (v8)."""
    p = dict(persona or {})
    p.pop("_repair", None)
    p.pop("_fresh_profile", None)
    _tulis_persona_json(profile_dir, p)


# Pixelscan MEMINDAHKAN pemindainya (terbukti probe langsung
# 2026-10-24): beranda sekarang halaman promosi TANPA pemindai;
# pemindai sungguhan tinggal di /fingerprint-check dan MULAI
# SENDIRI saat halaman dibuka (verdict tampil belasan detik).
PIXELSCAN_URL = "https://pixelscan.net/fingerprint-check"
PIXELSCAN_PATH = "/fingerprint-check"
PIXELSCAN_TIMEOUT_S = PIXELSCAN_CHECK_TIMEOUT_S


def pixelscan_heading(text: str) -> str:
    """Kalimat verdict ("Your Browser Fingerprint is ...") dari teks
    halaman, '' bila belum muncul. Teks DINORMALKAN dulu (semua
    spasi/baris-baru jadi satu spasi) dan kalimat diambil dengan
    regex yang berhenti tepat setelah kata verdict — build .20:
    di halaman pemindai baru, kata verdict bisa terpisah baris dari
    kalimatnya di innerText, dan pencocokan baris-per-baris yang
    lama membuat verdict hijau tidak terbaca sama sekali."""
    norm = re.sub(r"\s+", " ", text or "").strip()
    m = re.search(r"your browser fingerprint is\s+"
                  r"(scanning|inconsistent|consistent)", norm, re.I)
    return m.group(0) if m else ""


def pixelscan_verdict(text: str) -> str:
    """Klasifikasikan teks halaman Pixelscan: 'hijau' | 'merah' | 'belum'.

    Kalimat verdict didahulukan; tanpa kalimat itu, aturan atas
    seluruh teks yang SUDAH dinormalkan (jadi pemisahan baris di
    innerText tidak lagi menyembunyikan frasa hijau).
    """
    head = pixelscan_heading(text).lower()
    if head:
        if "scanning" in head:
            return "belum"
        if "inconsistent" in head or "not consistent" in head:
            return "merah"
        if "consistent" in head:
            return "hijau"
    t = re.sub(r"\s+", " ", (text or "").lower())
    if ("your browser fingerprint is consistent" in t
            or "no masking detected" in t):
        return "hijau"
    if ("inconsistent" in t or "masking detected" in t
            or "spoofing detected" in t or "emulation detected" in t):
        return "merah"
    # v8: tahan perubahan redaksi — kartu hasil yang sudah
    # muncul berarti scan selesai walau judul verdict berubah.
    if "fingerprint" in t and (
            "no masking" in t or "no inconsistencies" in t
            or "not detected" in t):
        return "hijau"
    if "fingerprint" in t and any(
            k in t for k in ("mismatch", "leak detected",
                             "spoofed", "emulation")):
        return "merah"
    return "belum"


_JS_VERDICT = r"""() => {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const els = document.querySelectorAll(
    'h1, h2, h3, h4, div, span, p');
  let best = '';
  for (const el of els) {
    const t = norm(el.textContent);
    if (/^your browser fingerprint is/i.test(t) && t.length <= 90) {
      if (!best || t.length < best.length) best = t;
    }
  }
  return best;
}"""


# XPath tombol Scan di beranda Pixelscan — diberikan langsung oleh
# pengguna dari halamannya (build .15); statis agar selalu diklik.
PIXELSCAN_SCAN_XPATH = ("/html/body/pxlscn-root/pxlscn-scanner/div/main/"
                        "div/pxlscn-new-home/div/section[1]/"
                        "pxlscn-main-banner/section/div[1]/div[2]/"
                        "pxl-button/a")


_JS_XPATH_INFO = r"""(xpath) => {
  try {
    const r = document.evaluate(xpath, document, null,
      XPathResult.FIRST_ORDERED_NODE_TYPE, null);
    const el = r.singleNodeValue;
    if (!el) return null;
    let a = el;
    if (a.tagName !== 'A' && el.closest) {
      const c = el.closest('a');
      if (c) a = c;
    }
    return {
      tag: el.tagName || '',
      href: (a && a.getAttribute) ? (a.getAttribute('href') || '') : '',
      text: ((el.innerText || '') + '').trim().slice(0, 60),
    };
  } catch (e) { return null; }
}"""


def _href_is_navigation(href: str) -> bool:
    """True bila href akan MEMBAWA PERGI dari halaman pemindai
    (build .17 — akar bug 'bot nyasar ke /cookie-converter':
    elemen di XPath statis ternyata tautan navigasi ke tool lain,
    dan build lama mengekliknya tanpa memeriksa). '', '#',
    'javascript:' dan path '' / '/' dianggap aman."""
    h = (href or "").strip()
    if not h or h.startswith("#") or h.lower().startswith("javascript:"):
        return False
    try:
        return urlparse(h).path not in ("", "/", PIXELSCAN_PATH)
    except Exception:
        return True


def pixelscan_click_start(page, log=None) -> str:
    """Klik kontrol mulai/ulangi Pixelscan bila pindaian belum
    menghasilkan verdict. Di halaman pemindai baru scan MULAI
    SENDIRI; kontrol yang relevan adalah "Restart" (muncul setelah
    scan pertama) atau tombol mulai. Urutan: (1) pencarian DOM —
    "restart" didahulukan, lalu label scan/start; jangkar ke path
    lain selalu dilewati; (2) XPath statis lama sebagai cadangan
    (tetap dengan penjaga href build .17). Mengembalikan penanda
    yang diklik, "" bila tidak ada."""
    def say(msg: str) -> None:
        if log is not None:
            try:
                log(msg)
            except Exception:
                pass

    try:
        got = str(page.evaluate(r"""() => {
          // v8: tanpa kata generik start/begin (bisa mengenai CTA
          // asing); hanya kontrol scan yang eksplisit.
          const words = ['restart', 're-scan', 'rescan', 'scan again',
            'try again', 'scan', 'start scan', 'scan now', 'run scan',
            'begin scan'];
          const els = [...document.querySelectorAll(
            'a, button, [role="button"]')];
          const cand = [];
          for (const el of els) {
            const t = (el.innerText || '').trim().toLowerCase()
              .replace(/\s+/g, ' ');
            if (!t || t.length > 30) continue;
            const r = el.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) continue;
            if (el.tagName === 'A') {
              const href = el.getAttribute('href') || '';
              if (href && !href.startsWith('#')) {
                try {
                  const path = new URL(href, location.href).pathname;
                  if (path !== location.pathname) continue;
                } catch (e) {}
              }
            }
            let wi = words.findIndex(w => t === w ||
              t.startsWith(w + ' '));
            if (wi < 0 && t.startsWith('scan')) wi = 5;
            if (wi >= 0) cand.push([wi, el, t]);
          }
          cand.sort((a, b) => a[0] - b[0]);
          if (cand.length) { cand[0][1].click(); return cand[0][2]; }
          return '';
        }""") or "")
        if got:
            return f"tombol '{got}'"
    except Exception:
        pass
    info = None
    try:
        info = page.evaluate(_JS_XPATH_INFO, PIXELSCAN_SCAN_XPATH)
    except Exception:
        info = None
    if info:
        href = str(info.get("href") or "")
        if _href_is_navigation(href):
            say(f"Pixelscan: elemen XPath statis ternyata tautan "
                f"navigasi (href={href!r}, teks="
                f"{info.get('text')!r}) — TIDAK diklik.")
        else:
            try:
                loc = page.locator(
                    f"xpath={PIXELSCAN_SCAN_XPATH}").first
                if loc.count() > 0:
                    loc.click(timeout=5000)
                    return "tombol scan (xpath statis)"
            except Exception:
                pass
    return ""


def pixelscan_check(page, log, driver=None,
                    timeout_s: int = PIXELSCAN_TIMEOUT_S,
                    stop_event=None, budget_deadline=None,
                    check_label: str = ""):
    """Cek Pixelscan SEBELUM script makro jalan (v8 berbatas keras).

    Satu cek maks `timeout_s` (bawaan 60 dtk) dan tidak pernah
    melewati `budget_deadline` fase gerbang. Progres dicatat
    tiap 10 dtk (berlalu/sisa + fase). Berhenti (driver.abort
    atau stop_event) diperiksa tiap irisan 1 dtk — respons
    Berhenti <5 dtk. Mengembalikan
    ('hijau'|'merah'|'tidak-diketahui'|'dibatalkan', findings).
    Tidak pernah melempar."""
    def say(msg: str) -> None:
        try:
            log(msg)
        except Exception:
            pass

    def aborted() -> bool:
        if driver is not None and driver.abort.is_set():
            return True
        return bool(stop_event is not None and stop_event.is_set())

    start = time.time()
    hard_deadline = start + float(timeout_s)
    if budget_deadline is not None:
        hard_deadline = min(hard_deadline, float(budget_deadline))

    def remaining_s() -> float:
        return max(0.0, hard_deadline - time.time())

    def nav_timeout_ms(cap_ms=60000) -> int:
        return max(1000, min(cap_ms, int(remaining_s() * 1000)))

    stray = {"n": 0, "warned": False}

    def _back_to_scanner() -> bool:
        """Kembalikan halaman ke pemindai bila menyimpang (termasuk
        keluar domain pixelscan.net). Maks 3x per cek."""
        if stray["n"] >= 3:
            if not stray["warned"]:
                stray["warned"] = True
                say("Pixelscan: halaman menyimpang berulang kali — "
                    "berhenti mengembalikan; menunggu verdict apa "
                    "adanya di halaman ini.")
            return False
        try:
            u = page.url or ""
        except Exception:
            return False
        host = (urlparse(u).hostname or "").lower()
        off = host != "pixelscan.net" or \
            urlparse(u).path.rstrip("/") != PIXELSCAN_PATH
        if u and off and remaining_s() > 3:
            stray["n"] += 1
            say(f"Pixelscan: halaman menyimpang ke {u} — kembali "
                f"ke halaman pemindai ({stray['n']}/3).")
            try:
                page.goto(PIXELSCAN_URL,
                          wait_until="domcontentloaded",
                          timeout=nav_timeout_ms())
            except Exception:
                pass
            accept_all_cookies(page, say)
            return True
        return False

    label = f" {check_label}" if check_label else ""
    say(f"Pixelscan{label}: memeriksa fingerprint profile "
        f"sebelum script jalan (batas cek "
        f"{int(max(0, hard_deadline - start))}s)...")
    holder = {"text": ""}
    scan_state = {"running": False}
    progress = {"last_log": 0.0, "phase": "muat"}

    def poll2(deadline: float) -> str:
        deadline = min(deadline, hard_deadline)
        while time.time() < deadline:
            if aborted():
                return "dibatalkan"
            if driver is not None and \
                    getattr(driver, "_gate_timed_out", False):
                return "tidak-diketahui"
            try:
                holder["text"] = page.evaluate(
                    "() => document.body ? document.body.innerText : ''") or ""
            except Exception:
                holder["text"] = ""
            if driver is not None:
                driver._gate_last_progress = time.time()
            low = holder["text"].lower()
            if not scan_state["running"] and (
                    "collecting data" in low or "is scanning" in low):
                scan_state["running"] = True
                progress["phase"] = "pindai berjalan"
                say("Pixelscan: pindai berjalan (mengumpulkan "
                    "data) — menunggu hasil...")
            now = time.time()
            if now - progress["last_log"] >= PIXELSCAN_PROGRESS_LOG_S:
                progress["last_log"] = now
                say(f"Pixelscan{label}: progres fase="
                    f"{progress['phase']} berlalu="
                    f"{int(now - start)}s sisa="
                    f"{int(max(0, hard_deadline - now))}s")
            if _back_to_scanner():
                holder["text"] = ""
                continue
            dom_head = ""
            try:
                dom_head = str(page.evaluate(_JS_VERDICT) or "")
            except Exception:
                dom_head = ""
            v = pixelscan_verdict(dom_head) if dom_head else "belum"
            if v == "belum":
                v = pixelscan_verdict(holder["text"])
            if v != "belum":
                head = dom_head or pixelscan_heading(holder["text"])
                if head:
                    say(f"Pixelscan: teks hasil pindai: {head!r}")
                return v
            # Irisan 1 dtk: Berhenti responsif <5 dtk.
            time.sleep(min(1.0, max(0.05, deadline - time.time())))
        return "belum"

    def findings() -> str:
        keys = ("inconsistent", "mismatch", "not match", "leak",
                "detected", "timezone", "time zone", "webrtc",
                "language", "locale", "screen", "resolution", "canvas",
                "webgl", "font", "proxy", "dns", "spoofed")
        lines = (holder["text"] or "").splitlines()
        for i, line in enumerate(lines):
            if "browser fingerprint is" in line.lower():
                lines = lines[i:]
                break
        out = []
        for line in lines:
            low = line.strip().lower()
            if low and "no masking" not in low \
                    and any(k in low for k in keys):
                out.append(line.strip()[:140])
            if len(out) >= 6:
                break
        return " | ".join(out)

    try:
        page.goto(PIXELSCAN_URL, wait_until="domcontentloaded",
                  timeout=nav_timeout_ms())
    except Exception as exc:
        say(f"Pixelscan: halaman tidak termuat ({exc}) — "
            "dilaporkan tidak-diketahui.")
        return "tidak-diketahui", ""
    if aborted():
        return "dibatalkan", ""
    accept_all_cookies(page, say)
    progress["phase"] = "menunggu verdict"
    verdict = poll2(start + min(25, timeout_s))
    if verdict == "belum" and remaining_s() > 5:
        progress["phase"] = "klik mulai"
        label2 = pixelscan_click_start(page, say)
        if label2:
            say(f"Pixelscan: belum ada hasil — {label2} diklik "
                "untuk memulai/mengulang pindai.")
        _back_to_scanner()
        progress["phase"] = "menunggu verdict"
        verdict = poll2(start + min(45, timeout_s))
    if verdict == "belum" and remaining_s() > 5:
        progress["phase"] = "muat ulang"
        say("Pixelscan: masih belum ada hasil — halaman pemindai "
            "dimuat ulang (scan mulai sendiri saat halaman dibuka).")
        try:
            page.reload(wait_until="domcontentloaded",
                        timeout=nav_timeout_ms())
        except Exception:
            pass
        accept_all_cookies(page, say)
        _back_to_scanner()
        progress["phase"] = "menunggu verdict"
        verdict = poll2(hard_deadline)
    if verdict == "hijau":
        say("Pixelscan: HIJAU — fingerprint konsisten "
            "(tidak terdeteksi masking).")
        return "hijau", findings()
    if verdict == "merah":
        f = findings()
        say("Pixelscan: MERAH — fingerprint bermasalah terdeteksi."
            + (f" Temuan: {f}" if f else ""))
        return "merah", f
    if verdict == "dibatalkan":
        say("Pixelscan: dibatalkan (run dihentikan).")
        return "dibatalkan", findings()
    snippet = re.sub(r"\s+", " ", holder["text"] or "")[:300]
    say(f"Pixelscan: hasil belum keluar dalam "
        f"{int(max(0, hard_deadline - start))}s — dilaporkan "
        f"tidak-diketahui. Cuplikan halaman: {snippet!r}")
    return "tidak-diketahui", findings()


def close_stale_tabs(context, main_page, seen: dict, now: float,
                     timeout_s: float, log, keep=()) -> int:
    """Tutup tab yang DIANGGURKAN lebih lama dari timeout_s
    (build .36: bawaan 10 menit). `seen`: id(page) ->
    (page, terakhir_aktif) — sejak build .36 capnya adalah
    terakhir kali tab itu jadi tab aktif driver (diisi
    _tab_watcher dari tab_activity driver), BUKAN sejak tab
    terbuka seperti sebelum .36 (batas lama 5 menit dari
    terbuka). Tab utama (yang dipakai driver) tidak pernah
    ditutup di sini. Halaman dalam `keep` (build .22: tab
    warming yang sedang berjalan) dikecualikan sepenuhnya —
    tidak dicatat, tidak ditutup. Mengembalikan jumlah tab
    yang ditutup."""
    def say(msg: str) -> None:
        try:
            log(msg)
        except Exception:
            pass

    try:
        pages = list(context.pages)
    except Exception:
        return 0
    alive = set()
    for pg in pages:
        if pg is main_page or pg in keep:
            seen.pop(id(pg), None)
            continue
        # v8: tab terblokir (setting/lokasi) ditutup segera,
        # bukan menunggu timeout; tab YouTube sah di `keep`
        # tidak pernah sampai ke sini.
        try:
            _u = pg.url or ""
        except Exception:
            _u = ""
        if _tab_url_blocked(_u):
            seen[id(pg)] = (pg, now - timeout_s - 1)
            alive.add(id(pg))
            continue
        alive.add(id(pg))
        if id(pg) not in seen:
            seen[id(pg)] = (pg, now)
            try:
                url = pg.url
            except Exception:
                url = ""
            say(f"  [tab] tab tambahan terbuka: {url} — ditutup "
                f"otomatis bila dianggurkan lebih dari "
                f"{int(timeout_s // 60)} menit.")
    closed = 0
    for pid, (pg, first) in list(seen.items()):
        if pid not in alive:
            del seen[pid]
            continue
        if now - first >= timeout_s:
            try:
                pg.close()
                closed += 1
                say("  [tab] tab ditutup otomatis "
                    "(dianggurkan melewati batas waktu).")
            except Exception:
                pass
            del seen[pid]
    return closed


def open_tab_beside(driver):
    """Buka tab baru di jendela yang sama, tepat sesudah tab
    utama driver (Ron 8 Des 12:27).

    context.new_page() di Camoufox/Playwright-Firefox membuka
    JENDELA baru (terbukti live 8 Des: page kedua tampil
    sebagai jendela sendiri bertab tunggal), bukan tab.
    window.open('about:blank','_blank') dari tab utama
    membuka TAB di jendela yang sama (pref
    browser.link.open_newwindow=3), menempel sesudah tab
    yang membuka bila tab bar hanya berisi tab utama.
    Mengembalikan page baru; melempar bila kedua jalur gagal.
    """
    main = driver.page
    try:
        main.bring_to_front()
    except Exception:
        pass
    try:
        with driver.context.expect_page(timeout=10000) as ev:
            main.evaluate("window.open('about:blank','_blank')")
        page = ev.value
    except Exception:
        page = driver.context.new_page()
        driver.log("  [s4-tab] window.open gagal — tab Script 4 "
                   "dibuka via new_page (mungkin jendela "
                   "terpisah).")
    # Tandai buatan runtime SEBELUM _adopt_new_tab sempat
    # mengadopsinya sebagai tab script.
    owned = getattr(driver, "_tab_owned", None)
    if owned is not None:
        owned.add(id(page))
    # Kembalikan fokus ke tab utama (YouTube): tab Script 4
    # bekerja di latar, tab utama tetap yang aktif terlihat.
    try:
        main.bring_to_front()
    except Exception:
        pass
    return page


def _s4_tab_stop(driver) -> None:
    """Tutup tab Script 4 saat run selesai/dihentikan.

    Dipanggil di finally run_flow sebelum browser ditutup:
    tidak ada tab/proses yatim, dan log menutup siklus hidup
    tab dengan jelas. Tidak pernah melempar.
    """
    page = getattr(driver, "s4_page", None)
    if page is None:
        return
    try:
        if not page.is_closed():
            page.close()
        driver.log("  [s4-tab] tab Script 4 ditutup (run "
                   "selesai/dihentikan).")
    except Exception:
        pass
    driver.s4_page = None
    driver.s4 = None


def _s4_tab_start(driver, combined: str, locale=None,
                  exit_ip: str = "") -> None:
    """Nyalakan tab Script 4 paralel (Ron 8 Des 00:08).

    Penjaga anti-dobel: tab aktif HANYA bila links-script4.txt
    berisi link DAN makro 4.refer tidak ikut alur yang berjalan
    (REFER_MARKER tidak ada di combined). Tab memakai proxy +
    profil worker yang sama dan dibuka sebagai TAB tepat di
    samping tab utama (YouTube) di jendela yang sama (Ron
    8 Des 12:27 — open_tab_beside, bukan jendela sendiri);
    page-nya ditandai _tab_owned supaya tidak pernah diikuti
    sebagai tab script dan tidak ditutup penutup tab
    nganggur. Kegagalan menyalakan tab tidak pernah
    menggagalkan run utama.

    Ron 8 Des 13:02: setiap hasil cek ditulis ke log dengan
    alasan jelas — Script 4 tidak boleh diam tanpa sebab
    (status UI membaca baris AKTIF / TIDAK AKTIF ini).
    """
    try:
        if uiv_script4.REFER_MARKER in combined:
            driver.log("  [s4-tab] TIDAK AKTIF: makro 4.refer "
                       "ikut alur — tab paralel nonaktif "
                       "(anti-dobel).")
            return
        links, _skipped = uiv_script4.load_links_file()
        if not links:
            lst = uiv_script4.links_file_status()
            driver.log(
                f"  [s4-tab] TIDAK AKTIF: links-script4.txt "
                f"{lst['error'] or 'kosong'} di {lst['path']} "
                "— isi link Adsterra di tab File Data Makro, "
                "lalu jalankan bot lagi.")
            return
        lst = uiv_script4.links_file_status()
        driver.log(f"  [s4-tab] cek: links-script4.txt terbaca: "
                   f"{len(links)} link ({lst['path']}).")
        cst = uiv_script4.chain_sites_status()
        sites = uiv_script4.load_chain_sites()
        if not sites:
            driver.log("  [s4-tab] TIDAK AKTIF: pool situs "
                       "rantai kosong — tab Script 4 diam.")
            return
        driver.log(
            f"  [s4-tab] cek: pool situs rantai: "
            f"{len(sites)} situs "
            f"({'file ' + cst['path'] if cst['source'] == 'file' else 'pool cadangan bawaan'}).")
        if exit_ip:
            driver.log(f"  [s4-tab] cek: proxy sama dengan "
                       f"setup utama (exit IP {exit_ip}).")
        page = open_tab_beside(driver)
        driver.s4_page = page
        # Bukti urutan tab: indeks tab utama vs tab Script 4
        # di tab bar jendela yang sama.
        try:
            pages = list(driver.context.pages)
            i_main = pages.index(driver.page)
            i_s4 = pages.index(page)
            driver.log(f"  [s4-tab] urutan tab: utama #{i_main} "
                       f"Script 4 #{i_s4} "
                       f"({'bersebelahan' if i_s4 == i_main + 1 else 'tidak bersebelahan'}).")
        except Exception:
            pass
        try:
            registry = uiv_script4.register_links(links)
        except Exception:
            registry = uiv_script4.load_link_registry()
        driver.s4 = S4TabController(
            page, lambda m: driver.log(f"  [uiv] {m}"),
            rng=driver.rng, links=links, chain_sites=sites,
            registry=registry,
            recent=uiv_script4.scan_recent_chain_links(),
            link_texts=uiv_script4.link_texts_for(locale=locale),
            note_start=getattr(driver, "note_call_start", None),
            note_end=getattr(driver, "note_call_end", None))
        driver.log(f"  [s4-tab] Script 4 tab AKTIF di samping "
                   f"tab utama: {len(links)} link, "
                   f"{len(sites)} situs rantai "
                   "(tanpa Google) — kunjungan berjalan selama "
                   "bot run.")
    except Exception as exc:
        driver.log(f"  [s4-tab] TIDAK AKTIF: gagal menyalakan "
                   f"tab Script 4: {exc} — alur utama lanjut "
                   "tanpa tab.")
        driver.s4 = None


def _tab_watcher(driver, timeout_s: float):
    while not driver.abort.is_set():
        time.sleep(10)
        try:
            keep = {t for t in (getattr(driver, "warm_tab", None),
                                getattr(driver, "s4_page", None),
                                getattr(driver, "_yt_page", None),
                                getattr(driver, "page", None))
                    if t is not None}
            # Build .36: jam nganggur dihitung dari tab_activity
            # driver (terakhir kali tiap tab jadi tab aktif),
            # bukan dari kapan tab terbuka.
            now = time.time()
            activity = getattr(driver, "tab_activity", {}) or {}
            seen = {}
            for pg in list(driver.context.pages):
                ts = activity.get(id(pg))
                if ts is not None:
                    seen[id(pg)] = (pg, ts)
            close_stale_tabs(driver.context, driver.page, seen,
                             now, timeout_s, driver.log,
                             keep=keep)
        except Exception:
            pass


FINGERPRINT_FILENAME = "fingerprint.json"

FP_STATUS_TEXT = {
    "dimuat": "TERKUNCI dari profile (stabil antar sesi)",
    "dibuat": "baru dibuat & DIKUNCI ke profile",
    "dilewati": "kunci dilewati (persona berubah dari kunci)",
    "gagal": "kunci gagal (acak seperti biasa)",
}


def muat_atau_buat_fingerprint(profile_dir, os_name="windows",
                               screen=None, mobile=None):
    """Kunci identitas perangkat (fingerprint) per profile — build .24.

    Masalah lama: Camoufox mengundi identitas BARU di setiap launch
    (salt identitas segar bila pemanggil tidak menguncinya), jadi
    fon, GPU WebGL, seed noise canvas/audio, dan daftar media
    device satu profile BERUBAH-UBAH antar sesi padahal cookie-nya
    sama — persis sinyal anomali "fingerprint tidak stabil".

    Fungsi ini membuat fingerprint Camoufox (fpgen) SEKALI untuk
    folder profile ini, menyimpannya sebagai fingerprint.json DI
    DALAM folder profile (ikut tersalin saat profile disalin), lalu
    memakainya lagi di setiap launch berikutnya — canvas/WebGL/
    audio/fon menjadi stabil untuk profile itu dan berbeda antar
    profile. Yang dikunci hanya identitas PERANGKAT; identitas
    LOKASI (timezone, bahasa, geolocation, WebRTC) tetap diisi
    geoip dari exit IP proxy saat itu juga, jadi profile tetap
    konsisten dengan proxy mana pun di lokasi yang sama.

    Meta (os/screen/mobile) disimpan bersama kunci: bila persona
    yang diminta berbeda dari meta kunci (mis. tangga perbaikan
    Pixelscan mengganti resolusi/OS atau membuang emulasi mobile),
    kunci DILEWATI untuk launch itu dan tidak ditimpa.

    Mengembalikan (dict | None, status) — tidak pernah melempar.
    """
    try:
        pdir = Path(profile_dir)
        want = {"os": os_name or "windows",
                "screen": ([int(screen[0]), int(screen[1])]
                           if screen else None),
                "mobile": mobile or None}
        fpath = pdir / FINGERPRINT_FILENAME
        if fpath.exists():
            try:
                data = json.loads(fpath.read_text(encoding="utf-8"))
            except Exception:
                return None, "gagal"
            if (isinstance(data, dict) and data.get("_pin") == want
                    and isinstance(data.get("fingerprint"), dict)):
                return data["fingerprint"], "dimuat"
            return None, "dilewati"
        from camoufox.fingerprints import Screen, generate_fingerprint
        if want["mobile"]:
            # Build .36: fingerprint mobile selaras (UA Firefox
            # mobile + platform/touch/layar ponsel), bukan
            # fingerprint desktop yang UA-nya ditimpa belakangan.
            fp = build_mobile_fingerprint(want["mobile"],
                                          want["screen"])
            if not isinstance(fp, dict):
                return None, "gagal"
        else:
            scr_obj = None
            if want["screen"]:
                w0, h0 = want["screen"]
                scr_obj = Screen(min_width=w0, max_width=w0,
                                 min_height=h0, max_height=h0)
            else:
                # Tanpa layar persona: batasi undian ke layar host,
                # meniru launch_options Camoufox sendiri. Pin yang
                # layarnya MELEBIHI display akan "diperbaiki paksa"
                # lapisan koherensi Camoufox di SETIAP launch (GPU dan
                # kawan-kawan digambar ulang ke nilai reparasi yang
                # sama untuk semua profile) — stabil, tapi profile-
                # profile jadi mirip satu sama lain.
                try:
                    from camoufox.utils import get_screen_cons
                    scr_obj = get_screen_cons(headless=False)
                except Exception:
                    scr_obj = None
            try:
                fp = generate_fingerprint(os=want["os"],
                                          screen=scr_obj)
            except Exception:
                # Kombinasi OS+layar yang fpgen tolak (mis.
                # macos+2560x1600): undi ulang tanpa batas layar
                # daripada launch gagal total.
                fp = generate_fingerprint(os=want["os"], screen=None)
        if not isinstance(fp, dict):
            return None, "gagal"
        try:
            pdir.mkdir(parents=True, exist_ok=True)
            tmp = fpath.with_suffix(".json.tmp")
            tmp.write_text(json.dumps({"_pin": want,
                                       "fingerprint": fp}),
                           encoding="utf-8")
            tmp.replace(fpath)
        except Exception:
            pass  # kunci tetap dipakai launch ini walau gagal disimpan
        return fp, "dibuat"
    except Exception:
        return None, "gagal"


def apply_pixelscan_repair(persona: dict, level: int, findings: str,
                           exit_ip: str):
    """Perbaikan mandiri Pixelscan (build .15): sesuaikan persona
    selangkah lebih dekat ke resep yang terbukti hijau, memakai
    temuan merah sebagai petunjuk. Mengembalikan
    (persona_baru, daftar_perubahan, config_tambahan).
    Tangga (kumulatif): 1 bahasa disamakan ke negara IP; 2 resolusi
    kembali ke bawaan Camoufox (+ WebRTC disamakan ke exit IP bila
    temuan menyebut webrtc); 3 OS windows + emulasi mobile dibuang;
    4 folder profile segar (kunci "_fresh_profile"); 5 bahasa en-US.
    """
    p = dict(persona or {})
    # v8: persona perbaikan tidak ditimpa persona beku dan
    # hanya dibekukan bila lolos gerbang.
    p["_repair"] = True
    changes: list[str] = []
    extra: dict = {}
    f = (findings or "").lower()
    if level >= 1:
        ip_loc = p.get("locale_ip")
        if ip_loc and p.get("locale") != ip_loc:
            p["locale"] = ip_loc
            changes.append(f"bahasa disamakan ke negara IP ({ip_loc})")
    if level >= 2:
        if p.get("mobile"):
            # Mobile: ganti resolusi ponsel ke varian lain agar
            # percobaan berikut benar-benar berbeda.
            alt = (390, 844) if tuple(p.get("screen") or ()) != (390, 844) \
                else (412, 915)
            p["screen"] = alt
            p["res_label"] = f"{alt[0]}x{alt[1]}"
            changes.append(f"resolusi ponsel diganti {alt[0]}x{alt[1]}")
        elif p.get("screen") is not None:
            p["screen"] = None
            p["res_label"] = "(bawaan Camoufox)"
            changes.append("resolusi layar dikembalikan ke bawaan "
                           "Camoufox")
        if "webrtc" in f:
            extra["webrtc:ipv4"] = exit_ip
            changes.append("WebRTC disamakan ke IP exit proxy")
    if level >= 3:
        if p.get("mobile"):
            p["mobile"] = None
            p["device"] = "desktop"
            p["dpr"] = None
            changes.append("persona mobile diganti desktop")
        if p.get("os") != "windows":
            p["os"] = "windows"
            changes.append("OS persona diganti windows")
    if level >= 4:
        p["_fresh_profile"] = True
        changes.append("folder profile segar (tanpa pakai-ulang)")
    if level >= 5:
        if p.get("locale") != "en-US":
            p["locale"] = "en-US"
            changes.append("bahasa terakhir diganti en-US")
    if not changes:
        changes.append("persona disesuaikan ulang")
    return p, changes, extra


def screen_size() -> tuple[int, int] | None:
    """Ukuran layar utama (Windows saja); None di platform lain."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        user32 = ctypes.windll.user32
        return (int(user32.GetSystemMetrics(0)),
                int(user32.GetSystemMetrics(1)))
    except Exception:
        return None


def grid_cell(slot: int, total: int, sw: int, sh: int,
              taskbar: int = 40) -> tuple[int, int, int, int]:
    """Matematika grid murni: (x, y, w, h) sel untuk slot 1..total.

    Kolom = ceil(akar(total)), baris = ceil(total/kolom); sel-sel
    menutupi layar tanpa tumpang tindih, 40px bawah disisakan untuk
    taskbar Windows.
    """
    total = max(1, int(total))
    slot = min(max(1, int(slot)), total)
    cols = math.ceil(math.sqrt(total))
    rows = math.ceil(total / cols)
    avail_h = max(200, sh - taskbar)
    cw, ch = max(200, sw // cols), max(200, avail_h // rows)
    return (((slot - 1) % cols) * cw, ((slot - 1) // cols) * ch, cw, ch)


def tile_browser_window(page, slot: int, total: int, log) -> bool:
    """Tempatkan jendela browser ke sel grid-nya (Windows saja).

    Hanya memindah/mengubah ukuran JENDELA via SetWindowPos — kursor OS
    tidak disentuh sama sekali. Mengembalikan True bila berhasil.
    """
    def say(msg: str) -> None:
        try:
            log(msg)
        except Exception:
            pass

    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        size = screen_size()
        if not size:
            return False
        x, y, w, h = grid_cell(slot, total, *size)
        # Judul unik agar HWND jendela ini ketemu di antara banyak
        # jendela Firefox yang terbuka bersamaan.
        token = f"ProfileBot-P{slot}-{os.getpid()}"
        try:
            page.evaluate(f"document.title = '{token}'")
        except Exception:
            pass
        time.sleep(1.0)
        user32 = ctypes.windll.user32
        found: list = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def enum_cb(hwnd, _lparam):
            try:
                n = user32.GetWindowTextLengthW(hwnd)
                if n:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    user32.GetWindowTextW(hwnd, buf, n + 1)
                    if token in buf.value:
                        found.append(hwnd)
            except Exception:
                pass
            return True

        user32.EnumWindows(enum_cb, 0)
        if not found:
            say(f"  [grid] jendela P{slot} tidak ditemukan — "
                "penataan dilewati.")
            return False
        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010
        if user32.SetWindowPos(found[0], 0, x, y, w, h,
                               SWP_NOZORDER | SWP_NOACTIVATE):
            say(f"  [grid] jendela P{slot} -> ({x},{y}) {w}x{h}.")
            return True
        say(f"  [grid] SetWindowPos gagal untuk P{slot} — lanjut tanpa grid.")
        return False
    except Exception as exc:
        say(f"  [grid] penataan dilewati: {exc}")
        return False


_MUTE_MARKER = "// ProfileBotRunner: prefs terkelola (jangan edit baris ini)"


WARM_SITES = [
    "https://www.google.com",
    "https://www.youtube.com",
    "https://www.wikipedia.org",
    "https://www.bbc.com",
    "https://www.amazon.com",
    "https://www.reddit.com",
]

_CAPTCHA_HINTS = ("captcha", "are you a robot", "not a robot",
                  "verify you are human", "unusual traffic",
                  "pastikan anda manusia", "verifikasi anda manusia")


def warm_tab_circuit(driver) -> tuple[int, int]:
    """Warming cookies di sela run (build .17): buka TAB BARU di
    browser yang sama, kunjungi situs populer, terima semua cookie
    (accept_all_cookies), lalu tutup tab-nya. Berjalan di thread
    utama run (sesuai syarat Playwright). CAPTCHA TIDAK PERNAH
    dipecahkan/dilewati secara otomatis — situs yang menampilkannya
    dilewati dan dicatat. Mengembalikan (situs_dikunjungi,
    banner_diterima). Tidak pernah melempar."""
    log = driver.log
    try:
        page = driver.context.new_page()
    except Exception as exc:
        log(f"  [warming] tab baru gagal dibuka: {exc}")
        return (0, 0)
    # Build .22 (perintah pengguna): warming WAJIB di tab baru —
    # tab script tidak pernah dinavigasi/diutak-atik sirkuit ini.
    # Tab warming ditandai di driver supaya pengawas tab
    # (close_stale_tabs) mengecualikannya: tidak dicatat sebagai
    # "tab tambahan" dan tidak ditutup olehnya.
    driver.warm_tab = page
    # Build .36: tab warming buatan runtime — jangan pernah
    # diikuti sebagai tab script oleh _adopt_new_tab.
    # (getattr: driver tiruan di suite lama tidak punya
    # atribut ini — jangan sampai warming ikut rusak.)
    _owned = getattr(driver, "_tab_owned", None)
    if _owned is not None:
        _owned.add(id(page))
    log("  [warming] tab BARU dibuka khusus warming — "
        "tab script tidak disentuh.")
    visited = accepted = 0
    try:
        for site in WARM_SITES:
            if driver.abort.is_set():
                break
            try:
                page.goto(site, wait_until="domcontentloaded",
                          timeout=30000)
            except Exception:
                log(f"  [warming] {site} tidak termuat — dilewati")
                continue
            try:
                body = (page.evaluate(
                    "() => document.body ? document.body.innerText "
                    ": ''") or "").lower()
            except Exception:
                body = ""
            if any(h in body for h in _CAPTCHA_HINTS):
                log(f"  [warming] {site}: captcha terdeteksi — "
                    "dilewati (captcha tidak pernah dipecahkan "
                    "otomatis)")
                continue
            if accept_all_cookies(page):
                accepted += 1
            visited += 1
            log(f"  [warming] hangat: {site}")
            try:
                driver._sleep_plain(2.0)
            except Exception:
                break
    finally:
        try:
            page.close()
        except Exception:
            pass
        if getattr(driver, "warm_tab", None) is page:
            driver.warm_tab = None
    log(f"  [warming] selesai: {visited} situs di tab baru, "
        f"{accepted} banner cookie diterima — tab ditutup")
    return (visited, accepted)


def prefs_browser_dasar() -> dict:
    """Pref Firefox dasar SEMUA sesi bot (build .35).

    - network.proxy.socks_remote_dns (build .24): nama host
      dituntaskan di sisi proxy, tidak bocor ke DNS lokal.
    - permissions.default.microphone/camera = 2 (build .35,
      laporan pengguna 2026-10-31): situs yang meminta
      mikrofon/kamera — mis. pencarian suara YouTube yang
      terklik makro — DITOLAK OTOMATIS oleh browser. Popup
      izin Firefox tidak pernah muncul (tidak ada yang
      menggantung menunggu klik manusia) dan tidak ada akses
      mikrofon yang terbuka. Ini setelan bawaan normal
      Firefox (nilai default izin per jenis), bukan
      mematikan API medianya."""
    return {
        "network.proxy.socks_remote_dns": True,
        # v8 (isu 3): tolak prompt izin diam-diam (nilai 2 =
        # Block, perilaku pengguna biasa di Settings Firefox).
        # BUKAN geo.enabled=false / media.navigator.permission
        # .disabled (yang terakhir justru meng-allow).
        "permissions.default.geo": 2,
        "permissions.default.desktop-notification": 2,
        "permissions.default.microphone": 2,
        "permissions.default.camera": 2,
        # Ron 8 Des 12:27: Script 4 berjalan sebagai TAB tepat
        # di samping tab YouTube di jendela yang sama.
        # open_newwindow=3: window.open/link target _blank
        # membuka TAB (bukan jendela baru). insertRelated
        # AfterCurrent=False: tab baru dari link menempel di
        # UJUNG tab bar, tidak menyela di antara tab utama
        # dan tab Script 4.
        "browser.link.open_newwindow": 3,
        "browser.tabs.insertRelatedAfterCurrent": False,
        # Ron 8 Des 12:35 (bug minimize): bot berhenti saat
        # jendela Camoufox diminimize/tidak fokus karena
        # Firefox men-throttle timer + men-suspend video di
        # latar. Matikan throttling latar supaya bot tetap
        # jalan walau jendela diminimize/tertutup program
        # lain. Pompa S4 + cek progres video di runner
        # sudah berbasis polling Python (wall-clock), bukan
        # rAF/timer halaman.
        "dom.timeout.enable_budget_timer_throttling": False,
        "dom.timeout.throttling_delay": 0,
        "dom.timeout.budget_throttling_max_delay": 0,
        "dom.min_background_timeout_value": 4,
        "dom.min_background_timeout_value_without_budget_throttling": 4,
        "dom.timeout.background_throttling_max_budget": 0,
        "media.suspend-bkgnd-video.enabled": False,
        "widget.windows.window_occlusion_tracking.enabled": False,
    }


def set_profile_muted(profile_dir, muted: bool) -> None:
    """Kelola user.js di folder profile untuk centang Sembunyikan
    Suara (build .16): media.volume_scale="0.0" — tumpukan audio dan
    kartu suara TETAP ADA (situs tetap mendeteksinya, pemeriksaan
    audio tetap lolos), hanya gain keluaran nol sehingga tidak ada
    suara yang terdengar dari perangkat pengguna. Baris lain di
    user.js tidak disentuh; file hanya diubah pada baris berpenanda
    kami. Semua kegagalan diabaikan."""
    try:
        d = Path(profile_dir)
        d.mkdir(parents=True, exist_ok=True)
        f = d / "user.js"
        lines = []
        if f.exists():
            lines = [ln for ln in f.read_text(
                encoding="utf-8", errors="ignore").splitlines()
                if "media.volume_scale" not in ln
                and _MUTE_MARKER not in ln]
        if muted:
            lines.append(_MUTE_MARKER)
            lines.append('user_pref("media.volume_scale", "0.0");')
        if lines:
            f.write_text("\n".join(lines) + "\n", encoding="utf-8")
        elif f.exists():
            f.unlink()
    except Exception:
        pass


def classify_page_closed(driver, exc):
    """Bedakan tutup browser yang diniatkan script dari yang tak
    terduga (build .21, kasus P3: tutup tepat setelah LOOP 1 mulai).

    Sebelum .21, SEMUA pengecualian 'has been closed' dihitung
    'script menutup browser — dituruti' dan slot dianggap tuntas —
    termasuk crash browser / proses mati sendiri, yang tidak pernah
    memberi perintah tutup. Sekarang hanya tutup eksplisit
    (tabs.close tab terakhir / evaluate window.close di loop yang
    sama) yang dihitung tuntas; sisanya = kegagalan browser yang
    dicoba ulang pemanggil dengan proxy/profile baru.
    Mengembalikan ("script_closed" | "browser_closed", pesan log)."""
    try:
        # B8: "sejak loop mulai" = loop_started (direset tiap loop),
        # bukan session_started.
        elapsed = time.time() - getattr(
            driver, "loop_started", driver.run_started)
    except Exception:
        elapsed = -1
    try:
        remaining = len(driver.context.pages)
    except Exception:
        remaining = -1
    detail = (f"browser tertutup (pengecualian: {type(exc).__name__}; "
              f"{elapsed:.1f}s sejak loop mulai; "
              f"sisa tab konteks: {remaining}; "
              f"tutup-eksplisit-script: "
              f"{bool(getattr(driver, 'closed_by_script', False))})")
    if getattr(driver, "closed_by_script", False):
        return "script_closed", detail
    return "browser_closed", detail


def _persona_ringkas(cur: dict) -> dict:
    """Ringkas persona EFEKTIF untuk pemanggil (penghitung
    gagal_mobile UI memakai ini, bukan undian)."""
    p = (cur or {}).get("persona") or {}
    return {"mobile": p.get("mobile"), "os": p.get("os"),
            "device": p.get("device")}


def run_flow(*, combined: str, sources: dict, proxy_url: str,
             exit_ip: str, loops: int, headless: bool,
             profile_dir=None, log_sink=None, stop_event=None,
             log_fp=None, locale=None, persona: dict | None = None,
             grid_slot: int | None = None,
             grid_total: int = 1, tag: str = "",
             human: bool = False, pixelscan: str = "report",
             tab_timeout_s: int = 600,
             stuck_timeout_s: int = STUCK_THRESHOLD_S,
             mute_audio: bool = False,
             warm_between: bool = False,
             s4_tab: bool = False) -> dict:
    """Jalankan naskah master `loops` kali dalam satu konteks Camoufox
    persisten (relay lokal + geo dari exit IP + persona).

    persona: dict {"os", "screen", "locale", "mobile", "locale_ip"}
    — pilihan "acak" sudah diundi pemanggil. grid_slot/grid_total:
    penataan jendela otomatis (Windows, non-headless); None =
    perilaku lama. tag: identitas profile di semua baris log.
    human: human behavior acak di level driver.
    pixelscan: "off" | "report" (laporkan, tetap jalan) | "strict"
    (tidak hijau -> PERBAIKI SENDIRI di IP yang sama, maks 5x:
    tangga apply_pixelscan_repair; tetap merah -> profile ditutup
    dan pemanggil mengganti IP/profile).
    tab_timeout_s: tab yang dianggurkan (tidak jadi tab aktif)
    lebih lama dari ini ditutup otomatis (build .36: bawaan
    600 detik = 10 menit, perintah pengguna; sebelum .36
    batasnya 5 menit dihitung sejak tab terbuka). Fokus tab
    mengikuti script: tab baru diikuti, perpindahan script
    dihormati, tidak ada paksa balik ke tab pertama.
    stuck_timeout_s: halaman/script tidak maju lebih lama dari
    ini saat loop berjalan -> refresh + mulai ulang script dari
    awal loop (build .33; maks STUCK_MAX_RECOVERY kali per sesi,
    lalu hasil "stuck" diserahkan ke pemanggil). 0 = nonaktif.
    warm_between: di antara putaran, buka tab baru untuk warming
    cookies (warm_tab_circuit) di browser yang sama.

    Mengembalikan dict {"ok", "fail", "pixelscan", "aborted",
    "abort_reason", "script_closed", "ended"}. ended "browser_closed"
    = halaman tertutup tanpa perintah tutup script (crash/proses
    mati) — pemanggil mencoba ulang. ended "captcha" = halaman
    blokir Google (/sorry/) terdeteksi saat run — loop dihentikan
    dan pemanggil/GUI WAJIB menangani captcha via probe YouTube
    (anticaptcha.handle_captcha: IP TIDAK di-FLAG; dipertahankan
    bila YT bisa dibuka, rotasi tanpa FLAG bila tidak); captcha
    TIDAK PERNAH dipecahkan/dilewati otomatis. ended "stuck" =
    halaman stuck
    berulang (pemulihan habis). Batas run 90 menit (RUN_CAP_SECONDS)
    dihitung per SESI (session_started, di-set sekali di awal
    run_flow), BUKAN per loop — run 9 loop tidak bisa berjalan
    9x90 menit. Kegagalan membuka browser dilempar sebagai
    pengecualian."""
    own_log = log_fp is None and log_sink is None
    if own_log:
        log_fp = RUN_LOG.open("a", encoding="utf-8")
    relay = SocksRelay(proxy_url).start()
    manager = None
    try:
        from camoufox import DefaultAddons
        from camoufox.sync_api import Camoufox

        cur = {"persona": dict(persona or {}),
               "locale": locale,
               "profile_dir": profile_dir or PROFILE_DIR,
               "config_extra": {}}
        orig_profile_dir = cur["profile_dir"]

        def _open_session(repair_note: str = ""):
            # Build .36: persona hasil undian dibekukan per
            # profile; sesi berikutnya memakai persona tersimpan.
            cur["persona"], _beku = persona_beku(
                cur["profile_dir"], cur["persona"])
            cur["persona_beku"] = _beku
            p = cur["persona"]
            os_choice = p.get("os") or "windows"
            mobile = p.get("mobile") or None
            scr = p.get("screen")
            virtual_note = ""
            if sys.platform != "win32":
                # Linux: paksa env virtual display via anticaptcha
                # (CAMOUFOX_VIRTUAL_DISPLAY_SIZE=1920x1080) dan
                # periksa launch — tanpa ini display virtual jatuh
                # ke 1x1 dan semua gerakan mouse ter-clamp ke (0,0)
                # (akar masalah v12). require_virtual_flag=False:
                # launch in-process Camoufox tidak memakai flag
                # CLI "--virtual" (itu jalur Xvfb launch.py) —
                # yang diperiksa di sini hanya env-nya.
                # Windows: TIDAK ADA Xvfb — dilewati total.
                venv = anticaptcha.virtual_display_env()
                os.environ["CAMOUFOX_VIRTUAL_DISPLAY_SIZE"] = \
                    venv["CAMOUFOX_VIRTUAL_DISPLAY_SIZE"]
                vok, vmsg = anticaptcha.check_virtual_launch(
                    env=venv, require_virtual_flag=False)
                if not vok:
                    raise RuntimeError(
                        "Launch virtual display ditolak: " + vmsg)
                virtual_note = f". {vmsg}"
            fp_pin, fp_status = muat_atau_buat_fingerprint(
                cur["profile_dir"], os_choice, scr, mobile)
            # v8 geo: geoip dari exit IP (timezone/locale/
            # geolocation/WebRTC satu paket). Bila paket
            # camoufox[geoip] tidak ada / lookup gagal, fallback
            # mapping negara proxy di bawah — run tidak gagal.
            _geo_tz, _geo_loc, _geo_lat, _geo_lon = geo_fallback_for(
                p.get("country_code"), cur["locale"] or p.get("locale"))
            cur["geo_note"] = (
                f"geoip exit IP {exit_ip} (fallback {_geo_tz}/"
                f"{_geo_loc})")
            cam_kwargs = dict(
                headless=headless,
                persistent_context=True,
                # Tahap 12-R3: timeout launch 90 dtk (bawaan
                # Playwright 180 dtk membakar 3 menit per launch
                # macet; 11x di tahap 12). Dengan antrean launch
                # maks 2 bersamaan, launch sehat jauh di bawah
                # ini; yang macet gagal cepat dan di-retry.
                timeout=LAUNCH_TIMEOUT_MS,
                user_data_dir=str(cur["profile_dir"]),
                proxy={"server": relay.local_url},
                geoip=exit_ip,
                os=os_choice,
                exclude_addons=[DefaultAddons.UBO],
                # v8: humanize launch MATI — kurva mouse sendiri
                # adalah satu-satunya lapisan pembentuk jalur
                # (jalur UI.Vision tidak terjangkau humanize
                # launcher; melapis keduanya = jalur ganda).
                humanize=False,
                i_know_what_im_doing=True,
                # Pref dasar bersama (build .35): DNS dituntaskan
                # di sisi proxy (build .24) + mikrofon/kamera
                # ditolak otomatis tanpa popup izin — lihat
                # prefs_browser_dasar().
                firefox_user_prefs=prefs_browser_dasar(),
            )
            if fp_pin is not None:
                cam_kwargs["fingerprint"] = fp_pin
            if scr and fp_status != "gagal":
                from camoufox.fingerprints import Screen
                w0, h0 = int(scr[0]), int(scr[1])
                cam_kwargs["screen"] = Screen(min_width=w0, max_width=w0,
                                              min_height=h0, max_height=h0)
            cfg_extra = dict(cur["config_extra"])
            if mobile:
                # Build .36: UA/platform/touch datang dari
                # fingerprint mobile selaras; config hanya untuk
                # tambahan tangga perbaikan Pixelscan. Viewport
                # emulation (Playwright) membuat innerWidth/DPR/
                # pointer-coarse ikut ponsel — tanpa ini jendela
                # desktop meng-clamp inner ke ~500px dan DPR 1.
                if cfg_extra:
                    cam_kwargs["config"] = cfg_extra
                mw, mh = ((int(scr[0]), int(scr[1])) if scr
                          else (412, 915))
                cam_kwargs["viewport"] = {
                    "width": mw, "height": max(mh - 110, 200)}
                cam_kwargs["device_scale_factor"] = float(
                    p.get("dpr") or 2.625)
                cam_kwargs["has_touch"] = True
                cam_kwargs["is_mobile"] = True
                if not headless:
                    # v8: jendela mobile dijepit ke layar host
                    # (Windows kecil 1366x768 tidak terpotong);
                    # viewport emulasi tetap ukuran ponsel agar
                    # selaras fingerprint.
                    _host = screen_size() or (1920, 1080)
                    _ww = min(mw, max(320, _host[0] - 20))
                    _wh = min(mh, max(320, _host[1] - 40))
                    cam_kwargs["window"] = (_ww, _wh)
                    if (_ww, _wh) != (mw, mh):
                        cur["window_note"] = (
                            f"jendela mobile dijepit ke "
                            f"{_ww}x{_wh} (layar host "
                            f"{_host[0]}x{_host[1]}); viewport "
                            f"emulasi tetap {mw}x{max(mh - 110, 200)}")
            elif cfg_extra:
                cam_kwargs["config"] = cfg_extra
            use_grid = grid_slot is not None and not headless \
                and not mobile
            if use_grid:
                size = screen_size()
                if size:
                    _gx, _gy, gw, gh = grid_cell(grid_slot, grid_total,
                                                 *size)
                    cam_kwargs["window"] = (gw, gh)
                else:
                    use_grid = False
            if not headless and "window" not in cam_kwargs:
                cam_kwargs["window"] = (1000, 500)
            if cur["locale"]:
                cam_kwargs["locale"] = cur["locale"]
            set_profile_muted(cur["profile_dir"], mute_audio)
            _t_launch = time.time()

            def _pre_log(msg):
                try:
                    if log_fp is not None:
                        log_fp.write(msg + "\n")
                        log_fp.flush()
                except Exception:
                    pass
                print(msg, flush=True)

            def _geo_fallback():
                # Fallback geo mapping negara proxy.
                cam_kwargs.pop("geoip", None)
                cam_kwargs["timezone_id"] = _geo_tz
                cam_kwargs["geolocation"] = {
                    "latitude": _geo_lat, "longitude": _geo_lon,
                    "accuracy": 100}
                cam_kwargs["locale"] = _geo_loc
                cur["geo_note"] = (
                    f"fallback mapping negara proxy "
                    f"({_geo_tz}/{_geo_loc}) — geoip gagal")

            # Perbaikan tahap 8b: retry launch di dalam runner
            # (timeout launch tidak lagi membunuh sesi).
            mgr, context = launch_camoufox_with_retry(
                cam_kwargs, cur["profile_dir"], _pre_log,
                camoufox_cls=Camoufox, geo_fallback=_geo_fallback)
            cur["launch_s"] = round(time.time() - _t_launch, 1)
            page = context.pages[0] if context.pages else context.new_page()
            if mobile:
                # v8: verifikasi viewport deterministik — inner
                # harus sama ukuran ponsel persona; catat nilai
                # terbaca ke log sesi.
                try:
                    _iw = page.evaluate("() => window.innerWidth")
                    _ih = page.evaluate("() => window.innerHeight")
                    _sh = page.evaluate("() => screen.height")
                    _dpr = page.evaluate(
                        "() => window.devicePixelRatio")
                    cur["mobile_verify"] = (
                        f"inner={_iw}x{_ih} screen_h={_sh} "
                        f"dpr={_dpr}")
                    if _iw and int(_iw) != mw:
                        page.set_viewport_size(
                            {"width": mw,
                             "height": max(mh - 110, 200)})
                        cur["mobile_verify"] += (
                            " -> viewport disamakan ke ponsel")
                except Exception:
                    pass
            drv = UivDriver(context, page, sources, log_fp, log_sink)
            # Eskalasi v4 tahap terakhir membunuh proses browser
            # profile ini — watchdog perlu tahu direktorinya.
            drv.profile_dir = str(cur["profile_dir"])
            drv.mobile = bool(mobile)
            drv.tag = tag or ""
            drv.human = bool(human)
            drv.rng = random.Random(f"{tag}-{time.time()}")
            if use_grid:
                tile_browser_window(page, grid_slot, grid_total, drv.log)
            res_txt = (f"{scr[0]}x{scr[1]}" if scr
                       else "(acak bawaan Camoufox)")
            drv.log(f"persona: device={p.get('device') or 'desktop'} "
                    f"OS={mobile or os_choice} "
                    f"browser={browser_label(p)} "
                    f"resolusi={res_txt} "
                    f"bahasa={cur['locale'] or '(bawaan)'} "
                    f"grid={'ya' if use_grid else 'tidak'}"
                    + (" (persona beku dari profile)"
                       if cur.get("persona_beku") else
                       " (persona diundi sesi ini, dibekukan ke "
                       "profile)" if p.get("acak") else "")
                    + (f" mobile={mobile} (fingerprint ponsel "
                       "selaras)" if mobile else "")
                    + (". human behavior acak: AKTIF" if human else "")
                    + f". fingerprint: "
                      f"{FP_STATUS_TEXT.get(fp_status, fp_status)}"
                    + repair_note + virtual_note
                    + f". geo: {cur.get('geo_note', '-')}"
                    + (f". {cur['window_note']}"
                       if cur.get("window_note") else "")
                    + (f". verifikasi mobile: "
                       f"{cur['mobile_verify']}"
                       if cur.get("mobile_verify") else "")
                    + f". launch {cur.get('launch_s', '?')}s")
            return mgr, drv

        verdict = None
        repair_level = 0
        # v8 fase gerbang berbatas keras: maks 3 cek, total
        # <=180 dtk per profile; sesudah batas run LANJUT dengan
        # peringatan tercatat. Kebijakan mobile eksplisit:
        # persona mobile dicek sekali mode report-efektif
        # (Pixelscan nyaris selalu merah untuk mobile) lalu
        # script tetap jalan sebagai mobile.
        gate_start = time.time()
        gate_deadline = gate_start + PIXELSCAN_GATE_BUDGET_S
        checks_done = 0
        unknown_retries = 0
        repair_seq = (2, 4)  # level perbaikan yang benar-benar mengubah persona
        repair_idx = 0
        manager, driver = _open_session()
        # _stopper dimulai SEBELUM gerbang: Berhenti responsif
        # selama cek Pixelscan (v8).
        if stop_event is not None:
            def _stopper_gate():
                stop_event.wait()
                if not driver.abort.is_set():
                    driver.abort_reason = "dihentikan pengguna"
                    driver.log("  [run] perintah berhenti diterima "
                               "— menghentikan...")
                    driver.abort.set()
            threading.Thread(target=_stopper_gate,
                             daemon=True).start()
        # Watchdog fase gerbang: kemajuan cek basi >60 dtk ->
        # tandai timeout gerbang (poll2 berhenti, run lanjut
        # dengan peringatan / dibatalkan sesuai abort).
        gate_done = threading.Event()
        def _gate_watchdog():
            while not gate_done.wait(5):
                if driver.abort.is_set():
                    return
                stale = time.time() - getattr(
                    driver, "_gate_last_progress", gate_start)
                if stale > GATE_STALE_RECOVERY_S:
                    driver._gate_timed_out = True
                    driver.log(
                        "  [gerbang] cek Pixelscan tidak maju "
                        f">{GATE_STALE_RECOVERY_S}s — recovery: "
                        "cek dihentikan, run lanjut dengan "
                        "peringatan tercatat.")
                    return
        threading.Thread(target=_gate_watchdog,
                         daemon=True).start()
        try:
            while True:
                page = driver.page
                if pixelscan == "off":
                    break
                if stop_event is not None and stop_event.is_set():
                    return {"ok": 0, "fail": 0,
                            "pixelscan": verdict,
                            "aborted": True,
                            "abort_reason": "dihentikan pengguna",
                            "script_closed": False,
                            "ended": "abort",
                            "persona_efektif": _persona_ringkas(cur)}
                if checks_done >= PIXELSCAN_MAX_CHECKS or \
                        time.time() >= gate_deadline:
                    driver.log(
                        "Gerbang Pixelscan: batas fase tercapai "
                        f"({checks_done} cek, "
                        f"{int(time.time() - gate_start)}s) — "
                        "run LANJUT dengan peringatan tercatat "
                        f"(verdict terakhir: {verdict}).")
                    break
                is_mobile = bool(cur["persona"].get("mobile"))
                checks_done += 1
                verdict, findings = pixelscan_check(
                    page, driver.log, driver=driver,
                    timeout_s=PIXELSCAN_CHECK_TIMEOUT_S,
                    stop_event=stop_event,
                    budget_deadline=gate_deadline,
                    check_label=f"cek {checks_done}/"
                                f"{PIXELSCAN_MAX_CHECKS}")
                if verdict == "dibatalkan":
                    return {"ok": 0, "fail": 0,
                            "pixelscan": verdict,
                            "aborted": True,
                            "abort_reason": "dihentikan pengguna",
                            "script_closed": False,
                            "ended": "abort",
                            "persona_efektif": _persona_ringkas(cur)}
                if verdict == "hijau":
                    if pixelscan == "strict":
                        driver.log("Gerbang Pixelscan: HIJAU — "
                                   "script dijalankan.")
                    break
                if pixelscan != "strict":
                    break
                if is_mobile:
                    driver.log(
                        "Gerbang Pixelscan: kebijakan mobile — "
                        f"verdict {verdict} dicatat, script tetap "
                        "jalan sebagai persona mobile (mobile "
                        "nyaris selalu merah di Pixelscan; gerbang "
                        "strict tidak memblokir mobile).")
                    break
                if verdict == "tidak-diketahui":
                    if unknown_retries < 1:
                        unknown_retries += 1
                        driver.log(
                            "Gerbang Pixelscan: verdict "
                            "tidak-diketahui (pemindai tidak "
                            "menjawab) — 1x retry tanpa mengubah "
                            "persona.")
                        continue
                    driver.log(
                        "Gerbang Pixelscan: tidak-diketahui "
                        "sesudah retry — run LANJUT dengan "
                        "peringatan tercatat (bukan merah).")
                    break
                # merah: tangga perbaikan berbatas
                if repair_idx >= len(repair_seq):
                    driver.log(
                        "Gerbang Pixelscan: tetap MERAH sesudah "
                        "tangga perbaikan habis — run LANJUT "
                        "dengan peringatan tercatat (bukan "
                        "blokir abadi).")
                    break
                repair_level = repair_seq[repair_idx]
                repair_idx += 1
                new_p, changes, extra = apply_pixelscan_repair(
                    cur["persona"], repair_level, findings,
                    exit_ip)
                if new_p.pop("_fresh_profile", False):
                    cur["profile_dir"] = Path(
                        str(orig_profile_dir) + "-perbaikan")
                cur["persona"] = new_p
                if new_p.get("locale"):
                    cur["locale"] = new_p["locale"]
                cur["config_extra"].update(extra)
                driver.log(
                    f"Perbaikan Pixelscan {repair_idx}/"
                    f"{len(repair_seq)} (level {repair_level}): "
                    f"{'; '.join(changes)} — memuat ulang "
                    "profile.")
                try:
                    manager.__exit__(None, None, None)
                except Exception:
                    pass
                manager = None
                if time.time() >= gate_deadline:
                    driver.log(
                        "Gerbang Pixelscan: anggaran waktu habis "
                        "sebelum sesi perbaikan dibuka — run "
                        "LANJUT dengan peringatan tercatat.")
                    manager, driver = _open_session(
                        " (lanjut sesudah batas gerbang)")
                    break
                manager, driver = _open_session(
                    f" (perbaikan Pixelscan {repair_idx}/"
                    f"{len(repair_seq)})")
                driver._gate_last_progress = time.time()
                driver._gate_timed_out = False
                # stopper lama menunjuk driver lama; pasang ulang
                if stop_event is not None:
                    def _stopper_gate2(drv=driver):
                        stop_event.wait()
                        if not drv.abort.is_set():
                            drv.abort_reason = "dihentikan pengguna"
                            drv.abort.set()
                    threading.Thread(target=_stopper_gate2,
                                     daemon=True).start()
        finally:
            gate_done.set()
        # Persona dibekukan hanya sesudah gerbang selesai
        # (hijau / mobile-report / lanjut-peringatan).
        bekukan_persona_lolos(cur["profile_dir"], cur["persona"])
        cur["persona"].pop("_repair", None)
        driver.log(
            f"Fase gerbang selesai: {checks_done} cek, "
            f"{int(time.time() - gate_start)}s, verdict="
            f"{verdict}; persona efektif dibekukan ke profile.")

        threading.Thread(target=proxy_watchdog,
                         args=(driver, proxy_url, exit_ip),
                         daemon=True).start()
        if stuck_timeout_s:
            threading.Thread(target=stuck_watchdog,
                             args=(driver, float(stuck_timeout_s)),
                             daemon=True).start()
        if tab_timeout_s:
            threading.Thread(target=_tab_watcher,
                             args=(driver, float(tab_timeout_s)),
                             daemon=True).start()

        driver.log(f"=== run mulai: loops={loops} exit={exit_ip} "
                   f"headless={headless} "
                   f"profile={cur['profile_dir']} ===")
        driver.log("file data aktif: "
                   + (", ".join(sorted(sources)) or "(tidak ada)"))
        ok = fail = 0
        completed_all = False
        browser_closed = None  # detail tutup tak terduga (build .21)
        stuck_dead = False     # stuck berulang, pemulihan habis (.33)
        captcha_dead = False   # halaman blokir Google terdeteksi
        # B8: session_started di-set SEKALI di sini (awal run) dan
        # TIDAK PERNAH direset di dalam loop — _guard() memakai
        # nilai ini untuk cap sesi 90 menit.
        driver.session_started = time.time()
        if WATCH_FRACTION_MARKER in combined:
            driver.log("  [runtime] tonton video 50-80% durasi: AKTIF")
        else:
            driver.log("  [runtime] tonton video 50-80% durasi: TIDAK "
                       "AKTIF — blok watchSeconds tidak ditemukan, "
                       "video ditonton penuh (cek macro 2.yt)")
        if ADCLICK_WINDOW_MARKER in combined:
            driver.log("  [runtime] jendela cek iklan 3.click 15 dtk: "
                       "AKTIF")
        else:
            driver.log("  [runtime] jendela cek iklan 3.click 15 dtk: "
                       "TIDAK AKTIF — jangkar minWaitSeconds tidak "
                       "ditemukan/unik (cek macro 3.click)")
        if ADCLICK_WATCH_MARKER in combined:
            driver.log("  [runtime] cek iklan mid-roll 3.click saat "
                       "menonton: AKTIF")
        else:
            driver.log("  [runtime] cek iklan mid-roll 3.click saat "
                       "menonton: TIDAK AKTIF — jangkar watchTick "
                       "tidak ditemukan/unik (cek macro 3.click)")
        if ADLURE_MARKER in combined:
            driver.log("  [runtime] mancing iklan 3.click (reload "
                       "bila slot kosong): AKTIF")
        else:
            driver.log("  [runtime] mancing iklan 3.click (reload "
                       "bila slot kosong): TIDAK AKTIF — jangkar "
                       "blok no-ad tidak ditemukan/unik "
                       "(cek macro 3.click)")
        if YT_RANDOM_MARKER in combined:
            driver.log("  [runtime] jumlah video 2.yt acak 1-3: AKTIF")
        else:
            driver.log("  [runtime] jumlah video 2.yt acak 1-3: TIDAK "
                       "AKTIF — jangkar totalVideos tidak "
                       "ditemukan/unik (cek macro 2.yt)")
        if YT_NO_VOICE_MARKER in combined:
            driver.log("  [runtime] hilangkan tombol pencarian suara "
                       "2.yt: AKTIF")
        else:
            driver.log("  [runtime] hilangkan tombol pencarian suara "
                       "2.yt: TIDAK AKTIF — jangkar searchLocator "
                       "tidak ditemukan/unik (cek macro 2.yt)")
        if CLICK_BALANCE_MARKER in combined:
            driver.log("  [runtime] 3.click rata antar channel "
                       "(pilih channel dulu baru video): AKTIF")
        else:
            driver.log("  [runtime] 3.click rata antar channel "
                       "(pilih channel dulu baru video): TIDAK AKTIF "
                       "— peta videomusic_channels.json tidak ada "
                       "atau jangkar pick tidak ditemukan/unik "
                       "(cek macro 3.click)")
        if YT_SEARCH_FIX_MARKER in combined:
            driver.log("  [runtime] deteksi hasil pencarian 2.yt "
                       "(durasi badge-shape): AKTIF")
        else:
            driver.log("  [runtime] deteksi hasil pencarian 2.yt "
                       "(durasi badge-shape): TIDAK AKTIF — jangkar "
                       "selector durasi tidak ditemukan/unik "
                       "(cek macro 2.yt)")
        if MOUSE_V2_MARKER in combined:
            driver.log("  [runtime] gerak kursor v13-fix2b "
                       "(2.yt + 3.click): AKTIF")
        else:
            driver.log("  [runtime] gerak kursor v13-fix2b: TIDAK "
                       "AKTIF — humanMouseMove lama tidak ditemukan "
                       "persis (cek macro 2.yt/3.click)")
        if NO_TELEPORT_MARKER in combined:
            driver.log("  [runtime] kursor tanpa teleport "
                       "(3.click): AKTIF")
        else:
            driver.log("  [runtime] kursor tanpa teleport: TIDAK "
                       "AKTIF — situs b.mouse.move tidak ditemukan "
                       "(cek macro 3.click)")
        if CLICK_STAGE2_MARKER in combined:
            driver.log("  [runtime] perbaiki matchedVideo Tahap 2 "
                       "(3.click): AKTIF")
        else:
            driver.log("  [runtime] perbaiki matchedVideo Tahap 2: "
                       "TIDAK AKTIF — jangkar tidak ditemukan/unik "
                       "(cek macro 3.click)")
        if KW_ROTATION_MARKER in combined:
            _kr = LAST_KEYWORD_ROTATION
            driver.log(f"  [runtime] rotasi keyword niche 2.yt "
                       f"(niche: {_kr.get('niche')}, pool "
                       f"{_kr.get('pool')} kata): AKTIF")
        else:
            driver.log("  [runtime] rotasi keyword niche: TIDAK "
                       "AKTIF — CSV niche tidak ada atau jangkar "
                       "pick tidak ditemukan/unik (cek macro 2.yt)")
        if TARGET_RECENCY_MARKER in combined:
            driver.log("  [runtime] hindari target 3.click yang "
                       "baru dipakai: AKTIF")
        else:
            driver.log("  [runtime] hindari target baru dipakai: "
                       "TIDAK AKTIF — injeksi channel balance "
                       "tidak jalan (cek macro 3.click)")
        if AD_MARKER_MARKER in combined:
            driver.log("  [runtime] penanda jeda iklan 3.click "
                       "(.ytp-ad-marker): AKTIF")
        else:
            driver.log("  [runtime] penanda jeda iklan: TIDAK "
                       "AKTIF — jangkar watchTick tidak ditemukan/"
                       "unik (cek macro 3.click)")
        if AGRE_JITTER_MARKER in combined:
            driver.log("  [runtime] jeda acak 1.agre: AKTIF")
        else:
            driver.log("  [runtime] jeda acak 1.agre: TIDAK AKTIF "
                       "— jeda tetap tidak ditemukan (cek macro "
                       "1.agre)")
        if YT_V9_MARKER in combined:
            driver.log("  [runtime] 2.yt v9 (pilihan berbobot + "
                       "hover thumbnail + saran pencarian + retry "
                       "keyword + tonton currentTime + interaksi "
                       "player): AKTIF")
        else:
            driver.log("  [runtime] 2.yt v9: TIDAK AKTIF — satu "
                       "jangkar 2.yt tidak ditemukan/unik (cek "
                       "macro 2.yt)")
        if MOBILE_YT_MARKER in combined:
            driver.log("  [runtime] dukungan YouTube mobile "
                       "(persona Android): AKTIF")
        else:
            driver.log("  [runtime] dukungan YouTube mobile: "
                       "TIDAK AKTIF — jangkar selector mobile "
                       "tidak ditemukan (cek macro 2.yt/3.click)")
        # v8 fail-fast mobile: persona mobile + makro 2.yt/3.click
        # tanpa patch mobile = selector desktop di m.youtube.com
        # (loop polling tanpa hasil). Berhenti segera dengan
        # alasan jelas, sebut patch yang gugur per nama.
        _patch_status = mobile_yt_patch_status(combined)
        _missing = [n for n, okk in _patch_status if not okk]
        if _patch_status:
            driver.log("  [runtime] patch mobile per nama: "
                       + ", ".join(f"{n}={'OK' if okk else 'GUGUR'}"
                                   for n, okk in _patch_status))
        if cur["persona"].get("mobile") and _missing:
            driver.log(
                "FAIL-FAST mobile: patch YouTube mobile tidak "
                f"terpasang ({', '.join(_missing) or 'penanda'}) "
                "— run dihentikan segera agar tidak berputar "
                "dengan selector desktop di m.youtube.com.")
            return {"ok": 0, "fail": 0, "pixelscan": verdict,
                    "aborted": False, "abort_reason": "",
                    "script_closed": False,
                    "ended": "mobile_patch_gagal",
                    "persona_efektif": _persona_ringkas(cur)}
        if uiv_script4.REFER_MARKER in combined:
            driver.log("  [runtime] Script 4 (makro 4.refer di "
                       "daftar): AKTIF")
        elif not s4_tab:
            driver.log("  [runtime] Script 4 tab: nonaktif di "
                       "jalur ini (tanpa --s4-tab) — jalur "
                       "paket/UI selalu mengaktifkan tab; VM "
                       "memakai fase direct terpisah.")
        if s4_tab:
            _s4_tab_start(driver, combined, locale=cur["locale"],
                          exit_ip=exit_ip)
        for i in range(1, loops + 1):
            if driver.abort.is_set():
                driver.log(f"Berhenti sebelum loop {i}: "
                           f"{driver.abort_reason}")
                break
            if getattr(driver, "captcha_detected", False):
                driver.log(f"Berhenti sebelum loop {i}: CAPTCHA "
                           "TERDETEKSI di loop sebelumnya.")
                captcha_dead = True
                break
            # B8: yang direset per loop hanya loop_started
            # (deteksi stuck / "sejak loop mulai") — BUKAN
            # session_started.
            driver.loop_started = time.time()
            driver.run_started = driver.loop_started
            driver.closed_by_script = False
            driver.log(f"===== LOOP {i}/{loops} =====")
            driver.loop_active = True
            driver.mark_progress()
            putus = None  # script_closed|browser_closed|stuck|abort
            while True:
                ctx = quickjs.Context()
                driver.bind(ctx)
                ctx.eval(PRELUDE)
                try:
                    ctx.eval(combined)
                    ok += 1
                    driver.log(f"===== LOOP {i}/{loops} SELESAI =====")
                    break
                except Exception as exc:
                    if getattr(driver, "captcha_detected", False):
                        # Halaman blokir Google (/sorry/) terdeteksi
                        # lewat _guard/_goto: hentikan run —
                        # ended="captcha" supaya pemanggil mem-probe
                        # YouTube (Ron 8 Des 2026: IP TIDAK di-FLAG;
                        # dipertahankan bila YT bisa dibuka, rotasi
                        # tanpa FLAG bila tidak). Captcha TIDAK
                        # PERNAH dipecahkan.
                        fail += 1
                        captcha_dead = True
                        driver.log(
                            f"===== LOOP {i} GAGAL: halaman "
                            f"blokir/captcha terdeteksi "
                            f"({driver.captcha_evidence}) — run "
                            "dihentikan; probe YouTube menentukan "
                            "IP dipertahankan atau rotasi =====")
                        putus = "captcha"
                        break
                    if driver.stuck_requested:
                        # Build .33: stuck_watchdog menandai halaman
                        # tidak maju > stuck_timeout_s — refresh dan
                        # ulangi script dari AWAL loop ini, maks
                        # STUCK_MAX_RECOVERY kali per sesi.
                        driver.stuck_requested = False
                        if driver.stuck_recoveries \
                                >= STUCK_MAX_RECOVERY:
                            fail += 1
                            stuck_dead = True
                            driver.log(
                                f"===== LOOP {i} GAGAL: halaman "
                                f"stuck berulang — "
                                f"{STUCK_MAX_RECOVERY}x pemulihan "
                                "tidak menolong; sesi diserahkan "
                                "ke pemanggil =====")
                            putus = "stuck"
                            break
                        driver.stuck_recoveries += 1
                        cara = _recover_stuck_page(driver)
                        driver.log(
                            f"  [stuck] pemulihan "
                            f"{driver.stuck_recoveries}/"
                            f"{STUCK_MAX_RECOVERY}: {cara} — "
                            f"script diulang dari awal LOOP {i}.")
                        if cara.startswith("gagal total"):
                            fail += 1
                            browser_closed = cara
                            putus = "browser_closed"
                            break
                        # B8: pemulihan stuck mereset loop_started
                        # saja — session_started TIDAK disentuh.
                        driver.loop_started = time.time()
                        driver.run_started = driver.loop_started
                        driver.closed_by_script = False
                        driver.mark_progress()
                        continue
                    if driver.page_is_closed() \
                            or "has been closed" in str(exc):
                        kind, detail = classify_page_closed(driver, exc)
                        if kind == "script_closed":
                            # Tutup eksplisit script (catatan
                            # pengguna: turuti) — dianggap tuntas.
                            driver.script_closed = True
                            ok += 1
                            driver.log(
                                f"===== LOOP {i}/{loops} SELESAI "
                                "(script menutup browser — dituruti) "
                                "=====")
                            putus = "script_closed"
                            break
                        # Tutup tak terduga (crash / proses mati):
                        # BUKAN tuntas — hentikan loop, pemanggil
                        # mencoba ulang dengan proxy/profile baru
                        # (bukan lanjut ke loop berikutnya dengan
                        # halaman yang sudah tertutup).
                        fail += 1
                        browser_closed = detail
                        driver.log(
                            f"===== LOOP {i}/{loops} GAGAL: "
                            f"browser tertutup tak terduga — {detail} "
                            "=====")
                        putus = "browser_closed"
                        break
                    fail += 1
                    driver.log(f"===== LOOP {i} GAGAL: {exc} =====")
                    try:
                        shot = Path(tempfile.gettempdir()) / \
                            f"uiv_loop{i}_error.png"
                        driver.page.screenshot(path=str(shot))
                        driver.log(f"screenshot kegagalan: {shot}")
                    except Exception:
                        pass
                    if driver.abort.is_set():
                        putus = "abort"
                    break
            driver.loop_active = False
            # Tekanan protokol terukur per loop (perbaikan 12
            # browser): jumlah panggilan per kategori + interval
            # sig adaptif saat ini.
            try:
                _pc = driver.proto_calls
                driver.log(
                    f"  [proto] loop {i}: sig={_pc['sig']} "
                    f"consent={_pc['consent']} find={_pc['find']} "
                    f"evaluate={_pc['evaluate']} "
                    f"interval_sig={driver._sig_interval:.0f}s")
            except Exception:
                pass
            if getattr(driver, "captcha_detected", False):
                # Macro selesai tepat setelah navigasi ke halaman
                # blokir (tanpa binding/sleep sesudahnya yang
                # memicu _guard): tetap hentikan dengan
                # ended="captcha".
                captcha_dead = True
            if putus is not None:
                break
            if captcha_dead:
                break
            if i == loops:
                completed_all = True
            if i < loops:
                if warm_between and not driver.abort.is_set():
                    driver.log("— warming cookies di sela putaran "
                               "(tab baru) —")
                    try:
                        warm_tab_circuit(driver)
                    except Exception as exc:
                        driver.log(f"  [warming] terlewat: {exc}")
                    driver._sleep(5000)
                else:
                    driver._sleep(20000)
        if captcha_dead:
            driver.log(f"RINGKASAN: berhasil={ok} gagal={fail}")
            return {"ok": ok, "fail": fail, "pixelscan": verdict,
                    "aborted": bool(driver.abort.is_set()),
                    "abort_reason": driver.abort_reason,
                    "script_closed": False, "ended": "captcha",
                    "persona_efektif": _persona_ringkas(cur),
                    "captcha_evidence": driver.captcha_evidence,
                    "stuck_recoveries": driver.stuck_recoveries}
        if stuck_dead:
            driver.log(f"RINGKASAN: berhasil={ok} gagal={fail}")
            return {"ok": ok, "fail": fail, "pixelscan": verdict,
                    "aborted": bool(driver.abort.is_set()),
                    "abort_reason": driver.abort_reason,
                    "script_closed": False, "ended": "stuck",
                    "persona_efektif": _persona_ringkas(cur),
                    "stuck_recoveries": driver.stuck_recoveries}
        if browser_closed is not None:
            driver.log(f"RINGKASAN: berhasil={ok} gagal={fail}")
            return {"ok": ok, "fail": fail, "pixelscan": verdict,
                    "aborted": bool(driver.abort.is_set()),
                    "abort_reason": driver.abort_reason,
                    "script_closed": False,
                    "ended": "browser_closed",
                    "persona_efektif": _persona_ringkas(cur),
                    "browser_closed": browser_closed}
        if completed_all and not driver.abort.is_set():
            driver.log(f"===== SEMUA LOOP SELESAI "
                       f"({ok} berhasil, {fail} gagal) =====")
        driver.log(f"RINGKASAN: berhasil={ok} gagal={fail}")
        return {"ok": ok, "fail": fail, "pixelscan": verdict,
                "aborted": bool(driver.abort.is_set()),
                "abort_reason": driver.abort_reason,
                "script_closed": bool(driver.script_closed),
                "stuck_recoveries": driver.stuck_recoveries,
                "persona_efektif": _persona_ringkas(cur),
                "ended": "script_close" if driver.script_closed
                         else ("abort" if driver.abort.is_set()
                               else "selesai")}
    finally:
        # Ron 8 Des 12:27: tab Script 4 ditutup eksplisit
        # saat run selesai/dihentikan (tombol Berhenti masuk
        # jalur abort -> finally ini juga).
        try:
            _s4_tab_stop(driver)
        except Exception:
            pass
        if manager is not None:
            try:
                manager.__exit__(None, None, None)
            except Exception:
                pass
        relay.stop()
        if own_log and log_fp is not None:
            log_fp.close()


# ---------------------------------------------------------------------------
# Anti-captcha untuk runner CLI (28 Nov 2026)
# ---------------------------------------------------------------------------
# TEMUAN 28 Nov (Ron: "fitur anti captcha kok masih gak fungsi ya"):
# modul anticaptcha.py lengkap + tes 33/33 lolos, TAPI hanya tersambung
# ke GUI (layar_awal.py: pre_run_gate sebelum Start, record_captcha
# sesudah captcha, scan_log_for_captcha, tab Anti-Captcha). Runner CLI
# (uiv_runner.py — satu-satunya jalur yang dipakai loop di VM) TIDAK
# PERNAH memanggil ketiganya: IP ter-FLAG tetap dipakai, cooldown /
# pacing tidak ditegakkan, IP kena captcha tidak di-FLAG. Yang jalan di
# CLI selama ini hanya deteksi halaman blokir /sorry/ (_check_blocked_url
# -> ended="captcha") + cek virtual display. File state
# (flagged_ips.json dkk.) bahkan belum pernah terbentuk di disk sini.
# Dua helper di bawah menyambungkan CLI ke modul yang sama (cermin GUI).
# PEMBARUAN 8 Des 2026 (Ron 08:35): captcha TIDAK lagi mem-FLAG IP —
# sesudah captcha, YouTube di-probe lewat proxy yang sama; YT bisa
# dibuka -> IP dipertahankan, YT tidak bisa dibuka -> rotasi tanpa
# FLAG. Gate hanya menegakkan pacing (catatan FLAG lama tidak
# memblokir, cooldown captcha dihapus).
# ---------------------------------------------------------------------------

def _gate_cli(profile_id, exit_ip, macro_slot="script1",
              skip_pacing=False):
    """Gate anti-captcha untuk runner CLI. Kembalikan
    ("lolos"/"ditolak", gate). Tidak pernah melempar.

    Beda dengan GUI: penolakan HANYA-pacing TIDAK ditunggu — CLI
    dipakai loop yang tiap iterasi ambil proxy segar, jadi penolakan
    berarti 'pakai IP lain' (pemanggil keluar kode 4 dan ambil proxy
    baru), bukan 'tunggu 5-15 menit'. Sejak Ron 8 Des 2026 gate
    hanya bisa menolak karena pacing: catatan FLAG lama tidak
    memblokir dan cooldown captcha dihapus — penentu pemakaian IP
    sesudah captcha adalah probe YouTube (_tangani_captcha_cli).

    skip_pacing (§22, 5 Des 2026): HANYA untuk run Script 4
    (master flow_script4.js.json — lihat main()). Pacing dikunci
    per EXIT IP (5-15 mnt acak, anticaptcha.record_run_end): run S4
    di loop YT memakai IP YANG SAMA dengan flow utama yang baru
    berakhir, jadi tanpa pembebasan ini langkah S4 praktis SELALU
    ditolak pacing (bukti live 5 Des 08:35: 13 mnt lagi, jeda acak
    14 mnt). Run S4 adalah run PENDEK (1-15 kunjungan, bukan run
    penuh YT), dan tiap sesi volume memakai IP segar — risikonya
    terbatas.
    """
    try:
        gate = anticaptcha.pre_run_gate(
            profile_id, exit_ip, macro_slot=macro_slot,
            include_pacing=not skip_pacing)
    except Exception as exc:
        print(f"PERINGATAN: pre-run gate gagal ({exc}) — IP dipakai "
              "tanpa gate.", flush=True)
        return "lolos", {}
    if gate.get("allowed"):
        if gate.get("warning"):
            print(f"PERINGATAN anti-captcha: {gate['warning']}",
                  flush=True)
        return "lolos", gate
    return "ditolak", gate


def _tangani_captcha_cli(profile_id, exit_ip, evidence, proxy_url=""):
    """Tangani captcha sesudah run (Ron 8 Des 2026): probe YouTube
    lewat proxy yang sama — YT bisa dibuka -> IP dipertahankan;
    YT tidak bisa dibuka -> rotasi TANPA FLAG. Tidak pernah
    melempar. `order` tidak dikenal CLI (hanya GUI yang
    mengalokasi proxy) — dicatat None.

    Baris "CAPTCHA TERDETEKSI — YouTube tidak bisa dibuka..."
    SENGAJA hanya dicetak pada vonis rotasi: loop_continuous.sh
    memakainya sebagai pemicu ambil proxy segar sebelum Script 4.
    Vonis keep mencetak baris berbeda supaya loop yang sedang
    berjalan (kode shell lama) tidak ikut merotasi."""
    try:
        import yt_probe

        hasil = anticaptcha.handle_captcha(
            profile_id, exit_ip, None, list(evidence or []),
            proxy_url=proxy_url, yt_probe=yt_probe.probe_youtube)
    except Exception as exc:
        print(f"PERINGATAN: penanganan captcha gagal ({exc}) — "
              "rotasi proxy demi keamanan.", flush=True)
        print("CAPTCHA TERDETEKSI — YouTube tidak bisa "
              "diverifikasi; rotasi proxy (tanpa FLAG).",
              flush=True)
        return {"decision": "rotate", "yt_ok": False,
                "yt_detail": f"penanganan gagal: {exc}",
                "exit_ip": exit_ip, "flagged": False,
                "rotation_request": None}
    if hasil.get("decision") == "keep":
        print(f"Captcha terdeteksi tapi YouTube bisa dibuka "
              f"({hasil.get('yt_detail')}) — IP {exit_ip} "
              "dipertahankan (tanpa FLAG).", flush=True)
    else:
        print(f"CAPTCHA TERDETEKSI — YouTube tidak bisa dibuka "
              f"lewat IP {exit_ip} ({hasil.get('yt_detail')}); "
              "rotasi proxy (tanpa FLAG).", flush=True)
    return hasil


def _rekam_captcha_cli(profile_id, exit_ip, evidence, proxy_url=""):
    """Alias kompatibilitas nama lama — perilaku baru ada di
    _tangani_captcha_cli (probe YouTube, tanpa FLAG)."""
    return _tangani_captcha_cli(profile_id, exit_ip, evidence,
                                 proxy_url)


# ---------------------------------------------------------------------------
# §20 — Ronde penyempurnaan 4 Des 2026 malam (mandat Ron 07:40 WIB,
# lanjutan §19). Rincian + bukti: V3-BUILD.md §20.
# ---------------------------------------------------------------------------

EXIT_IP_START_TIMEOUT_S = 60.0
HEARTBEAT_FILE = (Path(__file__).resolve().parent / "runs"
                  / "loop-heartbeat.json")


def _fetch_exit_ip_bounded(proxy_url: str,
                           timeout_s: float = EXIT_IP_START_TIMEOUT_S,
                           ) -> str | None:
    """Cek exit IP dengan batas waktu dinding yang keras.

    Bukti 4 Des 18:01-18:45: tiga iterasi gagal start masing-masing
    ~20 menit DI DALAM fetch_exit_ip sekali-jalan (timeout httpx /
    socket tidak selalu memutus gantungan DNS / blackhole gateway).
    Thread daemon + join(timeout) menjamin cek ini tidak pernah
    lebih dari timeout_s; timeout -> None (proxy dianggap mati,
    sama seperti gagal biasa — loop tetap menghitung strike dan
    penanda 3-strike tidak berubah)."""
    holder: dict = {}

    def _run():
        try:
            holder["ip"] = watchdog_mod.fetch_exit_ip(proxy_url)
        except Exception:
            holder["ip"] = None

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    t.join(timeout_s)
    if t.is_alive():
        print(f"Cek exit IP timeout (>{int(timeout_s)} dtk) — proxy "
              "dianggap mati.", flush=True)
        return None
    return holder.get("ip")


def _write_heartbeat(path: Path, **fields) -> None:
    """Tulis/refresh heartbeat loop (JSON, kunci file, atomik).

    Dipakai loop_continuous.sh (tahap fetch/run/pause) dan
    proxy_watchdog runner (tiap 15 dtk saat run). Bidang yang
    tidak disebut dipertahankan (merge, bukan timpa). Tidak pernah
    melempar — heartbeat gagal tidak boleh menggagalkan run."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)

        def _upd(d):
            if not isinstance(d, dict):
                d = {}
            d.update(fields)
            d["ts"] = time.time()
            d["time"] = time.strftime("%Y-%m-%d %H:%M:%S")
            return d

        atomic_json.locked_json_update(path, {}, _upd)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--loops", type=int, default=1)
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--master", default="flow_master_full.js.json")
    ap.add_argument("--proxy-url", default="",
                    help="URL proxy tetap; kosong = pakai file sesi VM")
    ap.add_argument("--profile-dir", default="",
                    help="folder profile Camoufox worker ini; kosong = "
                         "profile-uiv (bawaan). Wajib beda tiap worker "
                         "paralel supaya fingerprint/cookie tidak bentrok.")
    ap.add_argument("--log-file", default="",
                    help="file log worker ini; kosong = uiv-run-log.txt "
                         "(bawaan). Wajib beda tiap worker paralel.")
    ap.add_argument("--tag", default="CLI",
                    help="identitas worker di baris log (mis. W01).")
    ap.add_argument("--headless", action="store_true", default=None,
                    help="paksa headless; tanpa flag ini mengikuti "
                         "runner_config.json (headless), bawaan: tidak")
    ap.add_argument("--script4-volume", nargs="?", const="auto",
                    default=None, metavar="N",
                    help="Script 4 mode volume: 10-15 kunjungan per "
                         "sesi + dwell berlapis + klik-through 5-20%% "
                         "(tanpa nilai = acak 10-15; N = sesi N "
                         "kunjungan, dijepit 1..15, hanya untuk live "
                         "test sesi kecil)")
    ap.add_argument("--s4-tab", action="store_true",
                    help="Script 4 tab paralel (Ron 8 Des 00:08): "
                         "tab kedua menjalankan kunjungan rantai "
                         "selama bot run; input hanya "
                         "links-script4.txt. Tanpa flag ini tab "
                         "tidak jalan (loop VM tidak berubah).")
    args = ap.parse_args()

    # Script 4 mode volume (Ron 5 Des 08:18 + fokus 08:22): tanpa
    # flag -> mode normal 1-3 link; --script4-volume -> 10-15
    # kunjungan/sesi; --script4-volume=N -> sesi N kunjungan
    # (dijepit 1..15, hanya untuk live test sesi kecil).
    script4_volume = False
    if args.script4_volume is not None:
        if args.script4_volume == "auto":
            script4_volume = True
        else:
            try:
                script4_volume = max(
                    1, min(15, int(args.script4_volume)))
            except ValueError:
                print("--script4-volume butuh angka 1..15 atau tanpa "
                      "nilai.", file=sys.stderr)
                return 2
    data_dir = Path(args.data_dir)
    combined = load_script(data_dir, args.master,
                           volume=script4_volume)
    if WATCH_FRACTION_MARKER in combined:
        print("Tonton video 50-80% durasi: AKTIF", flush=True)
    else:
        print("Tonton video 50-80% durasi: TIDAK AKTIF — blok "
              "watchSeconds tidak ditemukan (cek macro 2.yt)",
              flush=True)
    if ADCLICK_WINDOW_MARKER in combined:
        print("Jendela cek iklan 3.click 15 dtk: AKTIF", flush=True)
    else:
        print("Jendela cek iklan 3.click 15 dtk: TIDAK AKTIF — "
              "jangkar minWaitSeconds tidak ditemukan/unik "
              "(cek macro 3.click)", flush=True)
    if ADCLICK_WATCH_MARKER in combined:
        print("Cek iklan mid-roll 3.click saat menonton: AKTIF",
              flush=True)
    else:
        print("Cek iklan mid-roll 3.click saat menonton: TIDAK AKTIF "
              "— jangkar watchTick tidak ditemukan/unik "
              "(cek macro 3.click)", flush=True)
    if ADLURE_MARKER in combined:
        print("Mancing iklan 3.click (reload bila slot kosong): AKTIF",
              flush=True)
    else:
        print("Mancing iklan 3.click (reload bila slot kosong): "
              "TIDAK AKTIF — jangkar blok no-ad tidak ditemukan/unik "
              "(cek macro 3.click)", flush=True)
    if YT_RANDOM_MARKER in combined:
        print("Jumlah video 2.yt acak 1-3: AKTIF", flush=True)
    else:
        print("Jumlah video 2.yt acak 1-3: TIDAK AKTIF — jangkar "
              "totalVideos tidak ditemukan/unik (cek macro 2.yt)",
              flush=True)
    if YT_NO_VOICE_MARKER in combined:
        print("Hilangkan tombol pencarian suara 2.yt: AKTIF",
              flush=True)
    else:
        print("Hilangkan tombol pencarian suara 2.yt: TIDAK AKTIF — "
              "jangkar searchLocator tidak ditemukan/unik "
              "(cek macro 2.yt)", flush=True)
    if CLICK_BALANCE_MARKER in combined:
        print("3.click rata antar channel (pilih channel dulu baru "
              "video): AKTIF", flush=True)
    else:
        print("3.click rata antar channel (pilih channel dulu baru "
              "video): TIDAK AKTIF — peta videomusic_channels.json "
              "tidak ada atau jangkar pick tidak ditemukan/unik "
              "(cek macro 3.click)", flush=True)
    if YT_SEARCH_FIX_MARKER in combined:
        print("Deteksi hasil pencarian 2.yt (durasi badge-shape): "
              "AKTIF", flush=True)
    else:
        print("Deteksi hasil pencarian 2.yt (durasi badge-shape): "
              "TIDAK AKTIF — jangkar selector durasi tidak "
              "ditemukan/unik (cek macro 2.yt)", flush=True)
    if MOUSE_V2_MARKER in combined:
        print("Gerak kursor v13-fix2b (2.yt + 3.click): AKTIF",
              flush=True)
    else:
        print("Gerak kursor v13-fix2b: TIDAK AKTIF — humanMouseMove "
              "lama tidak ditemukan persis (cek macro 2.yt/3.click)",
              flush=True)
    if NO_TELEPORT_MARKER in combined:
        print("Kursor tanpa teleport (3.click): AKTIF", flush=True)
    else:
        print("Kursor tanpa teleport: TIDAK AKTIF — situs "
              "b.mouse.move tidak ditemukan (cek macro 3.click)",
              flush=True)
    if CLICK_STAGE2_MARKER in combined:
        print("Perbaiki matchedVideo Tahap 2 (3.click): AKTIF",
              flush=True)
    else:
        print("Perbaiki matchedVideo Tahap 2: TIDAK AKTIF — jangkar "
              "tidak ditemukan/unik (cek macro 3.click)", flush=True)
    if KW_ROTATION_MARKER in combined:
        _kr = LAST_KEYWORD_ROTATION
        print(f"Rotasi keyword niche 2.yt (niche: {_kr.get('niche')}, "
              f"pool {_kr.get('pool')} kata): AKTIF", flush=True)
    else:
        print("Rotasi keyword niche 2.yt: TIDAK AKTIF — CSV niche "
              "tidak ada atau jangkar pick tidak ditemukan/unik "
              "(cek macro 2.yt)", flush=True)
    if TARGET_RECENCY_MARKER in combined:
        print("Hindari target 3.click yang baru dipakai: AKTIF",
              flush=True)
    else:
        print("Hindari target baru dipakai: TIDAK AKTIF — injeksi "
              "channel balance tidak jalan (cek macro 3.click)",
              flush=True)
    if AD_MARKER_MARKER in combined:
        print("Penanda jeda iklan 3.click (.ytp-ad-marker): AKTIF",
              flush=True)
    else:
        print("Penanda jeda iklan: TIDAK AKTIF — jangkar watchTick "
              "tidak ditemukan/unik (cek macro 3.click)", flush=True)
    if AGRE_JITTER_MARKER in combined:
        print("Jeda acak 1.agre: AKTIF", flush=True)
    else:
        print("Jeda acak 1.agre: TIDAK AKTIF — jeda tetap tidak "
              "ditemukan (cek macro 1.agre)", flush=True)
    if script4_volume is not False:
        n = ("acak 10-15" if script4_volume is True
             else str(script4_volume))
        print(f"Script 4 mode VOLUME: AKTIF ({n} kunjungan/sesi, "
              f"dwell berlapis, klik-through 1-5%)", flush=True)

    cfg: dict = {}
    cfg_path = Path(__file__).resolve().parent / "runner_config.json"
    if cfg_path.exists():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
    # Sumber file data: semua file terdukung di data-dir, ditimpa/ditambah
    # file yang dilampirkan pengguna di layar awal (runner_config.json).
    sources = build_data_sources(data_dir, cfg.get("data_files", []))
    headless = args.headless if args.headless is not None \
        else bool(cfg.get("headless", False))

    # Paralel 28 Nov: tiap worker pakai profile + log + tag sendiri.
    profile_dir = Path(args.profile_dir) if args.profile_dir \
        else PROFILE_DIR
    profile_id = profile_dir.name
    log_path = Path(args.log_file) if args.log_file else RUN_LOG
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # Offset byte log sebelum run ini — pemindaian captcha sesudah run
    # hanya membaca baris run ini (bukan seluruh histori log).
    log_offset = log_path.stat().st_size if log_path.exists() else 0
    run_id = f"{args.tag}-{time.strftime('%Y%m%d-%H%M%S')}"

    if args.proxy_url:
        proxy_url = args.proxy_url
    else:
        # B13: kedua file sesi bisa tidak ada (cadangan belum dibuat) —
        # jangan traceback mentah. RAW_SESSION kini di folder bot-v3
        # (tahan VM restart, 29 Nov 2026), bukan /tmp lagi.
        raw = None
        tried = []
        for cand in (RAW_SESSION,
                     Path(__file__).resolve().parent
                     / "session_backup.json"):
            tried.append(str(cand))
            try:
                raw = json.loads(cand.read_text(encoding="utf-8"))
                break
            except FileNotFoundError:
                continue
            except Exception as exc:
                print(f"File sesi {cand} tidak bisa dibaca ({exc}) — "
                      "pakai --proxy-url <url-proxy>.", flush=True)
                return 2
        if raw is None:
            print("tidak ada proxy: pakai --proxy-url <url-proxy> "
                  "(file sesi tidak ditemukan: "
                  + "; ".join(tried) + ")", flush=True)
            return 2
        found = shopsocks_client._find_proxies(raw)
        if not found:
            print("File sesi tidak memuat proxy.", flush=True)
            return 2
        proxy_url = found[0].url()
    # §20.4: cek exit IP berbatas 60 dtk — gantungan DNS/blackhole
    # tidak boleh lagi memakan ~20 menit per iterasi gagal start.
    exit_ip = _fetch_exit_ip_bounded(proxy_url)
    if not exit_ip:
        print("Proxy sesi mati — tidak bisa mulai.", flush=True)
        return 2

    # Anti-captcha CLI (28 Nov): gate sebelum start. Ditolak -> keluar
    # kode 4 (bukan 2): ini BUKAN "proxy mati" — loop pemanggil ambil
    # proxy segar di iterasi berikut, tanpa strike. Pesan TIDAK memuat
    # "Proxy sesi mati" supaya tidak dihitung gagal start.
    # §22 (5 Des 2026): run Script 4 DIBEBASKAN dari PACING saja —
    # penanda REFER_MARKER ada di naskah gabungan (master
    # flow_script4.js.json). Pacing dikunci per EXIT IP (5-15 mnt
    # acak): langkah S4 di loop YT memakai IP YANG SAMA dengan flow
    # utama yang baru berakhir, jadi tanpa pembebasan ini langkah S4
    # praktis SELALU ditolak pacing (bukti live 5 Des 08:35: 13 mnt
    # lagi, jeda acak 14 mnt). Sejak Ron 8 Des 2026 catatan FLAG
    # lama tidak memblokir + cooldown captcha dihapus (lihat
    # _gate_cli) — penentu IP sesudah captcha adalah probe
    # YouTube. Bukan flag --script4-volume / --tag S4 yang dipakai
    # sebagai penanda — flag tidak ada di run hook normal, tag
    # adalah label operator yang rapuh; penanda isi naskah
    # (REFER_MARKER) adalah sinyal yang sama dengan cetakan AKTIF
    # Script 4 di atas.
    is_script4 = uiv_script4.REFER_MARKER in combined
    hasil_gate, gate = _gate_cli(profile_id, exit_ip,
                                skip_pacing=is_script4)
    if is_script4:
        print("Script 4: pacing TIDAK diperiksa untuk run ini "
              "(hanya pacing yang dilewati — catatan FLAG lama "
              "tidak memblokir, penentu probe YouTube).",
              flush=True)
    if hasil_gate != "lolos":
        print(f"GATE ANTI-CAPTCHA DITOLAK: {gate.get('reason')}",
              flush=True)
        return 4

    # §20.6: detak awal — run tercatat hidup sebelum watchdog
    # (15 dtk pertama) sempat menulis.
    _write_heartbeat(HEARTBEAT_FILE, stage="run",
                     runner_pid=os.getpid(), exit_ip=exit_ip)

    with log_path.open("a", encoding="utf-8") as log_fp:
        try:
            res = run_flow(combined=combined, sources=sources,
                           proxy_url=proxy_url, exit_ip=exit_ip,
                           loops=args.loops, headless=headless,
                           profile_dir=profile_dir, log_fp=log_fp,
                           tag=args.tag, pixelscan="report",
                           s4_tab=args.s4_tab)
            print(f"Hasil: {res}", flush=True)
            # Anti-captcha CLI: tangani captcha (probe YouTube —
            # IP dipertahankan bila YT bisa dibuka, rotasi tanpa
            # FLAG bila tidak) + pacing (cermin GUI).
            ended = res.get("ended")
            if ended == "captcha":
                ev = [res.get("captcha_evidence")
                      or "halaman blokir/captcha terdeteksi "
                         "(ended=captcha)"]
                _tangani_captcha_cli(profile_id, exit_ip, ev,
                                     proxy_url)
            else:
                # Deteksi kedua: pindai log run INI untuk
                # captchaFound=true (macro sendiri yang mendeteksi).
                # Saring baris gate yang mengutip catatan FLAG lama
                # supaya tidak positif palsu (cermin GUI).
                try:
                    blob = log_path.read_bytes()[log_offset:]
                    teks = blob.decode("utf-8", errors="replace")
                except OSError:
                    teks = ""
                baris = [ln for ln in teks.splitlines()
                         if "gate anti-captcha" not in ln.lower()
                         and "ditolak gate" not in ln.lower()]
                ketemu, bukti = anticaptcha.scan_log_for_captcha(
                    "\n".join(baris))
                if ketemu:
                    _tangani_captcha_cli(profile_id, exit_ip, bukti,
                                         proxy_url)
            # §19 (4 Des 2026): rekam keyword + target yang dipakai
            # run ini — rotasi tanpa pengulangan + hindari kata yang
            # berulang gagal dan target yang baru dipakai. Dibaca
            # dari log run ini (di luar if/else captcha supaya run
            # captcha pun terekam).
            try:
                _teks = log_path.read_bytes()[log_offset:].decode(
                    "utf-8", errors="replace")
            except OSError:
                _teks = ""
            try:
                _record_run_histories(_teks, ended)
            except Exception as exc:
                print(f"PERINGATAN: rekam histori keyword/target "
                      f"gagal ({exc})", flush=True)
            if ended == "selesai":
                try:
                    anticaptcha.record_run_end(
                        profile_id, exit_ip, run_id)
                except Exception as exc:
                    print(f"PERINGATAN: record_run_end gagal ({exc})",
                          flush=True)
        except Exception as exc:
            print(f"Gagal membuka Camoufox: {exc}", flush=True)
            return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())

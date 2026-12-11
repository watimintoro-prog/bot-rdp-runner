"""Script 4 — kunjungan link dengan referrer acak (BOT V3).

Perintah Ron 4 Des 23:01 WIB + koreksi 23:07 WIB + koreksi ke-2
23:13 WIB: buat macro baru "Script 4" yang mengunjungi daftar link
sedemikian rupa sehingga kunjungan itu terlihat berasal dari tempat
lain — dan referrer-nya DIACAK dari pool CAMPURAN (search engine +
website random) tiap kunjungan, supaya tracker tidak melihat pola
satu jenis sumber saja.

Mekanisme (lihat 4.refer.js.json): mendarat di halaman sumber
terpilih (halaman pencarian untuk search engine, halaman depan
untuk website) -> sisipkan link target ke halaman itu -> gerakkan
kursor manusiawi (standar v13-fix2b) -> klik ASLI -> browser
mengirim header Referer: <sumber>. Tracker situs target membaca
traffic sebagai organik dari sumber itu. JANGAN pakai rel=noreferrer /
meta referrer no-referrer — tujuan justru Referer ASLI dari klik.

PENJADWALAN — STANDALONE (koreksi ke-3 Ron 5 Des 01:41 WIB):
Script 4 BERDIRI SENDIRI. Ia dieksekusi sebagai RUN RUNNER TERPISAH
(master flow_script4.js.json, macro 4.refer.js.json saja), sebagai
langkah sendiri di loop_continuous.sh SESUDAH flow utama 1.agre ->
2.yt -> 3.click selesai dan SEBELUM iterasi berikutnya dimulai.
Desain lama (interleave: macro didaftarkan ke globalThis lalu
dipanggil dari dalam 2.yt) DIBATALKAN Ron dan DIHAPUS dari modul
ini — apply_refer_interleave tidak ada lagi; JANGAN kembalikan.
Macro 4.refer AUTO-RUN saat dimuat (kunjungi semua link antrean
1-3, lalu selesai). Flow master gabungan (flow_master_full.js.json)
TIDAK BOLEH diubah untuk memasukkan 4.refer.

NATURALNESS (koreksi ke-3 Ron): tiap run Script 4 harus tampak
seperti manusia sungguhan, bukan pola bot. Yang diacak (lihat
SCRIPT4-SUMMARY.md bagian "Naturalness"):
- APAKAH run jalan di suatu jeda (script4_gate, peluang RUN_CHANCE)
  dan jeda TUNGGU sebelum mulai (WAIT_BEFORE_RUN_S) — jangan tiap
  jeda selalu jalan, jangan selalu langsung mulai.
- Sumber referrer (acak seragam per kunjungan, pool campuran).
- Dwell, scroll, mouse, kecepatan langkah, posisi + teks link
  sisipan, urutan link.
- Fase "membaca" halaman sumber (gerak mouse + scroll + jeda)
  SEBELUM klik — tanpa ini kunjungan tampak seperti navigasi
  instan bot.

MODE VOLUME (Ron 5 Des 08:18 + fokus 08:22 — IMPRESI, CTR, dan
KEAMANAN ADSTERRA di atas volume mentah): loop khusus
(loop_script4_volume.sh, VM) atau paralel (run_script4_parallel.py,
Windows) menjalankan SESI VOLUME — 1 proxy segar + 10-15 kunjungan
(HARD CAP 15/sesi, jangan 1000 dalam 1 sesi) + dwell berlapis
(70% pendek 20-40 dtk, 30% panjang 60-180 dtk, proporsi dijitter
per sesi) + klik-through konservatif 1-5% per kunjungan (ronde
apply CPM 5 Des — dulu 5-20%) (hanya bila kunjungan ditandai DAN
ada elemen CTA yang masuk akal di halaman destinasi; tanpa CTA,
kunjungan tetap impresi saja). Impresi =
kunjungan yang mendarat + halaman termuat + browsing; CTR =
klik/impresi, dicatat terpisah di runs/script4-volume-count.json.
Diaktifkan runner lewat flag --script4-volume (lihat
pick_links_volume + parse_session_log + update_volume_count).
Tanpa flag, mode normal (1-3 link) — TAPI sejak ronde apply CPM
5 Des, mode normal JUGA menandai click-through 1-5% (A2 — dulu
hook TIDAK PERNAH menandai, CTR 0% struktural).

RONDE APPLY CPM (mandat Ron 5 Des 12:18 — tes, cek, modif, tes cek
lagi sampai metode paling mujarab; rencana CPM-EXPERIMENT-PLAN.md
§D): A1 CTR 1-5%; A2 hook click-through; A3 pilih CTA niat kuat
dulu + BAD baru (previous/slide/carousel/page); A4 browsing 10-30
dtk sesudah klik CTA; A5 bounce + ekor panjang; A6 referrer
BERBOBOT (Google ~44%, YouTube/Bing ~12% masing-masing) + variasi
halaman mendarat di dalam sumber; A7 jeda 2-6 mnt antar kunjungan
dalam sesi volume (bukan 5-20 dtk); A8 diurnal (tekan 03:00-06:00
waktu setempat GEO target); A9 slot Smartlink_3/4 (URL menyusul
dari Ron); A10 direct-mix 30-50% (URL Smartlink Adsterra LANGSUNG
bila ada di links-script4.txt, sisanya via asiafilm); A11 ramp-up +
cap harian (minggu 1: 200, minggu 2: 500, minggu 3: 1000, jitter
harian ±20%); A12 log harian runs/cpm-experiment-log.json; A13 N3
koherensi referrer-GEO (host Google per GEO) + N4 pemanasan link
baru (bobot 0.25 selama 3 hari pertama) + N6 analisis varian CTA
vs eCPM. Direct-mix: link di links-script4.txt yang host-nya BUKAN
asiafilm.org dianggap URL direct (dipakai apa adanya); bila tidak
ada link direct, 100% via asiafilm. Cap 5% dihitung dari
penghitung harian (volume saja — kunjungan hook loop YT tidak
masuk penghitung itu; panel Adsterra tetap sumber kebenaran untuk
total).

File-file Script 4:
- runs/pusaka-2026-11-25-1/4.refer.js.json — macro (dibangun dari
  script4/4.refer.src.js oleh script4/build_macro.py).
- links-script4.txt — daftar link Ron (saat ini 1 link asiafilm.org).
- referrer-sources.json — pool sumber referrer CAMPURAN (konfigurasi).
- uiv_script4.py — modul ini (transform runtime + parsing).
- tests/test_script4.py — test otomatis.
- SCRIPT4-SUMMARY.md — dokumentasi lengkap + bukti live.

HOOK INTEGRASI (untuk parent — modul ini sengaja TIDAK menyentuh
uiv_runner.py / V3-BUILD.md / flow_master_full.js.json):
1. uiv_runner.py — tambah `import uiv_script4` di samping import
   lain. Di load_script(), bungkus rantai transform dengan transform
   Script 4 (HANYA apply_refer_links — TIDAK ADA interleave lagi):
       return uiv_script4.apply_refer_links(apply_agre_jitter(...))
   Di main(), tambah blok AKTIF/TIDAK AKTIF (pola yang sama):
       if uiv_script4.REFER_MARKER in combined:
           print("Script 4 (referrer acak, standalone): AKTIF",
                 flush=True)
       else:
           print("Script 4: TIDAK AKTIF — ...", flush=True)
2. runs/pusaka-2026-11-25-1/flow_script4.js.json — master BARU,
   isinya HANYA `// @include 4.refer.js.json` (file sudah dibuat,
   lihat SCRIPT4_MASTER). Flow master gabungan TIDAK DIUBAH.
3. loop_continuous.sh — tambah langkah Script 4 SESUDAH blok
   iterasi utama selesai (sesudah `heartbeat done`) dan SEBELUM
   `PAUSE=...` / `sleep "$PAUSE"` (lihat SCRIPT4-SUMMARY.md §4
   untuk skrip bash persisnya). Langkah itu: tanya gate
   (`python uiv_script4.py --gate` -> "RUN <tunggu_dtk>" atau
   "SKIP"); bila RUN, tidur selama tunggu_dtk, lalu jalankan runner
   dengan `--master flow_script4.js.json --tag S4` memakai proxy
   iterasi yang sama (shopsocks_raw.json — runner membacanya
   sendiri); apapun hasilnya, loop LANJUT (Script 4 tidak boleh
   menggagalkan iterasi/loop; kegagalan hanya dicatat di log).
4. Ron mengisi links-script4.txt (format di file itu). Pool sumber
   diedit di referrer-sources.json (tambah/hapus tanpa ubah logika;
   website baru masuk pool HANYA setelah lolos uji live).

Aturan keras yang dijaga modul ini:
- File pusaka 1.agre / 2.yt / 3.click TIDAK PERNAH diubah.
- Teks macro 4.refer TIDAK BOLEH mengandung penanda transform lain
  ("gerak kursor v13-fix2b", "kursor tanpa teleport",
  "perbaiki matchedVideo Tahap 2 3.click", "rotasi keyword niche",
  "hindari target baru dipakai", "penanda jeda iklan 3.click",
  "jeda acak 1.agre") — kalau mengandungnya, transform §19 yang
  bersangkutan jadi no-op untuk SELURUH naskah gabungan (early return
  di apply_*) dan merusak 2.yt/3.click. Komentar mouse v2 di macro
  sengaja ditulis ulang (lihat script4/build_macro.py).
- Macro TIDAK BOLEH mengandung literal uiv.sleep(5000/4000/3000);
  (apply_agre_jitter mengganti string itu di mana saja).
"""
from __future__ import annotations

import json
import os
import random
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

BOT_DIR = Path(__file__).resolve().parent
LINKS_FILE = BOT_DIR / "links-script4.txt"
SOURCES_FILE = BOT_DIR / "referrer-sources.json"
# Pool situs rantai (ronde rantai 5 Des 15:26 — spesifikasi Ron:
# 3-7 hop/kunjungan, deep link terverifikasi, bukan home page).
CHAIN_SITES_FILE = BOT_DIR / "referrer-chain-sites.json"
CHAIN_RECENT_LIMIT = 200  # link rantai terbaru yang dihindari antar sesi
# Pool keyword Tier-1 mahal berbahasa Inggris (ronde rantai 5 Des
# 15:46 — perintah Ron: keyword HARUS MAHAL, TIER 1, BAHASA INGGRIS).
TIER1_KEYWORDS_FILE = BOT_DIR / "tier1-keywords.json"
TIER1_NICHES = ("Insurance", "Legal", "Mortgage & Housing",
                "Personal Finance", "Credit & Loans", "Investing",
                "Tax & Accounting", "Real Estate",
                "Retirement & Wealth", "Health & Wellness")
# Fallback kecil bila file hilang/rusak — tetap Tier-1, jangan
# pernah pakai nama host sebagai keyword.
DEFAULT_TIER1 = [
    {"keyword": "best car insurance quotes", "niche": "Insurance"},
    {"keyword": "best life insurance companies", "niche": "Insurance"},
    {"keyword": "personal injury lawyer near me", "niche": "Legal"},
    {"keyword": "best mortgage rates today",
     "niche": "Mortgage & Housing"},
    {"keyword": "best credit cards for beginners",
     "niche": "Credit & Loans"},
    {"keyword": "best high yield savings account",
     "niche": "Personal Finance"},
    {"keyword": "best index funds to invest in", "niche": "Investing"},
    {"keyword": "best tax software for small business",
     "niche": "Tax & Accounting"},
    {"keyword": "best real estate investing strategies",
     "niche": "Real Estate"},
    {"keyword": "best retirement savings plans",
     "niche": "Retirement & Wealth"},
]

MAX_LINKS_PER_RUN = 3
MIN_DWELL_S = 5
MAX_DWELL_S = 600

# Naturalness — gate run Script 4 (koreksi ke-3 Ron 5 Des 01:41):
# jangan tiap jeda selalu jalan, jangan selalu langsung mulai.
RUN_CHANCE = 0.6            # peluang Script 4 jalan di suatu jeda
WAIT_BEFORE_RUN_S = (15, 90)  # jeda tunggu acak sebelum mulai (detik)

# MODE VOLUME (Ron 5 Des 08:18 + fokus 08:22: IMPRESI, CTR, dan
# KEAMANAN ADSTERRA di atas volume mentah).
VOLUME_MIN_VISITS = 10      # kunjungan per sesi: acak 10-15
VOLUME_MAX_VISITS = 15      # HARD CAP — tidak boleh lebih dari 15
VOLUME_DWELL_SHORT = (20, 40)    # sebagian besar kunjungan (pendek)
VOLUME_DWELL_LONG = (60, 180)    # sebagian kecil kunjungan (panjang)
VOLUME_LONG_FRACTION = 0.30      # ~30% kunjungan dwell panjang
VOLUME_LONG_FRACTION_RANGE = (0.20, 0.40)  # jitter proporsi per sesi
# RONDE APPLY CPM (A1, A5 — 5 Des): CTR 5-20% -> 1-5% (riset:
# traffic dingin realistis 0,5-4%; 5-20% itu sendiri sinyal click
# fraud). Catatan jujur: cap 5% TIDAK BISA diterapkan per sesi —
# 1 klik dalam 10-15 kunjungan = 6,7-10% (integer). Yang dijaga:
# tarif per kunjungan 1-5% + cap keras <= 1 klik/sesi + guard
# harian (CLICK_GUARD_* di bawah) yang mematikan klik bila CTR
# harian sudah >= 5% pada n >= 50 impresi. Agregat harian yang
# dinilai, bukan rasio satu sesi kecil.
CLICK_THROUGH_RATE = 0.03        # default tarif klik-through 3%
CLICK_THROUGH_RANGE = (0.01, 0.05)  # jitter tarif per sesi/run
CLICK_GUARD_MIN_IMPRESSIONS = 50  # guard harian baru aktif bila
CLICK_GUARD_MAX_CTR = 0.05        # impresi hari ini >= 50 dan CTR
# harian >= 5% (di bawah n=50, satu klik awal 100% akan mengunci
# klik seharian secara keliru — jangan).
# A5 — dwell berlapis ronde apply: bounce + ekor panjang.
VOLUME_BOUNCE_FRACTION_RANGE = (0.15, 0.25)  # fraksi kunjungan bounce
VOLUME_DWELL_BOUNCE = (10, 20)    # bounce: pergi cepat (10-20 dtk)
VOLUME_TAIL_FRACTION = 0.04       # ~4% kunjungan ekor panjang
VOLUME_DWELL_TAIL = (180, 480)    # ekor panjang: 3-8 menit
# A10 — direct-mix: fraksi kunjungan yang memakai URL Smartlink
# Adsterra LANGSUNG (bukan via asiafilm), dijitter per sesi/run.
# Hanya berlaku bila ada link direct di links-script4.txt; bila
# tidak ada, 100% via asiafilm (fallback aman).
DIRECT_MIX_RANGE = (0.30, 0.50)
# A11 — ramp-up + cap harian kunjungan (impresi): minggu 1: 200,
# minggu 2: 500, minggu 3+: 1000 (offset hari dari RAMP_START).
# Cap harian dikali jitter deterministik 0.8-1.2 (variasi ±20%).
RAMP_START = "2026-12-05"
DAILY_CAP_SCHEDULE = [(0, 200), (7, 500), (14, 1000)]
# A13/N4 — pemanasan link baru: link yang pertama kali muncul di
# links-script4.txt < WARMUP_DAYS hari mendapat bobot pilih
# WARMUP_WEIGHT (1/4 dari link matang) — volume naik bertahap.
WARMUP_DAYS = 3
WARMUP_WEIGHT = 0.25
# A13/N3 — koherensi referrer-GEO: host Google per GEO proxy
# (CA -> google.ca, US -> google.com, dst.). GEO dibaca dari env
# S4_GEO (bawaan CA — loop YT + loop volume VM memakai proxy CA).
GEO_TZ = {"CA": "America/Toronto", "US": "America/New_York",
          "GB": "Europe/London", "DE": "Europe/Berlin",
          "AU": "Australia/Sydney"}
GOOGLE_GEO_HOSTS = {"CA": "google.ca", "US": "google.com",
                    "GB": "google.co.uk", "DE": "google.de",
                    "AU": "google.com.au"}
VOLUME_PAUSE_BETWEEN_SESSIONS = (60, 300)  # jeda antar sesi (detik)
VOLUME_COUNT_FILE = BOT_DIR / "runs" / "script4-volume-count.json"
LINK_REGISTRY_FILE = BOT_DIR / "runs" / "script4-link-registry.json"
CPM_LOG_FILE = BOT_DIR / "runs" / "cpm-experiment-log.json"

# Master standalone Script 4 (HANYA 4.refer.js.json di dalamnya).
SCRIPT4_MASTER = "flow_script4.js.json"

REFER_MARKER = "Script 4: referrer mesin pencari"
REFER_LINKS_ANCHOR = "const __V3_REFER_LINKS = [];"
REFER_SOURCES_ANCHOR = ("const __V3_REFER_SOURCES = "
                        "__V3_REFER_SOURCES_DEFAULT;")
# Jangkar pool rantai + link recent di macro (ronde rantai 5 Des
# 15:26): diganti literal JSON oleh apply_refer_links.
CHAIN_SITES_ANCHOR = "const __V3_CHAIN_SITES = [];"
CHAIN_RECENT_ANCHOR = "const __V3_CHAIN_RECENT = [];"
# Jangkar mode volume di macro (ronde apply CPM, A7): diganti
# true/false oleh apply_refer_links (macro jeda 2-6 mnt antar
# kunjungan hanya bila true).
VOLUME_ANCHOR = "const __V3_S4_VOLUME = false;"

# Pool default (cermin referrer-sources.json, hanya sumber enabled)
# — dipakai bila file konfigurasi hilang/rusak. Website + YouTube
# TIDAK masuk pool default sampai terbukti live (lihat
# referrer-sources.json: enabled:false).
# RONDE APPLY CPM (A6): tiap sumber punya "weight" (pemilihan
# BERBOBOT: Google ~44%, YouTube/Bing ~12% masing-masing, sisanya
# ~4%) dan website punya "landingUrls" (variasi halaman mendarat —
# bukan selalu front page). Bobot dihitung dari angka ini:
# Google 4.5 / YouTube 1.25 / Bing 1.25 / 7 sumber lain 0.45
# (total 10.15 -> Google 44,3%, YouTube/Bing 12,3%, lain 4,4%).
DEFAULT_SOURCES = [
    {"name": "Google", "host": "google.com", "kind": "search",
     "searchUrl": "https://www.google.com/search?q={q}&hl=en",
     "check": "google.com/search", "weight": 4.5},
    {"name": "Bing", "host": "bing.com", "kind": "search",
     "searchUrl": "https://www.bing.com/search?q={q}",
     "check": "bing.com/search", "weight": 1.25},
    {"name": "DuckDuckGo", "host": "duckduckgo.com", "kind": "search",
     "searchUrl": "https://duckduckgo.com/?q={q}",
     "check": "duckduckgo.com", "weight": 0.45},
    {"name": "Yahoo", "host": "yahoo.com", "kind": "website",
     "landingUrl": "https://www.yahoo.com/",
     "landingUrls": ["https://www.yahoo.com/",
                     "https://www.yahoo.com/news/"],
     "check": "yahoo.com", "weight": 0.45},
    {"name": "YouTube", "host": "youtube.com", "kind": "search",
     "searchUrl": "https://www.youtube.com/results?search_query={q}",
     "check": "youtube.com/results", "weight": 1.25},
    {"name": "Wikipedia", "host": "en.wikipedia.org", "kind": "website",
     "landingUrl": "https://en.wikipedia.org/wiki/Main_Page",
     "landingUrls": ["https://en.wikipedia.org/wiki/Main_Page",
                     "https://en.wikipedia.org/wiki/Internet",
                     "https://en.wikipedia.org/wiki/Artificial_intelligence",
                     "https://en.wikipedia.org/wiki/World_War_II"],
     "check": "en.wikipedia.org", "weight": 0.45},
    {"name": "GitHub", "host": "github.com", "kind": "website",
     "landingUrl": "https://github.com/",
     "landingUrls": ["https://github.com/",
                     "https://github.com/trending",
                     "https://github.com/explore"],
     "check": "github.com", "weight": 0.45},
    {"name": "Stack Overflow", "host": "stackoverflow.com",
     "kind": "website",
     "landingUrl": "https://stackoverflow.com/",
     "landingUrls": ["https://stackoverflow.com/",
                     "https://stackoverflow.com/questions"],
     "check": "stackoverflow.com", "weight": 0.45},
    {"name": "Medium", "host": "medium.com", "kind": "website",
     "landingUrl": "https://medium.com/",
     "landingUrls": ["https://medium.com/",
                     "https://medium.com/tag/technology",
                     "https://medium.com/tag/programming"],
     "check": "medium.com", "weight": 0.45},
    {"name": "The Guardian", "host": "theguardian.com", "kind": "website",
     "landingUrl": "https://www.theguardian.com/",
     "landingUrls": ["https://www.theguardian.com/",
                     "https://www.theguardian.com/international",
                     "https://www.theguardian.com/world",
                     "https://www.theguardian.com/technology"],
     "check": "theguardian.com", "weight": 0.45},
]
# Pool default = 10 sumber yang TERBUKTI live 5 Des 2026 (lihat
# SCRIPT4-SUMMARY.md §8). Ecosia + BBC DICORET (Ecosia: tidak kirim
# Referer; BBC: connection refused 2x) — TIDAK ada di default ini.
# Yahoo: halaman HASIL PENCARIAN dicoret (membunuh browser 2x),
# tapi halaman DEPAN Yahoo TERBUKTI (07:56) dan masuk sebagai website.

# Penanda transform lain — teks macro 4.refer tidak boleh mengandung
# satu pun dari string ini (lihat docstring di atas).
FORBIDDEN_MARKERS = (
    "gerak kursor v13-fix2b",
    "kursor tanpa teleport",
    "perbaiki matchedVideo Tahap 2 3.click",
    "rotasi keyword niche",
    "hindari target baru dipakai",
    "penanda jeda iklan 3.click",
    "jeda acak 1.agre",
)

def load_tier1_keywords(path=None):
    """Baca pool keyword Tier-1 (tier1-keywords.json): daftar
    {keyword, niche} — keyword mahal berbahasa Inggris dari niche
    termahal (asuransi, legal, mortgage, finance, ...). Entri tidak
    valid dilewati (bukan Inggris/ASCII, mengandung 'asiafilm',
    niche di luar daftar). Bila file hilang, rusak, atau kosong ->
    DEFAULT_TIER1 (tetap Tier-1, bukan hostname)."""
    p = Path(path) if path else TIER1_KEYWORDS_FILE
    try:
        data = json.loads(_read_text_robust(p))
        items = data["keywords"] if isinstance(data, dict) else data
    except Exception:
        return [dict(e) for e in DEFAULT_TIER1]
    out = []
    for e in items or []:
        if not isinstance(e, dict):
            continue
        kw = e.get("keyword")
        niche = e.get("niche")
        if not (isinstance(kw, str) and kw.strip()):
            continue
        if niche not in TIER1_NICHES:
            continue
        if not re.fullmatch(r"[A-Za-z0-9 '&.,-]+", kw):
            continue
        if "asiafilm" in kw.lower():
            continue
        out.append({"keyword": kw.strip(), "niche": niche})
    if not out:
        return [dict(e) for e in DEFAULT_TIER1]
    return out


def draw_tier1_keyword(rng=None):
    """Satu keyword Tier-1 acak dari pool (untuk fallback keyword
    link bila field keyword kosong — ganti derive hostname)."""
    pool = load_tier1_keywords()
    r = rng if rng is not None else random
    return r.choice(pool)["keyword"]


def parse_link_list(text: str, rng=None):
    """Parse daftar link. Kembalikan (links, skipped).

    Format per baris: URL | keyword | dwell | sumber-paksa
    (bagian setelah URL semuanya opsional). Baris kosong / diawali '#'
    diabaikan. URL tidak valid (bukan http/https, tanpa host, atau
    mengandung backtick / '${' / karakter kontrol) dilewati dan
    dihitung sebagai skipped. Duplikat URL dihitung skipped (yang
    pertama menang). Dwell di luar 5-600 detik -> dipakai default
    (None = acak 60-180 di macro), link tetap dipakai.
    Keyword: eksplisit di file tetap menang; bila kosong, diundi
    ACAK dari pool Tier-1 (draw_tier1_keyword) — BUKAN nama host
    (nama host terbukti memicu captcha, bukti q=asiafilm sesi-1).
    """
    links: list = []
    skipped = 0
    seen: set = set()
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        url = parts[0]
        try:
            u = urlparse(url)
        except Exception:
            skipped += 1
            continue
        if u.scheme not in ("http", "https") or not u.netloc:
            skipped += 1
            continue
        if ("`" in url or "${" in url
                or any(ord(c) < 32 for c in url)):
            skipped += 1
            continue
        if url in seen:
            skipped += 1
            continue
        seen.add(url)
        keyword = (parts[1] if len(parts) > 1 and parts[1]
                   else draw_tier1_keyword(rng))
        dwell = None
        if len(parts) > 2 and parts[2]:
            try:
                dwell = int(parts[2])
            except ValueError:
                dwell = None
            if dwell is not None and not (MIN_DWELL_S
                                          <= dwell <= MAX_DWELL_S):
                dwell = None
        source = parts[3] if len(parts) > 3 and parts[3] else None
        host = u.netloc.split(":")[0]
        if host.startswith("www."):
            host = host[4:]
        links.append({"url": url, "keyword": keyword, "dwell": dwell,
                      "source": source, "host": host})
    return links, skipped


def links_path(base=None) -> Path:
    """Path links-script4.txt yang berlaku.

    Koreksi Ron 7 Des 16:12: links-script4.txt diinput lewat panel
    File Data Makro seperti txt lain — salinan di pusaka/
    (BOT_DIR/pusaka/links-script4.txt) adalah yang diedit pengguna
    lewat panel, jadi salinan itu yang menang bila ada dan berisi
    link. Di VM pusaka/ tidak memuat file ini (hanya README), jadi
    perilaku loop VM tidak berubah: fallback ke LINKS_FILE di root.
    `base` untuk tes (folder dasar pengganti BOT_DIR)."""
    root = Path(base) if base else BOT_DIR
    pusaka = root / "pusaka" / "links-script4.txt"
    # Audit 10 Des: salinan pusaka adalah yang diedit Ron lewat
    # panel File Data Makro — bila file itu ADA, ia otoritatif
    # walau kosong (txt dikosongkan = Script 4 diam). Fallback
    # root hanya bila salinan pusaka tidak ada sama sekali
    # (jalur VM: pusaka/ hanya berisi README).
    if pusaka.exists():
        return pusaka
    return root / "links-script4.txt"


def _read_text_robust(p: Path) -> str:
    """Baca file teks tahan encoding Windows (Notepad UTF-16/BOM).

    Ron mengedit txt lewat panel File Data Makro / Notepad di
    Windows: file bisa tersimpan UTF-16 atau UTF-8+BOM. Baca
    utf-8-sig dulu, lalu utf-16, terakhir cp1252 — jangan sampai
    Script 4 diam hanya karena encoding file.
    """
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def links_file_status(base=None) -> dict:
    """Status links-script4.txt untuk cek-diri + status UI.

    Mengembalikan {path, exists, n_links, n_skipped, error} —
    tidak pernah melempar. `base` untuk tes."""
    p = links_path(base)
    st = {"path": str(p), "exists": False, "n_links": 0,
          "n_skipped": 0, "error": ""}
    try:
        st["exists"] = p.exists()
        if not st["exists"]:
            st["error"] = "file tidak ditemukan"
            return st
        links, skipped = parse_link_list(_read_text_robust(p))
        st["n_links"] = len(links)
        st["n_skipped"] = skipped
        if not links:
            st["error"] = "file kosong / tidak ada link valid"
    except Exception as exc:  # noqa: BLE001
        st["error"] = f"gagal dibaca: {exc}"
    return st


def chain_sites_status(path=None) -> dict:
    """Status pool situs rantai: {path, exists, n_sites, source}.

    source = "file" bila referrer-chain-sites.json terbaca dan
    berisi situs valid; "cadangan" bila memakai pool bawaan."""
    p = Path(path) if path else CHAIN_SITES_FILE
    st = {"path": str(p), "exists": False, "n_sites": 0,
          "source": "cadangan"}
    try:
        st["exists"] = p.exists()
        if st["exists"]:
            data = json.loads(_read_text_robust(p))
            sites = data["sites"] if isinstance(data, dict) else data
            valid = [v for v in (_valid_chain_site(s)
                                 for s in sites or [])
                     if v is not None]
            if valid:
                st["n_sites"] = len(valid)
                st["source"] = "file"
                return st
    except Exception:  # noqa: BLE001
        pass
    st["n_sites"] = len(_default_chain_sites())
    return st


def load_links_file(path=None):
    """Baca links-script4.txt (kosong/hilang -> ([], 0), bukan error).

    Tanpa `path`: pakai links_path() (pusaka/ menang bila berisi
    link — lihat links_path)."""
    p = Path(path) if path else links_path()
    try:
        return parse_link_list(_read_text_robust(p))
    except FileNotFoundError:
        return [], 0
    except Exception:
        return [], 0


def _valid_source(s: dict):
    """Normalisasi satu entri sumber; None bila tidak valid.

    Field tambahan ronde apply (A6): "weight" (float, bawaan 1.0)
    dan "landingUrls" (daftar varian halaman mendarat website,
    bawaan [landingUrl]) dipertahankan bila ada.
    """
    if not isinstance(s, dict) or not s.get("enabled", True):
        return None
    name, check = s.get("name"), s.get("check")
    kind = s.get("kind", "search")
    try:
        weight = float(s.get("weight", 1.0))
    except (TypeError, ValueError):
        weight = 1.0
    if weight <= 0:
        weight = 1.0
    if not (name and check):
        return None
    if kind == "search":
        search = s.get("searchUrl")
        if not (search and "{q}" in search):
            return None
        return {"name": str(name), "host": str(s.get("host", "")),
                "kind": "search", "searchUrl": str(search),
                "check": str(check), "weight": weight}
    if kind == "website":
        landing = s.get("landingUrl")
        if not landing:
            return None
        variants = s.get("landingUrls")
        if not (isinstance(variants, list) and variants):
            variants = [landing]
        return {"name": str(name), "host": str(s.get("host", "")),
                "kind": "website", "landingUrl": str(landing),
                "landingUrls": [str(v) for v in variants],
                "check": str(check), "weight": weight}
    return None


def _google_geo_override(srcs: list, geo: str):
    """A13/N3 koherensi referrer-GEO: host Google disesuaikan dengan
    GEO proxy (CA -> google.ca, US -> google.com, DE -> google.de,
    dst.). Hanya entri Google yang diubah; sumber lain tidak
    disentuh. GEO tidak dikenal -> google.com (bawaan aman)."""
    host = GOOGLE_GEO_HOSTS.get((geo or "CA").upper(), "google.com")
    out = []
    for s in srcs:
        s = dict(s)
        if s.get("name") == "Google" and s.get("kind") == "search":
            s["searchUrl"] = s["searchUrl"].replace(
                "www.google.com", "www." + host)
            s["host"] = host
            s["check"] = host + "/search"
        out.append(s)
    return out


def load_sources(path=None, geo=None):
    """Baca pool sumber dari referrer-sources.json.

    Hanya sumber enabled:true yang dipakai; entri tidak valid
    dilewati. Bila file hilang, rusak, atau tidak ada sumber valid
    -> pool default. `geo` (bawaan env S4_GEO / "CA") dipakai
    override host Google (A13/N3).
    """
    if geo is None:
        geo = os.environ.get("S4_GEO", "CA")
    p = Path(path) if path else SOURCES_FILE
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        srcs = data["sources"] if isinstance(data, dict) else data
    except Exception:
        return _google_geo_override(
            [dict(s) for s in DEFAULT_SOURCES], geo)
    out = []
    for s in srcs or []:
        valid = _valid_source(s)
        if valid is not None:
            out.append(valid)
    if not out:
        out = [dict(s) for s in DEFAULT_SOURCES]
    return _google_geo_override(out, geo)


# MITIGASI GOOGLE HOP-1 (§26, pilihan Ron 5 Des 16:47 — "Kurangi Google
# jadi hop 1"): bobot Google HANYA untuk undian HOP 1 (awal kunjungan,
# sesi browser masih dingin) diturunkan 4.5 -> 0.5. Dua captcha S4
# terjadi di hop 1 — Etobicoke 99.252.88.53 (q=asiafilm) + North York
# 104.158.172.49 (15:56, query Tier-1 'insurance for gig workers quotes
# guide', 10 dtk sesudah mulai) — sementara Google di hop 2+ sejauh ini
# aman (test-chain: Google hop 2/4/6 tanpa captcha). Dugaan mekanisme:
# sesi baru langsung search = mencurigakan; sesi yang sudah browsing
# dulu = lebih hangat. "Kurangi", bukan "hapus": Google tetap MUNGKIN
# jadi hop 1. Hop 2+ TIDAK berubah — bobot A6 global tetap.
# Distribusi yang diharapkan (total hop-1 = 6.15; total hop-2+ = 10.15):
#   hop 1: Google 0.5/6.15 = ~8% (target 5-10%), Bing/YouTube ~20%
#          masing-masing, 7 situs lain ~7% masing-masing.
#   hop 2+: Google 4.5/10.15 = ~44%, Bing/YouTube ~12% masing-masing,
#          7 situs lain ~4% masing-masing.
# Field `weight_hop1` dibawa tiap situs rantai (JSON suntikan + pool
# cadangan); macro memakainya hanya bila undian itu hop pertama.
# Keputusan Ron 8 Des 00:09: Google dihapus total dari pool hop
# (lihat _valid_chain_site) — override hop-1 Google di bawah kini
# tidak terpakai, dipertahankan hanya sebagai catatan §26.
CHAIN_HOP1_WEIGHT_OVERRIDES = {"Google": 0.5}


def _is_google_site(name, host) -> bool:
    """True bila situs rantai adalah Google (nama/host google.*)."""
    if str(name or "").strip().lower() == "google":
        return True
    h = str(host or "").strip().lower()
    return h.startswith("google.") or ".google." in h


def _valid_chain_site(s: dict):
    """Normalisasi satu situs rantai; None bila tidak valid.

    Aturan pool rantai (spesifikasi Ron 5 Des 15:26): tiap situs
    punya 5-10 DEEP LINK (path lebih dalam dari '/', BUKAN home
    page), semua https, host link cocok dengan host situs.

    Keputusan Ron 8 Des 00:09: Google DIHAPUS TOTAL dari hop
    rantai (hop-1 maupun hop-2+) — situs Google tidak valid di
    pool hop. Referrer mode direct (header saja, tanpa navigasi
    Google) tidak berubah: DEFAULT_SOURCES tetap memuat Google.
    """
    if not isinstance(s, dict):
        return None
    name, host, check = s.get("name"), s.get("host"), s.get("check")
    if _is_google_site(name, host):
        return None
    links = s.get("links")
    if not (name and host and check):
        return None
    if not (isinstance(links, list) and len(links) >= 5):
        return None
    try:
        weight = float(s.get("weight", 1.0))
    except (TypeError, ValueError):
        weight = 1.0
    if weight <= 0:
        weight = 1.0
    clean = []
    for u in links:
        if not (isinstance(u, str) and u.startswith("https://")):
            return None
        p = urlparse(u)
        if p.path in ("", "/") and not p.query:
            return None  # home page telanjang — DILARANG di pool rantai
        # URL search dengan query saja (mis. duckduckgo.com/?q=...)
        # BUKAN home page: query-nya yang menjadikan halaman hasil.
        netloc = p.netloc.lower()
        if not (netloc == host.lower()
                or netloc.endswith("." + host.lower())):
            return None
        clean.append(u)
    return {"name": str(name), "host": str(host),
            "kind": str(s.get("kind", "website")),
            "check": str(check), "weight": weight,
            # §26: bobot khusus undian hop 1 (Google 0.5, lain = weight).
            "weight_hop1": CHAIN_HOP1_WEIGHT_OVERRIDES.get(
                str(name), weight),
            "links": clean}


def _default_chain_sites():
    """Pool rantai CADANGAN (cermin defaultChainSites() di macro) —
    diturunkan dari DEFAULT_SOURCES bila referrer-chain-sites.json
    hilang/rusak. Link website diambil dari landingUrls yang BUKAN
    home page; sumber search menyumbang template searchUrl."""
    out = []
    for s in DEFAULT_SOURCES:
        if _is_google_site(s.get("name"), s.get("host")):
            continue  # Ron 8 Des 00:09: Google keluar pool hop
        links = []
        if s.get("kind") == "website" and s.get("landingUrls"):
            for u in s["landingUrls"]:
                if urlparse(u).path != "/":
                    links.append(u)
        elif s.get("kind") == "search" and s.get("searchUrl"):
            links.append(s["searchUrl"])
        elif s.get("landingUrl"):
            links.append(s["landingUrl"])
        if links:
            out.append({"name": s["name"], "host": s["host"],
                        "kind": s["kind"], "check": s["check"],
                        "weight": s.get("weight", 1.0),
                        # §26: bobot khusus undian hop 1.
                        "weight_hop1": CHAIN_HOP1_WEIGHT_OVERRIDES.get(
                            s["name"], s.get("weight", 1.0)),
                        "links": links})
    return out


def _chain_google_geo_override(sites: list, geo: str):
    """A13/N3 untuk pool rantai: host Google disesuaikan dengan GEO
    proxy (CA -> google.ca, US -> google.com, dst.) — sama seperti
    _google_geo_override untuk pool sumber."""
    host = GOOGLE_GEO_HOSTS.get((geo or "CA").upper(), "google.com")
    out = []
    for s in sites:
        s = dict(s)
        if s.get("name") == "Google":
            s["links"] = [u.replace("www.google.com", "www." + host)
                          for u in s["links"]]
            s["host"] = host
            s["check"] = host + "/search"
        out.append(s)
    return out


def load_chain_sites(path=None, geo=None):
    """Baca pool situs rantai dari referrer-chain-sites.json.

    Hanya situs valid yang dipakai (tiap situs >= 5 deep link,
    tanpa home page — lihat _valid_chain_site); situs tidak valid
    dibuang. Bila file hilang, rusak, atau tidak ada situs valid
    -> pool cadangan dari DEFAULT_SOURCES. `geo` (bawaan env
    S4_GEO / "CA") dipakai override host Google (A13/N3).
    """
    if geo is None:
        geo = os.environ.get("S4_GEO", "CA")
    p = Path(path) if path else CHAIN_SITES_FILE
    try:
        data = json.loads(_read_text_robust(p))
        sites = data["sites"] if isinstance(data, dict) else data
    except Exception:
        return _chain_google_geo_override(_default_chain_sites(), geo)
    out = []
    for s in sites or []:
        valid = _valid_chain_site(s)
        if valid is not None:
            out.append(valid)
    if not out:
        out = _default_chain_sites()
    return _chain_google_geo_override(out, geo)


def scan_recent_chain_links(limit=CHAIN_RECENT_LIMIT, log_dirs=None):
    """Baca baris 'rantai kunjungan:' dari log S4 terakhir,
    kembalikan URL hop terbaru (paling baru dulu, max `limit`) —
    dipakai apply_refer_links untuk menghindari pengulangan
    langsung antar sesi (spesifikasi Ron 5 Des 15:26: situs boleh
    muncul lagi, linknya harus beda).

    Log dipindai: 3 file terbaru runs/loop-logs/iter-*.log + 3 file
    terbaru runs/script4-volume-logs/*.log. Baris lama (format
    tanpa URL) tidak menyumbang apa-apa. Tidak pernah gagal keras
    — bila log tidak ada/rusak, kembalikan [].
    """
    if log_dirs is None:
        log_dirs = [BOT_DIR / "runs" / "loop-logs",
                    BOT_DIR / "runs" / "script4-volume-logs"]
    found = []
    seen = set()
    try:
        files = []
        for d in log_dirs:
            try:
                files.extend(sorted(d.glob("*.log"),
                                    key=lambda p: p.stat().st_mtime,
                                    reverse=True)[:3])
            except OSError:
                continue
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        url_re = re.compile(r"https?://[^\s)]+")
        for p in files:
            try:
                lines = p.read_text(encoding="utf-8",
                                    errors="ignore").splitlines()
            except OSError:
                continue
            for line in reversed(lines):
                if "rantai kunjungan:" not in line:
                    continue
                for u in url_re.findall(line):
                    if u not in seen:
                        seen.add(u)
                        found.append(u)
                        if len(found) >= limit:
                            return found
    except Exception:
        return found
    return found


def _draw_dwell(rng, long_frac, bounce_frac, allow_tail=True):
    """Satu dwell + jenisnya (A5, ronde apply CPM).

    bounce (10-20 dtk, fraksi bounce_frac) — pergi cepat;
    ekor panjang (180-480 dtk, ~4%) — sebagian kecil sangat lama;
    panjang (60-180 dtk, fraksi long_frac dari sisanya) atau pendek
    (20-40 dtk). Hook mode: allow_tail=False (dwell 8 menit di jeda
    loop YT terlalu lama — ekor hanya untuk sesi volume).
    Kembalikan (dwell_dtk, jenis) dengan jenis salah satu dari
    "bounce"/"short"/"long"/"tail"/"manual".
    """
    r = rng.random()
    if r < bounce_frac:
        return rng.randint(*VOLUME_DWELL_BOUNCE), "bounce"
    if allow_tail and r < bounce_frac + VOLUME_TAIL_FRACTION:
        return rng.randint(*VOLUME_DWELL_TAIL), "tail"
    if rng.random() < long_frac:
        return rng.randint(*VOLUME_DWELL_LONG), "long"
    return rng.randint(*VOLUME_DWELL_SHORT), "short"


def _weighted_choice(rng, items, weights):
    """Pilih satu item sebanding bobot (bobot <= 0 diabaikan);
    bila semua bobot 0/kosong -> pilihan seragam."""
    if not items:
        return None
    total = sum(w for w in weights if w > 0)
    if total <= 0:
        return rng.choice(items)
    r = rng.random() * total
    for item, w in zip(items, weights):
        if w <= 0:
            continue
        r -= w
        if r <= 0:
            return item
    return items[-1]


def _is_direct_link(link: dict) -> bool:
    """True bila link ini URL DIRECT (Smartlink Adsterra langsung),
    yaitu host-nya BUKAN asiafilm.org (A10). Link asiafilm =
    shortlink/redirect, bukan direct."""
    return (link.get("host") or "") != "asiafilm.org"


def _split_direct_asiafilm(links):
    """Pisah pool jadi (direct, asiafilm)."""
    direct = [l for l in links if _is_direct_link(l)]
    asia = [l for l in links if not _is_direct_link(l)]
    return direct, asia


def load_link_registry(path=None):
    """Baca registry link {url: tanggal_pertama_dilihat} — rusak /
    hilang -> {} (semua link dianggap matang)."""
    p = Path(path) if path else LINK_REGISTRY_FILE
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def register_links(links, path=None, today=None):
    """Catat tanggal pertama tiap URL terlihat di links-script4.txt
    (atomik; URL lama tidak ditimpa). Kembalikan registry terbaru."""
    import atomic_json
    p = Path(path) if path else LINK_REGISTRY_FILE
    today = today or datetime.now().strftime("%Y-%m-%d")
    urls = [l["url"] for l in (links or []) if l.get("url")]

    def _upd(d):
        if not isinstance(d, dict):
            d = {}
        for u in urls:
            d.setdefault(u, today)
        return d

    return atomic_json.locked_json_update(p, {}, _upd)


def link_warmup_weight(url, registry, today=None):
    """Bobot pemanasan (A13/N4): link berumur < WARMUP_DAYS hari
    -> WARMUP_WEIGHT (0.25); link matang / tidak dikenal -> 1.0."""
    if not registry or url not in registry:
        return 1.0
    today = today or datetime.now().strftime("%Y-%m-%d")
    try:
        first = datetime.strptime(
            str(registry[url]), "%Y-%m-%d").date()
        now = datetime.strptime(today, "%Y-%m-%d").date()
    except Exception:
        return 1.0
    age = (now - first).days
    return WARMUP_WEIGHT if age < WARMUP_DAYS else 1.0


def _direct_probability(direct_frac, direct_pool, asia_pool,
                        registry, today=None):
    """Probabilitas efektif kunjungan memakai link direct (A10 +
    N4): fraksi direct dijitter dikoreksi bobot pemanasan rata-rata
    tiap sub-pool — link direct BARU (bobot 0.25) otomatis mendapat
    porsi lebih kecil sampai berumur >= 3 hari. Bila tidak ada link
    direct -> 0.0; bila tidak ada link asiafilm -> 1.0."""
    if not direct_pool:
        return 0.0
    if not asia_pool:
        return 1.0

    def _avg(pool):
        ws = [link_warmup_weight(l["url"], registry, today)
              for l in pool]
        return sum(ws) / len(ws) if ws else 1.0

    w_d = _avg(direct_pool)
    w_a = _avg(asia_pool)
    num = direct_frac * w_d
    den = num + (1.0 - direct_frac) * w_a
    return num / den if den > 0 else direct_frac


def _choose_link_mixed(rng, links, direct_frac, registry, today=None):
    """Pilih SATU link (dengan pengulangan) mengikuti direct-mix
    + bobot pemanasan (A10 + N4)."""
    direct, asia = _split_direct_asiafilm(links)
    p_dir = _direct_probability(direct_frac, direct, asia,
                                registry, today)
    if direct and (not asia or rng.random() < p_dir):
        pool = direct
    else:
        pool = asia or direct
    weights = [link_warmup_weight(l["url"], registry, today)
               for l in pool]
    return _weighted_choice(rng, pool, weights)


def click_allowed_today(count_path=None, today=None):
    """Guard CTR harian (A1): False bila penghitung hari ini sudah
    >= CLICK_GUARD_MIN_IMPRESSIONS impresi DAN CTR >= 5% — klik
    dimatikan untuk sisa hari itu (sesi/volume/hook). Di bawah n=50
    selalu True (satu klik awal tidak boleh mengunci seharian)."""
    p = Path(count_path) if count_path else VOLUME_COUNT_FILE
    today = today or datetime.now().strftime("%Y-%m-%d")
    try:
        c = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return True
    if not isinstance(c, dict) or c.get("date") != today:
        return True
    imp = int(c.get("total_impressions", 0) or 0)
    clicks = int(c.get("total_clicks", 0) or 0)
    if imp < CLICK_GUARD_MIN_IMPRESSIONS:
        return True
    return (clicks / imp) < CLICK_GUARD_MAX_CTR if imp else True


def pick_links(links, rng=None, max_links: int = MAX_LINKS_PER_RUN,
               count_path=None, registry=None, today=None, h8=None):
    """Acak urutan + ambil 1..max_links link untuk run ini (mode
    normal / hook).

    Ronde apply CPM (A2, A5, A10, N4): tiap link yang dipilih
    mendapat "dwell" (bila tidak ada dwell eksplisit di file —
    distribusi bounce/pendek/panjang, TANPA ekor) + "dwell_kind" +
    "click_through" (True dengan tarif per kunjungan 1-5% yang
    dijitter per run — dulu hook TIDAK PERNAH menandai; guard harian
    bisa mematikan klik) + "direct" (True bila URL direct). Pilihan
    link mengikuti direct-mix + bobot pemanasan (tanpa pengulangan
    dalam satu run).

    `h8` (koreksi Ron 7 Des 16:12 — saklar H8 di tab Script 4 UI):
    False -> click_through dimatikan total (rate 0); True/None ->
    tarif bawaan 1-5% + guard harian (perilaku lama persis, jalur
    loop VM tidak berubah).
    """
    rng = rng if rng is not None else random
    pool = list(links)
    if not pool:
        return []
    registry = registry or {}
    # `today` bisa disuntik (tes guard CTR lintas tanggal — §31:
    # fixture 2026-12-05 gagal di 2026-12-06 karena tanggal nyata
    # tidak cocok; produksi tetap tanggal nyata).
    today = today or datetime.now().strftime("%Y-%m-%d")
    long_frac = rng.uniform(*VOLUME_LONG_FRACTION_RANGE)
    bounce_frac = rng.uniform(*VOLUME_BOUNCE_FRACTION_RANGE)
    ctr = rng.uniform(*CLICK_THROUGH_RANGE)
    direct_frac = rng.uniform(*DIRECT_MIX_RANGE)
    allowed = click_allowed_today(count_path=count_path, today=today) \
        and h8 is not False
    n = rng.randint(1, min(max_links, len(pool)))
    picked = []
    remaining = list(pool)
    for _ in range(n):
        direct, asia = _split_direct_asiafilm(remaining)
        p_dir = _direct_probability(direct_frac, direct, asia,
                                    registry, today)
        if direct and (not asia or rng.random() < p_dir):
            sub = direct
        else:
            sub = asia or direct
        weights = [link_warmup_weight(l["url"], registry, today)
                   for l in sub]
        chosen = _weighted_choice(rng, sub, weights)
        remaining.remove(chosen)
        link = dict(chosen)
        if link.get("dwell") is None:
            dwell, kind = _draw_dwell(rng, long_frac, bounce_frac,
                                      allow_tail=False)
            link["dwell"] = dwell
            link["dwell_kind"] = kind
        else:
            link["dwell_kind"] = "manual"
        link["direct"] = _is_direct_link(link)
        # click_through eksplisit (bila ada di link masukan) TIDAK
        # diundi ulang — seperti dwell eksplisit yang dipertahankan.
        # Dipakai tes mock CTA (paksa klik) dan pemanggil yang
        # memang menentukan; dalam produksi field ini tidak ada dan
        # selalu diundi 1-5% di bawah.
        if "click_through" not in link:
            link["click_through"] = bool(allowed and rng.random() < ctr)
        if h8 is False:
            # Saklar H8 mati menang atas segalanya (termasuk
            # click_through eksplisit dari pemanggil).
            link["click_through"] = False
        picked.append(link)
    return picked


def pick_links_volume(links, rng=None, visits=None,
                      count_path=None, registry=None, today=None,
                      h8=None):
    """Pilih kunjungan untuk satu SESI VOLUME (mode volume Script 4).

    Satu sesi = 1 proxy segar + 10-15 kunjungan (Ron 5 Des 08:18:
    JANGAN 1000 dalam 1 sesi). `visits=None` -> jumlah acak 10-15;
    `visits=N` (int, dipakai live test sesi kecil) -> N kunjungan,
    DIJEPIT ke 1..15 — cap 15 TIDAK PERNAH bisa dilanggar dari
    pemanggil manapun.

    Kunjungan diambil WITH REPLACEMENT dari daftar link (daftar cuma
    2 link, jadi satu sesi berisi ~5-8 kunjungan per link, urutan
    acak) — sampling tanpa pengulangan tidak mungkin untuk 10-15
    kunjungan dari 2 link.

    Dwell BERLAPIS per kunjungan (fokus Ron 5 Des 08:22: impresi +
    CTR + keamanan Adsterra di atas volume mentah) — ronde apply
    (A5): 15-25% BOUNCE (10-20 dtk, TIDAK BOLEH klik-through),
    ~4% ekor panjang 3-8 mnt, sisanya pendek 20-40 dtk / panjang
    60-180 dtk (proporsi panjang dijitter per sesi 0.20-0.40).

    Klik-through (A1, ronde apply: CTR realistis 1-5%, bukan
    5-20%): jumlah klik per sesi diundi binomial dengan tarif sesi
    yang DIACAK per sesi (0.01-0.05), lalu DIJEPIT ke <= 1 klik per
    sesi (cap keras — 1 klik dalam 10-15 kunjungan = 6,7-10%, itu
    batas bawah integer yang mungkin; agregat harian yang dijaga
    <= 5% lewat guard). Kunjungan bounce TIDAK PERNAH dipilih jadi
    klik. Guard harian (CTR hari ini >= 5% pada n >= 50) mematikan
    klik sesi ini sepenuhnya. Macro hanya mengklik bila kunjungan
    ditandai DAN ada elemen CTA yang masuk akal di halaman
    destinasi; tanpa CTA, kunjungan tetap impresi saja.
    Env S4_VOLUME_FORCE_CLICK=1 (live test saja): paksa kunjungan
    pertama sesi klik-through supaya jalur klik CTA terbukti
    ujung-ke-ujung; TIDAK PERNAH dipakai loop volume / paralel.

    Direct-mix (A10): tiap kunjungan memakai link direct dengan
    probabilitas efektif dari DIRECT_MIX_RANGE (0.30-0.50) yang
    dikoreksi bobot pemanasan (N4); tanpa link direct -> 100%
    via asiafilm.
    """
    rng = rng if rng is not None else random
    pool = list(links)
    if not pool:
        return []
    registry = registry or {}
    # `today` bisa disuntik (tes guard CTR lintas tanggal — §31:
    # fixture 2026-12-05 gagal di 2026-12-06 karena tanggal nyata
    # tidak cocok; produksi tetap tanggal nyata).
    today = today or datetime.now().strftime("%Y-%m-%d")
    if visits is None:
        n = rng.randint(VOLUME_MIN_VISITS, VOLUME_MAX_VISITS)
    else:
        n = max(1, min(VOLUME_MAX_VISITS, int(visits)))
    long_frac = rng.uniform(*VOLUME_LONG_FRACTION_RANGE)
    bounce_frac = rng.uniform(*VOLUME_BOUNCE_FRACTION_RANGE)
    ctr = rng.uniform(*CLICK_THROUGH_RANGE)
    direct_frac = rng.uniform(*DIRECT_MIX_RANGE)
    allowed = click_allowed_today(count_path=count_path, today=today) \
        and h8 is not False
    # Dwell dulu (bounce tidak boleh klik) — baru undi klik.
    dwells = []
    kinds = []
    for _ in range(n):
        dwell, kind = _draw_dwell(rng, long_frac, bounce_frac,
                                  allow_tail=True)
        dwells.append(dwell)
        kinds.append(kind)
    max_clicks = 1  # cap keras per sesi (lihat docstring A1)
    non_bounce = [i for i in range(n) if kinds[i] != "bounce"]
    k = 0
    if allowed and non_bounce:
        k = sum(1 for i in non_bounce if rng.random() < ctr)
        k = min(k, max_clicks, len(non_bounce))
    click_idx = set(rng.sample(non_bounce, k)) if k else set()
    if os.environ.get("S4_VOLUME_FORCE_CLICK") == "1":
        click_idx.add(0)
    picked = []
    for i in range(n):
        link = dict(_choose_link_mixed(rng, pool, direct_frac,
                                       registry, today))
        link["dwell"] = dwells[i]
        link["dwell_kind"] = kinds[i]
        link["direct"] = _is_direct_link(link)
        # click_through eksplisit dihormati (bukan bounce) — lihat
        # pick_links; dalam produksi field ini tidak ada.
        if "click_through" in link and kinds[i] != "bounce":
            link["click_through"] = bool(link["click_through"])
        else:
            link["click_through"] = i in click_idx
        if h8 is False:
            # Saklar H8 mati: rate klik 0 mutlak (menang atas
            # eksplisit maupun S4_VOLUME_FORCE_CLICK).
            link["click_through"] = False
        picked.append(link)
    return picked


def apply_refer_links(script: str, links=None, sources=None,
                      rng=None, volume=False, count_path=None,
                      registry_path=None, chain_sites=None,
                      h8=None) -> str:
    """Transform runtime Script 4: suntikkan daftar link + pool sumber.

    Mengganti dua jangkar di 4.refer.js.json dengan literal JSON:
    daftar link run ini (acak 1-3 dari links-script4.txt) dan pool
    sumber dari referrer-sources.json. Idempotent dan no-op bila
    jangkar tidak ditemukan tepat 1x (mis. macro belum di-include).
    Bila daftar link kosong, yang disuntikkan adalah [] — macro lalu
    SKIP sopan di runtime (log "Script 4: daftar link kosong,
    dilewati"), loop TIDAK gagal.

    `volume`: False (bawaan) -> mode normal 1-3 link; True -> mode
    volume 10-15 kunjungan + dwell berlapis + klik-through acak
    (lihat pick_links_volume); int N -> sesi volume N kunjungan
    (dijepit 1..15, dipakai live test sesi kecil).

    Ronde apply CPM: jangkar ketiga `const __V3_S4_VOLUME = false;`
    diganti true/false (macro memakai jeda antar-kunjungan 2-6 mnt
    hanya di mode volume — A7); pool sumber di-override per GEO
    (env S4_GEO, bawaan CA — A13/N3); bila link dimuat dari file,
    registry pemanasan diperbarui (A13/N4) dan guard CTR harian
    dipakai (A1).

    Ronde rantai (5 Des 15:26): jangkar keempat + kelima — pool situs
    rantai dari referrer-chain-sites.json (load_chain_sites; param
    `chain_sites` untuk tes) dan link rantai yang baru dipakai sesi
    sebelumnya (scan_recent_chain_links atas log S4 terakhir) —
    macro menghindari pengulangan link antar sesi. Kedua jangkar
    diganti lenient (hanya bila ditemukan tepat 1x).

    `h8` (koreksi Ron 7 Des 16:12): diteruskan ke picker — False
    mematikan click_through chain (rate 0); True/None = tarif
    bawaan 1-5% + guard harian. Jalur loop VM tidak mengisi h8
    (None) sehingga perilakunya tidak berubah.
    """
    if REFER_MARKER in script:
        return script
    if script.count(REFER_LINKS_ANCHOR) != 1:
        return script
    if script.count(REFER_SOURCES_ANCHOR) != 1:
        return script
    from_file = links is None
    if links is None:
        links, _skipped = load_links_file()
    if sources is None:
        sources = load_sources()
    if chain_sites is None:
        chain_sites = load_chain_sites()
    registry = {}
    if from_file:
        try:
            registry = register_links(links, path=registry_path)
        except Exception:
            registry = load_link_registry(path=registry_path)
    elif registry_path is not None:
        registry = load_link_registry(path=registry_path)
    if volume is False:
        picked = pick_links(links, rng=rng, count_path=count_path,
                            registry=registry, h8=h8)
    else:
        picked = pick_links_volume(
            links, rng=rng,
            visits=None if volume is True else volume,
            count_path=count_path, registry=registry, h8=h8)
    out = script.replace(
        REFER_LINKS_ANCHOR,
        "const __V3_REFER_LINKS = %s; // %s"
        % (json.dumps(picked, ensure_ascii=False), REFER_MARKER), 1)
    out = out.replace(
        REFER_SOURCES_ANCHOR,
        "const __V3_REFER_SOURCES = %s; // %s"
        % (json.dumps(sources, ensure_ascii=False), REFER_MARKER), 1)
    if out.count(CHAIN_SITES_ANCHOR) == 1:
        out = out.replace(
            CHAIN_SITES_ANCHOR,
            "const __V3_CHAIN_SITES = %s; // %s"
            % (json.dumps(chain_sites, ensure_ascii=False),
               REFER_MARKER), 1)
    if out.count(CHAIN_RECENT_ANCHOR) == 1:
        out = out.replace(
            CHAIN_RECENT_ANCHOR,
            "const __V3_CHAIN_RECENT = %s; // %s"
            % (json.dumps(scan_recent_chain_links(),
                          ensure_ascii=False), REFER_MARKER), 1)
    if out.count(VOLUME_ANCHOR) == 1:
        out = out.replace(
            VOLUME_ANCHOR,
            "const __V3_S4_VOLUME = %s;"
            % ("true" if volume is not False else "false"), 1)
    out = _apply_native_injection(out, geo=os.environ.get(
        "S4_GEO", "CA"))
    return out


# ------------------------------------------------ teks injeksi per bahasa
# Keputusan Ron 8 Des 00:10: teks elemen link injeksi mengikuti
# bahasa negara proxy sesi (US/CA/GB -> Inggris; TIDAK PERNAH
# bahasa Indonesia di jalur injeksi). Peta extensible per negara.
LINK_TEXTS_EN = ["Read more", "Learn more", "Continue reading",
                 "View details", "See more", "Full article",
                 "Read the full story", "More information"]
LINK_TEXTS_BY_COUNTRY = {
    "US": LINK_TEXTS_EN, "CA": LINK_TEXTS_EN, "GB": LINK_TEXTS_EN,
    "AU": LINK_TEXTS_EN, "NZ": LINK_TEXTS_EN, "IE": LINK_TEXTS_EN,
    "DE": ["Mehr erfahren", "Weiterlesen", "Details ansehen",
           "Mehr Informationen", "Vollständiger Artikel"],
    "FR": ["Lire la suite", "En savoir plus", "Voir les détails",
           "Plus d'informations", "Article complet"],
    "ES": ["Leer más", "Más información", "Ver detalles",
           "Seguir leyendo", "Artículo completo"],
    "IT": ["Leggi di più", "Scopri di più", "Vedi dettagli",
           "Maggiori informazioni", "Articolo completo"],
    "NL": ["Lees meer", "Meer informatie", "Bekijk details",
           "Verder lezen", "Volledig artikel"],
    "JP": ["続きを読む", "詳細を見る", "もっと見る", "詳しくはこちら"],
    "ID": ["Baca selengkapnya", "Lihat detail", "Info lebih lanjut"],
}


# --- Accept cookies (Ron 8 Des 12:35) -------------------------------------
# Setiap halaman yang dibuka Script 4 (hop maupun landing) yang
# menampilkan banner consent cookies: klik tombol accept-nya
# dengan klik asli. Tombol "Manage preferences"/reject BUKAN
# accept dan tidak pernah dipilih.
# v8: "accept" polos dicabut dari STRONG — label generik hanya
# sah di dalam wadah consent (lihat classify_accept_button).
ACCEPT_STRONG = ["accept all cookies", "accept all", "allow all",
                 "accept cookies", "allow cookies", "i agree",
                 "agree to all", "terima semua", "izinkan semua",
                 "accept & close", "accept and close",
                 "agree and continue"]
ACCEPT_EXACT = {"ok", "agree", "allow", "terima", "setuju",
                "got it", "i accept", "yes, i agree"}
ACCEPT_BAD = ["reject", "decline", "manage", "setting",
              "customi", "preferen", "tolak", "pengaturan",
              "necessary only", "essential only", "more options",
              "cookie settings", "privacy choices",
              # v8 (isu 3): elemen lokasi/setting tidak pernah
              # diklik jalur consent.
              "location", "lokasi", "precise", "site settings",
              "permission", "izin lokasi", "preferences",
              "settings"]


def classify_accept_button(text: str, in_consent: bool = False) -> bool:
    """True bila tombol adalah accept cookies yang aman diklik.

    v8 penjaga wadah: label generik ("ok", "allow", "agree",
    "accept") hanya sah bila elemen berada di dalam wadah
    consent (in_consent=True). Frasa yang menyebut cookie
    ("accept all cookies") sah tanpa wadah. Label lokasi/
    setting selalu False."""
    t = " ".join(str(text or "").strip().lower().split())
    if not t or len(t) > 40:
        return False
    if any(b in t for b in ACCEPT_BAD):
        return False
    strong = any(w in t for w in ACCEPT_STRONG)
    if "cookie" in t and strong:
        return True
    if not in_consent:
        return False
    if t in ACCEPT_EXACT or t == "accept":
        return True
    return strong


def _accept_find_js() -> str:
    strong = json.dumps(ACCEPT_STRONG)
    exact = json.dumps(sorted(ACCEPT_EXACT))
    bad = json.dumps(ACCEPT_BAD)
    return ("() => {var strong=" + strong + ";var exact=" + exact
            + ";var bad=" + bad + ";"
            "var els=Array.from(document.querySelectorAll("
            "'button, a, [role=\"button\"], "
            "input[type=\"button\"], input[type=\"submit\"]'));"
            "function txt(el){return ((el.innerText||"
            "el.getAttribute('aria-label')||el.value||'')"
            ".trim().toLowerCase().replace(/\\s+/g,' '));}"
            "function inConsent(el){var n=el;"
            "for(var i=0;i<6&&n;i++){"
            "var cls=((n.id||'')+' '+"
            "(typeof n.className==='string'?n.className:''))"
            ".toLowerCase();"
            "if(/cookie|consent|gdpr|onetrust|cookiebot|trustarc|cmp/"
            ".test(cls))return true;n=n.parentElement;}"
            "return false;}"
            "function ok(t,el){if(!t||t.length>40)return false;"
            "if(bad.some(function(b){return t.indexOf(b)>=0;}))"
            "return false;"
            "var st=strong.some(function(w){"
            "return t.indexOf(w)>=0;});"
            "if(t.indexOf('cookie')>=0&&st)return true;"
            "if(!inConsent(el))return false;"
            "if(exact.indexOf(t)>=0||t==='accept')return true;"
            "return st;}"
            "var best=null;"
            "for(var i=0;i<els.length;i++){var el=els[i];"
            "var r=el.getBoundingClientRect();"
            "if(r.width<=0||r.height<=0)continue;"
            "var st=getComputedStyle(el);"
            "if(st.visibility==='hidden'||st.display==='none')"
            "continue;"
            "var t=txt(el);if(!ok(t,el))continue;"
            # v8: titik klik acak ber-padding di dalam elemen.
            "var fx=0.2+Math.random()*0.6,fy=0.2+Math.random()*0.6;"
            "var cand={text:t,x:Math.round(r.left+r.width*fx),"
            "y:Math.round(r.top+r.height*fy)};"
            "if(strong.some(function(w){"
            "return t.indexOf(w)>=0;})){best=cand;break;}"
            "if(!best)best=cand;}"
            "return best?JSON.stringify(best):'';}")


ACCEPT_FIND_JS = _accept_find_js()


def find_accept_target(page):
    """Cari tombol accept cookies di frame utama + iframe.

    Mengembalikan (x, y, text) koordinat viewport halaman
    utama, atau None. Tidak mengklik apa pun."""
    frames = []
    try:
        frames = list(page.frames)
    except Exception:
        frames = []
    if not frames:
        try:
            frames = [page.main_frame]
        except Exception:
            frames = []
    for fr in frames:
        try:
            raw = fr.evaluate(ACCEPT_FIND_JS)
        except Exception:
            continue
        if not raw:
            continue
        try:
            d = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            continue
        if not d:
            continue
        x, y = int(d.get("x") or 0), int(d.get("y") or 0)
        # Offset iframe terhadap viewport halaman utama.
        try:
            if fr is not page.main_frame:
                box = fr.frame_element().bounding_box()
                if box:
                    x += int(box["x"])
                    y += int(box["y"])
        except Exception:
            pass
        return (x, y, str(d.get("text") or "accept"))
    return None


def accept_cookies(page, log=None, rng=None, mouse_to=None):
    """Klik accept cookies bila banner tampil (klik asli).

    Mengembalikan teks tombol yang diklik, atau "" bila tidak
    ada tombol accept yang jelas. Sekali klik + satu retry
    bila banner masih ada sesudah klik. Tidak pernah melempar.
    """
    import time as _time
    rng = rng or random.Random()
    clicked = ""
    for attempt in range(2):
        try:
            target = find_accept_target(page)
        except Exception:
            return clicked
        if not target:
            return clicked
        x, y, text = target
        try:
            if mouse_to is not None:
                mouse_to(x, y)
            _time.sleep(rng.uniform(0.12, 0.35))
            page.mouse.click(x, y)
        except Exception:
            return clicked
        clicked = text
        if log is not None:
            try:
                from urllib.parse import urlparse
                host = urlparse(page.url or "").netloc or "?"
            except Exception:
                host = "?"
            try:
                log(f"[s4] accept cookies diklik di {host} "
                    f"('{text}').")
            except Exception:
                pass
        _time.sleep(rng.uniform(0.7, 1.2))
    return clicked


def link_texts_for(country=None, locale=None):
    """Frasa teks link injeksi untuk negara/locale sesi.

    `locale` mis. "en-US" -> negara US. Negara tidak dikenal ->
    Inggris (bahasa pool rantai)."""
    cc = str(country or "").strip().upper()
    if not cc and locale:
        parts = str(locale).replace("_", "-").split("-")
        if len(parts) > 1:
            cc = parts[-1].strip().upper()
    return list(LINK_TEXTS_BY_COUNTRY.get(cc, LINK_TEXTS_EN))


_INJ_TEXTS_ANCHOR = ("const linkTexts = ['Kunjungi situs', "
                     "'Lihat selengkapnya', 'Buka situs', "
                     "'Kunjungi website'];")
_INJ_STYLE_OLD = ("a.style.cssText = 'position:fixed;left:\" + "
                  "linkLeft + \"px;top:\" + linkTop + \"px;"
                  "z-index:2147483647;font-size:22px;line-height:1.3;"
                  "padding:14px 22px;background:#ffffff;color:#1a0dab;"
                  "border:2px solid #1a0dab;border-radius:8px;"
                  "text-decoration:none;font-family:Arial,sans-serif;'")
_INJ_STYLE_NEW = ("a.style.cssText = 'font:inherit;color:inherit;"
                  "text-decoration:underline;cursor:pointer;'")
_INJ_APPEND_OLD = "document.body.appendChild(a);"
_INJ_APPEND_NEW = ("(document.querySelector('article p, main p, "
                   "article, main') || document.body)"
                   ".appendChild(a);"
                   " a.scrollIntoView({block:'center'});")


def _apply_native_injection(script: str, geo=None) -> str:
    """Transform runtime injeksi makro 4.refer (Ron 8 Des 00:10):
    teks link mengikuti bahasa negara proxy + gaya native
    (tipografi warisan halaman, disisipkan ke alur konten
    article/main — bukan tombol mencolok). Semua penggantian
    terjaga hitungan tepat-1; jangkar tidak cocok -> makro
    dibiarkan apa adanya. File pusaka tidak diubah."""
    out = script
    if out.count(_INJ_TEXTS_ANCHOR) == 1:
        texts = link_texts_for(country=geo)
        out = out.replace(
            _INJ_TEXTS_ANCHOR,
            "const linkTexts = %s;" % json.dumps(
                texts, ensure_ascii=False), 1)
    if out.count(_INJ_STYLE_OLD) == 1:
        out = out.replace(_INJ_STYLE_OLD, _INJ_STYLE_NEW, 1)
    if out.count(_INJ_APPEND_OLD) == 1:
        out = out.replace(_INJ_APPEND_OLD, _INJ_APPEND_NEW, 1)
    return out


def _geo_now(now=None, geo=None):
    """Waktu sekarang (aware) di zona GEO target (bawaan env S4_GEO
    / "CA"). `now` boleh datetime aware (untuk test deterministik)."""
    if now is not None:
        return now
    geo = geo or os.environ.get("S4_GEO", "CA")
    tz_name = GEO_TZ.get(geo.upper(), "America/Toronto")
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(tz_name))
    except Exception:
        # Fallback tanpa zoneinfo: offset tetap EST (UTC-5, benar
        # untuk Toronto di musim dingin; musim panas selisih 1 jam).
        from datetime import timezone, timedelta
        return datetime.now(timezone(timedelta(hours=-5)))


def diurnal_factor(now=None, geo=None):
    """Faktor pengali RUN_CHANCE menurut jam setempat GEO target
    (A8): 08:00-23:00 -> 1.0 (jam aktif); 06:00-08:00 -> 0.7;
    23:00-03:00 -> 0.5 (malam, tetap ada tapi ditekan);
    03:00-06:00 -> 0.15 (hampir tidak ada traffic nyata)."""
    h = _geo_now(now, geo).hour
    if 8 <= h < 23:
        return 1.0
    if 6 <= h < 8:
        return 0.7
    if h >= 23 or h < 3:
        return 0.5
    return 0.15


def diurnal_sleep_seconds(now=None, geo=None):
    """Detik sampai 06:00 setempat bila sekarang 03:00-06:00
    (jendela yang ditekan — loop volume TIDAK memulai sesi baru);
    0 di luar jendela itu."""
    t = _geo_now(now, geo)
    if 3 <= t.hour < 6:
        target = t.replace(hour=6, minute=0, second=0,
                           microsecond=0)
        return int((target - t).total_seconds())
    return 0


def script4_gate(rng=None, chance: float = RUN_CHANCE, now=None,
                 geo=None):
    """Gate naturalness: apakah Script 4 jalan di jeda ini, dan
    berapa detik tunggu sebelum mulai.

    Kembalikan (run: bool, wait_s: int). run=True dengan peluang
    `chance` (default RUN_CHANCE = 0.6 — jangan tiap jeda selalu
    jalan) DIKALI faktor diurnal (A8 — jam 03:00-06:00 Toronto
    hampir tidak pernah jalan); wait_s acak dalam
    WAIT_BEFORE_RUN_S bila run, 0 bila skip. rng boleh
    random.Random(seed) untuk test deterministik; `now` datetime
    aware untuk test deterministik (bawaan: waktu sekarang).
    Dipakai loop_continuous.sh lewat CLI `--gate` (cetak
    "RUN <wait>" atau "SKIP").
    """
    rng = rng if rng is not None else random
    eff = chance * diurnal_factor(now=now, geo=geo)
    if rng.random() >= eff:
        return False, 0
    lo, hi = WAIT_BEFORE_RUN_S
    return True, rng.randint(lo, hi)


def parse_session_log(text: str):
    """Parse log satu sesi Script 4 -> metrik impresi/klik.

    IMPRESI = baris 'Script 4: mendarat di target via ...' (kunjungan
    yang sampai di destinasi + halaman termuat + browsing).
    KLIK = baris 'Script 4: klik CTA di destinasi: ...' (kunjungan
    yang klik-through pada elemen CTA di halaman destinasi).
    per_link dihitung dari baris awal kunjungan yang diikuti
    'mendarat' sebelum baris awal berikutnya; klik diatribusikan ke
    link yang terakhir mendarat. Baris awal kunjungan (ronde rantai
    5 Des 15:26): 'Script 4: rantai: N hop untuk <url>' — format
    lama 'Script 4: sumber terpilih: ... — <url>' tetap diterima
    (log lama di arsip). Format direct (s4_direct.py, 5 Des 21:48):
    '[S4-DIRECT] target: <url>' = awal kunjungan, '[S4-DIRECT]
    SESI OK: <url> <- ...' = mendarat (1 impresi). Klik direct
    (H8, 7 Des): '[S4-DIRECT] klik CTA: ...' = 1 klik, diatribusikan
    ke link kunjungan berjalan — tanpa H8 baris ini tidak pernah
    muncul, jadi log lama ter-parse persis seperti sebelumnya. attempts = jumlah baris awal kunjungan
    (termasuk yang gagal mendarat).
    Kembalikan dict {impressions, clicks, attempts, per_link,
    per_link_clicks}.
    """
    impressions = 0
    clicks = 0
    attempts = 0
    per_link: dict = {}
    per_link_clicks: dict = {}
    current_url = None
    for line in (text or "").splitlines():
        if "Script 4: sumber terpilih:" in line:
            attempts += 1
            # URL link ada sesudah " — " di akhir baris.
            current_url = (line.rsplit(" — ", 1)[-1].strip()
                           if " — " in line else None)
        elif "Script 4: rantai:" in line and " hop untuk " in line:
            attempts += 1
            # URL link ada sesudah " hop untuk " di akhir baris.
            current_url = line.rsplit(" hop untuk ", 1)[-1].strip()
        elif "[S4-DIRECT] target:" in line:
            attempts += 1
            current_url = line.rsplit("target:", 1)[-1].strip()
        elif "[S4-DIRECT] SESI OK:" in line:
            impressions += 1
            url = line.rsplit("SESI OK:", 1)[-1].strip()
            url = url.split(" <- ", 1)[0].strip() if " <- " in url else url
            if url:
                current_url = url
            if current_url:
                per_link[current_url] = \
                    per_link.get(current_url, 0) + 1
        elif "[S4-DIRECT] klik CTA:" in line:
            clicks += 1
            if current_url:
                per_link_clicks[current_url] = \
                    per_link_clicks.get(current_url, 0) + 1
        elif "Script 4: mendarat di target via" in line:
            impressions += 1
            if current_url:
                per_link[current_url] = \
                    per_link.get(current_url, 0) + 1
        elif "Script 4: klik CTA di destinasi:" in line:
            clicks += 1
            if current_url:
                per_link_clicks[current_url] = \
                    per_link_clicks.get(current_url, 0) + 1
    return {"impressions": impressions, "clicks": clicks,
            "attempts": attempts, "per_link": per_link,
            "per_link_clicks": per_link_clicks}


def _volume_count_default(today: str):
    return {"date": today, "total_impressions": 0,
            "total_clicks": 0, "total_sessions": 0,
            "total_attempts": 0, "per_link": {},
            "per_link_clicks": {}, "ctr": 0.0,
            "ramp_start": RAMP_START,
            "daily_cap": daily_cap(today),
            "counted_logs": {}}


def update_volume_count(log_text: str, count_path=None,
                       today: str = None, sessions: int = 1,
                       log_id: str = None):
    """Tambah metrik satu sesi ke penghitung harian (atomik).

    File runs/script4-volume-count.json: {date, total_impressions,
    total_clicks, total_sessions, total_attempts, per_link,
    per_link_clicks, ctr, counted_logs}. Bila tanggal tersimpan beda
    dengan hari ini -> reset dari nol (hari baru). ctr = klik/impresi
    (0.0 bila impresi 0). Kembalikan dict counter terbaru (dengan
    kunci transien "_delta" = metrik yang BARU ditambahkan panggilan
    ini; tidak ikut tersimpan).
    `sessions`: berapa sesi yang diwakili log_text ini (bawaan 1 —
    loop volume; paralel Windows memanggil sekali per ronde dengan
    sessions = jumlah worker yang benar-benar berkunjung).
    `log_id` (§31, 6 Des): identitas log sumber (nama file). Bila
    diisi, penghitungan IDEMPOTEN per log: snapshot metrik terakhir
    per log_id disimpan di counted_logs dan yang ditambahkan hanya
    SELISIHNYA — jadi --count-session boleh dipanggil sesudah TIAP
    kunjungan S4 (bukan hanya sesudah fase S4 selesai) tanpa hitung
    ganda. Ini menutup kehilangan impresi saat VM restart membunuh
    loop di tengah fase S4 (terbukti 6 Des 16:47: 3 kunjungan
    direct-bot-163757.log tidak pernah terhitung). Tanpa log_id
    perilaku lama dipertahankan persis.
    """
    import atomic_json
    p = Path(count_path) if count_path else VOLUME_COUNT_FILE
    today = today or datetime.now().strftime("%Y-%m-%d")
    metrics = parse_session_log(log_text)
    delta = {"impressions": 0, "clicks": 0, "attempts": 0,
             "sessions": 0, "per_link": {}, "per_link_clicks": {}}

    def _upd(d):
        if not isinstance(d, dict) or d.get("date") != today:
            d = _volume_count_default(today)
        d.setdefault("counted_logs", {})
        if log_id:
            prev = d["counted_logs"].get(log_id) or {}
            delta["impressions"] = max(
                0, metrics["impressions"] - int(prev.get("impressions", 0)))
            delta["clicks"] = max(
                0, metrics["clicks"] - int(prev.get("clicks", 0)))
            delta["attempts"] = max(
                0, metrics["attempts"] - int(prev.get("attempts", 0)))
            delta["sessions"] = 0 if prev else sessions
            for url, n in metrics["per_link"].items():
                dn = max(0, n - int((prev.get("per_link") or {}).get(url, 0)))
                if dn:
                    delta["per_link"][url] = dn
            for url, n in metrics["per_link_clicks"].items():
                dn = max(0, n - int(
                    (prev.get("per_link_clicks") or {}).get(url, 0)))
                if dn:
                    delta["per_link_clicks"][url] = dn
            d["counted_logs"][log_id] = {
                "impressions": metrics["impressions"],
                "clicks": metrics["clicks"],
                "attempts": metrics["attempts"],
                "per_link": dict(metrics["per_link"]),
                "per_link_clicks": dict(metrics["per_link_clicks"])}
        else:
            delta["impressions"] = metrics["impressions"]
            delta["clicks"] = metrics["clicks"]
            delta["attempts"] = metrics["attempts"]
            delta["sessions"] = sessions
            delta["per_link"] = dict(metrics["per_link"])
            delta["per_link_clicks"] = dict(metrics["per_link_clicks"])
        d["total_impressions"] += delta["impressions"]
        d["total_clicks"] += delta["clicks"]
        d["total_sessions"] += delta["sessions"]
        d["total_attempts"] += delta["attempts"]
        for url, n in delta["per_link"].items():
            d["per_link"][url] = d["per_link"].get(url, 0) + n
        for url, n in delta["per_link_clicks"].items():
            d["per_link_clicks"][url] = \
                d["per_link_clicks"].get(url, 0) + n
        imp = d["total_impressions"]
        d["ctr"] = round(d["total_clicks"] / imp, 4) if imp else 0.0
        return d

    result = atomic_json.locked_json_update(
        p, _volume_count_default(today), _upd)
    result["_delta"] = delta
    return result


def _daily_jitter(date_str: str) -> float:
    """Jitter deterministik per tanggal: 0.8-1.2 (variasi harian
    ±20% pada cap — total harian tidak boleh kaku sama tiap hari)."""
    import hashlib
    h = int(hashlib.md5(date_str.encode()).hexdigest()[:8], 16)
    return 0.8 + 0.4 * (h % 1000) / 1000.0


def daily_cap(date_str=None, ramp_start=RAMP_START):
    """Cap kunjungan harian (A11, ramp-up): offset hari dari
    RAMP_START -> minggu 1: 200, minggu 2: 500, minggu 3+: 1000 —
    dikali jitter harian 0.8-1.2. Cap dihitung dari IMPRESI
    (kunjungan yang tercatat), bukan attempts."""
    d = date_str or datetime.now().strftime("%Y-%m-%d")
    try:
        start = datetime.strptime(ramp_start, "%Y-%m-%d").date()
        day = datetime.strptime(d, "%Y-%m-%d").date()
        offset = max(0, (day - start).days)
    except Exception:
        offset = 0
    base = DAILY_CAP_SCHEDULE[-1][1]
    for off, cap in DAILY_CAP_SCHEDULE:
        if offset >= off:
            base = cap
    return int(round(base * _daily_jitter(d)))


def cap_status(count_path=None, today=None):
    """(cap, dipakai_impresi, tercapai?) untuk hari ini. Dipakai
    loop volume / paralel SEBELUM memulai sesi: bila tercapai,
    jangan ambil proxy baru — tidur lalu cek lagi besok."""
    p = Path(count_path) if count_path else VOLUME_COUNT_FILE
    today = today or datetime.now().strftime("%Y-%m-%d")
    cap = daily_cap(today)
    used = 0
    try:
        c = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(c, dict) and c.get("date") == today:
            used = int(c.get("total_impressions", 0) or 0)
    except Exception:
        used = 0
    return cap, used, used >= cap


def cpm_ci(ecpm: float, n: int, cv: float = 3.0):
    """CI 95% eCPM (rencana §B.2): SE ≈ eCPM × CV/√n; 95% CI =
    ±1,96×SE. n=0 atau eCPM<=0 -> (0.0, 0.0)."""
    if n <= 0 or ecpm <= 0:
        return (0.0, 0.0)
    half = 1.96 * ecpm * cv / (n ** 0.5)
    return (round(max(0.0, ecpm - half), 4),
            round(ecpm + half, 4))


def cpm_decision(control: dict, variant: dict, cv: float = 3.0):
    """Keputusan A/B per §B.2: control/variant = {"ecpm": float,
    "n": int}. Menang bila rasio >= 1,3 DAN CI 95% tidak
    bersinggungan DAN n >= 300/sel; menang kuat bila rasio >= 1,5
    dan n >= 500/sel. Kembalikan dict verdict + angka."""
    ce, cn = float(control.get("ecpm", 0) or 0), int(control.get("n", 0))
    ve, vn = float(variant.get("ecpm", 0) or 0), int(variant.get("n", 0))
    ratio = (ve / ce) if ce > 0 else 0.0
    c_lo, c_hi = cpm_ci(ce, cn, cv)
    v_lo, v_hi = cpm_ci(ve, vn, cv)
    overlap = not (v_lo > c_hi or c_lo > v_hi)
    n_ok = cn >= 300 and vn >= 300
    strong_n = cn >= 500 and vn >= 500
    if ratio >= 1.5 and not overlap and strong_n:
        verdict = "menang kuat"
    elif ratio >= 1.3 and not overlap and n_ok:
        verdict = "menang"
    elif ratio < 1.0 and not overlap and n_ok:
        verdict = "kalah"
    else:
        verdict = "tidak meyakinkan"
    return {"ratio": round(ratio, 3), "ci_overlap": overlap,
            "n_ok": n_ok, "verdict": verdict,
            "control_ci": [c_lo, c_hi], "variant_ci": [v_lo, v_hi]}


def _cpm_grouping_stats(grouping: dict):
    """Hitung eCPM + CI tiap sel grouping {nama: {impressions,
    revenue}} -> {nama: {impressions, revenue, ecpm, ci}}."""
    out = {}
    for name, cell in (grouping or {}).items():
        if not isinstance(cell, dict):
            continue
        imp = int(cell.get("impressions", 0) or 0)
        rev = float(cell.get("revenue", 0) or 0.0)
        ecpm = round(rev / imp * 1000, 4) if imp else 0.0
        out[str(name)] = {"impressions": imp, "revenue": rev,
                          "ecpm": ecpm, "ci": list(cpm_ci(ecpm, imp))}
    return out


def update_cpm_log(entry: dict, log_path=None):
    """Tambah/perbarui entri HARIAN eksperimen CPM (A12) di
    runs/cpm-experiment-log.json — angka disalin dari panel Adsterra
    tiap akhir hari GMT+00 (oleh parent lewat browser task; subagent
    tidak punya browser).

    entry: {"date": "YYYY-MM-DD", "impressions": N, "revenue": R,
      "groupings": {"placement": {id: {"impressions":..,"revenue":..}},
        "country": {...}, "device": {...}, "os": {...},
        "browser": {...}}, "session_params": {...},
      "cta_variant_mix": {"A": n, "B": n, "C": n, "D": n},
      "notes": "..."}.
    eCPM + CI dihitung otomatis (hari + tiap sel grouping).
    Kembalikan entri hari itu sesudah dihitung.
    """
    import atomic_json
    p = Path(log_path) if log_path else CPM_LOG_FILE
    date = str(entry.get("date") or
               datetime.now().strftime("%Y-%m-%d"))
    imp = int(entry.get("impressions", 0) or 0)
    rev = float(entry.get("revenue", 0) or 0.0)
    ecpm = round(rev / imp * 1000, 4) if imp else 0.0
    day = {"date": date, "impressions": imp, "revenue": rev,
           "ecpm": ecpm, "ci": list(cpm_ci(ecpm, imp)),
           "groupings": {k: _cpm_grouping_stats(v)
                         for k, v in (entry.get("groupings") or {})
                         .items()},
           "session_params": entry.get("session_params") or {},
           "cta_variant_mix": entry.get("cta_variant_mix") or {},
           "notes": entry.get("notes") or ""}

    def _upd(d):
        if not isinstance(d, dict) or "days" not in d:
            d = {"version": 1, "days": {}}
        d["days"][date] = day
        return d

    atomic_json.locked_json_update(p, {"version": 1, "days": {}}, _upd)
    return day


def classify_cta_variant(scan_total: int, sample):
    """Klasifikasi varian CTA destinasi (pemetaan 5 Des, N6):
    A = 0 elemen; B = header Google (About|Store|Gmail);
    C = SIGN UP NOW; D = gaya kasino (total >= 100 / My Wins /
    Hall of Legends); other = lainnya."""
    if not scan_total:
        return "A"
    joined = " | ".join(sample or [])
    if "SIGN UP NOW" in joined:
        return "C"
    if scan_total >= 100 or "My Wins" in joined \
            or "Hall of Legends" in joined:
        return "D"
    if "About" in joined and "Gmail" in joined:
        return "B"
    return "other"


def cta_variant_mix(log_text: str):
    """Hitung varian CTA dari baris log 'CTA di destinasi: N elemen
    klik (contoh: ...)'. Kembalikan {varian: jumlah} (N6 — agregat
    harian untuk dikorelasikan dengan eCPM harian di cpm log)."""
    counts: dict = {}
    pat = re.compile(
        r"CTA di destinasi: (\d+) elemen klik \(contoh: ([^)]*)\)")
    for line in (log_text or "").splitlines():
        m = pat.search(line)
        if not m:
            continue
        total = int(m.group(1))
        sample = [s.strip() for s in m.group(2).split("|")
                  if s.strip() and s.strip() != "-"]
        v = classify_cta_variant(total, sample)
        counts[v] = counts.get(v, 0) + 1
    return counts


def _cli_gate():
    import sys
    run, wait_s = script4_gate()
    print(f"RUN {wait_s}" if run else "SKIP")
    return 0


def _cli_count_session(argv):
    import sys
    if not argv:
        print("penggunaan: uiv_script4.py --count-session <logfile> "
              "[--count-file <path>]", file=sys.stderr)
        return 2
    log_path = Path(argv[0])
    count_path = None
    if "--count-file" in argv:
        i = argv.index("--count-file")
        if i + 1 < len(argv):
            count_path = argv[i + 1]
    try:
        text = log_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"log tidak bisa dibaca: {exc}", file=sys.stderr)
        return 2
    c = update_volume_count(text, count_path=count_path,
                            log_id=log_path.name)
    m = c.get("_delta") or parse_session_log(text)
    sess_ctr = (round(m["clicks"] / m["impressions"], 4)
                if m["impressions"] else 0.0)
    print(f"SESI: +{m['impressions']} impresi, +{m['clicks']} klik "
          f"(CTR sesi {sess_ctr:.1%}) | HARI INI ({c['date']}): "
          f"{c['total_impressions']} impresi / {c['total_clicks']} klik "
          f"/ CTR {c['ctr']:.1%} / {c['total_sessions']} sesi")
    return 0


def _cli_cap_check(argv):
    import sys
    count_path = None
    if "--count-file" in argv:
        i = argv.index("--count-file")
        if i + 1 < len(argv):
            count_path = argv[i + 1]
    cap, used, reached = cap_status(count_path=count_path)
    print(f"{'CAP' if reached else 'OK'} cap={cap} dipakai={used}")
    return 1 if reached else 0


def _cli_diurnal_check():
    secs = diurnal_sleep_seconds()
    print(secs)
    return 0


def _cli_cpm_add(argv):
    import sys
    if not argv:
        print("penggunaan: uiv_script4.py --cpm-add <file.json> "
              "[--cpm-file <path>]", file=sys.stderr)
        return 2
    log_path = None
    if "--cpm-file" in argv:
        i = argv.index("--cpm-file")
        if i + 1 < len(argv):
            log_path = argv[i + 1]
    try:
        entry = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"entri CPM tidak bisa dibaca: {exc}", file=sys.stderr)
        return 2
    day = update_cpm_log(entry, log_path=log_path)
    print(f"CPM {day['date']}: {day['impressions']} impresi, "
          f"${day['revenue']:.3f}, eCPM ${day['ecpm']:.3f} "
          f"(CI 95% ${day['ci'][0]:.3f}-${day['ci'][1]:.3f})")
    return 0


def _cli_cpm_show():
    try:
        print(CPM_LOG_FILE.read_text(encoding="utf-8"))
    except OSError:
        print(json.dumps({"version": 1, "days": {}}))
    return 0


def _cli_cpm_analyze():
    try:
        data = json.loads(CPM_LOG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("belum ada log CPM (runs/cpm-experiment-log.json).")
        return 0
    days = data.get("days", {})
    if not days:
        print("belum ada entri harian di log CPM.")
        return 0
    print("tanggal      | impresi | revenue | eCPM   | CI 95%           "
          "| varian CTA")
    for date in sorted(days):
        d = days[date]
        mix = d.get("cta_variant_mix") or {}
        mix_s = ",".join(f"{k}:{v}" for k, v in sorted(mix.items())) or "-"
        print(f"{date} | {d['impressions']:>7} | "
              f"${d['revenue']:>6.3f} | ${d['ecpm']:>5.3f} | "
              f"${d['ci'][0]:.3f}-${d['ci'][1]:.3f} | {mix_s}")
    return 0


def _cli_cta_mix(argv):
    import sys
    if not argv:
        print("penggunaan: uiv_script4.py --cta-mix <logfile> [...]",
              file=sys.stderr)
        return 2
    counts: dict = {}
    for name in argv:
        try:
            text = Path(name).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"log tidak bisa dibaca: {exc}", file=sys.stderr)
            return 2
        for k, v in cta_variant_mix(text).items():
            counts[k] = counts.get(k, 0) + v
    print(json.dumps(counts, sort_keys=True))
    return 0


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2 and sys.argv[1] == "--gate":
        sys.exit(_cli_gate())
    if len(sys.argv) >= 2 and sys.argv[1] == "--count-session":
        sys.exit(_cli_count_session(sys.argv[2:]))
    if len(sys.argv) >= 2 and sys.argv[1] == "--count-show":
        try:
            print(VOLUME_COUNT_FILE.read_text(encoding="utf-8"))
        except OSError:
            print(json.dumps(_volume_count_default(
                datetime.now().strftime("%Y-%m-%d"))))
        sys.exit(0)
    if len(sys.argv) >= 2 and sys.argv[1] == "--cap-check":
        sys.exit(_cli_cap_check(sys.argv[2:]))
    if len(sys.argv) >= 2 and sys.argv[1] == "--diurnal-check":
        sys.exit(_cli_diurnal_check())
    if len(sys.argv) >= 2 and sys.argv[1] == "--cpm-add":
        sys.exit(_cli_cpm_add(sys.argv[2:]))
    if len(sys.argv) >= 2 and sys.argv[1] == "--cpm-show":
        sys.exit(_cli_cpm_show())
    if len(sys.argv) >= 2 and sys.argv[1] == "--cpm-analyze":
        sys.exit(_cli_cpm_analyze())
    if len(sys.argv) >= 2 and sys.argv[1] == "--cta-mix":
        sys.exit(_cli_cta_mix(sys.argv[2:]))
    print("penggunaan: uiv_script4.py --gate | --count-session "
          "<logfile> [--count-file <path>] | --count-show | "
          "--cap-check | --diurnal-check | --cpm-add <file.json> | "
          "--cpm-show | --cpm-analyze | --cta-mix <logfile> [...]")
    sys.exit(2)

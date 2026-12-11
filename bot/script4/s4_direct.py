#!/usr/bin/env python3
"""Script 4 DIRECT — navigasi langsung ke URL Adsterra dengan Referer injeksi,
pakai bot yang sudah ada (Camoufox/Firefox + Playwright), BUKAN Chromium.

Keputusan Ron 5 Des 21:27 + 21:41: server Adsterra hanya melihat header
request (Referer, Sec-Fetch-*, status) — hop yang di-render tidak meninggalkan
jejak di request, dan "detection of redirects" Adsterra justru mengawasi
rantai redirect. Maka mode direct + injeksi Referer. Chromium TIDAK dipakai
(download cdn.playwright.dev gagal 2x: 90% lalu server closed connection) —
pakai Camoufox yang sudah ada. Firefox tidak punya CDP Network domain, dan
injeksi header saja TERBUKTI tidak cukup (tes live 21:43: wire Referer kena,
tapi document.referrer='' → REF_FAIL) — jadi referrer dipasang di level
navigasi via page.goto(referer=...). Probe echo httpbin 21:47 membuktikan:
goto(referer=...) → wire Referer ✓ + document.referrer ✓ + Sec-Fetch-Mode/
Dest/User ✓; route continue_({headers}) → TIDAK mengirim Referer sama sekali
(dibuang — bukan fallback); Sec-Fetch-Site='none' di semua primitif API
(navigasi browser-initiated, bukan klik) — dicatat, bukan gerbang gagal.
Rantai (macro 4.refer + hook loop) TETAP ADA sebagai baseline canary 10% —
file ini tidak mengubah macro/hook/rantai sama sekali, dan tidak menyentuh
script 1-3.

Cara jalan (VM, headed di Xvfb — jangan headless):
    cd ~/workspace/bot-v3 && ./fetch_proxy.py   # bila shopsocks_raw.json basi
    xvfb-run -a ~/workspace/camoufox/.venv/bin/python script4/s4_direct.py
Wajib pakai proxy (dari shopsocks_raw.json). Tanpa proxy / proxy mati -> exit 2,
TIDAK PERNAH direct tanpa proxy.

Asumsi (1 baris): page.goto(referer=...) membuat wire Referer +
document.referrer konsisten; Sec-Fetch-Site='none' adalah nilai Firefox untuk
navigasi API — diverifikasi runtime oleh gerbang REF_FAIL.

H8 click-through (7 Des 2026, perintah Ron 08:21): di balik flag,
DEFAULT MATI. Penanda aktif: env S4_CLICK_THROUGH=1, atau file
runs/s4-click-through.on (tahan VM restart — guard me-restart loop
tanpa env khusus); env eksplisit menang atas file (S4_CLICK_THROUGH=0
mematikan paksa). Tanpa flag itu perilaku sesi 100% sama seperti
sebelumnya. Saat aktif: 1-5% kunjungan (jitter per kunjungan,
guard CTR harian >=5% pada n>=50 mematikan klik) mengklik CTA asli di
halaman landing (STRONG dulu, lalu GENERIC), lalu browse halaman
penawaran 10-30 dtk + journey 1-2 link internal/opsi kuis/trailer.
LARANGAN KERAS: CTA deposit & instal aplikasi tidak pernah diklik; form
tidak pernah diisi/disubmit (berhenti sebelum submit pada form
email/password/telepon). Perbaikan 7 Des (temuan live FinanceBuzz):
landing form kuis multi-langkah dikenali — opsi radio/checkbox +
tombol langkah (next/continue/get quote/...) terinventarisir sebagai
kelas 'langkah-kuis'; undian klik yang kena menjalankan engagement
kuis maks 3 langkah (opsi acak + Next), berhenti begitu input
sensitif terlihat. Setiap kunjungan (flag nyala/mati) mencatat
satu baris JSON ke runs/landing-study.jsonl (inventaris CTA, sidik
varian, rantai URL, form terlihat) — bahan mempelajari website iklan;
pencatatan dibungkus try/except dan tidak pernah menggagalkan SESI OK.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

BOT_DIR = Path(__file__).resolve().parent.parent
LINKS_FILE = BOT_DIR / "links-script4.txt"
CHAIN_FILE = BOT_DIR / "referrer-chain-sites.json"
RAW_FILE = BOT_DIR / "shopsocks_raw.json"
PROFILE_S4V = BOT_DIR / "profile-s4v"

MAX_RETRIES_403_429 = 2  # retry maks 2x, jangan loop


def log(msg: str) -> None:
    print(f"[S4-DIRECT] {msg}", flush=True)


def _read_links() -> list[str]:
    urls: list[str] = []
    for line in LINKS_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        url = line.split("|")[0].strip()
        if url.startswith("http"):
            urls.append(url)
    return urls


def _read_chain_links() -> list[str]:
    data = json.loads(CHAIN_FILE.read_text(encoding="utf-8"))
    links: list[str] = []

    def _collect(obj) -> None:
        if isinstance(obj, str):
            links.append(obj)
        elif isinstance(obj, list):
            for item in obj:
                _collect(item)
        elif isinstance(obj, dict):
            for key in ("links", "urls", "deep_links"):
                if key in obj:
                    _collect(obj[key])
            if "sites" in obj:
                _collect(obj["sites"])

    _collect(data)
    good = []
    for url in links:
        if not url.startswith("http"):
            continue
        if urlparse(url).path in ("", "/"):
            continue  # deep link saja — bukan home page
        good.append(url)
    return good


def _read_proxy_info():
    """ProxyInfo sesi dari shopsocks_raw.json (shopsocks_client._find_proxies)."""
    sys.path.insert(0, str(BOT_DIR))
    import shopsocks_client

    try:
        raw = json.loads(RAW_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
    found = shopsocks_client._find_proxies(raw)
    return found[0] if found else None


def _lower_headers(headers: dict) -> dict:
    return {str(k).lower(): str(v) for k, v in (headers or {}).items()}


def _draw_dwell(rng):
    """Durasi baca di halaman target — lapis seperti mode rantai (A5),
    aturan Ron 23:38 (jangan barbar, jaga human behavior): 15% bounce
    10-20 dtk, 60% normal 20-60 dtk, 20% panjang 60-150 dtk, 5% ekor
    180-300 dtk. Rata-rata ~60 dtk. Kembalikan (detik, kelas)."""
    r = rng.random()
    if r < 0.15:
        return rng.uniform(10, 20), "bounce"
    if r < 0.75:
        return rng.uniform(20, 60), "normal"
    if r < 0.95:
        return rng.uniform(60, 150), "panjang"
    return rng.uniform(180, 300), "ekor"


def _browse_like_human(page, seconds, rng):
    """Scroll + gerak mouse acak selama `seconds` di halaman target.
    Halaman boleh redirect lanjutan — konteks yang hancur ditelan
    diam-diam (bukan gagal run)."""
    end = time.time() + seconds
    while time.time() < end:
        try:
            dy = rng.choice([-1, 1]) * rng.randint(150, 700)
            page.mouse.wheel(0, dy)
            if rng.random() < 0.5:
                page.mouse.move(rng.randint(100, 1800),
                                rng.randint(100, 900),
                                steps=rng.randint(2, 6))
            time.sleep(rng.uniform(1.5, 5.0))
        except Exception:
            return


# ---------------------------------------------------------------------------
# H8 click-through (7 Des 2026) — di balik flag S4_CLICK_THROUGH=1,
# default MATI. Semua fungsi klasifikasi/keputusan di bawah murni
# (tanpa browser) supaya bisa dites unit; fungsi browser dibungkus
# try/except oleh pemanggil dan tidak pernah menggagalkan SESI OK.
# ---------------------------------------------------------------------------

LANDING_STUDY_FILE = BOT_DIR / "runs" / "landing-study.jsonl"
H8_MARKER_FILE = BOT_DIR / "runs" / "s4-click-through.on"

H8_CLICK_RANGE = (0.01, 0.05)  # tarif klik per kunjungan (jitter)
H8_STRONG = ("sign up", "signup", "register", "claim", "get started",
             "verify", "join", "claim now", "play now", "watch trailer")
# GENERIC mengikuti pola rantai (4.refer.src.js) TANPA "submit":
# garis form melarang klik submit, jadi kata itu tidak pernah jadi
# pemicu klik di H8.
H8_GENERIC = ("continue", "watch", "play", "learn more", "confirm",
              "next", "open", "free", "start", "proceed", "enter",
              "access", "get access", "watch now", "click here")
H8_BAD = ("close", "cancel", "back", "menu", "log in", "sign in",
          "login", "accept", "reject", "cookie", "cookies", "privacy",
          "setting", "manage", "download", "install", "previous",
          "slide", "carousel", "page")
# LARANGAN KERAS (Ron 7 Des 08:21): deposit & instal aplikasi TIDAK
# PERNAH diklik — kelas terpisah, dicek paling dulu.
H8_FORBIDDEN = ("deposit", "add funds", "cashier", "top up", "topup",
                "install", "download app", "get it on google play",
                "google play", "app store", "download now")
H8_FORBIDDEN_HREF = ("play.google.com", "apps.apple.com",
                     "itunes.apple.com")
H8_APP_CONTEXT = ("app", "android", "ios", "apk")
H8_SENSITIVE_TYPES = ("email", "password", "tel")
H8_SENSITIVE_NAME_HINTS = ("email", "e-mail", "pass", "phone", "tel")
# Langkah kuis (perbaikan 7 Des, temuan live FinanceBuzz): halaman
# form lead multi-langkah — opsi radio/checkbox + tombol lanjut.
# Teks langkah dikenali sebagai kelas sendiri 'langkah-kuis';
# terlarang (deposit/instal) tetap dicek paling dulu.
H8_QUIZ_STEP_TEXTS = ("next", "continue", "get quote",
                      "get my quote", "see results", "check rates",
                      "get started")
H8_QUIZ_MAX_STEPS = 3
# H8-deep (7 Des 2026 malam, mandat CPM Ron: tes-cek-modif):
# sesudah klik opsi kuis pertama (undian 1-5% tidak berubah),
# lanjutkan klik opsi/langkah kuis berikutnya sampai input
# sensitif TERLIHAT, form menuntut teks (ZIP), funnel selesai,
# atau cap langkah/waktu tercapai. Bukti kebutuhan: 2 klik live
# 7 Des berhenti di cap lama 3 langkah ('3'->'2004'->'All
# Makes >') padahal funnel FinanceBuzz masih lanjut. Berhenti
# SEBELUM submit/install/deposit/beli — gerbang yang sama
# (pick_quiz_option/pick_quiz_step menolak submit, terlarang,
# dan form sensitif). Progresi per langkah dicatat di
# landing-study (quiz_progression).
H8_DEEP_MAX_STEPS = 12
H8_DEEP_MAX_SECONDS = 240.0
H8_DEEP_SETTLE_BUDGET_S = 15.0


def h8_enabled(env=None, marker_path=None) -> bool:
    """Flag H8 (Ron 7 Des 08:25). Prioritas: env eksplisit menang
    (S4_CLICK_THROUGH=1 nyala, nilai lain termasuk 0 = mati paksa);
    tanpa env, file penanda runs/s4-click-through.on menentukan
    (file ada = aktif; tahan VM restart karena guard me-restart
    loop tanpa env khusus); tanpa keduanya mati."""
    env = os.environ if env is None else env
    val = env.get("S4_CLICK_THROUGH")
    if val is not None:
        return val == "1"
    p = Path(marker_path) if marker_path else H8_MARKER_FILE
    try:
        return p.exists()
    except Exception:
        return False


def click_rate(rng) -> float:
    """Tarif klik kunjungan ini — jitter seragam 1-5% (A1)."""
    return rng.uniform(*H8_CLICK_RANGE)


def should_click(rng, allowed: bool) -> bool:
    """Undian klik: False bila guard harian melarang; selain itu
    True dengan peluang tarif jitter 1-5%."""
    if not allowed:
        return False
    return rng.random() < click_rate(rng)


def classify_cta(text: str, href: str = "") -> str:
    """Klasifikasi teks CTA -> 'terlarang' | 'bad' | 'kuat' |
    'generik' | 'lain'. Terlarang (deposit/instal) dicek paling
    dulu dan tidak pernah diklik dalam keadaan apa pun."""
    t = (text or "").strip().lower()
    h = (href or "").lower()
    if any(p in h for p in H8_FORBIDDEN_HREF):
        return "terlarang"
    if any(p in t for p in H8_FORBIDDEN):
        # "download now" hanya terlarang bila konteks aplikasi;
        # tanpa konteks aplikasi ia jatuh ke BAD ("download").
        if t == "download now" or ("download now" in t and not any(
                c in t for c in H8_APP_CONTEXT)):
            pass
        else:
            return "terlarang"
    if "download" in t and any(c in t for c in H8_APP_CONTEXT):
        return "terlarang"
    if any(p in t for p in H8_BAD):
        return "bad"
    if any(p in t for p in H8_STRONG):
        return "kuat"
    if any(p in t for p in H8_GENERIC):
        return "generik"
    return "lain"


def classify_quiz_step(text: str, href: str = "") -> str:
    """Klasifikasi kontrol langkah kuis -> 'terlarang' | 'bad' |
    'langkah-kuis' | 'lain'. Terlarang (deposit/instal) dicek
    paling dulu via classify_cta; BAD (mis. 'next slide') sesudah
    itu; baru teks langkah kuis (next/continue/get quote/...)."""
    base = classify_cta(text, href)
    if base in ("terlarang", "bad"):
        return base
    t = (text or "").strip().lower()
    if any(p in t for p in H8_QUIZ_STEP_TEXTS):
        return "langkah-kuis"
    return "lain"


def is_quiz_option(el: dict) -> bool:
    """True bila elemen adalah opsi kuis: radio/checkbox (input
    atau labelnya — scan menandai quiz_option) atau role
    radio/checkbox/option."""
    if not isinstance(el, dict):
        return False
    if el.get("quiz_option"):
        return True
    tag = str(el.get("tag") or "").upper()
    typ = str(el.get("type") or "").lower()
    if tag == "INPUT" and typ in ("radio", "checkbox"):
        return True
    if str(el.get("role") or "").lower() in (
            "radio", "checkbox", "option"):
        return True
    return False


def scan_visible_sensitive(scan) -> bool:
    """True bila ada input sensitif (email/tel/password) yang
    TERLIHAT pada scan ini — gerbang berhenti journey kuis.
    Input sensitif yang masih tersembunyi (langkah form
    berikutnya belum tampil) tidak menghentikan langkah kuis."""
    if not isinstance(scan, dict):
        return False
    if scan.get("visible_sensitive"):
        return True
    for f in (scan.get("forms") or []):
        if isinstance(f, dict) and f.get("visible_sensitive"):
            return True
    for e in (scan.get("elements") or []):
        if isinstance(e, dict) and e.get("form_visible_sensitive"):
            return True
    return False


def scan_text_first(scan) -> bool:
    """True bila ada input teks non-sensitif yang terlihat
    (mis. ZIP) — langkah form menuntut ketikan dulu. Kita tidak
    pernah mengisi field teks, jadi ini batas engagement:
    berhenti dengan alasan 'form-teks-dulu', bukan memaksakan."""
    if not isinstance(scan, dict):
        return False
    try:
        return int(scan.get("visible_text_inputs") or 0) > 0
    except Exception:
        return False


def _normalize_scan(scan):
    """Tandai opsi kuis berbentuk tombol jawaban (temuan live
    FinanceBuzz 7 Des: <button class="question-answer-button">
    berteks "1".."4" di dalam kontainer pertanyaan — bukan
    radio/label, jadi is_quiz_option lama melewatkannya).
    Aturan penandaan (idempoten, murni):
    (a) q_container dari scan JS + BUTTON/role-button -> opsi;
    (b) grup tombol: >=2 tombol berteks pendek (<=12) kelas
        'lain', >=2 teks berbeda, bukan submit, bukan di
        header/footer/nav, bukan terlarang/bad -> semua opsi.
    Penandaan tidak mengizinkan klik sendiri — _quiz_option_
    candidate tetap gerbang kliknya (submit/form sensitif)."""
    if not isinstance(scan, dict):
        return scan
    elements = scan.get("elements")
    if not isinstance(elements, list):
        return scan
    group = []
    for el in elements:
        if not isinstance(el, dict) or el.get("quiz_option"):
            continue
        tag = str(el.get("tag") or "").upper()
        role = str(el.get("role") or "").lower()
        if tag != "BUTTON" and role != "button":
            continue
        if el.get("q_container"):
            el["quiz_option"] = True
            continue
        if el.get("in_landmark") or is_submit_control(el):
            continue
        text = str(el.get("text") or "").strip()
        if len(text) < 1 or len(text) > 12:
            continue
        if classify_cta(text, str(el.get("href") or "")) != "lain":
            continue
        group.append(el)
    texts = {str(e.get("text") or "").strip().lower()
             for e in group}
    if len(group) >= 2 and len(texts) >= 2:
        for el in group:
            el["quiz_option"] = True
    return scan


def _scan_signature(scan):
    """Sidik ringkas scan untuk deteksi settle (judul, jumlah
    elemen, jumlah form, jumlah opsi kuis)."""
    if not isinstance(scan, dict):
        return ("", 0, 0, 0)
    elements = [e for e in (scan.get("elements") or [])
                if isinstance(e, dict)]
    quiz = sum(1 for e in elements if is_quiz_option(e))
    return (str(scan.get("title") or ""), len(elements),
            len(scan.get("forms") or []), quiz)


def _scan_settled(prev, cur) -> bool:
    """True bila scan sudah settle: judul terisi, ada elemen/
    form, dan sidik sama dengan scan sebelumnya (render JS
    selesai). Scan pada stub redirect (judul kosong) atau
    render yang masih berubah -> belum settle."""
    if not isinstance(cur, dict) or not isinstance(prev, dict):
        return False
    title, n_el, n_form, _q = _scan_signature(cur)
    if not title:
        return False
    if n_el == 0 and n_form == 0:
        return False
    return _scan_signature(prev) == _scan_signature(cur)


def _quiz_option_candidate(el: dict) -> bool:
    """Opsi kuis boleh diklik: opsi radio/checkbox/tombol
    jawaban, teks wajar, bukan submit, tidak ada input sensitif
    terlihat di form-nya, bukan terlarang/bad. Pengecualian
    submit: BUTTON jawaban di kontainer pertanyaan yang
    form-nya TIDAK punya input sensitif sama sekali — klik =
    menjawab kuis (aksi yang memang dirancang halaman), tidak
    ada data kontak yang bisa terkirim; form sensitif tetap
    memblokir mutlak."""
    if not is_quiz_option(el):
        return False
    text = str(el.get("text") or "").strip()
    if len(text) < 1 or len(text) > 60:
        return False
    if is_submit_control(el):
        if not (el.get("q_container")
                and not el.get("form_sensitive")):
            return False
    if el.get("form_visible_sensitive"):
        return False
    if classify_cta(text, str(el.get("href") or "")) in (
            "terlarang", "bad"):
        return False
    return True


def pick_quiz_option(elements, rng=None):
    """Pilih satu opsi kuis secara ACAK (jangan selalu opsi
    pertama). Kembalikan dict elemen (+_kind 'opsi-kuis') atau
    None."""
    opts = [e for e in (elements or []) if _quiz_option_candidate(e)]
    if not opts:
        return None
    if rng is not None and hasattr(rng, "choice"):
        chosen = dict(rng.choice(opts))
    elif rng is not None:
        chosen = dict(opts[int(rng.random() * len(opts)) % len(opts)])
    else:
        chosen = dict(opts[0])
    chosen["_kind"] = "opsi-kuis"
    return chosen


def pick_quiz_step(elements):
    """Pilih tombol langkah kuis (Next/Continue/Get Quote/...).
    Syarat ketat: klasifikasi langkah-kuis, BUKAN kontrol submit
    (tidak pernah submit), form tanpa input sensitif (baik yang
    terlihat maupun yang ada di form). Next/Continue didahulukan.
    Kembalikan dict elemen (+_kind 'langkah-kuis') atau None."""
    cands = []
    for el in (elements or []):
        if not isinstance(el, dict):
            continue
        text = str(el.get("text") or "").strip()
        if len(text) < 2 or len(text) > 40:
            continue
        if is_submit_control(el):
            continue
        if el.get("form_sensitive") or el.get(
                "form_visible_sensitive"):
            continue
        if classify_quiz_step(
                text, str(el.get("href") or "")) != "langkah-kuis":
            continue
        cands.append(el)
    if not cands:
        return None
    for el in cands:
        if any(p in str(el.get("text") or "").lower()
               for p in ("next", "continue")):
            chosen = dict(el)
            chosen["_kind"] = "langkah-kuis"
            return chosen
    chosen = dict(cands[0])
    chosen["_kind"] = "langkah-kuis"
    return chosen


def plan_quiz_step(scan, rng=None):
    """Keputusan satu langkah kuis (murni, bisa dites).
    Kembalikan (opsi|None, tombol_langkah|None, alasan). Input
    sensitif terlihat -> berhenti total ('form-sensitif'), tidak
    ada klik apa pun."""
    if scan_visible_sensitive(scan):
        return None, None, "form-sensitif"
    elements = (scan or {}).get("elements") if isinstance(scan, dict) \
        else None
    option = pick_quiz_option(elements, rng=rng)
    step = pick_quiz_step(elements)
    if option is None and step is None:
        return None, None, "tanpa-kuis"
    return option, step, "langkah-kuis"


def _quiz_controls_count(elements) -> int:
    """Jumlah kontrol kuis pada daftar elemen (opsi + tombol
    langkah) — sama dengan hitungan quiz_controls di record."""
    n = 0
    for e in (elements or []):
        if not isinstance(e, dict):
            continue
        if is_quiz_option(e) or classify_quiz_step(
                str(e.get("text") or ""),
                str(e.get("href") or "")) == "langkah-kuis":
            n += 1
    return n


def plan_deep_step(scan, rng=None):
    """Keputusan satu langkah H8-deep (murni, bisa dites).
    Kembalikan (target|None, alasan). Urutan gerbang:
    (1) input sensitif terlihat -> berhenti 'form-sensitif';
    (2) opsi kuis boleh diklik -> klik opsi (pilihan acak);
    (3) input teks terlihat tanpa opsi -> 'form-teks-dulu'
        (tombol langkah tidak diklik di atas form teks kosong —
        tidak pernah mengisi field teks, tidak pernah submit);
    (4) tombol langkah kuis -> klik langkah;
    (5) elemen ada tapi kontrol kuis habis -> funnel selesai
        'journey-selesai'; scan kosong/gagal render ->
        'tanpa-target-lanjutan'."""
    if isinstance(scan, dict):
        scan = _normalize_scan(scan)
    if scan_visible_sensitive(scan):
        return None, "form-sensitif"
    elements = (scan or {}).get("elements") if isinstance(scan, dict) \
        else None
    if not elements:
        return None, "tanpa-target-lanjutan"
    option = pick_quiz_option(elements, rng=rng)
    if option is not None:
        return option, "opsi-kuis"
    if scan_text_first(scan):
        return None, "form-teks-dulu"
    step = pick_quiz_step(elements)
    if step is not None:
        return step, "langkah-kuis"
    if _quiz_controls_count(elements) == 0:
        return None, "journey-selesai"
    return None, "tanpa-target-lanjutan"


def deep_signature(scan):
    """Sidik progresi funnel: sidik scan + teks opsi kuis yang
    terlihat. Klik yang tidak mengubah sidik = funnel macet
    (mis. klik tidak memajukan pertanyaan)."""
    if isinstance(scan, dict):
        scan = _normalize_scan(scan)
    elements = (scan or {}).get("elements") if isinstance(scan, dict) \
        else None
    texts = tuple(sorted(
        str(e.get("text") or "").strip().lower()
        for e in (elements or [])
        if isinstance(e, dict) and is_quiz_option(e)))
    return (_scan_signature(scan), texts)


def quiz_step_record(step_n, target, scan_after, step_s=None):
    """Satu entri progresi kuis H8-deep (murni): langkah ke-n,
    opsi/langkah terklik, form terlihat sesudah klik, input
    sensitif terlihat sesudah klik, sisa kontrol kuis, URL."""
    if isinstance(scan_after, dict):
        scan_after = _normalize_scan(scan_after)
    elements = (scan_after or {}).get("elements") \
        if isinstance(scan_after, dict) else None
    forms = (scan_after or {}).get("forms") \
        if isinstance(scan_after, dict) else None
    kind = None
    if isinstance(target, dict):
        kind = target.get("_kind") or target.get("kind")
        if not kind:
            kind = "opsi-kuis" if is_quiz_option(target) \
                else "langkah-kuis"
    return {
        "step": int(step_n),
        "clicked": str((target or {}).get("text") or "")
        if isinstance(target, dict) else "",
        "kind": kind,
        "form_visible": bool(forms),
        "form_sensitive_visible": scan_visible_sensitive(scan_after),
        "quiz_controls": _quiz_controls_count(elements),
        "url": (scan_after or {}).get("url")
        if isinstance(scan_after, dict) else None,
        "step_s": round(float(step_s), 1) if step_s is not None
        else None,
    }


def is_submit_control(el: dict) -> bool:
    """True bila elemen adalah kontrol submit form. Pakai field
    is_submit dari scan bila ada; selain itu hitung dari
    tag/type/in_form (button tanpa type di dalam form = submit)."""
    if not isinstance(el, dict):
        return False
    if "is_submit" in el:
        return bool(el.get("is_submit"))
    tag = str(el.get("tag") or "").upper()
    typ = str(el.get("type") or "").lower()
    if tag == "INPUT" and typ in ("submit", "image"):
        return True
    if tag == "BUTTON" and (typ == "submit"
                            or (typ == "" and el.get("in_form"))):
        return True
    return False


def form_is_sensitive(input_types, input_names=()) -> bool:
    """True bila form punya input email/password/telepon (berdasar
    type atau petunjuk nama/id/autocomplete)."""
    for t in (input_types or []):
        if str(t).lower() in H8_SENSITIVE_TYPES:
            return True
    for n in (input_names or []):
        nl = str(n).lower()
        if any(h in nl for h in H8_SENSITIVE_NAME_HINTS):
            return True
    return False


def _cta_candidate(el: dict) -> bool:
    """Syarat dasar kandidat klik: teks wajar, bukan terlarang/bad,
    bukan kontrol submit, bukan di form sensitif."""
    if not isinstance(el, dict):
        return False
    text = str(el.get("text") or "").strip()
    if len(text) < 2 or len(text) > 40:
        return False
    if is_submit_control(el):
        return False
    if el.get("form_sensitive"):
        return False
    return classify_cta(text, str(el.get("href") or "")) in (
        "kuat", "generik")


def pick_cta(elements):
    """Pilih CTA untuk diklik: STRONG dulu (urutan DOM), lalu
    GENERIC. Terlarang/bad/submit/form-sensitif selalu dilewati.
    Kembalikan dict elemen (+field _tier) atau None."""
    els = [e for e in (elements or []) if _cta_candidate(e)]
    for tier in ("kuat", "generik"):
        for el in els:
            if classify_cta(str(el.get("text") or ""),
                            str(el.get("href") or "")) == tier:
                chosen = dict(el)
                chosen["_tier"] = tier
                return chosen
    return None


def pick_journey_target(elements, current_host: str, visited=(),
                        rng=None):
    """Target langkah journey di halaman penawaran: (1) link
    internal (host sama, belum dikunjungi), (2) opsi kuis / tombol
    non-submit (mis. watch trailer). Submit, terlarang, bad, dan
    elemen form sensitif tidak pernah dipilih. Kembalikan dict
    elemen (+_kind) atau None."""
    visited = set(visited or ())
    internal, quiz = [], []
    for el in (elements or []):
        if not isinstance(el, dict):
            continue
        text = str(el.get("text") or "").strip()
        if len(text) < 1 or len(text) > 40:
            continue
        # Teks 1 karakter hanya untuk opsi kuis (tombol jawaban
        # "1".."4"); elemen lain tetap minimal 2 karakter.
        if len(text) < 2 and not is_quiz_option(el):
            continue
        if is_submit_control(el) or el.get("form_sensitive"):
            continue
        href = str(el.get("href") or "")
        cls = classify_cta(text, href)
        if cls in ("terlarang", "bad"):
            continue
        tag = str(el.get("tag") or "").upper()
        if tag == "A" and href.startswith("http"):
            if urlparse(href).netloc == current_host \
                    and href not in visited:
                internal.append(el)
        elif tag in ("BUTTON", "INPUT") or el.get("role") == "button":
            quiz.append(el)
    if internal:
        chosen = dict(rng.choice(internal) if rng else internal[0])
        chosen["_kind"] = "internal"
        return chosen
    option = pick_quiz_option(elements, rng=rng)
    if option is not None:
        return option
    step = pick_quiz_step(elements)
    if step is not None:
        return step
    if quiz:
        chosen = dict(rng.choice(quiz) if rng else quiz[0])
        chosen["_kind"] = "kuis"
        return chosen
    return None


def plan_click(rng, scan, allowed: bool, enabled: bool):
    """Keputusan klik kunjungan ini (murni, bisa dites).
    Kembalikan (elemen|None, tarif|None, alasan). Flag mati ->
    selalu None tanpa undian."""
    if not enabled:
        return None, None, "flag-mati"
    if not allowed:
        return None, None, "guard-ctr"
    # Penyesuaian terukur sel US baru (8 Des 2026, mulai run
    # 14:15 WIB): kunjungan dengan kontrol kuis (quiz_controls>0)
    # memakai peluang klik ujung atas pita desain (5%) agar
    # H8-deep cukup klik kuis untuk mengukur progresi kedalaman
    # vs eCPM; kunjungan lain tetap undian jitter 1-5%. Penjaga
    # CTR harian dan larangan submit form tidak berubah.
    _scan_norm = _normalize_scan(scan)
    _elements_pre = (_scan_norm or {}).get("elements") \
        if isinstance(_scan_norm, dict) else None
    if _quiz_controls_count(_elements_pre) > 0:
        rate = H8_CLICK_RANGE[1]
    else:
        rate = click_rate(rng)
    if rng.random() >= rate:
        return None, rate, "undian-tidak-klik"
    scan = _normalize_scan(scan)
    elements = (scan or {}).get("elements") if isinstance(scan, dict) \
        else None
    if not elements:
        if scan_visible_sensitive(scan):
            return None, rate, "form-sensitif"
        if scan_text_first(scan):
            return None, rate, "form-teks-dulu"
        return None, rate, "tanpa-cta"
    # Landing form kuis (temuan live FinanceBuzz): bila ada opsi
    # kuis, engagement kuis didahulukan — opsi dipilih dulu, bukan
    # tombol Next (Next tanpa opsi terpilih tidak memajukan form).
    # Input sensitif terlihat di landing kuis = berhenti, tanpa
    # klik apa pun.
    if any(_quiz_option_candidate(e) for e in elements):
        if scan_visible_sensitive(scan):
            return None, rate, "form-sensitif"
        option, _step, _alasan = plan_quiz_step(scan, rng=rng)
        if option is not None:
            option["_tier"] = "langkah-kuis"
            option["_quiz"] = True
            return option, rate, "klik-kuis"
    el = pick_cta(elements)
    if el is not None:
        return el, rate, "klik"
    # Tanpa CTA standar dan tanpa opsi: tombol langkah kuis
    # sendirian (mis. layar pembuka) tetap jadi engagement kuis.
    if scan_visible_sensitive(scan):
        return None, rate, "form-sensitif"
    step = pick_quiz_step(elements)
    if step is None:
        # Langkah form menuntut input teks (mis. ZIP) sebelum
        # opsi apa pun: batas engagement kita — catat, jangan
        # paksakan (tidak pernah mengisi field teks).
        if scan_text_first(scan):
            return None, rate, "form-teks-dulu"
        return None, rate, "tanpa-cta"
    step["_tier"] = "langkah-kuis"
    step["_quiz"] = True
    return step, rate, "klik-kuis"


def _click_allowed_today(count_path=None) -> bool:
    """Guard CTR harian: pakai uiv_script4.click_allowed_today
    bila bisa diimpor; fallback logika cermin (CTR >=5% pada
    n>=50 -> klik mati)."""
    try:
        sys.path.insert(0, str(BOT_DIR))
        import uiv_script4
        return bool(uiv_script4.click_allowed_today(
            count_path=count_path))
    except Exception:
        pass
    p = Path(count_path) if count_path else (
        BOT_DIR / "runs" / "script4-volume-count.json")
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        c = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return True
    if not isinstance(c, dict) or c.get("date") != today:
        return True
    imp = int(c.get("total_impressions", 0) or 0)
    clicks = int(c.get("total_clicks", 0) or 0)
    if imp < 50:
        return True
    return (clicks / imp) < 0.05 if imp else True


def variant_fingerprint(title: str, cta_texts) -> str:
    """Sidik varian landing sederhana: hash judul + jumlah CTA +
    teks CTA pertama (12 hex)."""
    first = cta_texts[0] if cta_texts else ""
    raw = f"{title or ''}|{len(cta_texts or [])}|{first}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def build_landing_record(adsterra_url: str, chain_url: str, scan,
                         dwell_s: float, dwell_class: str,
                         enabled: bool, rate=None, clicked=False,
                         cta_clicked=None, cta_tier=None,
                         url_chain=None, exit_reason="selesai-normal",
                         final_url=None, ts=None, offer_scan=None,
                         quiz_progression=None, h8_deep=False) -> dict:
    """Bangun record landing-study satu kunjungan (murni). Judul +
    inventaris CTA + sidik varian dari halaman LANDING (scan);
    info form dari halaman terakhir yang dilihat (offer_scan bila
    ada — form penawaran adalah yang relevan untuk garis form).
    Hanya tipe input form yang dicatat — tidak pernah nilai input."""
    scan = _normalize_scan(scan) if isinstance(scan, dict) else {}
    elements = scan.get("elements") or []
    cta_texts = [str(e.get("text") or "").strip() for e in elements
                 if isinstance(e, dict) and str(
                     e.get("text") or "").strip()]
    form_source = offer_scan if isinstance(offer_scan, dict) else scan
    forms = form_source.get("forms") or []
    input_types: list[str] = []
    sensitive = False
    for f in forms:
        if not isinstance(f, dict):
            continue
        input_types.extend(str(t) for t in (f.get("input_types") or []))
        if f.get("sensitive"):
            sensitive = True
    title = str(scan.get("title") or "")
    quiz_controls = 0
    for e in elements:
        if not isinstance(e, dict):
            continue
        if is_quiz_option(e) or classify_quiz_step(
                str(e.get("text") or ""),
                str(e.get("href") or "")) == "langkah-kuis":
            quiz_controls += 1
    sensitive_at_landing = scan_visible_sensitive(scan)
    parsed = urlparse(adsterra_url or "")
    link_key = parsed.path.rstrip("/").rsplit("/", 1)[-1] \
        if parsed.path else ""
    return {
        "ts": ts or datetime.now().astimezone().isoformat(
            timespec="seconds"),
        "target_url": adsterra_url,
        "target_host": parsed.netloc,
        "link_key": link_key,
        "referrer_url": chain_url,
        "referrer_host": urlparse(chain_url or "").netloc,
        "title": title,
        "offer_title": str((offer_scan or {}).get("title") or "")
        if isinstance(offer_scan, dict) else None,
        "cta_total": len(cta_texts),
        "cta_inventory": cta_texts[:30],
        "quiz_controls": quiz_controls,
        "visible_text_inputs": int(
            scan.get("visible_text_inputs") or 0),
        "sensitive_at_landing": sensitive_at_landing,
        "variant": variant_fingerprint(title, cta_texts),
        "h8_enabled": bool(enabled),
        "click_rate": round(rate, 4) if rate is not None else None,
        "clicked": bool(clicked),
        "cta_clicked": cta_clicked,
        "cta_tier": cta_tier,
        "h8_deep": bool(h8_deep),
        "quiz_steps_reached": len(quiz_progression or []),
        "quiz_progression": list(quiz_progression or []),
        "url_chain": list(url_chain or []),
        "form_visible": bool(forms),
        "form_input_types": input_types,
        "form_sensitive": sensitive,
        "exit_reason": exit_reason,
        "dwell_s": round(float(dwell_s or 0), 1),
        "dwell_class": dwell_class,
        "final_url": final_url,
    }


def append_landing_record(record: dict, path=None) -> bool:
    """Append satu baris JSON ke landing-study.jsonl. Tidak pernah
    melempar exception — kegagalan catat tidak boleh menggagalkan
    sesi. Kembalikan True bila tertulis."""
    try:
        p = Path(path) if path else LANDING_STUDY_FILE
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False


_SCAN_SELECTOR = (
    'a, button, [role="button"], input[type="submit"],'
    ' input[type="button"], input[type="image"],'
    ' input[type="radio"], input[type="checkbox"], label,'
    ' [role="radio"], [role="checkbox"], [role="option"]')

_SCAN_JS = """() => {
  const SEL = 'a, button, [role="button"], input[type="submit"],' +
    ' input[type="button"], input[type="image"],' +
    ' input[type="radio"], input[type="checkbox"], label,' +
    ' [role="radio"], [role="checkbox"], [role="option"]';
  const els = Array.from(document.querySelectorAll(SEL));
  const idxOf = new Map();
  els.forEach((el, i) => idxOf.set(el, i));
  function isVisible(el) {
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    const cs = getComputedStyle(el);
    return cs.display !== 'none' && cs.visibility !== 'hidden';
  }
  function inputSensitive(i) {
    const t = (i.getAttribute('type') || 'text').toLowerCase();
    if (t === 'email' || t === 'password' || t === 'tel') return true;
    const n = ((i.getAttribute('name') || '') + ' ' +
      (i.getAttribute('id') || '') + ' ' +
      (i.getAttribute('autocomplete') || '')).toLowerCase();
    return /e-?mail|pass|phone|tel/.test(n);
  }
  function formSensitive(f) {
    if (!f) return false;
    for (const i of f.querySelectorAll('input'))
      if (inputSensitive(i)) return true;
    return false;
  }
  function formVisibleSensitive(f) {
    if (!f) return false;
    for (const i of f.querySelectorAll('input')) {
      const t = (i.getAttribute('type') || 'text').toLowerCase();
      if (t === 'hidden') continue;
      if (inputSensitive(i) && isVisible(i)) return true;
    }
    return false;
  }
  function labelFor(input) {
    if (input.id) {
      const l = document.querySelector(
        'label[for="' + CSS.escape(input.id) + '"]');
      if (l) return l;
    }
    return input.closest ? input.closest('label') : null;
  }
  function cleanText(el) {
    return (el.innerText || el.getAttribute('aria-label') ||
      el.value || '').trim().replace(/\\s+/g, ' ');
  }
  function inQuestionContainer(el) {
    // Kontainer pertanyaan kuis (temuan live FinanceBuzz 7 Des:
    // tombol jawaban <button class="question-answer-button"> di
    // dalam .question-answers / [data-object-type="question"]).
    if (el.hasAttribute && el.hasAttribute('ai-cta')) return true;
    let n = el;
    for (let d = 0; n && d < 7; d++) {
      const c = ((n.className || '') + ' ' + (n.id || ''))
        .toString().toLowerCase();
      if (/question|answer|quiz|funnel|survey/.test(c)) return true;
      if (n.getAttribute &&
          n.getAttribute('data-object-type') === 'question')
        return true;
      n = n.parentElement;
    }
    return false;
  }
  const out = [];
  const emittedLabels = new Set();
  function pushEntry(idx, el, text, quizOption, typeOverride) {
    const r = el.getBoundingClientRect();
    const form = el.closest ? el.closest('form') : null;
    const tag = el.tagName;
    const type = typeOverride !== undefined ? typeOverride :
      (el.getAttribute('type') || '').toLowerCase();
    let isSubmit = false;
    if (tag === 'INPUT' && (type === 'submit' || type === 'image'))
      isSubmit = true;
    if (tag === 'BUTTON' && (type === 'submit' ||
        (type === '' && form))) isSubmit = true;
    out.push({i: idx, tag: tag, text: text.slice(0, 60),
      href: el.href || '', type: type,
      role: el.getAttribute('role') || '',
      x: Math.round(r.left + r.width / 2),
      y: Math.round(r.top + r.height / 2),
      in_form: !!form, is_submit: isSubmit,
      form_sensitive: formSensitive(form),
      form_visible_sensitive: formVisibleSensitive(form),
      q_container: inQuestionContainer(el),
      in_landmark: !!(el.closest &&
        el.closest('header,footer,nav')),
      quiz_option: !!quizOption});
  }
  for (let idx = 0; idx < els.length && out.length < 80; idx++) {
    const el = els[idx];
    const tag = el.tagName;
    const type = (el.getAttribute('type') || '').toLowerCase();
    const role = (el.getAttribute('role') || '').toLowerCase();
    if (tag === 'INPUT' && (type === 'radio' || type === 'checkbox')) {
      const lab = labelFor(el);
      if (lab && idxOf.has(lab)) {
        if (emittedLabels.has(idxOf.get(lab))) continue;
        if (!isVisible(lab)) continue;
        const t = cleanText(lab);
        if (!t || t.length > 60) continue;
        emittedLabels.add(idxOf.get(lab));
        pushEntry(idxOf.get(lab), lab, t, true, type);
      } else {
        if (!isVisible(el)) continue;
        const t = cleanText(el);
        if (!t || t.length > 60) continue;
        pushEntry(idx, el, t, true);
      }
      continue;
    }
    if (tag === 'LABEL') {
      if (emittedLabels.has(idx)) continue;
      const ctl = el.control ||
        el.querySelector('input[type="radio"],' +
          ' input[type="checkbox"]');
      if (!ctl) continue;
      const ct = (ctl.getAttribute('type') || '').toLowerCase();
      if (ct !== 'radio' && ct !== 'checkbox') continue;
      if (!isVisible(el)) continue;
      const t = cleanText(el);
      if (!t || t.length > 60) continue;
      emittedLabels.add(idx);
      pushEntry(idx, el, t, true, ct);
      continue;
    }
    if (!isVisible(el)) continue;
    const t = cleanText(el);
    // Tombol jawaban kuis bisa berteks 1 karakter ("1".."4" di
    // FinanceBuzz) — filter <2 lama membuangnya. Teks 1 karakter
    // diterima untuk BUTTON/role tombol; elemen lain tetap >=2.
    const minLen = (tag === 'BUTTON' || role === 'button' ||
      role === 'option' || role === 'radio' ||
      role === 'checkbox') ? 1 : 2;
    if (!t || t.length < minLen || t.length > 60) continue;
    const quizOpt = role === 'radio' || role === 'checkbox' ||
      role === 'option';
    pushEntry(idx, el, t, quizOpt);
  }
  const formInfo = Array.from(document.querySelectorAll('form')).map(
    f => ({input_types: Array.from(f.querySelectorAll('input')).map(
      i => (i.getAttribute('type') || 'text').toLowerCase()),
      sensitive: formSensitive(f),
      visible_sensitive: formVisibleSensitive(f)}));
  let visibleSensitive = formInfo.some(f => f.visible_sensitive);
  if (!visibleSensitive) {
    for (const i of document.querySelectorAll('input')) {
      const t = (i.getAttribute('type') || 'text').toLowerCase();
      if (t === 'hidden') continue;
      if (inputSensitive(i) && isVisible(i)) {
        visibleSensitive = true;
        break;
      }
    }
  }
  // Input teks non-sensitif yang terlihat (mis. ZIP): langkah
  // form yang menuntut ketikan dulu = batas engagement kita
  // (tidak pernah mengisi field teks) -> 'form-teks-dulu'.
  const TEXT_TYPES = ['text', 'search', 'number', 'url', 'date',
    'month', 'week', 'time', ''];
  let visibleTextInputs = 0;
  const textHints = [];
  for (const i of document.querySelectorAll('input')) {
    const t = (i.getAttribute('type') || 'text').toLowerCase();
    if (!TEXT_TYPES.includes(t)) continue;
    if (inputSensitive(i) || !isVisible(i)) continue;
    visibleTextInputs++;
    if (textHints.length < 3) {
      const h = ((i.getAttribute('name') || '') + ' ' +
        (i.id || '') + ' ' +
        (i.getAttribute('placeholder') || '')).trim()
        .toLowerCase().slice(0, 30);
      if (h) textHints.push(h);
    }
  }
  return JSON.stringify({title: document.title || '',
    url: location.href, elements: out, forms: formInfo,
    visible_sensitive: visibleSensitive,
    visible_text_inputs: visibleTextInputs,
    text_input_hints: textHints});
}"""


def _scan_page(page):
    """Scan halaman saat ini (judul, elemen klik, form) via satu
    evaluate, lalu normalisasi opsi kuis tombol jawaban.
    Kembalikan dict atau None bila gagal."""
    try:
        raw = page.evaluate(_SCAN_JS)
        data = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(data, dict):
            return None
        return _normalize_scan(data)
    except Exception:
        return None


def _scan_until_settled(page, rng, budget_s: float):
    """Scan berulang sampai halaman settle (render JS selesai)
    atau budget habis. Temuan live 7 Des: scan tunggal 5-9 dtk
    sesudah goto menangkap stub redirect / funnel yang belum
    ter-render (judul kosong, 0 kontrol) — funnel FinanceBuzz
    baru muncul ±8 dtk sesudah domcontentloaded, dan rantai
    redirect Smartlink menambah waktu. Di sela poll, browse
    singkat seperti manusia (bagian dari dwell). Kembalikan
    scan terakhir (bisa None bila semua gagal)."""
    t_end = time.time() + max(0.0, float(budget_s or 0.0))
    prev = None
    cur = _scan_page(page)
    while not _scan_settled(prev, cur):
        if time.time() >= t_end:
            break
        prev = cur
        _browse_like_human(page, rng.uniform(1.5, 2.5), rng)
        cur = _scan_page(page)
    return cur


def _human_click(page, el: dict, rng) -> None:
    """Klik elemen seperti manusia: scroll ke elemen, gerak mouse
    bertahap (waypoint + jeda ragu), klik asli. Koordinat diambil
    segar sesudah scrollIntoView supaya akurat."""
    idx = el.get("i")
    fresh = page.evaluate(
        """(args) => {
          const els = document.querySelectorAll(args.sel);
          const el = els[args.idx];
          if (!el) return null;
          el.scrollIntoView({block: 'center'});
          const r = el.getBoundingClientRect();
          return {x: Math.round(r.left + r.width / 2),
                  y: Math.round(r.top + r.height / 2)};
        }""", {"sel": _SCAN_SELECTOR, "idx": idx})
    if not fresh:
        raise RuntimeError("elemen CTA tidak ditemukan ulang")
    x = int(fresh["x"]) + rng.randint(-4, 4)
    y = int(fresh["y"]) + rng.randint(-3, 3)
    time.sleep(rng.uniform(0.3, 0.9))
    sx, sy = rng.randint(200, 1600), rng.randint(150, 800)
    page.mouse.move(sx, sy, steps=rng.randint(3, 6))
    mx = (sx + x) // 2 + rng.randint(-120, 120)
    my = (sy + y) // 2 + rng.randint(-80, 80)
    page.mouse.move(mx, my, steps=rng.randint(5, 10))
    time.sleep(rng.uniform(0.15, 0.5))
    page.mouse.move(x, y, steps=rng.randint(6, 14))
    time.sleep(rng.uniform(0.25, 1.0))
    page.mouse.click(x, y, delay=rng.randint(40, 120))


def _wait_url_stable(page, timeout_s: float = 12.0) -> str:
    """Tunggu URL stabil (navigasi via proxy commit lambat):
    poll tiap 0,4 dtk, stabil = 3 bacaan sama berturut-turut."""
    end = time.time() + timeout_s
    last, same = None, 0
    while time.time() < end:
        try:
            cur = page.url
        except Exception:
            break
        if cur == last:
            same += 1
            if same >= 3:
                break
        else:
            last, same = cur, 0
        time.sleep(0.4)
    try:
        return page.url
    except Exception:
        return last or ""


def _h8_journey(page, rng, state: dict) -> None:
    """Sesudah klik CTA: browse halaman penawaran 10-30 dtk, lalu
    1-2 langkah journey (link internal / opsi kuis / trailer).
    Berhenti begitu form sensitif terlihat — tidak pernah submit.
    Mengisi state: url_chain, exit_reason, journey_s, form info
    terakhir (scan_offer)."""
    t0 = time.time()
    try:
        url = _wait_url_stable(page)
        state["url_chain"].append(url)
        _browse_like_human(page, rng.uniform(10, 30), rng)
        visited = set(state["url_chain"])
        for _hop in range(2):
            scan = _scan_page(page)
            state["scan_offer"] = scan
            forms = (scan or {}).get("forms") or []
            if any(isinstance(f, dict) and f.get("sensitive")
                   for f in forms):
                state["exit_reason"] = "form-sensitif"
                break
            host = urlparse(page.url).netloc
            target = pick_journey_target(
                (scan or {}).get("elements"), host, visited, rng=rng)
            if target is None:
                state["exit_reason"] = "tanpa-target-lanjutan"
                break
            log(f"H8 journey: klik '{target.get('text')}' "
                f"({target.get('_kind')})")
            _human_click(page, target, rng)
            url = _wait_url_stable(page)
            state["url_chain"].append(url)
            visited.add(url)
            _browse_like_human(page, rng.uniform(8, 25), rng)
            if target.get("_kind") in (
                    "opsi-kuis", "langkah-kuis", "kuis"):
                # Journey mendarat di funnel kuis: serahkan ke
                # H8-deep supaya langkah kuis berikutnya diikuti
                # sampai depan form sensitif, bukan berhenti di
                # 1-2 hop journey biasa.
                state["quiz_first"] = {
                    "clicked": str(target.get("text") or ""),
                    "kind": "opsi-kuis" if target.get(
                        "_kind") in ("opsi-kuis", "kuis")
                    else "langkah-kuis"}
                _h8_quiz_journey_deep(
                    page, rng, state,
                    skip_first_option=target.get(
                        "_kind") == "opsi-kuis")
                break
        else:
            state["exit_reason"] = "journey-selesai"
        if state["exit_reason"] == "klik":
            state["exit_reason"] = "journey-selesai"
    except Exception as exc:
        state["exit_reason"] = f"journey-error:{type(exc).__name__}"
        log(f"H8 journey berhenti ({exc}) — sesi tetap lanjut")
    state["journey_s"] = time.time() - t0


def _h8_quiz_journey(page, rng, state: dict, first=None,
                     skip_first_option: bool = False) -> None:
    """H8-deep: engagement kuis multi-langkah sesudah klik kuis
    pertama. Poll sampai funnel render settle (deteksi v2:
    q_container + teks 1 karakter + _scan_until_settled), klik
    opsi/langkah berikutnya satu per satu — maks
    H8_DEEP_MAX_STEPS langkah total (termasuk klik pertama
    pemanggil) dan H8_DEEP_MAX_SECONDS detik — sampai input
    sensitif TERLIHAT (form-sensitif), form menuntut teks
    (form-teks-dulu), funnel selesai (journey-selesai), macet
    2x tanpa progresi (tanpa-target-lanjutan), atau cap
    (batas-langkah-deep / batas-waktu-deep). Tidak pernah
    mengisi field teks, tidak pernah submit/install/deposit/
    beli: pick_quiz_option/pick_quiz_step menolak submit,
    terlarang, dan form sensitif; gerbang sensitif dicek ulang
    sebelum tiap klik. Progresi per langkah dicatat ke
    state['quiz_progression'] (langkah ke-n, opsi terklik, form
    terlihat sesudah klik, sensitif terlihat, sisa kontrol).
    Klik pertama pemanggil diteruskan via state['quiz_first']
    ({clicked, kind}) dan dicatat sebagai langkah 1 dengan scan
    settle pertama sesudahnya. skip_first_option=True (klik
    pertama = opsi radio yang butuh Next): langkah deep pertama
    mendahulukan tombol Next/Continue bila ada, bukan memilih
    opsi lain. Jeda manusiawi antar langkah via _human_click +
    browse singkat (scroll/mouse acak)."""
    t0 = time.time()
    progression = state.setdefault("quiz_progression", [])
    state["h8_deep"] = True
    try:
        # Beri waktu transisi pertanyaan berikut ter-render.
        _browse_like_human(page, rng.uniform(2, 3.5), rng)
        scan = _scan_until_settled(
            page, rng, H8_DEEP_SETTLE_BUDGET_S)
        state["scan_offer"] = scan
        first_info = state.get("quiz_first")
        if first_info and not progression:
            progression.append(quiz_step_record(
                1, {"text": first_info.get("clicked") or "",
                    "_kind": first_info.get("kind")},
                scan))
            if scan_visible_sensitive(scan):
                state["exit_reason"] = "form-sensitif"
                state["journey_s"] = time.time() - t0
                state["quiz_steps_reached"] = len(progression)
                return
        pending = first
        first_deep = True
        stall = 0
        while len(progression) < H8_DEEP_MAX_STEPS:
            if time.time() - t0 > H8_DEEP_MAX_SECONDS:
                state["exit_reason"] = "batas-waktu-deep"
                break
            if scan_visible_sensitive(scan):
                state["exit_reason"] = "form-sensitif"
                break
            if pending is not None:
                target, pending = pending, None
            else:
                target, reason = plan_deep_step(scan, rng=rng)
                if target is None:
                    state["exit_reason"] = reason
                    break
                if first_deep and skip_first_option \
                        and not scan_text_first(scan):
                    step_el = pick_quiz_step(
                        (scan or {}).get("elements"))
                    if step_el is not None:
                        target = step_el
            first_deep = False
            sig_before = deep_signature(scan)
            t_step = time.time()
            log(f"H8-deep kuis langkah {len(progression) + 1}: "
                f"klik '{target.get('text')}' "
                f"({target.get('_kind')})")
            _human_click(page, target, rng)
            url = _wait_url_stable(page, timeout_s=6.0)
            if url and (not state["url_chain"]
                        or state["url_chain"][-1] != url):
                state["url_chain"].append(url)
            _browse_like_human(page, rng.uniform(3, 8), rng)
            scan = _scan_until_settled(
                page, rng, H8_DEEP_SETTLE_BUDGET_S)
            state["scan_offer"] = scan
            progression.append(quiz_step_record(
                len(progression) + 1, target, scan,
                step_s=time.time() - t_step))
            if scan_visible_sensitive(scan):
                state["exit_reason"] = "form-sensitif"
                break
            if deep_signature(scan) == sig_before:
                stall += 1
                if stall >= 2:
                    state["exit_reason"] = "tanpa-target-lanjutan"
                    break
            else:
                stall = 0
        else:
            state["exit_reason"] = "batas-langkah-deep"
        if state["exit_reason"] == "klik":
            state["exit_reason"] = "journey-selesai"
    except Exception as exc:
        state["exit_reason"] = f"journey-error:{type(exc).__name__}"
        log(f"H8-deep kuis berhenti ({exc}) — sesi tetap lanjut")
    state["journey_s"] = time.time() - t0
    state["quiz_steps_reached"] = len(progression)


_h8_quiz_journey_deep = _h8_quiz_journey


def run_session(adsterra_url: str, chain_url: str, proxy_info,
                profile_dir=None) -> int:
    """Satu sesi direct via Camoufox. Return 0 sukses; 2 tanpa proxy;
    3 verifikasi gagal; 5 sesi gagal (403/429 habis retry).
    profile_dir: folder profil Camoufox (default PROFILE_S4V; mode
    --rotate memakai profil dari pair pool)."""
    sys.path.insert(0, str(BOT_DIR))
    from socks_relay import SocksRelay
    from camoufox import DefaultAddons
    from camoufox.sync_api import Camoufox

    rng = random.Random()
    observed: dict = {}
    proxy_url = proxy_info.url()
    profile_dir = Path(profile_dir) if profile_dir else PROFILE_S4V

    # Exit IP untuk geoip (best-effort — gagal = lanjut tanpa geoip).
    exit_ip = None
    try:
        import watchdog as watchdog_mod
        exit_ip = watchdog_mod.fetch_exit_ip(proxy_url)
    except Exception as exc:
        log(f"exit IP tidak didapat ({exc}) — lanjut tanpa geoip")

    relay = SocksRelay(proxy_url).start()
    try:
        os.environ["CAMOUFOX_VIRTUAL_DISPLAY_SIZE"] = "1920x1080"
        # Fingerprint pin + prefs dasar dari runner (best-effort).
        fp_pin = None
        prefs: dict = {}
        try:
            import uiv_runner
            fp_pin, _st = uiv_runner.muat_atau_buat_fingerprint(
                str(profile_dir), "windows", (1920, 1080))
            prefs = uiv_runner.prefs_browser_dasar()
        except Exception as exc:
            log(f"helper runner tidak dipakai ({exc}) — fingerprint segar")
        from camoufox.fingerprints import Screen
        cam_kwargs = dict(
            headless=False,
            persistent_context=True,
            user_data_dir=str(profile_dir),
            proxy={"server": relay.local_url},
            os="windows",
            exclude_addons=[DefaultAddons.UBO],
            humanize=True,
            i_know_what_im_doing=True,
            firefox_user_prefs=prefs,
            window=(1920, 1080),
            screen=Screen(min_width=1920, max_width=1920,
                          min_height=1080, max_height=1080),
        )
        if exit_ip:
            cam_kwargs["geoip"] = exit_ip
        if fp_pin is not None:
            cam_kwargs["fingerprint"] = fp_pin

        with Camoufox(**cam_kwargs) as context:
            page = context.pages[0] if context.pages else context.new_page()

            def _on_request(request):
                if request.resource_type == "document" and "document" not in observed:
                    observed["document"] = _lower_headers(request.headers)

            page.on("request", _on_request)

            def _goto():
                observed.pop("document", None)
                # Referrer di level navigasi (bukan cuma header): wire
                # Referer + document.referrer konsisten (browser menghitung
                # Sec-Fetch-Mode/Dest/User; Site='none' untuk navigasi API).
                return page.goto(adsterra_url, referer=chain_url,
                                 wait_until="domcontentloaded")

            status = None
            for attempt in range(1, MAX_RETRIES_403_429 + 2):
                resp = _goto()
                status = resp.status if resp is not None else None
                log(f"attempt {attempt}: status dokumen = {status}")
                if status in (403, 429):
                    if attempt <= MAX_RETRIES_403_429:
                        log(f"status {status} — retry {attempt}/{MAX_RETRIES_403_429}")
                        time.sleep(rng.uniform(2.0, 5.0))
                        continue
                    log(f"SESI GAGAL: status {status} sesudah {attempt} attempt")
                    return 5
                break

            # Verifikasi kawat: header document yang benar-benar terkirim.
            # (Sec-Fetch-Site dicatat saja — Firefox memberi 'none' untuk
            # navigasi API; bukan gerbang gagal.)
            wire = observed.get("document", {})
            if wire.get("referer") != chain_url:
                log(f"REF_FAIL (wire): referer={wire.get('referer')!r} != {chain_url!r}")
                return 3
            log(f"wire OK: referer={wire.get('referer')!r}, "
                f"sec-fetch-site={wire.get('sec-fetch-site')!r} (info saja)")

            referrer = page.evaluate("() => document.referrer")
            if referrer != chain_url:
                log(f"REF_FAIL: document.referrer={referrer!r} != {chain_url!r}")
                return 3
            log(f"document.referrer OK: {referrer!r}")

            # Human behavior (Ron 23:38): baca halaman target seperti
            # manusia — scroll + mouse acak selama dwell berlapis, bukan
            # langsung tutup sesudah verifikasi (0 dtk = sinyal bot).
            # H8 (7 Des): di sela dwell, scan landing untuk
            # landing-study (selalu) dan — hanya bila flag
            # S4_CLICK_THROUGH=1 — undian klik CTA + journey
            # penawaran. Seluruh blok H8/study dibungkus try/except:
            # kegagalan apa pun kembali ke dwell normal dan SESI OK
            # tidak pernah gagal karenanya. Flag mati = dwell utuh
            # seperti sebelum H8 (scan hanya menambah catatan).
            dwell, kelas = _draw_dwell(rng)
            log(f"browsing target {dwell:.0f} dtk ({kelas}) — scroll + mouse acak")
            t_phase = time.time()
            enabled = h8_enabled()
            rate = None
            clicked = False
            cta_clicked = None
            cta_tier = None
            url_chain: list[str] = []
            quiz_progression: list = []
            h8_deep = False
            scan = None
            offer_scan = None
            exit_reason = "selesai-normal" if enabled else "flag-mati"
            try:
                # Ron 8 Des 12:35: accept cookies di landing
                # sebelum browse/scan (klik asli; banner tidak
                # menutupi CTA dan tombol accept tidak terbaca
                # sebagai CTA).
                try:
                    import uiv_script4 as _s4mod
                    _s4mod.accept_cookies(page, log=log, rng=rng)
                except Exception:
                    pass
                # Baca dulu sebentar (manusia membaca sebelum
                # bertindak; halaman juga settle) — bagian dari
                # dwell, bukan tambahan. Lalu scan berulang
                # sampai settle: rantai redirect Smartlink +
                # render JS funnel butuh >9 dtk (temuan live
                # FinanceBuzz 7 Des — scan tunggal menangkap
                # stub, 0 kontrol). Budget poll dibatasi sisa
                # dwell supaya total dwell tidak berubah.
                first_chunk = min(rng.uniform(5, 9), dwell)
                _browse_like_human(page, first_chunk, rng)
                budget = min(28.0, max(
                    0.0, dwell - (time.time() - t_phase) - 10.0))
                scan = _scan_until_settled(page, rng, budget)
                if scan is None:
                    exit_reason = "scan-gagal"
                if enabled:
                    allowed = _click_allowed_today()
                    el, rate, reason = plan_click(
                        rng, scan, allowed, True)
                    exit_reason = reason
                    if el is not None:
                        log(f"H8: klik CTA '{el.get('text')}' "
                            f"(tier {el.get('_tier')}, "
                            f"tarif {rate:.1%})")
                        _human_click(page, el, rng)
                        clicked = True
                        cta_clicked = str(el.get("text") or "")
                        cta_tier = el.get("_tier")
                        # Baris penanda klik untuk penghitung
                        # (parse_session_log: '[S4-DIRECT] klik CTA:')
                        log(f"klik CTA: {cta_clicked!r} "
                            f"(tier {cta_tier})")
                        state = {"url_chain": url_chain,
                                 "exit_reason": "klik",
                                 "quiz_progression": []}
                        if el.get("_quiz"):
                            # Klik undian di atas = langkah kuis
                            # pertama; H8-deep melanjutkan langkah
                            # berikutnya sampai depan form sensitif
                            # / funnel selesai / cap. Bila yang
                            # diklik opsi, langkah deep pertama
                            # mendahulukan Next/Continue; bila yang
                            # diklik tombol langkah, deep memilih
                            # opsi pertanyaan berikutnya.
                            state["quiz_first"] = {
                                "clicked": cta_clicked,
                                "kind": "opsi-kuis"
                                if is_quiz_option(el)
                                else "langkah-kuis"}
                            _h8_quiz_journey_deep(
                                page, rng, state,
                                skip_first_option=is_quiz_option(el))
                        else:
                            _h8_journey(page, rng, state)
                        exit_reason = state["exit_reason"]
                        offer_scan = state.get("scan_offer")
                        quiz_progression = state.get(
                            "quiz_progression") or []
                        h8_deep = bool(state.get("h8_deep"))
            except Exception as exc:
                log(f"H8/landing-study dilewati ({exc}) — "
                    f"lanjut dwell normal")
                if not clicked:
                    exit_reason = "h8-error"
            elapsed = time.time() - t_phase
            if clicked:
                remaining = max(5.0, min(45.0, dwell - elapsed))
            else:
                remaining = max(0.0, dwell - elapsed)
            if remaining > 0:
                _browse_like_human(page, remaining, rng)
            try:
                try:
                    final_url = page.url
                except Exception:
                    final_url = None
                record = build_landing_record(
                    adsterra_url, chain_url, scan, dwell, kelas,
                    enabled, rate=rate, clicked=clicked,
                    cta_clicked=cta_clicked, cta_tier=cta_tier,
                    url_chain=url_chain, exit_reason=exit_reason,
                    final_url=final_url, offer_scan=offer_scan,
                    quiz_progression=quiz_progression,
                    h8_deep=h8_deep)
                if append_landing_record(record):
                    log(f"landing-study: varian {record['variant']} "
                        f"CTA={record['cta_total']} "
                        f"kuis={record['quiz_controls']} "
                        f"klik={'ya' if clicked else 'tidak'} "
                        f"langkah-kuis={record['quiz_steps_reached']} "
                        f"({exit_reason})")
            except Exception:
                pass
            log(f"SESI OK: {adsterra_url} <- {chain_url} (status {status}, "
                f"browsing {dwell:.0f} dtk {kelas})")
            return 0
    finally:
        relay.stop()


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Script 4 DIRECT — Adsterra via bot Camoufox + injeksi Referer")
    ap.add_argument("--adsterra-url", default=None,
                    help="URL Adsterra (default: acak dari links-script4.txt)")
    ap.add_argument("--chain-url", default=None,
                    help="URL rantai sbg Referer (default: acak deep link)")
    ap.add_argument("--rotate", action="store_true",
                    help="pakai rotasi pasangan (proxy, profil) dari pair pool "
                         "(aturan Ron 23:26: proxy boleh dipakai ulang, tapi "
                         "tidak dengan profil yang sama)")
    ap.add_argument("--iteration-proxy", action="store_true",
                    help="proxy iterasi loop (shopsocks_raw.json — proxy yang "
                         "sama dengan script 1,2,3 iterasi ini) + rotasi "
                         "profil dari pair pool (aturan Ron 6 Des 15:02: "
                         "script 1,2,3,4 untuk 1 proxy; profil tidak pernah "
                         "diulang untuk proxy yang sama)")
    args = ap.parse_args()

    rng = random.Random()
    links = _read_links()
    if not links:
        log("GAGAL: links-script4.txt kosong")
        return 2
    adsterra_url = args.adsterra_url or rng.choice(links)
    chain_links = _read_chain_links()
    if not chain_links:
        log("GAGAL: referrer-chain-sites.json kosong")
        return 2
    chain_url = args.chain_url or rng.choice(chain_links)

    profile_dir = PROFILE_S4V
    if args.iteration_proxy:
        # Proxy iterasi (sudah diambil loop untuk script 1-3) + profil
        # rotasi — TIDAK fetch proxy baru (hemat kuota 50/hari).
        proxy_info = _read_proxy_info()
        if proxy_info is None:
            log("GAGAL: tidak ada proxy iterasi (shopsocks_raw.json) — "
                "TIDAK PERNAH direct tanpa proxy")
            return 2
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import pair_pool
        pair = pair_pool.pick_profile_for(proxy_info)
        if pair is None:
            log("GAGAL: semua profil sudah pernah dipasangkan dengan "
                "proxy iterasi ini")
            return 2
        proxy_dict, profile_name = pair
        profile_dir = BOT_DIR / profile_name
        log(f"pair: proxy {proxy_dict['host']}:{proxy_dict['port']} + "
            f"profil {profile_name} (pakai ke-{proxy_dict.get('uses', 1)})")
    elif args.rotate:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import pair_pool
        pair = pair_pool.pick_pair()
        if pair is None:
            log("GAGAL: tidak ada pasangan (proxy, profil) yang bisa dipakai")
            return 2
        proxy_dict, profile_name = pair
        proxy_info = pair_pool.proxy_info_from_dict(proxy_dict)
        profile_dir = BOT_DIR / profile_name
        log(f"pair: proxy {proxy_dict['host']}:{proxy_dict['port']} + "
            f"profil {profile_name} (pakai ke-{proxy_dict.get('uses', 1)})")
    else:
        proxy_info = _read_proxy_info()
        if proxy_info is None:
            log("GAGAL: tidak ada proxy sesi (shopsocks_raw.json) — "
                "TIDAK PERNAH direct tanpa proxy")
            log("petunjuk: jalankan fetch_proxy.py dulu untuk mengambil "
                "proxy, atau pakai --rotate (pool mengambil proxy "
                "sendiri; kredensial shopsocks harus terisi)")
            return 2

    log(f"target: {adsterra_url}")
    log(f"chain (Referer): {chain_url}")
    return run_session(adsterra_url, chain_url, proxy_info, profile_dir)


if __name__ == "__main__":
    raise SystemExit(main())

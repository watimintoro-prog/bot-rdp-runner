"""Tahap 12 RDP: 9 browser, negara tier-1 acak per slot, 90 menit.

Perintah Ron 11 Des 2026 20:10-20:12 WIB: tes tahap 12 R3 juga di
RDP GitHub (repo publik, menit gratis), negara diacak, tahap
YouTube ikut dipantau.

- 9 slot (runner GitHub 4-core; 12 browser tidak realistis di
  sini — angka volume tetap urusan PC Ron).
- Negara per slot: acak dari tier-1 US/GB/DE/AU/CA/NL (pool
  2x tier-1 diacak, 9 slot -> tiap negara >=1 slot). Seed acak
  tercatat di summary supaya pembagian bisa direproduksi.
- Proxy per slot: fetch shopsocks negara slot, dedupe exit IP
  antar slot (fetch ulang maks 3x), verifikasi geo exit lewat
  ip-api via proxy (curl); mismatch -> fetch ulang maks 2x lalu
  terima + catat exit_cc.
- Antrean launch R3 aktif: UIV_LAUNCH_GATE_DIR + MAX=2 diteruskan
  ke tiap runner (termasuk relaunch).
- Budget fetch run ini dari env BUDGET_FETCH_RDP (bawaan 12);
  workflow menghitungnya dari cap harian 230 dikurangi offset
  VM+PC. Budget habis -> slot tanpa proxy berhenti rapi, slot
  berproxy jalan terus.
- Sesi berakhir: proxy mati (penanda log) atau 2 sesi beruntun
  nol pendaratan -> fetch proxy segar negara sama (bila budget);
  selain itu relaunch proxy sama. Putaran per sesi 14.
- Metrik per slot: S4 (pendaratan, CTA, hop gagal) + tahap
  YouTube (putaran berhasil/gagal, video tonton selesai + %
  rata-rata, klik sponsor, consent accept/reject, IKLAN-MACET,
  konteks mati, retry launch) + negara/exit_cc.
- Akhir: summary-tahap12-rdp.json + ringkasan-tahap12-rdp.txt
  di root repo; log slot slot-W0N.log.

Jalankan dari folder bot/:
  python ../tests-windows/jalanin_tahap12_rdp.py
Kredensial dari env SHOPSOCKS_USER_NAME / SHOPSOCKS_API_TOKEN.
"""
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bot"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from shopsocks_client import fetch_proxies  # noqa: E402
from jalanin_rdp_kontinu import (  # noqa: E402
    PENANDA_PROXY_MATI, tata_grid, url_proxy)

JUMLAH_SLOT = 9
TIER1 = ["US", "GB", "DE", "AU", "CA", "NL"]
DURASI_MENIT = int(os.environ.get("DURASI_MENIT", "90"))
BUDGET_FETCH = int(os.environ.get("BUDGET_FETCH_RDP", "12"))
SEED_ACAK = os.environ.get("SEED_ACAK", "").strip()
PUTARAN_PER_SESI = 14
MAKS_DUP_EXIT = 3
MAKS_GEO_REFETCH = 2
MAKS_SESI_NOL = 2
JEDA_SPAWN_DETIK = 30


def analisis_log(teks: str) -> dict:
    berhasil = gagal = 0
    for mb, mg in re.findall(r"RINGKASAN: berhasil=(\d+) gagal=(\d+)", teks):
        berhasil += int(mb)
        gagal += int(mg)
    persen = [int(p) for p in re.findall(
        r"tonton selesai posisi \d+s dari \d+s \((\d+)%\)", teks)]
    return {
        # Script 4
        "mendarat": teks.count("mendarat di target"),
        "klik_cta": teks.count("klik CTA di destinasi"),
        "hop_gagal": teks.count("GAGAL dimuat"),
        "rantai_gagal": teks.count("rantai GAGAL"),
        "accept_cookies": teks.count("accept cookies diklik"),
        # Tahap YouTube (script 1-3)
        "putaran_berhasil": berhasil,
        "putaran_gagal": gagal,
        "video_tonton_selesai": len(persen),
        "tonton_persen_rata": (round(sum(persen) / len(persen), 1)
                               if persen else None),
        "klik_sponsor": len(re.findall(r"sponsor iklan: clicked_", teks)),
        "consent_accept": teks.count("consent=accept"),
        "consent_reject": teks.count("consent=reject"),
        "iklan_macet": teks.count("IKLAN-MACET"),
        # Kematian sesi / R3
        "konteks_mati": teks.count("konteks browser tidak bisa dipakai"),
        "stuck_flag": teks.count("[stuck]"),
        "proxy_mati": any(p in teks for p in PENANDA_PROXY_MATI),
    }


def verifikasi_geo(it: dict, target_cc: str) -> tuple:
    """(exit_cc, terverifikasi) via ip-api menembus proxy slot."""
    sock = str(it.get("sock_ip") or "")
    host, _, port = sock.partition(":")
    port = port or "1080"
    user = it.get("user_name") or ""
    pw = it.get("password") or ""
    auth = f"{user}:{pw}@" if user else ""
    try:
        r = subprocess.run(
            ["curl", "-s", "--max-time", "20",
             "--socks5-hostname", f"{auth}{host}:{port}",
             "http://ip-api.com/json/?fields=countryCode,query"],
            capture_output=True, text=True, timeout=30)
        d = json.loads(r.stdout or "{}")
        cc = str(d.get("countryCode") or "").upper()
        if cc:
            return cc, cc == target_cc
    except Exception:
        pass
    # Fallback: country_code dari shopsocks (belum terverifikasi bebas)
    return str(it.get("country_code") or "").upper(), False


def main() -> int:
    user = os.environ.get("SHOPSOCKS_USER_NAME", "")
    token = os.environ.get("SHOPSOCKS_API_TOKEN", "")
    if not user or not token:
        print("GAGAL: kredensial shopsocks tidak ada di env", flush=True)
        return 1

    bot_dir = Path.cwd()
    root = bot_dir.parent
    t0 = time.time()
    batas = t0 + DURASI_MENIT * 60

    seed = int(SEED_ACAK) if SEED_ACAK.isdigit() else int(t0) % 100000
    rng = random.Random(seed)
    pool = TIER1 * 2
    rng.shuffle(pool)
    negara_slot = pool[:JUMLAH_SLOT]
    print(f"Seed acak negara: {seed} -> {negara_slot}", flush=True)
    print(f"Budget fetch RDP run ini: {BUDGET_FETCH}; durasi "
          f"{DURASI_MENIT} mnt; slot {JUMLAH_SLOT}", flush=True)

    gate_dir = root / "launch-gate"
    gate_dir.mkdir(exist_ok=True)
    env_runner = dict(os.environ)
    env_runner["UIV_LAUNCH_GATE_DIR"] = str(gate_dir)
    env_runner["UIV_LAUNCH_GATE_MAX"] = "2"

    fetch_terpakai = 0
    exit_terpakai: set = set()

    def fetch_slot(negara: str):
        """Fetch 1 proxy negara slot: dedupe exit + verifikasi geo.

        Mengembalikan dict item atau None (budget habis / API kosong).
        """
        nonlocal fetch_terpakai
        geo_coba = 0
        while True:
            it = None
            for _ in range(1 + MAKS_DUP_EXIT):
                if fetch_terpakai >= BUDGET_FETCH:
                    print(f"[fetch] budget {BUDGET_FETCH} habis", flush=True)
                    return None
                fetch_terpakai += 1
                items = []
                try:
                    _p, raw = fetch_proxies(
                        country=negara, sock_type="residential",
                        level="1", qty="1", user_name=user,
                        api_token=token)
                    if isinstance(raw, dict):
                        items = raw.get("response", []) or []
                except Exception as exc:  # noqa: BLE001
                    print(f"[fetch] {negara} error: {exc}", flush=True)
                if not items:
                    print(f"[fetch] {negara}: respons kosong "
                          f"(fetch {fetch_terpakai}/{BUDGET_FETCH})",
                          flush=True)
                    return None
                it = items[0]
                if it.get("ip_real") not in exit_terpakai:
                    break
                print(f"[fetch] {negara}: exit {it.get('ip_real')} "
                      f"duplikat, fetch ulang", flush=True)
                it = None
            if it is None:
                return None
            cc, cocok = verifikasi_geo(it, negara)
            it["_exit_cc"] = cc
            it["_geo_cocok"] = cocok
            print(f"[fetch] {negara}: exit {it.get('ip_real')} "
                  f"{it.get('city')} exit_cc={cc} cocok={cocok} "
                  f"(fetch {fetch_terpakai}/{BUDGET_FETCH})", flush=True)
            if cocok or geo_coba >= MAKS_GEO_REFETCH:
                exit_terpakai.add(it.get("ip_real"))
                return it
            geo_coba += 1
            print(f"[fetch] {negara}: geo mismatch, fetch ulang "
                  f"({geo_coba}/{MAKS_GEO_REFETCH})", flush=True)

    slots = []
    for i in range(JUMLAH_SLOT):
        slots.append({
            "tag": f"W{i + 1:02d}", "negara": negara_slot[i],
            "proc": None, "item": None, "proxy_url": "",
            "logs": [], "sesi": 0, "sesi_nol_beruntun": 0,
            "mulai": None, "selesai": None, "berhenti": "",
            "proxies": [],
        })

    def spawn(s: dict) -> None:
        s["sesi"] += 1
        log = root / f"slot-{s['tag']}.log"
        s["logs"].append(log)
        cmd = [sys.executable, "uiv_runner.py",
               "--data-dir", "pusaka",
               "--loops", str(PUTARAN_PER_SESI),
               "--proxy-url", s["proxy_url"],
               "--profile-dir", f"profile-{s['tag'].lower()}",
               "--log-file", str(log),
               "--tag", f"STG12RDP-{s['tag']}",
               "--s4-tab"]
        mode = "a" if log.exists() else "w"
        fh = open(log, mode, encoding="utf-8", errors="ignore")
        fh.write(f"\n=== SESI {s['sesi']} {s['tag']} negara "
                 f"{s['negara']} exit {s['item'].get('ip_real')} ===\n")
        fh.flush()
        s["proc"] = subprocess.Popen(
            cmd, cwd=str(bot_dir), stdout=fh, stderr=subprocess.STDOUT,
            env=env_runner)
        if s["mulai"] is None:
            s["mulai"] = time.time()
        print(f"[{s['tag']}] sesi {s['sesi']} start pid={s['proc'].pid} "
              f"negara {s['negara']}", flush=True)

    def analisis_slot(s: dict) -> dict:
        teks = ""
        for lg in s["logs"]:
            try:
                teks += lg.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                pass
        return analisis_log(teks)

    def sesi_terakhir(s: dict) -> dict:
        try:
            teks = s["logs"][-1].read_text(encoding="utf-8",
                                           errors="ignore")
        except Exception:
            teks = ""
        # Hanya bagian sesudah penanda SESI terakhir
        teks = teks.rsplit("=== SESI", 1)[-1]
        return analisis_log(teks)

    def bunuh_pohon(proc) -> None:
        if proc is None or proc.poll() is not None:
            return
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=30)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    # Start bertahap: fetch + spawn per slot, jeda antar spawn.
    for s in slots:
        it = fetch_slot(s["negara"])
        if it is None:
            s["berhenti"] = "tidak dapat proxy (budget/API)"
            print(f"[{s['tag']}] berhenti: {s['berhenti']}", flush=True)
            continue
        s["item"] = it
        s["proxy_url"] = url_proxy(it)
        s["proxies"].append({"exit": it.get("ip_real"),
                              "city": it.get("city"),
                              "exit_cc": it.get("_exit_cc"),
                              "geo_cocok": it.get("_geo_cocok")})
        spawn(s)
        time.sleep(JEDA_SPAWN_DETIK)

    grid_terakhir = 0.0
    while time.time() < batas:
        time.sleep(15)
        if time.time() - grid_terakhir >= 120:
            tata_grid(slots)
            grid_terakhir = time.time()
        aktif = 0
        for s in slots:
            if s["berhenti"]:
                continue
            proc = s["proc"]
            if proc is not None and proc.poll() is None:
                aktif += 1
                continue
            # Sesi berakhir: nilai, lalu relaunch / rotasi / berhenti.
            a = sesi_terakhir(s)
            if a["mendarat"] == 0:
                s["sesi_nol_beruntun"] += 1
            else:
                s["sesi_nol_beruntun"] = 0
            print(f"[{s['tag']}] sesi {s['sesi']} berakhir rc="
                  f"{proc.returncode if proc else '?'} mendarat="
                  f"{a['mendarat']} proxy_mati={a['proxy_mati']} "
                  f"nol_beruntun={s['sesi_nol_beruntun']}", flush=True)
            if time.time() >= batas:
                s["berhenti"] = "durasi selesai"
                continue
            perlu_baru = a["proxy_mati"] or \
                s["sesi_nol_beruntun"] >= MAKS_SESI_NOL
            if perlu_baru:
                exit_terpakai.discard(s["item"].get("ip_real"))
                it = fetch_slot(s["negara"])
                if it is None:
                    s["berhenti"] = "budget fetch habis"
                    print(f"[{s['tag']}] berhenti: budget fetch habis",
                          flush=True)
                    continue
                s["item"] = it
                s["proxy_url"] = url_proxy(it)
                s["proxies"].append({"exit": it.get("ip_real"),
                                      "city": it.get("city"),
                                      "exit_cc": it.get("_exit_cc"),
                                      "geo_cocok": it.get("_geo_cocok")})
                s["sesi_nol_beruntun"] = 0
            spawn(s)
            aktif += 1
        if aktif == 0:
            print("Semua slot berhenti sebelum durasi habis.", flush=True)
            break

    for s in slots:
        bunuh_pohon(s["proc"])
        s["selesai"] = time.time()
        if not s["berhenti"]:
            s["berhenti"] = "durasi selesai"

    ringkas = []
    total_mendarat = 0
    for s in slots:
        a = analisis_slot(s)
        menit = ((s["selesai"] - s["mulai"]) / 60.0) if s["mulai"] else 0.0
        laju = (a["mendarat"] / (menit / 60.0)) if menit > 0 else 0.0
        total_mendarat += a["mendarat"]
        ringkas.append({
            "slot": s["tag"], "negara": s["negara"],
            "exit_cc_terakhir": (s["proxies"][-1]["exit_cc"]
                                 if s["proxies"] else None),
            "geo_cocok_semua": all(p["geo_cocok"] for p in s["proxies"]),
            "sesi": s["sesi"], "proxy_dipakai": len(s["proxies"]),
            "proxies": s["proxies"], "menit_aktif": round(menit, 1),
            "laju_per_jam": round(laju, 1), "berhenti": s["berhenti"],
            **a,
        })
    menit_total = (time.time() - t0) / 60.0
    per_negara: dict = {}
    for r in ringkas:
        n = per_negara.setdefault(r["negara"], {
            "slot": 0, "mendarat": 0, "putaran_berhasil": 0,
            "putaran_gagal": 0, "klik_sponsor": 0})
        n["slot"] += 1
        n["mendarat"] += r["mendarat"]
        n["putaran_berhasil"] += r["putaran_berhasil"]
        n["putaran_gagal"] += r["putaran_gagal"]
        n["klik_sponsor"] += r["klik_sponsor"]

    summary = {
        "tahap": "12-rdp", "seed_acak": seed,
        "negara_slot": negara_slot, "durasi_menit": DURASI_MENIT,
        "menit_berjalan": round(menit_total, 1),
        "fetch_terpakai": fetch_terpakai, "budget_fetch": BUDGET_FETCH,
        "total_mendarat": total_mendarat,
        "impresi_per_proxy": (round(total_mendarat / fetch_terpakai, 1)
                              if fetch_terpakai else None),
        "per_negara": per_negara, "slots": ringkas,
    }
    (root / "summary-tahap12-rdp.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False),
        encoding="utf-8")

    baris = [f"Tahap 12 RDP selesai: {total_mendarat} pendaratan, "
             f"fetch {fetch_terpakai}/{BUDGET_FETCH}, seed {seed}"]
    for r in ringkas:
        baris.append(
            f"{r['slot']} {r['negara']} mendarat={r['mendarat']} "
            f"laju={r['laju_per_jam']}/jam putaran="
            f"{r['putaran_berhasil']}/{r['putaran_berhasil'] + r['putaran_gagal']} "
            f"video={r['video_tonton_selesai']} tonton%="
            f"{r['tonton_persen_rata']} sponsor={r['klik_sponsor']} "
            f"consent={r['consent_accept']}/{r['consent_reject']} "
            f"konteks_mati={r['konteks_mati']} berhenti={r['berhenti']}")
    (root / "ringkasan-tahap12-rdp.txt").write_text(
        "\n".join(baris) + "\n", encoding="utf-8")
    print("\n".join(baris), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

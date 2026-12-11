"""Jalanin 9 browser paralel sampai target 50 browser/profile tuntas.

Perintah Ron 10 Des 09:29 + 09:36 + 09:38: 9 browser sekaligus,
berputar terus sampai target 50; browser hanya berhenti karena
proxy mati/berubah, target tercapai, atau batas job. HEMAT PROXY
+ MAKSIMALKAN IMPRESI: 1 fetch per profile, proxy dipegang lintas
putaran (14 putaran per profile), fetch baru hanya untuk profile
berikutnya sesudah proxy profile ini mati / 14 putaran tuntas.
Metrik penentu: impresi per proxy (target >=40) dan laju
impresi/jam/browser (target >=27).

Profile TUNTAS bila: proxy mati/berubah sesudah >=1 putaran penuh,
atau menyelesaikan 14 putaran. Profile gagal (proxy mati sebelum
1 putaran / runner error) tidak dihitung tuntas; slot mengambil
profile berikutnya selama percobaan < 65 dan fetch < cap 150.

State lintas run GitHub: state50.json di root repo (diunduh dari
artefak run sebelumnya oleh workflow). Bila batas job tercapai
sebelum 50, state ditulis dan orkestrator mencetak LANJUT.

Jalankan dari folder bot/: python ../tests-windows/jalanin_9browser_target50.py
"""
import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bot"))

from shopsocks_client import fetch_proxies  # noqa: E402

JUMLAH_SLOT = 9
TARGET_TUNTAS = 50
MAKS_PERCOBAAN = 80
MAKS_RELAUNCH = 8
CAP_FETCH = 150
PUTARAN_PER_PROFILE = 14
BATAS_JOB_DETIK = int(os.environ.get("BATAS_JOB_DETIK", str(5 * 3600 + 20 * 60)))

PENANDA_PROXY_MATI = ("proxy berubah/mati", "Proxy sesi mati")


def url_proxy(it: dict) -> str:
    sock = str(it.get("sock_ip") or "")
    host, _, port = sock.partition(":")
    port = port or "1080"
    user = it.get("user_name") or ""
    pw = it.get("password") or ""
    return (f"socks5://{user}:{pw}@{host}:{port}" if user
            else f"socks5://{host}:{port}")


def baca_state(path: Path) -> dict:
    try:
        st = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(st, dict) and "profiles" in st:
            return st
    except Exception:
        pass
    return {"profiles": [], "fetch_calls": 0, "fetch_ok": 0,
            "runs": 0}


def tulis_state(path: Path, st: dict) -> None:
    path.write_text(json.dumps(st, indent=1), encoding="utf-8")


def tuntas_count(st: dict) -> int:
    return sum(1 for p in st["profiles"] if p.get("tuntas"))


def analisis_log(teks: str) -> dict:
    berhasil = gagal = 0
    for mb, mg in re.findall(r"RINGKASAN: berhasil=(\d+) gagal=(\d+)", teks):
        berhasil += int(mb)
        gagal += int(mg)
    return {
        "putaran_berhasil": berhasil,
        "putaran_gagal": gagal,
        "putaran": berhasil + gagal,
        "mendarat": teks.count("mendarat di target"),
        "klik_cta": teks.count("klik CTA di destinasi"),
        "proxy_mati": any(p in teks for p in PENANDA_PROXY_MATI),
        "rantai_gagal": teks.count("rantai GAGAL"),
        "hop_gagal": teks.count("GAGAL dimuat"),
        "captcha_hop": teks.count("captcha di hop"),
        "tidak_mendarat": teks.count("tidak mendarat"),
        "cap_impresi": teks.count("cap impresi harian tercapai"),
        "accept_cookies": teks.count("accept cookies diklik"),
    }


# --- Penataan grid 3x3 jendela Camoufox per slot (permintaan Ron
# 10 Des 16:57: "Bot gw kan kalau 9 browser. Dia bakal jadi grid").
# Worker CLI membuka jendela ukuran penuh bertumpuk; orkestrator
# menata jendela utama tiap slot ke sel grid-nya lewat Win32
# (ctypes, tanpa dependensi). Jendela dikenali dari pohon proses
# worker (PID runner -> turunan Camoufox/Firefox). Kegagalan
# penataan tidak fatal: terlog, bukti alternatif = daftar judul
# jendela + jumlah proses aktif per slot.

def _pohon_pid(akar: int) -> set:
    """Semua PID turunan (termasuk akar) via Toolhelp32 snapshot."""
    import ctypes
    from ctypes import wintypes
    TH32CS_SNAPPROCESS = 0x2
    class PROCESSENTRY32(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD),
                    ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                    ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_char * 260)]
    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == -1:
        return {akar}
    anak = {}
    pe = PROCESSENTRY32()
    pe.dwSize = ctypes.sizeof(PROCESSENTRY32)
    ok = k32.Process32First(snap, ctypes.byref(pe))
    while ok:
        anak.setdefault(pe.th32ParentProcessID, []).append(pe.th32ProcessID)
        ok = k32.Process32Next(snap, ctypes.byref(pe))
    k32.CloseHandle(snap)
    hasil = {akar}
    antre = [akar]
    while antre:
        pid = antre.pop()
        for c in anak.get(pid, []):
            if c not in hasil:
                hasil.add(c)
                antre.append(c)
    return hasil


def _jendela_terlihat(pids: set) -> list:
    """[(hwnd, pid, judul, luas)] jendela terlihat milik pids."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    hasil = []
    def cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in pids:
            return True
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        luas = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
        if luas > 0:
            hasil.append((hwnd, pid.value, buf.value, luas))
        return True
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return hasil


def _area_kerja() -> tuple:
    import ctypes
    from ctypes import wintypes
    rect = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def tata_grid(slots: list) -> None:
    """Tata jendela utama tiap slot aktif ke sel grid 3x3-nya."""
    if os.name != "nt":
        return
    import ctypes
    user32 = ctypes.windll.user32
    SWP_NOZORDER = 0x0004
    SWP_NOACTIVATE = 0x0010
    SWP_SHOWWINDOW = 0x0040
    try:
        x0, y0, w_layar, h_layar = _area_kerja()
    except Exception as exc:  # noqa: BLE001
        print(f"[grid] gagal baca area kerja: {exc}", flush=True)
        return
    w_sel, h_sel = w_layar // 3, h_layar // 3
    total_jendela = 0
    for idx, s in enumerate(slots):
        proc = s.get("proc")
        if proc is None or proc.poll() is not None:
            continue
        try:
            pids = _pohon_pid(proc.pid)
            jendela = _jendela_terlihat(pids)
        except Exception as exc:  # noqa: BLE001
            print(f"[grid] {s['tag']}: gagal enumerasi jendela: {exc}",
                  flush=True)
            continue
        if not jendela:
            print(f"[grid] {s['tag']}: belum ada jendela terlihat "
                  f"(proses aktif {len(pids)})", flush=True)
            continue
        total_jendela += len(jendela)
        hwnd, pid, judul, _luas = max(jendela, key=lambda j: j[3])
        kol, bar = idx % 3, idx // 3
        x, y = x0 + kol * w_sel, y0 + bar * h_sel
        ok = user32.SetWindowPos(hwnd, 0, x, y, w_sel, h_sel,
                                 SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW)
        judul_aman = judul[:60].encode("ascii", "replace").decode("ascii")
        print(f"[grid] {s['tag']}: jendela pid={pid} '{judul_aman}' "
              f"-> sel ({kol},{bar}) {x},{y} {w_sel}x{h_sel} "
              f"({'ok' if ok else 'GAGAL'}) | jendela slot ini: "
              f"{len(jendela)}, proses aktif {len(pids)}", flush=True)
    if total_jendela:
        print(f"[grid] total jendela terlihat semua slot: "
              f"{total_jendela} di layar {w_layar}x{h_layar}", flush=True)


def main() -> int:
    user = os.environ.get("SHOPSOCKS_USER_NAME", "")
    token = os.environ.get("SHOPSOCKS_API_TOKEN", "")
    if not user or not token:
        print("GAGAL: kredensial shopsocks tidak ada di env", flush=True)
        return 1

    bot_dir = Path.cwd()
    root = bot_dir.parent
    state_path = root / "state50.json"
    st = baca_state(state_path)
    st["runs"] = int(st.get("runs") or 0) + 1
    print(f"Run ke-{st['runs']}: mulai dari tuntas "
          f"{tuntas_count(st)}/{TARGET_TUNTAS}, percobaan "
          f"{len(st['profiles'])}, fetch terpakai "
          f"{st['fetch_ok']} (panggilan {st['fetch_calls']})",
          flush=True)

    slots = [{"tag": f"W{i + 1:02d}", "proc": None, "profil": None,
              "mulai": 0.0, "log": None, "logs": [], "proxy_url": "",
              "relaunch": 0}
             for i in range(JUMLAH_SLOT)]
    t0 = time.time()

    def _hari_wib() -> str:
        from datetime import datetime, timedelta, timezone
        return datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d")

    def fetch_hari_ini() -> int:
        if st.get("fetch_tanggal") != _hari_wib():
            st["fetch_tanggal"] = _hari_wib()
            st["fetch_calls_hari_ini"] = 0
        return int(st.get("fetch_calls_hari_ini") or 0)

    def boleh_klaim() -> bool:
        jalan = sum(1 for s in slots if s["proc"] is not None)
        return (tuntas_count(st) + jalan < TARGET_TUNTAS
                and len(st["profiles"]) + jalan < MAKS_PERCOBAAN
                and fetch_hari_ini() < CAP_FETCH)

    def spawn_runner(s: dict, loops: int) -> None:
        pid = s["profil"]["id"]
        log = root / f"profil-{pid}-r{s['relaunch']}.log"
        s["logs"].append(log)
        s["log"] = log
        cmd = [sys.executable, "uiv_runner.py",
               "--data-dir", "pusaka",
               "--loops", str(max(1, loops)),
               "--proxy-url", s["proxy_url"],
               "--profile-dir", f"profile-{pid}",
               "--log-file", str(log),
               "--tag", f"{s['tag']}-{pid}",
               "--s4-tab"]
        s["proc"] = subprocess.Popen(
            cmd, cwd=str(bot_dir), stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT)

    def analisis_slot(s: dict) -> dict:
        teks = ""
        for lg in s["logs"]:
            try:
                teks += lg.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                pass
        return analisis_log(teks)

    def klaim(s: dict) -> bool:
        # Nomor profile dari penghitung persisten di state — rumus
        # lama (len(profiles)+jalan+1) bertabrakan sesudah finalize
        # (len+1 dan jalan-1 saling meniadakan) sehingga dua slot
        # bisa mengklaim nomor sama dan membakar fetch.
        nomor = int(st.get("next_profile_num") or (len(st["profiles"]) + 1))
        st["next_profile_num"] = nomor + 1
        pid = f"P{nomor:03d}"
        items = []
        for percobaan in range(3):
            st["fetch_calls"] += 1
            fetch_hari_ini()
            st["fetch_calls_hari_ini"] = int(st.get("fetch_calls_hari_ini") or 0) + 1
            try:
                _proxies, raw = fetch_proxies(
                    country="US", sock_type="residential",
                    level="1", qty="1", user_name=user,
                    api_token=token)
                items = (raw.get("response", [])
                         if isinstance(raw, dict) else [])
            except Exception as exc:  # noqa: BLE001
                items = []
                print(f"[{s['tag']}] fetch gagal: {exc}", flush=True)
            if items:
                break
            print(f"[{s['tag']}] fetch kosong "
                  f"(percobaan {percobaan + 1}/3)", flush=True)
            time.sleep(30)
        if not items:
            print(f"[{s['tag']}] fetch menyerah — slot tidur 5 mnt",
                  flush=True)
            return False
        st["fetch_ok"] += 1
        it = items[0]
        s["profil"] = {"id": pid, "slot": s["tag"],
                       "exit": it.get("ip_real"),
                       "city": it.get("city"),
                       "mulai": time.time()}
        s["proxy_url"] = url_proxy(it)
        s["logs"] = []
        s["relaunch"] = 0
        s["mulai"] = time.time()
        spawn_runner(s, PUTARAN_PER_PROFILE)
        print(f"[{s['tag']}] {pid} mulai: exit {it.get('ip_real')} "
              f"{it.get('city')} (fetch ok ke-{st['fetch_ok']})",
              flush=True)
        tulis_state(state_path, st)
        return True

    def selesaikan(s: dict, rc, dipotong_job=False) -> None:
        a = analisis_slot(s)
        # Aturan Ron: browser hanya berhenti karena proxy mati,
        # target tercapai, atau batas job. Runner keluar tanpa
        # penanda proxy (mis. bridge JS-Python gagal di bawah
        # kontensi CPU) BUKAN alasan berhenti: jalanin lagi runner
        # pada profile+proxy yang sama (tanpa fetch baru).
        if (not dipotong_job and not a["proxy_mati"]
                and a["putaran"] < PUTARAN_PER_PROFILE
                and s["relaunch"] < MAKS_RELAUNCH
                and time.time() - t0 < BATAS_JOB_DETIK - 600):
            s["relaunch"] += 1
            print(f"[{s['tag']}] {s['profil']['id']} runner keluar "
                  f"rc={rc} tanpa penanda proxy (putaran kumulatif "
                  f"{a['putaran']}) — relaunch ke-{s['relaunch']} "
                  f"proxy sama, tanpa fetch baru", flush=True)
            time.sleep(10)
            spawn_runner(s, PUTARAN_PER_PROFILE - a["putaran"])
            return
        durasi = int(time.time() - s["mulai"])
        if dipotong_job:
            tuntas = False
            alasan = "terpotong batas job (proxy masih hidup)"
        elif a["putaran"] >= PUTARAN_PER_PROFILE:
            tuntas = True
            alasan = f"{PUTARAN_PER_PROFILE} putaran tuntas"
        elif a["proxy_mati"] and a["putaran"] >= 1:
            tuntas = True
            alasan = (f"proxy mati/berubah sesudah "
                      f"{a['putaran']} putaran")
        elif a["proxy_mati"]:
            tuntas = False
            alasan = "proxy mati sebelum 1 putaran penuh"
        else:
            tuntas = False
            alasan = f"runner berhenti rc={rc} tanpa penanda proxy"
        rec = dict(s["profil"] or {})
        rec.update({"durasi_dtk": durasi, "rc": rc,
                    "tuntas": tuntas, "alasan": alasan, **a})
        st["profiles"].append(rec)
        print(f"[{s['tag']}] {rec['id']} selesai: "
              f"{'TUNTAS' if tuntas else 'gagal'} — {alasan} | "
              f"putaran {a['putaran']} | mendarat {a['mendarat']}x "
              f"| CTA {a['klik_cta']}x | {durasi} dtk | total "
              f"tuntas {tuntas_count(st)}/{TARGET_TUNTAS}",
              flush=True)
        rec["relaunch"] = s["relaunch"]
        s["proc"] = None
        s["profil"] = None
        s["logs"] = []
        s["proxy_url"] = ""
        s["relaunch"] = 0
        tulis_state(state_path, st)

    for s in slots:
        if boleh_klaim():
            klaim(s)
            time.sleep(5)
    time.sleep(20)
    try:
        tata_grid(slots)
    except Exception as exc:  # noqa: BLE001
        print(f"[grid] tata_grid gagal (diabaikan): {exc}", flush=True)

    while time.time() - t0 < BATAS_JOB_DETIK:
        if tuntas_count(st) >= TARGET_TUNTAS:
            break
        jalan = 0
        for s in slots:
            if s["proc"] is None:
                if boleh_klaim() and klaim(s):
                    jalan += 1
                continue
            rc = s["proc"].poll()
            if rc is None:
                jalan += 1
                continue
            selesaikan(s, rc)
            if boleh_klaim() and klaim(s):
                jalan += 1
        if jalan == 0:
            break
        try:
            tata_grid(slots)
        except Exception as exc:  # noqa: BLE001
            print(f"[grid] tata_grid gagal (diabaikan): {exc}", flush=True)
        time.sleep(20)

    for s in slots:
        if s["proc"] is not None and s["proc"].poll() is None:
            s["proc"].terminate()
            try:
                s["proc"].wait(timeout=30)
            except Exception:
                s["proc"].kill()
            selesaikan(s, s["proc"].returncode, dipotong_job=True)

    tulis_state(state_path, st)

    profs = st["profiles"]
    total_mendarat = sum(p["mendarat"] for p in profs)
    total_cta = sum(p["klik_cta"] for p in profs)
    total_jam = sum(p["durasi_dtk"] for p in profs) / 3600.0
    umur_proxy = [p["durasi_dtk"] for p in profs
                  if p["proxy_mati"] and p["putaran"] >= 1]
    median_umur = (int(statistics.median(umur_proxy))
                   if umur_proxy else 0)
    baris = [f"RINGKASAN 9 BROWSER TARGET 50 — run ke-{st['runs']}",
             f"Browser tuntas: {tuntas_count(st)}/{TARGET_TUNTAS} "
             f"(percobaan {len(profs)})",
             f"Fetch proxy: {st['fetch_ok']} berhasil / "
             f"{st['fetch_calls']} panggilan total "
             f"(hari ini {st.get('fetch_calls_hari_ini', 0)}/"
             f"{CAP_FETCH} cap harian)",
             f"Total impresi Script 4 (mendarat): {total_mendarat}",
             f"Klik CTA: {total_cta}",
             f"Impresi per proxy: "
             f"{total_mendarat / max(1, st['fetch_ok']):.2f} "
             f"(target >=40)",
             (f"Impresi per jam per browser: "
              f"{total_mendarat / total_jam:.2f} (target >=27)"
              if total_jam else
              "Impresi per jam per browser: -"),
             f"Umur proxy median (yang mati sesudah >=1 putaran): "
             f"{median_umur} dtk (n={len(umur_proxy)})",
             ""]
    for p in profs:
        laju = (p["mendarat"] / (p["durasi_dtk"] / 3600.0)
                if p["durasi_dtk"] else 0)
        baris.append(
            f"{p['id']} [{p['slot']}]: exit {p['exit']} {p['city']} "
            f"| {'TUNTAS' if p['tuntas'] else 'gagal'} | "
            f"putaran {p['putaran']} (ok {p['putaran_berhasil']}) "
            f"| mendarat {p['mendarat']}x | laju {laju:.1f}/jam "
            f"| CTA {p['klik_cta']}x "
            f"| cookies {p['accept_cookies']}x | {p['durasi_dtk']} dtk "
            f"| {p['alasan']}")
        if p["mendarat"] == 0:
            baris.append(
                f"   ^ nol pendaratan: rantai gagal "
                f"{p['rantai_gagal']}x, hop gagal {p['hop_gagal']}x, "
                f"captcha hop {p['captcha_hop']}x, tidak mendarat "
                f"{p['tidak_mendarat']}x, cap {p['cap_impresi']}x")
    if tuntas_count(st) < TARGET_TUNTAS:
        baris.append("")
        baris.append("LANJUT: target 50 belum tercapai — dispatch "
                     "run berikutnya dengan prev_run_id run ini.")
    ringkasan = "\n".join(baris)
    (root / "ringkasan-9browser50.txt").write_text(
        ringkasan, encoding="utf-8")
    print(ringkasan, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

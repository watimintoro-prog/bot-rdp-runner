"""Paket diagnosis bot untuk tombol "Unduh Log" (Ron 8 Des 13:04).

Membuat satu zip bertimestamp berisi bahan diagnosis bot:
log run terakhir + hari ini, log Script 4, counter Script 4,
ringkasan landing-study, riwayat proxy (tanpa kredensial),
persona profile aktif, ringkasan config tersamar, info sistem,
dan RINGKASAN.txt (status Script 4 + alasan, impresi/klik hari
ini, error terakhir, putaran terakhir).

Kredensial TIDAK PERNAH masuk zip: nilai token/password/api
disamarkan, dan isi zip diverifikasi tidak memuat nilai
kredensial yang dikenal bot sebelum zip dinyatakan selesai.
"""
from __future__ import annotations

import json
import platform
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parent

_RAHASIA_KEYS = ("token", "password", "api_key", "apikey",
                 "secret", "credential", "dpapi",
                 "user_name", "username")
_MAX_FILE = 2_000_000          # batas per file log (byte)
_MAX_LANDING_LINES = 200


def _samarkan(obj):
    """Samarkan nilai kunci rahasia secara rekursif."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if any(s in str(k).lower() for s in _RAHASIA_KEYS):
                out[k] = "***disamarkan***" if v else v
            else:
                out[k] = _samarkan(v)
        return out
    if isinstance(obj, list):
        return [_samarkan(v) for v in obj]
    return obj


def _nilai_rahasia() -> list:
    """Nilai kredensial yang dikenal bot (untuk verifikasi zip).

    Dibaca dari resolver kredensial bot sendiri; nilai TIDAK
    pernah ditulis ke mana pun — hanya dipakai untuk memeriksa
    bahwa zip bersih."""
    vals = []
    try:
        import fetch_proxy
        user, token = fetch_proxy._read_credentials()
        for v in (user, token):
            if v and len(str(v)) >= 6:
                vals.append(str(v))
    except Exception:
        pass
    return vals


def _baca_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _ekor(p: Path, maks: int = _MAX_FILE) -> bytes:
    data = p.read_bytes()
    return data[-maks:] if len(data) > maks else data


def _log_terbaru(logs_dir: Path, pola: str, n: int = 3):
    try:
        files = sorted(logs_dir.glob(pola),
                       key=lambda f: f.stat().st_mtime,
                       reverse=True)
    except Exception:
        return []
    return files[:n]


def _status_script4(bot_dir: Path) -> dict:
    """Status Script 4 dari file + log run terakhir."""
    st = {"aktif": None, "alasan": "belum ada run tercatat",
          "impresi": 0, "klik": 0, "error_terakhir": "",
          "putaran_terakhir": "", "kunjungan_terakhir": ""}
    try:
        import uiv_script4
        lst = uiv_script4.links_file_status(bot_dir)
        if not lst["n_links"]:
            st["aktif"] = False
            st["alasan"] = (f"links-script4.txt {lst['error']} "
                            f"di {lst['path']}")
        else:
            st["alasan"] = f"{lst['n_links']} link terbaca"
    except Exception as exc:  # noqa: BLE001
        st["alasan"] = f"cek links gagal: {exc}"
    cnt = _baca_json(bot_dir / "runs" / "script4-volume-count.json")
    if isinstance(cnt, dict):
        st["impresi"] = int(cnt.get("total_impressions") or 0)
        st["klik"] = int(cnt.get("total_clicks") or 0)
    logs = _log_terbaru(bot_dir / "logs", "run-*.txt", 1)
    if logs:
        try:
            txt = logs[0].read_text(encoding="utf-8",
                                    errors="ignore")
        except Exception:
            txt = ""
        if "tab AKTIF" in txt:
            st["aktif"] = True
            st["alasan"] = "tab Script 4 aktif di run terakhir"
        m = re.findall(r"TIDAK AKTIF: ([^\n]+)", txt)
        if m and st["aktif"] is not True:
            st["aktif"] = False
            st["alasan"] = m[-1].strip()
        errs = [l for l in txt.splitlines()
                if "GAGAL" in l or "ERROR" in l or "gagal" in l]
        if errs:
            st["error_terakhir"] = errs[-1].strip()[:300]
        put = re.findall(r"LOOP (\d+)/(\d+)", txt)
        if put:
            st["putaran_terakhir"] = f"loop {put[-1][0]}/{put[-1][1]}"
        kunj = [l for l in txt.splitlines()
                if "Script 4: hop" in l
                or "mendarat di target via" in l]
        if kunj:
            st["kunjungan_terakhir"] = kunj[-1].strip()[:300]
    return st


def _ringkasan(bot_dir: Path, st: dict) -> str:
    aktif = ("AKTIF" if st["aktif"] else
             "TIDAK AKTIF" if st["aktif"] is False else "BELUM JALAN")
    lines = [
        "RINGKASAN DIAGNOSIS BOT",
        f"Dibuat: {datetime.now():%Y-%m-%d %H:%M:%S}",
        "",
        f"Script 4: {aktif} — {st['alasan']}",
        f"Impresi Script 4 hari ini: {st['impresi']}",
        f"Klik CTA hari ini: {st['klik']}",
        f"Kunjungan Script 4 terakhir: "
        f"{st['kunjungan_terakhir'] or '(belum ada)'}",
        f"Putaran terakhir: {st['putaran_terakhir'] or '(belum ada)'}",
        f"Error terakhir: {st['error_terakhir'] or '(tidak ada)'}",
        "",
        "Kirim file zip ini ke UI Vision untuk diagnosis.",
    ]
    return "\n".join(lines) + "\n"


def _info_sistem(bot_dir: Path) -> str:
    cam = "tidak diketahui"
    try:
        import importlib.metadata as md
        cam = md.version("camoufox")
    except Exception:
        pass
    n_prof = 0
    try:
        prof = bot_dir / "profiles"
        if prof.is_dir():
            n_prof = sum(1 for d in prof.iterdir() if d.is_dir())
    except Exception:
        pass
    return "\n".join([
        f"OS: {platform.platform()}",
        f"Python: {sys.version.split()[0]}",
        f"Camoufox: {cam}",
        f"Jumlah profile tersimpan: {n_prof}",
        f"Folder bot: {bot_dir}",
    ]) + "\n"


def buat_zip_log(bot_dir: Path = None, out_dir: Path = None,
                 now: datetime = None) -> Path:
    """Buat zip diagnosis; kembalikan path zip.

    Melempar RuntimeError bila verifikasi kredensial gagal
    (zip kotor tidak pernah dinyatakan selesai)."""
    bot_dir = Path(bot_dir) if bot_dir else BOT_DIR
    out_dir = Path(out_dir) if out_dir else bot_dir / "Log-Unduhan"
    out_dir.mkdir(parents=True, exist_ok=True)
    now = now or datetime.now()
    zpath = out_dir / f"log-bot-{now:%Y%m%d-%H%M}.zip"

    st = _status_script4(bot_dir)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("RINGKASAN.txt", _ringkasan(bot_dir, st))
        z.writestr("info-sistem.txt", _info_sistem(bot_dir))
        # log run: terakhir + hari ini
        logs_dir = bot_dir / "logs"
        hari_ini = now.strftime("%Y%m%d")
        for f in _log_terbaru(logs_dir, "run-*.txt", 3):
            z.writestr(f"logs/{f.name}", _ekor(f))
        for f in _log_terbaru(logs_dir, f"run-{hari_ini}*.txt", 5):
            if f"logs/{f.name}" not in z.namelist():
                z.writestr(f"logs/{f.name}", _ekor(f))
        for nama in ("loop-continuous.log", "script4-cek-log.txt"):
            f = bot_dir / nama
            if f.exists():
                z.writestr(nama, _ekor(f))
        # counter + landing-study ringkas
        cnt = bot_dir / "runs" / "script4-volume-count.json"
        if cnt.exists():
            z.writestr("script4-volume-count.json", _ekor(cnt))
        ls = bot_dir / "runs" / "landing-study.jsonl"
        if ls.exists():
            baris = ls.read_text(encoding="utf-8",
                                 errors="ignore").splitlines()
            z.writestr("landing-study-ringkas.jsonl",
                       "\n".join(baris[-_MAX_LANDING_LINES:]))
        # riwayat proxy (tanpa kredensial — file ini memang
        # hanya berisi hitungan pemakaian)
        rp = bot_dir / "proxy_usage.json"
        if rp.exists():
            z.writestr("proxy_usage.json", _ekor(rp))
        # persona profile aktif (persona.json terbaru)
        personas = sorted(
            (bot_dir / "profiles").rglob("persona.json"),
            key=lambda f: f.stat().st_mtime, reverse=True) \
            if (bot_dir / "profiles").is_dir() else []
        if personas:
            z.writestr("persona.json", _ekor(personas[0]))
        # ringkasan config tersamar
        cfg = _baca_json(bot_dir / "runner_config.json")
        if isinstance(cfg, dict):
            ringkas = {k: cfg.get(k) for k in
                       ("macro_files", "country", "countries",
                        "persona_os", "persona_device",
                        "concurrent_profiles", "macro_loops",
                        "pixelscan_check", "shopsocks_user_name")}
            z.writestr("config-ringkas.json",
                       json.dumps(_samarkan(ringkas), indent=1,
                                  ensure_ascii=False))
        # status links Script 4 (path + jumlah, tanpa isi link)
        try:
            import uiv_script4
            lst = uiv_script4.links_file_status(bot_dir)
            cst = uiv_script4.chain_sites_status()
            z.writestr("script4-status.json",
                       json.dumps({"links": lst, "pool": cst},
                                  indent=1, ensure_ascii=False))
        except Exception:
            pass

    # Verifikasi: tidak ada nilai kredensial di zip.
    rahasia = _nilai_rahasia()
    if rahasia:
        with zipfile.ZipFile(zpath) as z:
            for nama in z.namelist():
                isi = z.read(nama).decode("utf-8", errors="ignore")
                for v in rahasia:
                    if v in isi:
                        zpath.unlink(missing_ok=True)
                        raise RuntimeError(
                            "zip dibatalkan: kredensial terdeteksi "
                            f"di {nama}")
    return zpath

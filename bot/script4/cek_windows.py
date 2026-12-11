#!/usr/bin/env python3
"""Diagnostik Script 4 untuk Windows (v3.3, 7 Des 2026).

Jalankan lewat cek-script4.bat di folder utama bot, atau:
    py -3.12 script4\\cek_windows.py          (cek saja)
    py -3.12 script4\\cek_windows.py --tes    (cek + 1 kunjungan tes)

Memeriksa: versi Python, paket (camoufox/playwright/httpx), biner
browser Camoufox, file data Script 4, kredensial shopsocks (hanya
status ada/tidak — nilai TIDAK pernah dicetak), fetch 1 proxy tes,
dan (dengan --tes) satu kunjungan Script 4 asli via --rotate.
Semua hasil ditulis ke script4-cek-log.txt di folder utama bot —
file itu yang dikirim balik bila masih gagal.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parent.parent
LOG_FILE = BOT_DIR / "script4-cek-log.txt"
_lines: list[str] = []


def out(msg: str = "") -> None:
    print(msg, flush=True)
    _lines.append(msg)


def check(label: str, ok: bool, detail: str = "") -> bool:
    out(f"[{'OK ' if ok else 'GAGAL'}] {label}" + (f" — {detail}" if detail else ""))
    return ok


def main() -> int:
    tes = "--tes" in sys.argv[1:]
    out("=== CEK SCRIPT 4 (Windows) ===")
    out(f"OS: {platform.platform()}")
    out(f"Python: {sys.version.split()[0]} ({sys.executable})")
    out(f"Folder bot: {BOT_DIR}")
    out("")

    semua_ok = True

    # 1. Paket Python
    for mod in ("camoufox", "playwright", "httpx"):
        try:
            __import__(mod)
            try:
                from importlib.metadata import version as _pkg_version
                ver = _pkg_version(mod)
            except Exception:
                ver = "?"
            semua_ok &= check(f"paket {mod}", True, f"versi {ver}")
        except Exception as exc:
            semua_ok &= check(
                f"paket {mod}", False,
                f"{exc} -> jalankan: py -3.12 -m pip install camoufox httpx")

    # 2. Biner browser Camoufox (hasil `camoufox fetch`)
    biner_ok = False
    try:
        from camoufox.pkgman import get_path  # type: ignore
        p = Path(get_path())
        biner_ok = p.exists()
        semua_ok &= check("biner Camoufox", biner_ok,
                          str(p) if biner_ok else
                          "belum diunduh -> jalankan: py -3.12 -m camoufox fetch")
    except Exception:
        # API pkgman beda antar versi: cari folder cache umum.
        kandidat = [
            Path.home() / ".cache" / "camoufox",
            Path(os.environ.get("LOCALAPPDATA", "")) / "camoufox",
            Path.home() / "AppData" / "Local" / "camoufox",
        ]
        ada = [str(k) for k in kandidat if k.exists()]
        biner_ok = bool(ada)
        semua_ok &= check("biner Camoufox", biner_ok,
                          ada[0] if ada else
                          "tidak ketemu -> jalankan: py -3.12 -m camoufox fetch")

    # 3. File data Script 4
    links_file = BOT_DIR / "links-script4.txt"
    n_links = 0
    if links_file.exists():
        n_links = sum(1 for ln in links_file.read_text(
            encoding="utf-8", errors="ignore").splitlines()
            if ln.strip().startswith("http"))
    semua_ok &= check("links-script4.txt", n_links > 0,
                      f"{n_links} link" if n_links else
                      "kosong/hilang — file data Script 4 harus ada di "
                      "folder utama bot")
    chain_file = BOT_DIR / "referrer-chain-sites.json"
    semua_ok &= check("referrer-chain-sites.json", chain_file.exists(),
                      "" if chain_file.exists() else "hilang dari folder bot")
    macro = BOT_DIR / "pusaka" / "4.refer.js.json"
    out(f"[INFO] pusaka/4.refer.js.json (macro rantai lama): "
        f"{'ada' if macro.exists() else 'tidak ada — mode direct tidak membutuhkannya'}")

    # 4. Kredensial shopsocks (status saja, nilai tidak dicetak)
    sys.path.insert(0, str(BOT_DIR))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    creds_ok = False
    try:
        import pair_pool
        user_name, api_token = pair_pool._read_credentials()
        creds_ok = bool(user_name and api_token)
        check("kredensial shopsocks", creds_ok, "terbaca (nilai disembunyikan)")
    except Exception as exc:
        semua_ok &= check("kredensial shopsocks", False, str(exc))

    # 5. Negara proxy + fetch tes 1 proxy (menghormati kuota harian)
    country = "CA"
    try:
        import pair_pool
        country = pair_pool._held_country()
    except Exception:
        pass
    out(f"Negara proxy (runs/held-country.txt): {country}")
    if creds_ok:
        try:
            from shopsocks_client import fetch_proxies
            proxies, _raw = fetch_proxies(
                country=country, sock_type="residential", level="1",
                qty="1", user_name=user_name, api_token=api_token)
            if proxies:
                p = proxies[0]
                check("fetch proxy tes", True,
                      f"1 proxy {country} didapat (gateway {p.host}:{p.port})")
            else:
                semua_ok &= check("fetch proxy tes", False,
                                  "API mengembalikan 0 proxy — cek plan/"
                                  "kuota shopsocks")
        except Exception as exc:
            semua_ok &= check("fetch proxy tes", False, f"{type(exc).__name__}: {exc}")

    out("")
    if semua_ok and biner_ok:
        out("Semua cek dasar LULUS. Script 4 siap dijalankan:")
        out("  py -3.12 script4\\s4_direct.py --rotate")
    else:
        out("Ada cek yang GAGAL — perbaiki baris [GAGAL] di atas, lalu "
            "jalankan cek ini lagi.")

    # 6. Kunjungan tes asli (opsional)
    if tes:
        out("")
        out("=== KUNJUNGAN TES (s4_direct --rotate) ===")
        cmd = [sys.executable, str(Path(__file__).resolve().parent
                                   / "s4_direct.py"), "--rotate"]
        out("Perintah: " + " ".join(cmd))
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              cwd=str(BOT_DIR), timeout=600)
        for ln in (proc.stdout or "").splitlines():
            out(ln)
        for ln in (proc.stderr or "").splitlines():
            out("[stderr] " + ln)
        out(f"Exit code kunjungan tes: {proc.returncode} "
            "(0 = SESI OK, 2 = tanpa proxy/profil, 3 = verifikasi "
            "Referer gagal, 5 = sesi gagal 403/429)")

    LOG_FILE.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    out("")
    out(f"Log lengkap ditulis ke: {LOG_FILE}")
    return 0 if semua_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

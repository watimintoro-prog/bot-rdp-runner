"""BOT V3 — entry point utama (cross-platform Windows + Linux).

Cara pakai:
    python run.py            # buka GUI Layar Awal
    python run.py --help     # bantuan (tanpa GUI)

Di Linux tanpa display (server/VM tanpa X), jalankan lewat run.sh —
skrip itu memakai Xvfb otomatis. Menjalankan run.py langsung tanpa
$DISPLAY akan berhenti dengan pesan yang jelas (bukan traceback
tkinter yang membingungkan).

Tidak ada token/kredensial di file ini. Macro + data pusaka diisi
Ron sendiri ke folder pusaka/ dan pusaka2/ (lihat README di sana).
"""
from __future__ import annotations

import argparse
import os
import runpy
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent

sys.path.insert(0, str(APP_DIR))

__version__ = "3.0"


def _tanpa_display() -> bool:
    """True bila di Linux/posix tanpa display grafis."""
    if sys.platform == "win32":
        return False
    return not os.environ.get("DISPLAY") and not os.environ.get(
        "WAYLAND_DISPLAY")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="run.py",
        description="BOT V3 — Layar Awal Profile Bot Runner "
                    "(GUI desktop, Windows + Linux).")
    parser.add_argument(
        "--version", action="version",
        version=f"BOT V3 {__version__}")
    args = parser.parse_args(argv)
    _ = args

    if _tanpa_display():
        print(
            "BOT V3: tidak ada display grafis (variabel $DISPLAY kosong).\n"
            "Di Linux jalankan lewat ./run.sh — skrip itu memakai Xvfb\n"
            "otomatis (CAMOUFOX_VIRTUAL_DISPLAY_SIZE=1920x1080).\n"
            "Alternatif: jalankan di sesi X yang aktif "
            "(mis. xvfb-run -a python3 run.py).",
            file=sys.stderr)
        return 2

    runpy.run_path(str(APP_DIR / "layar_awal.py"), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

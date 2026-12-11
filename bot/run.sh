#!/bin/sh
# BOT V3 — launcher Linux (VM/server tanpa display maupun desktop X).
#
#   ./run.sh            # buka GUI Layar Awal
#   ./run.sh --help     # bantuan (tanpa GUI)
#
# - Memakai python venv Camoufox (~/workspace/camoufox/.venv/bin/python)
#   bila ada, kalau tidak python3.
# - Memaksa CAMOUFOX_VIRTUAL_DISPLAY_SIZE=1920x1080 (akar masalah v12:
#   tanpa ini display virtual Camoufox jatuh ke 1x1 dan semua gerakan
#   mouse ter-clamp ke (0,0)).
# - Bila tidak ada $DISPLAY, jalan lewat xvfb-run bila tersedia;
#   kalau tidak ada, berhenti dengan pesan yang jelas.
# - Tanpa token/kredensial di file ini.
set -eu
cd "$(dirname "$0")"

export CAMOUFOX_VIRTUAL_DISPLAY_SIZE=1920x1080

if [ -x "$HOME/workspace/camoufox/.venv/bin/python" ]; then
  PY="$HOME/workspace/camoufox/.venv/bin/python"
else
  PY="python3"
fi

if [ "${1:-}" = "--help" ] || [ "${1:-}" = "-h" ]; then
  exec "$PY" run.py --help
fi

if [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ]; then
  if command -v xvfb-run >/dev/null 2>&1; then
    exec xvfb-run -a "$PY" run.py "$@"
  else
    echo "BOT V3: tidak ada display grafis dan xvfb-run tidak ditemukan." >&2
    echo "Pasang Xvfb (mis. sudo apt install xvfb) atau jalankan di sesi X." >&2
    echo "Alternatif: xvfb-run -a $PY run.py" >&2
    exit 1
  fi
fi

exec "$PY" run.py "$@"

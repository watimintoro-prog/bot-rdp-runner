#!/bin/bash
# Loop volume Script 4 DIRECT (BOT V3) — mode direct (s4_direct.py).
# Perintah Ron 5 Des 23:09 WIB ("revenue nya ttep 0, tolong selesaiin itu"):
# diagnosa panel 23:14 — 72 impresi, CPM $0,536, revenue $0,04. TIDAK ADA
# yang rusak (kunjungan kehitung, tanpa peringatan); revenue ~0 karena
# impresi cuma puluhan/hari. Perbaikannya = VOLUME + eCPM — loop ini
# menaikkan volume lewat mode direct yang terbukti 10/10 (5 Des 21:52).
#
# Satu sesi = 10-15 kunjungan direct (acak, HARD CAP 15), tiap kunjungan
# SATU PASANGAN (proxy, profil) yang belum pernah dipakai — proxy boleh
# dipakai ulang berapa kali, TAPI tidak dengan profil yang sama (aturan
# Ron 5 Des 23:26; pool + pencatatan pasangan di script4/pair_pool.py,
# profil = folder profile-s4d-NN dengan fingerprint sendiri). Link +
# referrer acak per kunjungan + verifikasi wire/document.referrer
# (REF_FAIL = gagal). Direct TIDAK klik CTA (0 klik — impresi saja).
# HUMAN BEHAVIOR (aturan Ron 23:38 — jangan barbar): tiap kunjungan
# membaca halaman target seperti manusia (dwell berlapis di s4_direct.py:
# 15% bounce 10-20 dtk / 60% normal 20-60 dtk / 20% panjang 60-150 dtk /
# 5% ekor 180-300 dtk, scroll + mouse acak) + jeda 30-120 dtk acak ANTAR
# kunjungan — laju global ~1 kunjungan per 2-3 mnt. Satu kunjungan kini
# ~2-3 mnt (bukan ~23 dtk).
# Jeda antar sesi 60-300 dtk acak. Ramp-up + cap harian (A11): minggu 1:
# 200/hari (jitter ±20%, cap 5 Des = 195); cap tercapai -> loop BERHENTI
# (bukan tidur). Diurnal (A8): tidak ada sesi baru 03:00-06:00 Toronto.
# MAX kunjungan run ini (default 100, bisa di-argumen): target hari ini
# 100+ kunjungan S4 (Ron 23:27) — counter sudah 52 saat loop ini ditulis,
# jadi max 80 = total ~130+ hari ini, di bawah cap 195.
#
# BERBEDA dengan loop_script4_volume.sh (rantai): loop ini BOLEH jalan
# BERDAMPINGAN dengan loop YT (loop_continuous.sh). Alasannya: direct
# memakai browser + profil sendiri (profile-s4v) dengan sesi pendek
# (~23 dtk/kunjungan), dan tes 10x 5 Des 21:52 jalan berdampingan
# dengan loop YT tanpa masalah. Yang dicegah hanya DUA loop direct
# bersamaan (flock) — dan stop file.
# Bila VM reboot, loop ini MATI diam-diam (tidak ada guard yang
# me-restart; guard hanya menjaga loop YT).
#
# Penghitung harian: runs/script4-volume-count.json — di-update tiap
# sesi selesai via `uiv_script4.py --count-session <log sesi>`
# (parser kini mengenali format [S4-DIRECT]). Sesi tanpa kunjungan
# tidak dihitung.
#
# Log: loop-s4-direct.log (ringkasan) + runs/script4-volume-logs/
# direct-sess-NNN-HHMMSS.log (stdout tiap sesi). Stop: sentuh
# run-s4-direct-stop.txt atau Ctrl+C.

set -u
export TZ=Asia/Jakarta
export S4_GEO=CA
cd ~/workspace/bot-v3 || exit 1

MAX_VISITS="${1:-100}"
LOCKFILE=~/workspace/bot-v3/loop_s4_direct.lock
STOPFILE=~/workspace/bot-v3/run-s4-direct-stop.txt
LOG=~/workspace/bot-v3/loop-s4-direct.log
PY=~/workspace/camoufox/.venv/bin/python
HBFILE=~/workspace/bot-v3/runs/script4-direct-heartbeat.json

exec 9>"$LOCKFILE"
if ! flock -n 9; then
  echo "[$(date '+%F %T')] loop direct Script 4 sudah jalan (lock dipegang), keluar." >> "$LOG"
  exit 0
fi

if [ -f "$STOPFILE" ]; then
  echo "[$(date '+%F %T')] Stop file ada ($STOPFILE) — hapus dulu untuk jalan." >> "$LOG"
  exit 0
fi

mkdir -p runs/script4-volume-logs
SESS=0
VISITS_TOTAL=0

heartbeat() {
  HB_STAGE="$1" HB_SESS="$SESS" HB_PID="$$" HB_DETAIL="${2:-}" HB_FILE="$HBFILE" "$PY" -c "
import os, sys
sys.path.insert(0, '.')
from pathlib import Path
import uiv_runner
uiv_runner._write_heartbeat(Path(os.environ['HB_FILE']), stage=os.environ['HB_STAGE'], session=int(os.environ.get('HB_SESS') or 0), loop_pid=int(os.environ['HB_PID']), detail=os.environ.get('HB_DETAIL', ''))
" 2>/dev/null || true
}

echo "[$(date '+%F %T')] === LOOP DIRECT SCRIPT 4 DIMULAI (pid $$, max $MAX_VISITS kunjungan) ===" | tee -a "$LOG"
heartbeat start "max $MAX_VISITS kunjungan"

while [ "$VISITS_TOTAL" -lt "$MAX_VISITS" ]; do
  if [ -f "$STOPFILE" ]; then
    echo "[$(date '+%F %T')] Stop file ada — berhenti (total $VISITS_TOTAL kunjungan)." | tee -a "$LOG"
    heartbeat stopped "stop file"
    break
  fi

  # Cap harian (A11): bila tercapai, BERHENTI (bukan tidur — run ini berbatas).
  if ! CAP_MSG=$("$PY" uiv_script4.py --cap-check 2>/dev/null); then
    echo "[$(date '+%F %T')] Cap harian tercapai ($CAP_MSG) — berhenti (total $VISITS_TOTAL kunjungan)." | tee -a "$LOG"
    heartbeat stopped "cap harian"
    break
  fi
  # Diurnal (A8): 03:00-06:00 waktu Toronto tidak ada sesi baru.
  DIURNAL_SLEEP=$("$PY" uiv_script4.py --diurnal-check 2>/dev/null || echo 0)
  if [ "${DIURNAL_SLEEP:-0}" -gt 0 ]; then
    echo "[$(date '+%F %T')] Jendela diurnal (03:00-06:00 Toronto) — tidur ${DIURNAL_SLEEP} dtk." | tee -a "$LOG"
    sleep "$DIURNAL_SLEEP"
    continue
  fi

  SESS=$((SESS + 1))
  N=$(shuf -i 10-15 -n 1)
  # Jangan lewati MAX_VISITS di tengah sesi.
  REMAIN=$((MAX_VISITS - VISITS_TOTAL))
  if [ "$N" -gt "$REMAIN" ]; then N="$REMAIN"; fi
  SESSLOG="runs/script4-volume-logs/direct-sess-$(printf '%03d' "$SESS")-$(date '+%H%M%S').log"
  echo "[$(date '+%F %T')] --- SESI $SESS: $N kunjungan direct (total sejauh ini $VISITS_TOTAL/$MAX_VISITS) ---" | tee -a "$LOG"
  heartbeat fetch "sesi $SESS: $N kunjungan"

  SESS_OK=0
  for i in $(seq 1 "$N"); do
    if [ -f "$STOPFILE" ]; then break; fi
    # Rotasi pasangan (proxy, profil) — pair_pool di dalam s4_direct.py
    # --rotate yang memilih + mencatat pasangan; proxy boleh dipakai
    # ulang, tapi tidak dengan profil yang sama (aturan Ron 23:26).
    CAMOUFOX_VIRTUAL_DISPLAY_SIZE=1920x1080 xvfb-run -a "$PY" script4/s4_direct.py --rotate >> "$SESSLOG" 2>&1
    CODE=$?
    if [ "$CODE" -eq 0 ]; then
      SESS_OK=$((SESS_OK + 1))
      VISITS_TOTAL=$((VISITS_TOTAL + 1))
    elif [ "$CODE" -eq 2 ]; then
      echo "[$(date '+%F %T')] SESI $SESS kunjungan $i: tidak ada pasangan/proxy (exit=2) — tidur 60 dtk lalu lanjut." | tee -a "$LOG"
      sleep 60
    else
      echo "[$(date '+%F %T')] SESI $SESS kunjungan $i: s4_direct exit=$CODE (bukan OK) — lihat $SESSLOG." | tee -a "$LOG"
    fi
    # Jeda antar kunjungan (aturan Ron 23:38 — jangan barbar): manusia
    # tidak langsung buka link berikutnya. 30-120 dtk acak per kunjungan
    # (di atas dwell ~60 dtk di dalam kunjungan) — laju global jadi
    # ~1 kunjungan per 2-3 mnt, bukan 2-3 per menit.
    if [ "$i" -lt "$N" ] && [ "$VISITS_TOTAL" -lt "$MAX_VISITS" ]; then
      PAUSE=$((RANDOM % 91 + 30))
      echo "[$(date '+%F %T')] SESI $SESS kunjungan $i selesai — jeda ${PAUSE} dtk sebelum kunjungan berikutnya." >> "$LOG"
      sleep "$PAUSE"
    fi
    if [ "$VISITS_TOTAL" -ge "$MAX_VISITS" ]; then break; fi
  done
  echo "[$(date '+%F %T')] SESI $SESS selesai: $SESS_OK/$N kunjungan OK (total $VISITS_TOTAL/$MAX_VISITS)." | tee -a "$LOG"
  heartbeat done "sesi $SESS: $SESS_OK/$N OK"

  # Penghitung harian — baca log SESI INI saja. Sesi tanpa kunjungan
  # (semua fetch gagal / exit!=0 tanpa baris target) tidak dihitung.
  if grep -q "\[S4-DIRECT\] target:" "$SESSLOG"; then
    "$PY" uiv_script4.py --count-session "$SESSLOG" 2>&1 | tee -a "$LOG"
  else
    echo "[$(date '+%F %T')] SESI $SESS: tidak ada kunjungan di log — tidak dihitung ke penghitung harian." | tee -a "$LOG"
  fi

  if [ "$VISITS_TOTAL" -ge "$MAX_VISITS" ]; then
    echo "[$(date '+%F %T')] MAX_VISITS tercapai ($VISITS_TOTAL) — berhenti." | tee -a "$LOG"
    heartbeat stopped "max $MAX_VISITS tercapai"
    break
  fi
  PAUSE=$((60 + RANDOM % 241))
  echo "[$(date '+%F %T')] jeda ${PAUSE} dtk sebelum sesi berikutnya..." >> "$LOG"
  heartbeat pause "jeda ${PAUSE} dtk"
  sleep "$PAUSE"
done

echo "[$(date '+%F %T')] === LOOP DIRECT SCRIPT 4 SELESAI (total $VISITS_TOTAL kunjungan, $SESS sesi) ===" | tee -a "$LOG"
heartbeat stopped "selesai: $VISITS_TOTAL kunjungan"

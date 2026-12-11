#!/bin/bash
# Loop kontinu BOT V3 — jalanin 1 loop pusaka penuh, lalu mulai ulang.
# Perintah Ron 27 Nov 2026 17:53 WIB: "jalanin bot itu setiap loop
# habis. lu mulai ulang lagi".
#
# Per iterasi: pastikan proxy pegangan (fetch hanya bila tidak ada /
# basi >=90 mnt / tidak valid) -> jalanin 1 loop penuh (--loops 1,
# headed via Xvfb 1920x1080) -> Script 4 (6-10 impresi di proxy
# pegangan yang sama, rotasi profil) -> jeda acak 60-180 dtk ->
# iterasi berikutnya. Spesifikasi Ron 6 Des 2026 15:02 + 15:15 WIB:
# "jalanin kayak biasa. Script 1,2,3,4 untuk 1 proxy. Khusus script
# 4: 1 loop harus dapat impresi 6-10... 14 putaran" + "1 proxy
# putarannya itu 14 kali... script 4 nya 6-10x dikali 14" + "kalau
# restart mulai ulang dari 0" + kuota proxy 150/hari. Jadi: SATU
# proxy dipegang lintas putaran (diganti hanya bila sesi kedaluwarsa
# ~2 jam / mati / captcha + YT tidak bisa dibuka / gate pacing
# menolak), 14 putaran,
# hitungan putaran mulai ulang dari 0 bila VM restart (boot berubah);
# restart loop tanpa VM restart melanjutkan hitungan. MAX_ITER dari
# env (0 = tanpa batas). Berhenti HANYA bila:
#   - target putaran terbatas (MAX_ITER) tercapai — loop menulis
#     runs/loop-done.txt; guard menghormatinya (tidak restart),
#   - 3x gagal start beruntun DAN API shopsocks terbukti hidup saat
#     dicek ulang (= gateway baru kemungkinan butuh kartu persetujuan
#     Ron; jangan restart otomatis, nanti kartu menumpuk),
#   - atau proses dibunuh (VM restart / Ron minta berhenti).
#
# Diskriminator 29 Nov 2026: stop 05:26 WIB ternyata BUKAN kartu —
# API shopsocks down (TLS timeout) sehingga fetch gagal + fallback
# ikut mati start. Loop lama tidak bisa membedakan keduanya dan
# berhenti 8,5 jam sia-sia. Sekarang, saat strike ke-3, loop tes
# fetch SEKALI lagi: bila fetch gagal juga (= outage jaringan/API)
# loop TIDAK berhenti — tidur 300 dtk, reset strike, lanjut coba.
# Hanya bila fetch BERHASIL (API up tapi start tetap mati) loop
# menulis STOPFILE dan berhenti. Penjaga cron (bot-v3-loop-guard)
# punya aturan cermin untuk instansi lama.
#
# Fallback proxy terakhir tersimpan di shopsocks_raw.json DI FOLDER
# BOT-V3 (bukan /tmp — /tmp hilang saat VM restart, itu yang bikin
# fallback mati 29 Nov 01:45). Ditulis fetch_proxy.py.
#
# Anti-duplikat: flock eksklusif di loop_continuous.lock — cron
# penjaga menjalankan skrip yang sama; bila lock dipegang, keluar
# diam-diam. Jadi aman dipanggil berkali-kali.
#
# Log: loop-continuous.log (ringkasan) + runs/loop-logs/iter-NNN.log
# (stdout tiap iterasi). uiv-run-log.txt tetap log utama runner.

set -u
export TZ=Asia/Jakarta
cd ~/workspace/bot-v3 || exit 1

# §32 (6 Des 2026): self-detach. Dua kematian diam-diam malam ini
# (19:29 & 19:48) membunuh SELURUH grup proses loop 2-4 menit
# sesudah start, bertepatan dengan berakhirnya sesi exec yang
# men-spawn loop: loop yang di-start tanpa setsid ikut mati saat
# sesi pen-spawn dibersihkan (runner + shell loop hilang tanpa
# baris "ITERASI selesai"). Re-exec via setsid+nohup membuat loop
# selalu jadi session leader sendiri, siapa pun yang men-start-nya
# (guard cron, main agent, manual). Env penanda mencegah re-exec
# berulang; flock di bawah tetap anti-duplikat.
if [ -z "${BOT_V3_LOOP_DETACHED:-}" ]; then
  export BOT_V3_LOOP_DETACHED=1
  exec setsid nohup bash "$(readlink -f "$0")" "$@" > /dev/null 2>&1 < /dev/null
fi
# §32: catat sinyal yang membunuh loop supaya kematian berikutnya
# punya jejak (sebelumnya: hilang tanpa baris apa pun).
trap 'echo "[$(date "+%F %T")] LOOP menerima sinyal TERM — keluar (pid $$)." >> ~/workspace/bot-v3/loop-continuous.log; exit 143' TERM
trap 'echo "[$(date "+%F %T")] LOOP menerima sinyal HUP — keluar (pid $$)." >> ~/workspace/bot-v3/loop-continuous.log; exit 129' HUP
trap 'echo "[$(date "+%F %T")] LOOP menerima sinyal INT — keluar (pid $$)." >> ~/workspace/bot-v3/loop-continuous.log; exit 130' INT

LOCKFILE=~/workspace/bot-v3/loop_continuous.lock
STOPFILE=~/workspace/bot-v3/loop-stopped-approval
RAWFILE=~/workspace/bot-v3/shopsocks_raw.json
LOG=~/workspace/bot-v3/loop-continuous.log
PY=~/workspace/camoufox/.venv/bin/python

exec 9>"$LOCKFILE"
if ! flock -n 9; then
  echo "[$(date '+%F %T')] loop sudah jalan (lock dipegang), keluar." >> "$LOG"
  exit 0
fi

if [ -f "$STOPFILE" ]; then
  echo "[$(date '+%F %T')] STOP marker ada ($STOPFILE) — tidak restart otomatis." >> "$LOG"
  exit 0
fi

mkdir -p runs/loop-logs
ITER=0
FAIL_START=0
FETCH_FAILS=0
# Putaran terbatas + proxy pegangan (Ron 6 Des 15:02 + 15:15):
# MAX_ITER dari env (0 = tanpa batas). State run di
# runs/loop-run-state.txt (MAX/DONE/BOOT/RESET). DONE_ITER menghitung
# putaran SELESAI saja (flow utama benar-benar jalan + langkah S4
# selesai/dilewati karena captcha) — iterasi gagal-start/gate-ditolak
# tidak dihitung. VM RESTART (boot epoch berubah): DONE mulai ulang
# dari 0 bila RESET=1 (aturan Ron 15:15 "kalau restart mulai ulang
# dari 0"); RESET=0 = hitungan dilanjutkan lintas restart (pilihan
# Ron sesudah melihat data interval restart VM). Restart loop tanpa
# VM restart (guard/silent death) selalu melanjutkan DONE. Target
# tercapai -> tulis runs/loop-done.txt, hapus state, berhenti; guard
# menghormati file itu (langkah 3a). Proxy pegangan: INVALID_FLAG
# menandai proxy pegangan tidak valid (gate pacing menolak /
# captcha + YT tidak bisa dibuka / proxy mati) —
# iterasi berikutnya wajib fetch segar dan proxy lama tidak dipakai
# fallback.
STATEFILE=~/workspace/bot-v3/runs/loop-run-state.txt
DONEFILE=~/workspace/bot-v3/runs/loop-done.txt
INVALID_FLAG=~/workspace/bot-v3/runs/loop-proxy-invalid
rm -f "$DONEFILE" ~/workspace/bot-v3/runs/loop-done-reported.txt
BOOT_NOW=$(awk '/^btime/{print $2}' /proc/stat)
RESET_ON_BOOT=1
write_state() {
  printf 'MAX=%s\nDONE=%s\nBOOT=%s\nRESET=%s\n' "$MAX_ITER" "$DONE_ITER" "$BOOT_NOW" "$RESET_ON_BOOT" > "$STATEFILE"
}
if [ "${MAX_ITER:-0}" -gt 0 ]; then
  DONE_ITER=0
  write_state
elif [ -f "$STATEFILE" ]; then
  MAX_ITER=$(grep '^MAX=' "$STATEFILE" | cut -d= -f2)
  DONE_ITER=$(grep '^DONE=' "$STATEFILE" | cut -d= -f2)
  BOOT_LAMA=$(grep '^BOOT=' "$STATEFILE" | cut -d= -f2)
  RESET_ON_BOOT=$(grep '^RESET=' "$STATEFILE" | cut -d= -f2)
  MAX_ITER=${MAX_ITER:-0}
  DONE_ITER=${DONE_ITER:-0}
  RESET_ON_BOOT=${RESET_ON_BOOT:-1}
  if [ "$BOOT_LAMA" != "$BOOT_NOW" ]; then
    if [ "$RESET_ON_BOOT" -eq 1 ]; then
      echo "[$(date '+%F %T')] VM RESTART terdeteksi (boot berubah) — putaran mulai ulang dari 0 (aturan Ron 15:15; sebelumnya $DONE_ITER/$MAX_ITER)." | tee -a "$LOG"
      DONE_ITER=0
    else
      echo "[$(date '+%F %T')] VM RESTART terdeteksi (boot berubah) — hitungan putaran dilanjutkan ($DONE_ITER/$MAX_ITER selesai)." | tee -a "$LOG"
    fi
    write_state
  fi
else
  MAX_ITER=0
  DONE_ITER=0
fi

# Heartbeat §20.6 (4 Des 2026): runs/loop-heartbeat.json ditulis
# tiap pergantian tahap (start/fetch/run/done/pause/stopped) +
# tiap 15 dtk oleh proxy_watchdog runner saat run. Guard bisa
# membedakan "loop hidup tapi iterasi macet" (detak basi +
# stage run) dari "loop mati" (proses hilang + detak basi).
# Memakai _write_heartbeat runner (merge bidang, kunci file).
heartbeat() {
  HB_STAGE="$1" HB_ITER="$ITER" HB_PID="$$" HB_DETAIL="${2:-}" "$PY" -c "
import os, sys
sys.path.insert(0, '.')
import uiv_runner
uiv_runner._write_heartbeat(uiv_runner.HEARTBEAT_FILE, stage=os.environ['HB_STAGE'], iteration=int(os.environ.get('HB_ITER') or 0), loop_pid=int(os.environ['HB_PID']), detail=os.environ.get('HB_DETAIL', ''))
" 2>/dev/null || true
}

echo "[$(date '+%F %T')] === LOOP KONTINU DIMULAI (pid $$) ===" | tee -a "$LOG"
if [ "$MAX_ITER" -gt 0 ]; then
  echo "[$(date '+%F %T')] Target putaran terbatas: $MAX_ITER putaran (script 1,2,3,4 per putaran, 1 proxy dipegang lintas putaran, S4 6-10 impresi/putaran)." | tee -a "$LOG"
  if [ "$DONE_ITER" -gt 0 ]; then
    echo "[$(date '+%F %T')] Melanjutkan run terbatas: sudah $DONE_ITER/$MAX_ITER putaran selesai." | tee -a "$LOG"
  fi
fi
heartbeat start

while true; do
  ITER=$((ITER + 1))
  ITERLOG="runs/loop-logs/iter-$(printf '%03d' "$ITER")-$(date '+%H%M%S').log"
  echo "[$(date '+%F %T')] --- ITERASI $ITER: siapkan proxy pegangan ---" | tee -a "$LOG"
  heartbeat fetch

  # Proxy PEGANGAN (Ron 15:15: 1 proxy untuk 14 putaran): fetch segar
  # HANYA bila tidak ada proxy / umur >= 90 mnt (sesi shopsocks
  # kedaluwarsa ~2 jam — bukti 6 Des: mati di 122-124 mnt) / proxy
  # ditandai tidak valid (gate pacing menolak / captcha + YT
  # tidak bisa dibuka putaran lalu / proxy mati).
  # Umur dari mtime RAWFILE (fetch_proxy.py menulisnya tiap fetch
  # sukses). Fallback saat fetch gagal: proxy pegangan terakhir
  # (maks 3x beruntun), kecuali bila ditandai tidak valid.
  NEED_FETCH=0
  PROXY_AGE=0
  PROXY_DEAD=0
  if [ ! -f "$RAWFILE" ] || [ -f "$INVALID_FLAG" ]; then
    NEED_FETCH=1
  else
    PROXY_AGE=$(( $(date +%s) - $(stat -c %Y "$RAWFILE") ))
    if [ "$PROXY_AGE" -ge 5400 ]; then
      NEED_FETCH=1
    else
      # Aturan Ron 6 Des 19:28: probe proxy pegangan sebelum pakai
      # ulang (termasuk iterasi pertama sesudah VM restart — file
      # raw bertahan, sesi proxy bisa saja sudah mati). Aktif ->
      # pakai lagi; mati -> fetch baru (PROXY_DEAD melarang
      # fallback ke proxy yang sudah terbukti mati).
      PROBE_IP=$("$PY" probe_proxy.py 2>/dev/null)
      if [ -n "$PROBE_IP" ]; then
        echo "[$(date '+%F %T')] ITERASI $ITER: probe proxy pegangan AKTIF (exit $PROBE_IP, umur $((PROXY_AGE / 60)) mnt) — pakai lagi." | tee -a "$LOG"
      else
        echo "[$(date '+%F %T')] ITERASI $ITER: probe proxy pegangan MATI (umur $((PROXY_AGE / 60)) mnt) — fetch proxy baru." | tee -a "$LOG"
        NEED_FETCH=1
        PROXY_DEAD=1
      fi
    fi
  fi
  if [ "$NEED_FETCH" -eq 1 ]; then
    if ! "$PY" fetch_proxy.py >> "$ITERLOG" 2>&1; then
      FETCH_FAILS=$((FETCH_FAILS + 1))
      if [ -f "$RAWFILE" ] && [ ! -f "$INVALID_FLAG" ] && [ "$PROXY_DEAD" -eq 0 ] && [ "$FETCH_FAILS" -le 3 ]; then
        echo "[$(date '+%F %T')] ITERASI $ITER: fetch proxy GAGAL (ke-$FETCH_FAILS) — pakai proxy pegangan terakhir sebagai fallback" | tee -a "$LOG"
      else
        echo "[$(date '+%F %T')] ITERASI $ITER: fetch proxy GAGAL (ke-$FETCH_FAILS), tidur 300 dtk lalu coba lagi" | tee -a "$LOG"
        sleep 300
        continue
      fi
    else
      FETCH_FAILS=0
      rm -f "$INVALID_FLAG"
    fi
  else
    FETCH_FAILS=0
    echo "[$(date '+%F %T')] ITERASI $ITER: pakai proxy pegangan (umur $((PROXY_AGE / 60)) mnt) — tidak fetch." | tee -a "$LOG"
  fi
  grep "^proxy:" "$ITERLOG" | tail -1 | tee -a "$LOG" || true

  echo "[$(date '+%F %T')] --- ITERASI $ITER: jalanin bot (loops 1) ---" | tee -a "$LOG"
  heartbeat run "$(grep '^proxy:' "$ITERLOG" | tail -1)"
  # §20.5 (4 Des 2026): retry 1x dengan proxy segar SEBELUM strike.
  # Alasan: 3 gagal start 18:01-18:45 masing-masing ~20 menit di cek
  # exit IP — satu proxy mati tidak berarti gateway butuh kartu;
  # percobaan ke-2 dengan proxy segar memberi peluang gateway yang
  # sudah di-approve. Dibatasi 1x/iterasi (maks 2 proxy/iterasi).
  # Strike HANYA dihitung bila percobaan terakhir juga gagal start
  # — semantik 3-strike + marker + diskriminator tidak berubah.
  ATTEMPT=1
  ITER_OK=0
  while true; do
    BEFORE_LINES=$(wc -l < "$ITERLOG")
    CAMOUFOX_VIRTUAL_DISPLAY_SIZE=1920x1080 xvfb-run -a "$PY" uiv_runner.py \
      --data-dir runs/pusaka-2026-11-25-1 \
      --master flow_master_full.js.json --loops 1 >> "$ITERLOG" 2>&1
    CODE=$?
    if [ "$ATTEMPT" -eq 1 ]; then
      echo "[$(date '+%F %T')] ITERASI $ITER selesai, exit=$CODE" | tee -a "$LOG"
    else
      echo "[$(date '+%F %T')] ITERASI $ITER selesai, exit=$CODE (percobaan 2, retry)" | tee -a "$LOG"
    fi
    tail -3 "$ITERLOG" >> "$LOG"
    # Hanya segmen log percobaan ini yang diperiksa — "Proxy sesi
    # mati" percobaan 1 tidak boleh menular ke percobaan 2.
    # Gagal yang layak retry 1x proxy segar: proxy sesi mati (sesi
    # kedaluwarsa/gateway) ATAU gate anti-captcha menolak (exit 4 —
    # sejak 8 Des 2026 gate hanya menolak karena pacing; catatan
    # FLAG lama tidak memblokir, cooldown captcha dihapus). Gate
    # menolak bukan
    # strike (bukan soal kartu gateway): proxy diganti, putaran
    # diulang; strike hanya untuk proxy mati (deteksi kartu).
    PROXY_MATI=0
    if tail -n +"$((BEFORE_LINES + 1))" "$ITERLOG" | grep -q "Proxy sesi mati"; then PROXY_MATI=1; fi
    if [ "$PROXY_MATI" -eq 1 ] || [ "$CODE" -eq 4 ]; then
      if [ "$ATTEMPT" -eq 1 ]; then
        echo "[$(date '+%F %T')] ITERASI $ITER percobaan 1 gagal (proxy mati=$PROXY_MATI exit=$CODE) — retry 1x dengan proxy segar." | tee -a "$LOG"
        ATTEMPT=2
        if "$PY" fetch_proxy.py >> "$ITERLOG" 2>&1; then
          FETCH_FAILS=0
          rm -f "$INVALID_FLAG"
          grep "^proxy:" "$ITERLOG" | tail -1 | tee -a "$LOG"
          heartbeat run "retry: $(grep '^proxy:' "$ITERLOG" | tail -1)"
          continue
        fi
        echo "[$(date '+%F %T')] ITERASI $ITER: fetch proxy retry GAGAL — tidak ada proxy segar." | tee -a "$LOG"
      fi
      if [ "$PROXY_MATI" -eq 0 ]; then
        # Gate menolak 2x (proxy segar pun ditolak — tidak lazim):
        # tandai proxy tidak valid supaya iterasi berikut fetch segar;
        # iterasi ini bukan putaran (flow utama tidak jalan).
        touch "$INVALID_FLAG"
        echo "[$(date '+%F %T')] ITERASI $ITER: gate anti-captcha menolak 2x — proxy ditandai tidak valid; bukan putaran selesai." | tee -a "$LOG"
        break
      fi
      FAIL_START=$((FAIL_START + 1))
      echo "[$(date '+%F %T')] ITERASI $ITER gagal START (proxy sesi mati — kemungkinan kartu persetujuan gateway baru ATAU timeout jaringan/API). Strike $FAIL_START/3." | tee -a "$LOG"
      if [ "$FAIL_START" -ge 3 ]; then
        # Diskriminator 29 Nov: API hidup atau mati? Tes fetch sekali.
        if "$PY" fetch_proxy.py >> "$ITERLOG" 2>&1; then
          echo "[$(date '+%F %T')] 3x gagal start beruntun padahal API shopsocks HIDUP — kemungkinan gateway baru butuh kartu persetujuan Ron. LOOP BERHENTI. Hapus $STOPFILE, lalu jalanin lagi." | tee -a "$LOG"
          echo "3x gagal start beruntun ($(date '+%F %T')). API hidup saat dicek ulang — gateway baru kemungkinan butuh kartu persetujuan Ron. Loop berhenti sendiri; jangan restart otomatis." > "$STOPFILE"
          heartbeat stopped "3x gagal start"
          exit 0
        else
          echo "[$(date '+%F %T')] 3x gagal start, TAPI fetch API juga gagal — ini outage jaringan/API, bukan kartu. TIDAK berhenti: tidur 300 dtk, reset strike, lanjut coba." | tee -a "$LOG"
          FAIL_START=0
          sleep 300
        fi
      fi
      break
    else
      FAIL_START=0
      ITER_OK=1
      break
    fi
  done
  heartbeat done "exit=$CODE"

  # Captcha di putaran ini (Ron 8 Des 2026 08:35): IP TIDAK di-FLAG.
  # Penentu: YouTube bisa dibuka lewat proxy pegangan atau tidak
  # (yt_probe.py). YT OK -> proxy pegangan DIPERTAHANKAN, Script 4
  # lanjut di proxy yang sama. YT tidak bisa dibuka -> ambil proxy
  # segar SEBELUM S4 (rotasi biasa TANPA FLAG permanen); fetch
  # pengganti gagal -> S4 dilewati putaran ini; putaran tetap
  # dihitung (flow utama jalan) dan kekurangan impresi dicatat.
  S4_BOLEH=1
  S4_OK=0
  S4_REPLACED=0
  if [ "$ITER_OK" -eq 1 ] && grep -qi "captcha terdeteksi" "$ITERLOG"; then
    if "$PY" yt_probe.py >> "$ITERLOG" 2>&1; then
      echo "[$(date '+%F %T')] Captcha terdeteksi di iterasi $ITER tapi YouTube bisa dibuka — proxy pegangan dipertahankan (tanpa FLAG); Script 4 lanjut di proxy yang sama." | tee -a "$LOG"
    else
      echo "[$(date '+%F %T')] Captcha terdeteksi di iterasi $ITER dan YT tidak bisa dibuka — ambil proxy segar untuk Script 4 (rotasi tanpa FLAG)." | tee -a "$LOG"
      touch "$INVALID_FLAG"
      if "$PY" fetch_proxy.py >> "$ITERLOG" 2>&1; then
        FETCH_FAILS=0
        rm -f "$INVALID_FLAG"
        grep "^proxy:" "$ITERLOG" | tail -1 | tee -a "$LOG" || true
      else
        echo "[$(date '+%F %T')] Fetch proxy pengganti GAGAL — Script 4 dilewati putaran ini (YT tidak bisa dibuka lewat proxy pegangan)." | tee -a "$LOG"
        S4_BOLEH=0
      fi
    fi
  fi

  # §34 (7 Des): probe ulang proxy pegangan SEBELUM fase S4.
  # Proxy bisa mati di tengah putaran (kasus putaran 8: probe
  # iterasi 00:09 AKTIF umur 75 mnt, sesi mati ~00:55, 7/9
  # kunjungan S4 gagal exit=1). Aturan Ron 19:28 berlaku juga di
  # sini: mati -> fetch baru; fetch gagal -> S4 dilewati putaran
  # ini (putaran tetap dihitung — flow utama jalan).
  if [ "$ITER_OK" -eq 1 ] && [ "$S4_BOLEH" -eq 1 ]; then
    S4_PROBE_IP=$("$PY" probe_proxy.py 2>/dev/null)
    if [ -n "$S4_PROBE_IP" ]; then
      echo "[$(date '+%F %T')] Script 4: probe proxy pegangan AKTIF (exit $S4_PROBE_IP) — lanjut di proxy pegangan." | tee -a "$LOG"
    else
      echo "[$(date '+%F %T')] Script 4: probe proxy pegangan MATI — fetch proxy baru untuk Script 4." | tee -a "$LOG"
      touch "$INVALID_FLAG"
      if "$PY" fetch_proxy.py >> "$ITERLOG" 2>&1; then
        FETCH_FAILS=0
        rm -f "$INVALID_FLAG"
        S4_REPLACED=1
        grep "^proxy:" "$ITERLOG" | tail -1 | tee -a "$LOG" || true
      else
        echo "[$(date '+%F %T')] Script 4: fetch proxy baru GAGAL — Script 4 dilewati putaran ini." | tee -a "$LOG"
        S4_BOLEH=0
      fi
    fi
  fi

  # Script 4 (Ron 6 Des 15:02 + 15:15): script 1,2,3,4 untuk 1 proxy —
  # S4 jalan di proxy PEGANGAN yang sama dengan rotasi profil
  # (pair_pool.pick_profile_for; pasangan (proxy, profil) tidak pernah
  # diulang — aturan 5 Des 23:26 tetap berlaku). 6-10 kunjungan per
  # putaran (acak), dwell human behavior + jeda antar kunjungan. Hanya
  # jalan bila flow utama benar-benar jalan (ITER_OK=1) dan proxy
  # boleh dipakai (S4_BOLEH=1). Cap harian (A11) diperiksa sebelum
  # tiap kunjungan. Apapun hasilnya, loop LANJUT.
  if [ "$ITER_OK" -eq 1 ]; then
    if [ "$S4_BOLEH" -eq 1 ]; then
      mkdir -p runs/script4-volume-logs
      S4_N=$((6 + RANDOM % 5))
      echo "[$(date '+%F %T')] --- Script 4 (direct, proxy pegangan): $S4_N kunjungan, rotasi profil + dwell ---" | tee -a "$LOG"
      S4LOG="runs/script4-volume-logs/direct-bot-$(date '+%H%M%S').log"
      for s4i in $(seq 1 "$S4_N"); do
        if ! "$PY" uiv_script4.py --cap-check >/dev/null 2>&1; then
          echo "[$(date '+%F %T')] Script 4: cap harian tercapai — sisa kunjungan dilewati." | tee -a "$LOG"
          break
        fi
        CAMOUFOX_VIRTUAL_DISPLAY_SIZE=1920x1080 xvfb-run -a "$PY" script4/s4_direct.py --iteration-proxy >> "$S4LOG" 2>&1
        S4_CODE=$?
        if [ "$S4_CODE" -eq 0 ]; then
          S4_OK=$((S4_OK + 1))
        else
          echo "[$(date '+%F %T')] Script 4 kunjungan $s4i: s4_direct exit=${S4_CODE} (tidak mempengaruhi loop)." | tee -a "$LOG"
          # §34: kunjungan gagal bisa berarti proxy mati di tengah
          # fase S4 — probe sekali; mati -> ganti proxy dan
          # kunjungan berikutnya jalan di proxy baru (maks 1x
          # ganti per fase; fetch gagal -> sisa kunjungan dilewati).
          if [ "$S4_REPLACED" -eq 0 ]; then
            S4_PROBE_IP=$("$PY" probe_proxy.py 2>/dev/null)
            if [ -z "$S4_PROBE_IP" ]; then
              echo "[$(date '+%F %T')] Script 4: probe sesudah kunjungan $s4i -> proxy MATI — fetch proxy baru." | tee -a "$LOG"
              touch "$INVALID_FLAG"
              if "$PY" fetch_proxy.py >> "$ITERLOG" 2>&1; then
                FETCH_FAILS=0
                rm -f "$INVALID_FLAG"
                S4_REPLACED=1
                grep "^proxy:" "$ITERLOG" | tail -1 | tee -a "$LOG" || true
              else
                echo "[$(date '+%F %T')] Script 4: fetch proxy baru GAGAL — sisa kunjungan dilewati." | tee -a "$LOG"
                break
              fi
            fi
          fi
        fi
        # §31 (6 Des): hitung impresi SESUDAH TIAP kunjungan, bukan
        # hanya sesudah fase S4 selesai. --count-session kini
        # idempoten per nama log (counted_logs), jadi panggilan
        # berulang hanya menambah selisih. VM restart di tengah
        # fase S4 tidak lagi menghapus kunjungan yang sudah OK
        # dari penghitung (kasus 16:47: 3 kunjungan hilang).
        if [ -f "$S4LOG" ] && grep -q "\[S4-DIRECT\] target:" "$S4LOG"; then
          "$PY" uiv_script4.py --count-session "$S4LOG" >/dev/null 2>&1 || true
        fi
        # Jeda antar kunjungan S4 (human behavior): 30-120 dtk acak,
        # kecuali sesudah kunjungan terakhir.
        if [ "$s4i" -lt "$S4_N" ]; then
          S4_PAUSE=$((RANDOM % 91 + 30))
          sleep "$S4_PAUSE"
        fi
      done
      echo "[$(date '+%F %T')] Script 4 selesai: $S4_OK/$S4_N kunjungan OK (tidak mempengaruhi loop)" | tee -a "$LOG"
      # Penghitung harian — baca log S4 iterasi ini saja.
      if [ -f "$S4LOG" ] && grep -q "\[S4-DIRECT\] target:" "$S4LOG"; then
        "$PY" uiv_script4.py --count-session "$S4LOG" 2>&1 | tee -a "$LOG"
      fi
    fi
    DONE_ITER=$((DONE_ITER + 1))
    write_state
    DONE_LABEL="$DONE_ITER"
    if [ "$MAX_ITER" -gt 0 ]; then DONE_LABEL="$DONE_ITER/$MAX_ITER"; fi
    echo "[$(date '+%F %T')] PUTARAN SELESAI: $DONE_LABEL (S4: $S4_OK impresi putaran ini)." | tee -a "$LOG"
    if [ "$MAX_ITER" -gt 0 ] && [ "$DONE_ITER" -ge "$MAX_ITER" ]; then
      echo "Putaran terbatas selesai: $DONE_ITER putaran ($(date '+%F %T')). Target Ron tercapai — loop berhenti sendiri; guard jangan restart (lihat langkah 3a)." > "$DONEFILE"
      rm -f "$STATEFILE"
      echo "[$(date '+%F %T')] === TARGET $MAX_ITER PUTARAN TERCAPAI — LOOP BERHENTI ===" | tee -a "$LOG"
      heartbeat stopped "target $MAX_ITER putaran tercapai"
      exit 0
    fi
  else
    echo "[$(date '+%F %T')] Iterasi $ITER tidak jalan (gagal start / gate menolak) — Script 4 dilewati, bukan putaran selesai." | tee -a "$LOG"
  fi

  PAUSE=$((60 + RANDOM % 121))
  echo "[$(date '+%F %T')] jeda ${PAUSE} dtk sebelum iterasi berikutnya..." >> "$LOG"
  heartbeat pause "jeda ${PAUSE} dtk"
  sleep "$PAUSE"
done

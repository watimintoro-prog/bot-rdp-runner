@echo off
chcp 65001 >nul
title BOT V3 - Script 4 Volume Paralel (9 browser)
cd /d %~dp0
rem Script 4 mode volume PARALEL — 9 browser headed serentak, tiap worker
rem 1 sesi volume (10-15 kunjungan, dwell berlapis, CTR 5-20%).
rem Pastikan: 4.refer.js.json + flow_script4.js.json sudah di folder
rem pusaka/, dan uiv_script4.py + links-script4.txt +
rem referrer-sources.json ada di folder ini; kredensial shopsocks sudah
rem diisi di runner_config.json (Settings layar awal).
rem RAM: 9 browser ~14GB, ideal 16GB+.
rem Berhenti: buat file run-script4-parallel-stop.txt di folder ini,
rem atau Ctrl+C.
where py >nul 2>nul
if not errorlevel 1 (
  py -3.12 --version >nul 2>nul
  if not errorlevel 1 (
    py -3.12 run_script4_parallel.py --workers 9 %*
    goto selesai
  )
)
python run_script4_parallel.py --workers 9 %*
:selesai
pause

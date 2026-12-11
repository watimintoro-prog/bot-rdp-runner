@echo off
chcp 65001 >nul
title BOT V3 - Paralel (10 browser)
cd /d %~dp0
rem BOT V3 paralel — 10 browser headed serentak (bawaan --workers 10).
rem Pastikan: script pusaka + master sudah di folder pusaka/, dan
rem kredensial shopsocks sudah diisi di runner_config.json (Settings
rem layar awal) atau environment. RAM: 10 browser ~15GB, ideal 16GB+.
rem Berhenti: buat file run-parallel-stop.txt di folder ini, atau Ctrl+C.
where py >nul 2>nul
if not errorlevel 1 (
  py -3.12 --version >nul 2>nul
  if not errorlevel 1 (
    py -3.12 run_parallel.py --workers 10 %*
    goto selesai
  )
)
python run_parallel.py --workers 10 %*
:selesai
pause

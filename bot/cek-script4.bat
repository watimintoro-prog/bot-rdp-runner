@echo off
chcp 65001 >nul
title BOT V3 - Cek Script 4 (Windows)
cd /d %~dp0
rem Diagnostik Script 4: cek paket, biner Camoufox, file data,
rem kredensial shopsocks, dan fetch proxy tes. Hasil lengkap
rem ditulis ke script4-cek-log.txt di folder ini.
rem Tambah argumen --tes untuk sekalian 1 kunjungan tes asli:
rem   cek-script4.bat --tes
where py >nul 2>nul
if not errorlevel 1 (
  py -3.12 --version >nul 2>nul
  if not errorlevel 1 (
    py -3.12 script4\cek_windows.py %*
    goto selesai
  )
)
python script4\cek_windows.py %*
:selesai
pause

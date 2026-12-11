@echo off
chcp 65001 >nul
title BOT - Layar Awal Profile Bot Runner
cd /d "%~dp0"
py -3.12 run.py
if errorlevel 1 (
  echo.
  echo Gagal membuka aplikasi. Pastikan Python 3.12 terpasang
  echo (python.org, centang "py launcher"), lalu jalankan
  echo MULAI.bat sekali untuk memasang dependensi.
  pause
)

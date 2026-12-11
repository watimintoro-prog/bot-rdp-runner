@echo off
chcp 65001 >nul
title BOT V3 - Layar Awal Profile Bot Runner
cd /d %~dp0
where py >nul 2>nul
if not errorlevel 1 (
  py -3.12 --version >nul 2>nul
  if not errorlevel 1 (
    py -3.12 run.py %*
    goto selesai
  )
)
python run.py %*
:selesai
pause

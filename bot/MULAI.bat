@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo  BOT LENGKAP — SETUP + TES SCRIPT 4
echo ============================================================
echo.
echo [1/4] Cek Python 3.12...
py -3.12 --version
if errorlevel 1 (
  echo.
  echo GAGAL: Python 3.12 tidak ditemukan.
  echo Install Python 3.12 dari python.org, centang "py launcher",
  echo lalu jalankan MULAI.bat ini lagi.
  pause
  exit /b 1
)
echo.
echo [2/4] Install paket (camoufox, httpx, quickjs)...
py -3.12 -m pip install "camoufox[geoip]" httpx quickjs tzdata
if errorlevel 1 (
  echo GAGAL install paket. Cek koneksi internet lalu coba lagi.
  pause
  exit /b 1
)
echo.
echo [3/4] Download browser Camoufox (sekali saja, agak lama)...
py -3.12 -m camoufox fetch
echo.
echo [4/4] Diagnostik + tes 1 kunjungan Script 4...
py -3.12 script4\cek_windows.py
echo.
echo ------------------------------------------------------------
echo Tes kunjungan Script 4 (1x, butuh kredensial terisi)...
echo ------------------------------------------------------------
py -3.12 script4\s4_direct.py --rotate
echo.
echo ============================================================
echo  SELESAI. Kalau di atas ada tulisan SESI OK, Script 4 jalan.
echo  Kalau gagal, kirim file script4-cek-log.txt + teks error
echo  terakhir di jendela ini.
echo ============================================================
pause

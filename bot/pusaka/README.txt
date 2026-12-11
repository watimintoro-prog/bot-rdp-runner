FOLDER PUSAKA — SLOT SCRIPT 1 (BOT V3)
========================================

Paket BOT V3 dikirim dengan folder ini KOSONG — sengaja. Ron yang
mengisi macro + data pusakanya sendiri ke sini. JANGAN meminta file
pusaka ke orang lain; file aslinya hanya ada di tangan Ron.

APA YANG DIMASUKKAN KE SINI (Script 1):
  - File macro Ui.Vision (.js.json) — contoh dari bot lama (v1):
      1.agre.js.json, 2.yt.js.json, 3.click.js.json
    Dijalankan BERURUTAN dari atas ke bawah, lalu diulang sebanyak
    "Putaran makro (loop)". File gabungan yang @include file lain
    di folder yang sama dilewati otomatis (bagian-bagiannya yang
    dimasukkan) supaya tidak jalan dua kali.
  - File data (.txt, satu entri per baris) yang dibaca macro persis
    menurut NAMA file — contoh dari bot lama:
      judul.txt, keyword.txt, linkplaylist.txt, videomusic.txt
    File .json adalah file macro, BUKAN file data — jangan taruh
    file data .json di sini.

DARI MANA:
  Folder pusaka Ron (bot v1 "Profile Bot") — salin file-file di atas
  dari sana ke folder ini.

CARA MEMASUKKAN:
  1. Salin file macro (.js.json) + file data (.txt) ke folder ini,
     atau tambahkan lewat tombol "Tambah File..." / "Tambah Folder..."
     di panel Makro Ui.Vision + tab File Data Makro di aplikasi.
  2. Selama slot ini kosong, tombol "Jalankan Bot" NONAKTIF dan
     aplikasi menolak run dengan pesan ini — itu normal, bukan error.

CATATAN:
  - Folder ini TIDAK berisi token/kredensial apa pun. API token
    shopsocks5 diisi Ron sendiri di kolom API aplikasi (dan hanya
    disimpan bila "Ingat token" dicentang).
  - Script 2 adalah script LAIN yang beda total — lihat
    pusaka2/README.txt. Jangan campur file Script 1 dan Script 2.

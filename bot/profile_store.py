"""Penyimpanan profile browser per lokasi koneksi.

Gagasan user: profile yang sudah disimpan dipakai lagi bila ada
koneksi baru yang lokasinya sama, supaya cookie & riwayat profile
itu menyambung (tidak mulai dari nol setiap sesi).

Di folder penyimpanan yang dipilih user dibuat:
  profiles_index.json   indeks: kunci lokasi -> metadata profile
  <kunci lokasi>/       folder data profile Camoufox (user_data_dir)

Kunci lokasi mode API = "<country_code>_<states>_<zipcode>" dari
respons shopsocks5 (build .22, perintah pengguna: profile disimpan
sampai tingkat ZIPCODE — dua koneksi satu provinsi tapi beda zipcode
adalah profile BERBEDA). Cadangan bila zipcode kosong: level
provinsi "<country_code>_<states>", lalu country_code + city, lalu
country_code saja. Mode proxy tetap tidak punya metadata lokasi,
jadi kuncinya "FIXED_<ip exit>".
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

import atomic_json

INDEX_NAME = "profiles_index.json"

# Kunci thread untuk semua operasi indeks (antar-thread). Kunci file
# antar-proses ditangani atomic_json.locked_json_update (B1).
_INDEX_THREAD_LOCK = threading.RLock()


def sanitize_key(raw: str) -> str:
    """Kunci lokasi -> nama folder yang aman di semua OS."""
    key = re.sub(r"[^A-Za-z0-9]+", "_", str(raw or "").strip())
    return key.strip("_") or "UNKNOWN"


def _compact_zip(zipcode: str = "") -> str:
    """Zipcode -> bentuk ringkas untuk kunci: huruf+angka saja,
    huruf besar ("M4B 1B3" -> "M4B1B3", "10001" -> "10001")."""
    return re.sub(r"[^A-Za-z0-9]+", "", str(zipcode or "")).upper()


def location_key(country_code: str = "", states: str = "",
                 city: str = "", zipcode: str = "") -> str:
    parts = [p for p in (country_code, states or city) if p]
    zc = _compact_zip(zipcode)
    if zc:
        parts.append(zc)
    return sanitize_key("_".join(parts) if parts else "UNKNOWN")


def fixed_key(exit_ip: str) -> str:
    return sanitize_key(f"FIXED_{exit_ip}")


def _index_path(profiles_dir: Path) -> Path:
    return Path(profiles_dir) / INDEX_NAME


def load_index(profiles_dir: Path) -> dict:
    try:
        data = json.loads(_index_path(profiles_dir).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_index(profiles_dir: Path, index: dict) -> None:
    """Tulis indeks secara ATOMIK di bawah kunci thread + kunci file
    (B1). Pemanggil yang sudah memegang kunci (mis. dari dalam
    locked_json_update) tetap aman: kunci bersifat re-entrant."""
    p = _index_path(profiles_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    with _INDEX_THREAD_LOCK:
        atomic_json.locked_json_update(
            p, {}, lambda _old: index)


def _update_index(profiles_dir, fn):
    """Jalankan fn(indeks) di bawah kunci thread + kunci file, dengan
    indeks yang BARU DIBACA dari disk di dalam kunci (baca-ulang —
    last-writer-wins dilarang, B1). Mengembalikan hasil fn."""
    return atomic_json.locked_json_update(
        _index_path(profiles_dir), {}, fn)


def find_or_register(profiles_dir: Path, key: str, meta: dict) -> tuple[Path, bool]:
    """Cari profile untuk kunci lokasi; buat + daftarkan bila belum ada.

    Mengembalikan (folder_profile, dipakai_lagi?). dipakai_lagi=True
    berarti profile lama untuk lokasi ini ditemukan dan harus dipakai
    lagi. Metadata terakhir (IP exit, kota, waktu pakai, jumlah pakai)
    selalu diperbarui.
    """
    profiles_dir = Path(profiles_dir)
    profiles_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now().isoformat(timespec="seconds")
    hasil: dict = {}

    def _upd(index: dict) -> dict:
        # Indeks di sini BARU DIBACA dari disk di dalam kunci (B1):
        # thread/proses lain yang menulis lebih dulu sudah terlihat.
        entry = index.get(key)
        if entry and (profiles_dir / entry.get("folder", key)).exists():
            entry.update({k: v for k, v in meta.items() if v})
            entry["last_used_at"] = now
            entry["uses"] = int(entry.get("uses", 0)) + 1
            hasil["folder"] = profiles_dir / entry["folder"]
            hasil["reused"] = True
            return index
        folder = profiles_dir / key
        folder.mkdir(parents=True, exist_ok=True)
        index[key] = {
            "folder": key,
            **{k: v for k, v in meta.items() if v},
            "created_at": now,
            "last_used_at": now,
            "uses": 1,
        }
        hasil["folder"] = folder
        hasil["reused"] = False
        return index

    _update_index(profiles_dir, _upd)
    return hasil["folder"], hasil["reused"]


def lookup(profiles_dir: Path, key: str):
    """Cari profile tersimpan TANPA mengubah apa pun (read-only).

    Mengembalikan (folder, entri_indeks) atau None. Dipakai pemanggil
    untuk memutuskan pakai-ulang + membaca persona terkunci profile.
    """
    profiles_dir = Path(profiles_dir)
    index = load_index(profiles_dir)
    entry = index.get(key)
    if entry and (profiles_dir / entry.get("folder", key)).exists():
        return profiles_dir / entry["folder"], entry
    return None


# ---------------------------------------------------------------------------
# Kunci folder profile (build .25, adaptasi Master Prompt: lifecycle +
# crash recovery). Satu folder profile tidak boleh dibuka dua proses
# sekaligus. Kunci = file ".botlock" DI DALAM folder profile berisi
# {pid, sejak}. Kunci milik PID yang sudah mati adalah SISA CRASH:
# boleh dibersihkan (recovery), bukan dianggap masih terkunci.
# ---------------------------------------------------------------------------
import os
import sys

LOCK_NAME = ".botlock"


def _pid_alive(pid: int) -> bool:
    """True bila proses `pid` masih hidup di mesin ini."""
    try:
        pid = int(pid)
    except Exception:
        return False
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return False
            try:
                code = ctypes.c_ulong(0)
                if not kernel32.GetExitCodeProcess(
                        handle, ctypes.byref(code)):
                    return False
                return code.value == 259  # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    # POSIX: proses zombie (sudah mati, belum dipanen induknya)
    # lolos os.kill(pid, 0) padahal tidak lagi hidup — cek status.
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        if stat.rsplit(")", 1)[-1].split()[0] == "Z":
            return False
    except Exception:
        pass
    return True


def _read_lock(folder) -> dict | None:
    try:
        data = json.loads((Path(folder) / LOCK_NAME).read_text(
            encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def acquire_lock(folder) -> str:
    """Ambil kunci folder untuk proses ini.

    Hasil: "ok" (kunci didapat), "ok_basi" (kunci sisa crash dari PID
    mati dibersihkan lalu kunci didapat), "sibuk" (proses LAIN yang
    masih hidup memegang kunci — folder jangan dipakai).
    Tidak pernah melempar.
    """
    folder = Path(folder)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / LOCK_NAME
        for _ in range(2):
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                cur = _read_lock(folder)
                if cur and _pid_alive(cur.get("pid", 0)):
                    if int(cur.get("pid", 0)) == os.getpid():
                        return "ok"
                    return "sibuk"
                # Kunci basi (PID mati / file rusak): bersihkan, ulangi.
                try:
                    path.unlink()
                except Exception:
                    return "sibuk"
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(json.dumps(
                    {"pid": os.getpid(),
                     "sejak": datetime.now().isoformat(timespec="seconds")}))
            return "ok_basi" if _ == 1 else "ok"
        return "sibuk"
    except Exception:
        return "sibuk"


def release_lock(folder) -> None:
    """Lepas kunci folder — hanya bila kunci itu milik proses ini."""
    try:
        cur = _read_lock(folder)
        if cur and int(cur.get("pid", 0)) == os.getpid():
            (Path(folder) / LOCK_NAME).unlink()
    except Exception:
        pass


def locked_by_other(folder) -> bool:
    """True bila folder dikunci proses LAIN yang masih hidup."""
    cur = _read_lock(folder)
    if not cur:
        return False
    pid = int(cur.get("pid", 0) or 0)
    return pid != os.getpid() and _pid_alive(pid)


def sweep_stale_locks(profiles_dir) -> list[str]:
    """Rekonsiliasi saat aplikasi mulai: hapus kunci basi (PID mati)
    di semua subfolder profile. Mengembalikan nama folder yang
    dibersihkan. Kunci hidup (PID masih jalan) tidak disentuh."""
    dibersihkan: list[str] = []
    try:
        base = Path(profiles_dir)
        if not base.exists():
            return dibersihkan
        for sub in sorted(base.iterdir()):
            if not sub.is_dir():
                continue
            lock = sub / LOCK_NAME
            if not lock.exists():
                continue
            cur = _read_lock(sub)
            if cur and _pid_alive(cur.get("pid", 0)):
                continue
            try:
                lock.unlink()
                dibersihkan.append(sub.name)
            except Exception:
                pass
    except Exception:
        pass
    return dibersihkan


# ---------------------------------------------------------------------------
# Kelola profile (build .27): daftar + ukuran + hapus aman untuk tab
# "Kelola Profile". Hapus menolak folder yang kuncinya dipegang proses
# yang MASIH HIDUP (proses mana pun, termasuk proses ini) — sisa kunci
# dari PID mati tidak menghalangi.
# ---------------------------------------------------------------------------
import shutil


def ukuran_folder(folder) -> int:
    """Total byte isi folder (rekursif). Tidak pernah melempar."""
    total = 0
    try:
        for root, _dirs, files in os.walk(folder):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
    except Exception:
        pass
    return total


def daftar_profile(profiles_dir) -> list[dict]:
    """Semua profile di folder simpan: entri indeks (terdaftar) +
    folder yatim yang tidak dikenal indeks (varian lama, sisa
    -perbaikan, dsb). Tiap baris: kunci, folder, terdaftar, uses,
    last_used_at, created_at, fingerprint (ada fingerprint.json),
    ada, ukuran (byte)."""
    profiles_dir = Path(profiles_dir)
    rows: list[dict] = []
    index = load_index(profiles_dir)
    dikenal: set[str] = set()
    for key, entry in sorted(index.items()):
        nama = str(entry.get("folder") or key)
        folder = profiles_dir / nama
        dikenal.add(nama)
        rows.append({
            "kunci": key, "folder": folder, "terdaftar": True,
            "uses": int(entry.get("uses", 0) or 0),
            "last_used_at": str(entry.get("last_used_at", "") or ""),
            "created_at": str(entry.get("created_at", "") or ""),
            "fingerprint": (folder / "fingerprint.json").exists(),
            "alias": str(entry.get("alias", "") or ""),
            "pixelscan_terakhir": str(
                entry.get("pixelscan_terakhir", "") or ""),
            "pixelscan_waktu": str(
                entry.get("pixelscan_waktu", "") or ""),
            "ada": folder.exists(),
            "ukuran": ukuran_folder(folder) if folder.exists() else 0,
        })
    if profiles_dir.exists():
        for child in sorted(profiles_dir.iterdir()):
            if child.is_dir() and child.name not in dikenal:
                rows.append({
                    "kunci": "", "folder": child, "terdaftar": False,
                    "uses": 0, "last_used_at": "", "created_at": "",
                    "fingerprint": (child / "fingerprint.json").exists(),
                    "alias": "",
                    "ada": True, "ukuran": ukuran_folder(child),
                })
    return rows


def hapus_profile(profiles_dir, folder, kunci: str = "") -> str:
    """Hapus folder profile (+ entri indeksnya bila kunci diberikan).

    Hasil: "ok" | "terkunci" (kunci dipegang PID yang masih hidup)
    | "gagal". Tidak pernah melempar."""
    folder = Path(folder)
    try:
        info = _read_lock(folder)
        if info and _pid_alive(int(info.get("pid", 0))):
            return "terkunci"
        if folder.exists():
            shutil.rmtree(folder)
        if kunci:
            def _del(index: dict) -> dict:
                index.pop(kunci, None)
                return index

            _update_index(profiles_dir, _del)
        return "ok"
    except Exception:
        return "gagal"


def catat_verdict(profiles_dir, folder, verdict: str) -> bool:
    """Catat verdict gerbang Pixelscan terakhir (build .29) pada
    entri indeks pemilik folder ini — varian "<key>_<n>" dipetakan
    ke entri dasarnya. verdict hanya "hijau"/"merah". Mengembalikan
    True bila tercatat. Tidak pernah melempar."""
    try:
        if verdict not in ("hijau", "merah") or not profiles_dir:
            return False
        profiles_dir = Path(profiles_dir)
        nama = Path(folder).name
        kandidat = [nama]
        dasar = re.sub(r"_\d+$", "", nama)
        if dasar != nama:
            kandidat.append(dasar)
        ketemu = {"ok": False}

        def _upd(index: dict) -> dict:
            for key, entry in index.items():
                if entry.get("folder") in kandidat or key in kandidat:
                    entry["pixelscan_terakhir"] = verdict
                    entry["pixelscan_waktu"] = datetime.now().isoformat(
                        timespec="seconds")
                    ketemu["ok"] = True
                    break
            return index

        _update_index(profiles_dir, _upd)
        return ketemu["ok"]
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Nama samaran + pulihkan ringan (build .34, keputusan pengguna
# 2026-10-31): profile diberi NAMA SAMARAN sebagai tanda khusus;
# hanya profile bernama samaran yang dipulihkan. Pulihkan RINGAN
# (pilihan pengguna): verdict Pixelscan terakhir + kunci
# fingerprint + kunci basi dibersihkan; cookie & data browser
# TIDAK diubah — profile langsung bisa dipakai lagi.
# ---------------------------------------------------------------------------

def _cari_kunci_indeks(index: dict, folder, kunci: str = ""):
    """Kunci indeks pemilik folder ini (pola catat_verdict: nama
    folder, nama dasar tanpa akhiran _<angka>, atau kunci yang
    diberikan). None bila tidak ditemukan."""
    nama = Path(folder).name
    kandidat = [nama]
    dasar = re.sub(r"_\d+$", "", nama)
    if dasar != nama:
        kandidat.append(dasar)
    if kunci:
        kandidat.append(kunci)
    for key, entry in index.items():
        if entry.get("folder") in kandidat or key in kandidat:
            return key
    return None


def set_alias(profiles_dir, folder, kunci: str = "",
              alias: str = "") -> str:
    """Beri/hapus nama samaran profile. Hasil "ok" | "gagal".

    Profile terdaftar: alias disimpan di entri indeksnya.
    Folder YATIM (tidak dikenal indeks): memberi alias
    MENDAFTARKANNYA ke indeks (kunci = nama folder yang
    disanitasi) — profile lama yang ada hidup lagi dan bisa
    dipakai bot. Menghapus alias yatim tidak mengubah apa pun.
    Alias kosong = hapus tanda. Tidak pernah melempar."""
    try:
        profiles_dir = Path(profiles_dir)
        folder = Path(folder)
        alias = " ".join(str(alias or "").split())[:48]
        key = None

        def _upd(index: dict) -> dict:
            nonlocal key
            key = _cari_kunci_indeks(index, folder, kunci)
            if key is not None:
                if alias:
                    index[key]["alias"] = alias
                else:
                    index[key].pop("alias", None)
                return index
            if not alias:
                return index
            if not folder.exists():
                return index
            k = sanitize_key(folder.name)
            dasar, n = k, 2
            while k in index and index[k].get("folder") != folder.name:
                k = f"{dasar}_{n}"
                n += 1
            index[k] = {
                "folder": folder.name,
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "last_used_at": "",
                "uses": 0,
                "alias": alias,
            }
            key = k
            return index

        _update_index(profiles_dir, _upd)
        if key is None and alias and not folder.exists():
            return "gagal"
        return "ok"
    except Exception:
        return "gagal"


def pulihkan_ringan(profiles_dir, folder, kunci: str = "") -> dict:
    """Pulihkan RINGAN satu profile (build .34): bersihkan
    verdict Pixelscan terakhir, kunci fingerprint
    (fingerprint.json — pemakaian berikutnya menggulung
    fingerprint baru), dan kunci folder basi. Cookie & data
    browser TIDAK disentuh. Folder yang kuncinya dipegang
    proses HIDUP ditolak ("terkunci") — profile yang sedang
    berjalan tidak boleh dipulihkan. Tidak pernah melempar.

    Hasil: {"hasil": "ok"|"terkunci"|"gagal", "fp_dihapus",
    "kunci_basi_dibersihkan", "verdict_dibersihkan"}."""
    hasil = {"hasil": "gagal", "fp_dihapus": False,
             "kunci_basi_dibersihkan": False,
             "verdict_dibersihkan": False}
    try:
        profiles_dir = Path(profiles_dir)
        folder = Path(folder)
        if not folder.exists():
            return hasil
        info = _read_lock(folder)
        if info and _pid_alive(int(info.get("pid", 0))):
            hasil["hasil"] = "terkunci"
            return hasil
        lock_path = folder / LOCK_NAME
        if lock_path.exists():
            try:
                lock_path.unlink()
                hasil["kunci_basi_dibersihkan"] = True
            except Exception:
                pass
        fp = folder / "fingerprint.json"
        if fp.exists():
            try:
                fp.unlink()
                hasil["fp_dihapus"] = True
            except Exception:
                pass
        dibersihkan = {"ok": False}

        def _upd(index: dict) -> dict:
            key = _cari_kunci_indeks(index, folder, kunci)
            if key is not None:
                entri = index[key]
                for field in ("pixelscan_terakhir", "pixelscan_waktu"):
                    if entri.pop(field, None) is not None:
                        dibersihkan["ok"] = True
            return index

        _update_index(profiles_dir, _upd)
        hasil["verdict_dibersihkan"] = dibersihkan["ok"]
        hasil["hasil"] = "ok"
        return hasil
    except Exception:
        return hasil


def daftar_beralias(profiles_dir) -> list[dict]:
    """Baris daftar_profile yang punya nama samaran (bertanda
    khusus) — sasaran tombol Pulihkan (build .34)."""
    return [r for r in daftar_profile(profiles_dir)
            if str(r.get("alias") or "").strip()]

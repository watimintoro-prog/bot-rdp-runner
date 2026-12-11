"""atomic_json.py — tulis JSON/teks atomik + kunci file antar-proses.

Dipakai semua modul V3 yang melakukan baca-ubah-tulis file JSON state
(profiles_index.json, flagged_ips.json, anticaptcha_state.json, ...).
Perbaikan bug B1 (OLDBOT-STUDY.md §10): tanpa kunci + tulis langsung,
6 worker paralel menimpa indeks satu sama lain (last-writer-wins —
indeks akhir 5/180, 44/180, 2/180, 1/180 entri pada reproduksi).

Murni stdlib — tidak ada dependensi tambahan untuk .exe Windows.
Kunci file: Windows pakai msvcrt.locking, POSIX pakai fcntl.flock.
Kunci bersifat re-entrant per thread: bila thread yang sama sudah
memegang kunci untuk path yang sama, pemanggilan bersarang menjadi
no-op (menghindari deadlock saat save_index() dipanggil dari dalam
locked_json_update()).
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

__all__ = [
    "atomic_write_json",
    "atomic_write_text",
    "file_lock",
    "locked_json_update",
]

# Kunci thread per path (serialisasi antar-thread dalam proses ini).
# file_lock() di bawah menangani serialisasi antar-proses.
_THREAD_LOCKS: dict[str, threading.RLock] = {}
_THREAD_LOCKS_GUARD = threading.Lock()

# Kunci file yang sedang dipegang thread ini (untuk re-entrancy):
# {id thread: {path kunci: kedalaman}}
_HELD = threading.local()


def _thread_lock_for(key: str) -> threading.RLock:
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _THREAD_LOCKS[key] = lock
        return lock


def _lockfile_path(path) -> Path:
    """File kunci untuk `path` (file terpisah supaya JSON-nya tetap
    bersih — mengunci file JSON itu sendiri akan gagal bila file
    belum ada, dan mengunci lalu menimpanya via os.replace akan
    memutus kunci)."""
    return Path(str(path) + ".lock")


def _held_set() -> set:
    held = getattr(_HELD, "paths", None)
    if held is None:
        held = set()
        _HELD.paths = held
    return held


@contextlib.contextmanager
def file_lock(path, timeout: float = 30.0, poll: float = 0.05):
    """Context manager kunci file antar-proses (eksklusif).

    Windows: msvcrt.locking (LK_NBLCK, 1 byte). POSIX: fcntl.flock
    non-blocking dengan retry sampai `timeout` detik; bila gagal
    setelah timeout, raise TimeoutError yang jelas.
    Re-entrant per thread: pemanggilan bersarang untuk path yang
    sama oleh thread yang sama tidak mengunci ulang.
    """
    lock_path = _lockfile_path(path)
    key = os.path.abspath(str(lock_path))
    held = _held_set()
    if key in held:
        yield
        return
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o644)
    locked = False
    deadline = time.monotonic() + max(0.0, timeout)
    try:
        if sys.platform == "win32":
            import msvcrt

            while True:
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    locked = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            f"kunci file tidak didapat dalam {timeout:g} dtk: "
                            f"{lock_path} (proses lain sedang menulis "
                            f"{path})"
                        ) from None
                    time.sleep(poll)
        else:
            import fcntl

            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    locked = True
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            f"kunci file tidak didapat dalam {timeout:g} dtk: "
                            f"{lock_path} (proses lain sedang menulis "
                            f"{path})"
                        ) from None
                    time.sleep(poll)
        held.add(key)
        try:
            yield
        finally:
            held.discard(key)
    finally:
        if locked:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except Exception:
                pass
        os.close(fd)


def atomic_write_text(path, text: str) -> None:
    """Tulis teks atomik: tulis ke file .tmp di folder yang sama
    (fsync), lalu os.replace ke tujuan. Pembaca lain tidak pernah
    melihat file setengah tertulis, dan crash di tengah tulis
    meninggalkan file lama yang utuh."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, p)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_json(path, data) -> None:
    """Tulis JSON atomik (indent 2, UTF-8)."""
    atomic_write_text(
        path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def locked_json_update(path, default, fn, timeout: float = 30.0):
    """Baca-ubah-tulis JSON di bawah kunci thread + kunci file.

    - `default`: nilai bila file tidak ada / isinya rusak / bukan
      JSON yang diharapkan (deep-copy via json round-trip supaya
      pemanggil tidak memutasi objek default bersama).
    - `fn(data) -> data_baru`: dipanggil di dalam kunci dengan data
      yang BARU DIBACA dari disk (baca-ulang di dalam kunci —
      last-writer-wins dilarang). Hasilnya ditulis atomik.
    - Mengembalikan data baru yang ditulis.
    """
    p = Path(path)
    key = os.path.abspath(str(p))
    with _thread_lock_for(key):
        with file_lock(p, timeout=timeout):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                data = None
            if data is None:
                data = json.loads(json.dumps(default))
            new_data = fn(data)
            atomic_write_json(p, new_data)
            return new_data

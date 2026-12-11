"""Tes DPAPI token round-trip di Windows asli.

Fitur yang diuji: token shopsocks disimpan terenkripsi DPAPI lewat UI
(layar_awal.py) dan harus terbaca ulang sesudah UI ditutup/dibuka lagi.
Di Linux jalur ini tidak bisa dibuktikan; di runner windows-latest bisa.

Tes ini tidak memakai kredensial asli: token dummy saja.
Jalankan dari folder bot/:  python ../tests-windows/test_dpapi_windows.py
Keluar 0 = lolos, 1 = gagal (dengan pesan penyebab).
"""
import os
import sys

sys.path.insert(0, os.getcwd())


def main() -> int:
    if sys.platform != "win32":
        print("SKIP: bukan Windows")
        return 0

    try:
        import layar_awal
    except Exception as e:  # noqa: BLE001
        print(f"GAGAL: layar_awal tidak bisa diimpor: {e}")
        return 1

    enkripsi = getattr(layar_awal, "enkripsi_token", None)
    dekripsi = getattr(layar_awal, "dekripsi_token", None)
    if enkripsi is None or dekripsi is None:
        print("GAGAL: enkripsi_token/dekripsi_token tidak ditemukan di layar_awal.py")
        return 1

    token_dummy = "TOKEN-DUMMY-TES-WINDOWS-12345"
    try:
        b64 = enkripsi(token_dummy)
        if not b64:
            print("GAGAL: enkripsi_token mengembalikan kosong di Windows")
            return 1
        hasil_baca = dekripsi(b64)
    except Exception as e:  # noqa: BLE001
        print(f"GAGAL: round-trip DPAPI error: {e}")
        return 1

    if hasil_baca == token_dummy:
        print("LOLOS: token DPAPI tersimpan dan terbaca ulang dengan benar")
        return 0
    print(f"GAGAL: token terbaca tidak sama (dapat: {hasil_baca!r})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

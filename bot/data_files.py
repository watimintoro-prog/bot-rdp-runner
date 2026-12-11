"""data_files.py — membaca file data untuk makro Ui.Vision.

Makro membaca data lewat uiv.csv.list() / uiv.text.read(nama). Di
Ui.Vision asli, file data berupa teks/CSV. Di sini ditambah dukungan
Excel: file .xlsx dibaca sheet pertamanya dan diubah menjadi teks
satu baris per baris (sel-sel digabung spasi), sehingga makro yang
mengharapkan daftar per baris (keyword, link, judul) tetap bekerja.

Format yang didukung: .txt, .csv, .xlsx (butuh openpyxl).
.xls lama tidak didukung — simpan ulang sebagai .xlsx.
"""

from __future__ import annotations

from pathlib import Path

SUPPORTED_SUFFIXES = {".txt", ".csv", ".xlsx"}
FILE_DIALOG_TYPES = (
    ("File data (txt/csv/xlsx)", "*.txt *.csv *.xlsx"),
    ("Teks", "*.txt"),
    ("CSV", "*.csv"),
    ("Excel", "*.xlsx"),
    ("Semua file", "*.*"),
)


def is_supported(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_SUFFIXES


def read_data_text(path: str | Path) -> str:
    """Isi file data sebagai teks (satu entri per baris)."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in (".txt", ".csv"):
        return p.read_text(encoding="utf-8", errors="replace")
    if suffix == ".xlsx":
        return read_xlsx_text(p)
    if suffix == ".xls":
        raise ValueError(
            f"{p.name}: format .xls lama tidak didukung — "
            "simpan ulang sebagai .xlsx.")
    raise ValueError(f"{p.name}: format tidak didukung "
                     f"(pakai .txt, .csv, atau .xlsx).")


def read_xlsx_text(path: Path) -> str:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError(
            "Membaca .xlsx butuh paket openpyxl: "
            "pip install openpyxl") from exc
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb[wb.sheetnames[0]]
        lines: list[str] = []
        for row in ws.iter_rows(values_only=True):
            cells = [str(c).strip() for c in row
                     if c is not None and str(c).strip()]
            if cells:
                lines.append(" ".join(cells))
        return "\n".join(lines)
    finally:
        wb.close()


def count_entries(path: str | Path) -> int:
    """Jumlah baris tidak kosong dalam file data."""
    text = read_data_text(path)
    return sum(1 for line in text.splitlines() if line.strip())

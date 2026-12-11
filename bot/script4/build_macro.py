"""Bangun runs/pusaka-2026-11-25-1/4.refer.js.json dari
script4/4.refer.src.js.

Menyuntikkan humanMouseMove v2 (byte-identik dengan template runner
uiv_runner._mouse_v2_new, KECUALI baris komentar penanda yang diganti)
— penanda 'gerak kursor v13-fix2b' TIDAK BOLEH muncul di teks macro:
apply_mouse_human_v2 di uiv_runner.py early-return untuk SELURUH
naskah gabungan bila penanda itu ada di mana saja, sehingga transform
§19.2 buat 2.yt/3.click akan mati (regresi). Komentar diganti menjadi
'Kursor manusiawi standar v13-fix2b ...' (tidak mengandung frasa
penanda). Logika gerak (2-3 segmen, waypoint, Bezier, overshoot 15%,
jeda ragu 25%, tremor ±1-3px, lacak __V3_MOUSE_X/Y) tetap identik —
test_script4.py memverifikasi kesamaan ini terhadap template runner.

Jalankan ulang bila _mouse_v2_new di uiv_runner.py berubah:
    ~/workspace/camoufox/.venv/bin/python script4/build_macro.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uiv_runner  # noqa: E402

SRC = Path(__file__).resolve().parent / "4.refer.src.js"
OUT = (Path(__file__).resolve().parent.parent / "runs"
       / "pusaka-2026-11-25-1" / "4.refer.js.json")
PLACEHOLDER = "/*__V3_MOUSE_V2__*/"
SAFE_COMMENT = ("  // Kursor manusiawi standar v13-fix2b (Script 4, sudah "
                "v2 sejak awal) — 2-3\n")


def build_mouse_v2() -> str:
    """Teks humanMouseMove v2 dari template runner, komentar penanda
    diganti dengan komentar aman (tanpa frasa penanda)."""
    mouse = uiv_runner._mouse_v2_new("fromX", "fromY", "toX", "toY")
    lines = mouse.splitlines(keepends=True)
    for i, ln in enumerate(lines):
        if "gerak kursor v13-fix2b" in ln:
            lines[i] = SAFE_COMMENT
            break
    else:
        raise AssertionError("template mouse berubah — baris komentar "
                             "penanda tidak ditemukan")
    mouse = "".join(lines)
    assert "gerak kursor v13-fix2b" not in mouse
    return mouse


def main() -> None:
    src = SRC.read_text(encoding="utf-8")
    assert src.count(PLACEHOLDER) == 1, "placeholder mouse harus 1x"
    script = src.replace(PLACEHOLDER, build_mouse_v2(), 1)
    for marker in uiv_runner_MUST_NOT_CONTAIN(script):
        raise AssertionError(f"teks macro mengandung penanda: {marker}")
    payload = {"Name": "4.refer", "Commands": [], "Script": script}
    OUT.write_text(json.dumps(payload, ensure_ascii=False),
                   encoding="utf-8")
    print(f"ditulis {OUT} ({len(script)} karakter JS)")


def uiv_runner_MUST_NOT_CONTAIN(script: str):
    """Penanda transform lain yang tidak boleh ada di teks macro."""
    import uiv_script4
    return [m for m in uiv_script4.FORBIDDEN_MARKERS if m in script]


if __name__ == "__main__":
    main()

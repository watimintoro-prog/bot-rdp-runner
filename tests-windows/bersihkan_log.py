"""Bersihkan log run CI dari kredensial sebelum diunggah sebagai artefak."""
import os
import pathlib
import re

rahasia = [os.environ.get("SHOPSOCKS_API_TOKEN", ""),
           os.environ.get("PROXY_URL", "")]
for nama in ("ci-run-log.txt", "ci-run-stdout.txt"):
    p = pathlib.Path(nama)
    if not p.exists():
        continue
    teks = p.read_text(encoding="utf-8", errors="ignore")
    for r in rahasia:
        if r:
            teks = teks.replace(r, "***")
    teks = re.sub(r"socks5://[^@\s]+@", "socks5://***@", teks)
    p.write_text(teks, encoding="utf-8")
print("log dibersihkan")

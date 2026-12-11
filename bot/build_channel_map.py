"""Bangun peta channel untuk videomusic.txt via oEmbed YouTube (publik, tanpa auth).

Usage: python build_channel_map.py
Output: videomusic_channels.json di folder yang sama
  { "<video_id_11>": {"channel": "<nama channel>", "author_url": "<url channel>"} }
URL yang gagal di-resolve tidak masuk peta — transform runtime
memperlakukan URL tak dikenal sebagai channel-nya sendiri (singleton).
Jalankan ulang script ini bila videomusic.txt berubah.
"""
import json
import sys
import time
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
URLS_FILE = HERE / "runs" / "pusaka-2026-11-25-1" / "videomusic.txt"
OUT_FILE = HERE / "videomusic_channels.json"


def extract_id(url: str):
    import re
    m = re.search(
        r"(?:youtu\.be/|v/|u/\w/|embed/|watch\?v=|watch\?.+&v=)([^#&?]{11})",
        url, re.I)
    return m.group(1) if m else None


def main():
    urls = [l.strip() for l in URLS_FILE.read_text(
        encoding="utf-8").splitlines() if l.strip()]
    print(f"{len(urls)} URL dibaca dari videomusic.txt")
    mapping = {}
    failed = []
    with httpx.Client(timeout=15.0, follow_redirects=True,
                      trust_env=False) as client:
        for i, url in enumerate(urls, 1):
            vid = extract_id(url)
            if not vid:
                failed.append((url, "no-video-id"))
                continue
            ok = False
            for _attempt in range(2):
                try:
                    r = client.get(
                        "https://www.youtube.com/oembed",
                        params={"url": url, "format": "json"})
                    if r.status_code == 200:
                        data = r.json()
                        mapping[vid] = {
                            "channel": data.get("author_name", ""),
                            "author_url": data.get("author_url", ""),
                        }
                        ok = True
                        break
                except Exception as exc:  # noqa: BLE001 - retry sekali
                    last = str(exc)
                    time.sleep(1.0)
            if not ok:
                failed.append((url, "oembed-gagal"))
            if i % 25 == 0:
                print(f"  {i}/{len(urls)} ... {len(mapping)} terpetakan, "
                      f"{len(failed)} gagal")
            time.sleep(0.15)
    OUT_FILE.write_text(
        json.dumps(mapping, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"SELESAI: {len(mapping)} terpetakan, {len(failed)} gagal "
          f"-> {OUT_FILE}")
    for url, why in failed:
        print(f"  GAGAL [{why}]: {url}")


if __name__ == "__main__":
    sys.exit(main())

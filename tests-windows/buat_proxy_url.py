"""Bangun URL proxy socks5 dari shopsocks_raw.json (hasil fetch_proxy.py).

Menulis proxy-url.txt di folder kerja dan mencetak exit IP saja
(tanpa kredensial proxy).
"""
import json
import pathlib

raw = json.loads(pathlib.Path("shopsocks_raw.json").read_text())
it = raw["response"][0]
sock = str(it.get("sock_ip") or "")
host, _, port = sock.partition(":")
port = port or "1080"
user = it.get("user_name") or ""
pw = it.get("password") or ""
url = f"socks5://{user}:{pw}@{host}:{port}" if user else f"socks5://{host}:{port}"
pathlib.Path("proxy-url.txt").write_text(url)
print("exit IP:", it.get("ip_real"), it.get("city"), it.get("country"))

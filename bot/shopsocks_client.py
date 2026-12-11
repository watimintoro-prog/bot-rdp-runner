"""Client untuk API shopsocks5.

Endpoint yang diberikan user:
    POST https://shopsocks5.com/socks/all_plan
    form: user_name, api_token, country, sock_type, level, qty

Bentuk respons endpoint ini SUDAH terkonfirmasi dari respons asli
(2026-10-23): {"success": bool, "response": [ {item}, ... ]} dengan item
berisi field: id, sock_ip ("host:port" gabungan), user_name, password,
proxy_type, ip_real, isp_name, zipcode, city, states, sock_score,
sock_level, sock_type, country, country_code, times. Parser menangani
bentuk ini secara eksplisit (sock_ip digabung dengan user_name/password
se-dict) dan tetap fleksibel untuk bentuk lain.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import httpx

API_URL = "https://shopsocks5.com/socks/all_plan"

# Batas pemakaian proxy — aturan Ron 6 Des 01:46 WIB ("Jangan gunain
# lebih dari 50 proxy ya"), dinaikkan 6 Des 15:15 ("masalah kuota.
# Lu gpp sampe 150"), lalu dinaikkan lagi 10 Des 23:06 WIB (Ron
# menyetujui "cap proxy 230" untuk tes bertahap PC target ≥$5/hari):
# maks 230 proxy/hari (buffer 20 dari jatah shopsocks 250/hari).
# Dihitung per hari kalender
# (waktu lokal VM) dari proxy yang BERHASIL diambil API; qty fetch
# di-clamp ke sisa kuota (batch tidak bisa overshoot — bukti 6 Des:
# 48+6=54 saat batas 50); begitu batas tercapai fetch_proxies menolak
# TANPA memanggil API. File counter: runs/shopsocks-fetch-count.json
# {"date": "YYYY-MM-DD", "count": N}.
MAX_FETCH_PER_DAY = 230
_COUNT_FILE = Path(__file__).resolve().parent / "runs" / "shopsocks-fetch-count.json"


def _baca_counter() -> dict:
    try:
        data = json.loads(_COUNT_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("date") == datetime.now().date().isoformat():
            return {"date": data["date"], "count": int(data.get("count") or 0)}
    except Exception:
        pass
    return {"date": datetime.now().date().isoformat(), "count": 0}


def _simpan_counter(count: int) -> None:
    try:
        _COUNT_FILE.parent.mkdir(parents=True, exist_ok=True)
        _COUNT_FILE.write_text(
            json.dumps({"date": datetime.now().date().isoformat(),
                        "count": count}, indent=1), encoding="utf-8")
    except Exception:
        pass


def hitung_fetch_hari_ini() -> int:
    """Berapa proxy sudah diambil hari ini (untuk laporan/status)."""
    return _baca_counter()["count"]


@dataclass
class ProxyInfo:
    host: str
    port: int
    username: str = ""
    password: str = ""

    def url(self, scheme: str = "socks5") -> str:
        auth = ""
        if self.username:
            auth = quote(self.username, safe="")
            if self.password:
                auth += ":" + quote(self.password, safe="")
            auth += "@"
        return f"{scheme}://{auth}{self.host}:{self.port}"


def describe_shape(obj, depth: int = 0, max_depth: int = 4):
    """Struktur JSON tanpa nilai — aman untuk dicatat/dibagikan."""
    if depth > max_depth:
        return "..."
    if isinstance(obj, dict):
        return {k: describe_shape(v, depth + 1, max_depth) for k, v in obj.items()}
    if isinstance(obj, list):
        return [describe_shape(obj[0], depth + 1, max_depth)] if obj else []
    return type(obj).__name__


_HOST_KEYS = ("host", "ip", "address", "server", "proxy")
_PORT_KEYS = ("port",)
_USER_KEYS = ("user", "username", "user_name", "login")
_PASS_KEYS = ("pass", "password", "passwd")


def _pick(d: dict, keys) -> str | None:
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return str(d[k])
    return None


# ---- Validasi host/port (B6) ----
# Parser fleksibel v1 mengarang proxy dari string apa pun yang
# mengandung ":" + angka — mis. "2026-10-23 18:24:10" jadi
# host='2026-10-23 18', port=24. Semua cabang _find_proxies kini
# menolak host yang bukan hostname/IPv4 sah (tanpa spasi, tanpa
# pola tanggal) dan port di luar 1-65535.
_IPV4_RE = re.compile(r"^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$")
_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")


def _valid_host(host) -> bool:
    """True bila host adalah IPv4 sah atau hostname sah (tanpa spasi,
    tanpa pola tanggal seperti '2026-10-23 18').

    Tahap 3: tolak host yang SELURUHNYA angka tanpa titik (mis. '12'
    dari string waktu '12:30:45' atau '18' dari '18:24') — hostname
    numerik murni bukan host proxy yang sah; IPv4 tetap lolos lewat
    cabang _IPV4_RE di atas (mengandung titik)."""
    if not isinstance(host, str) or not host or " " in host:
        return False
    m = _IPV4_RE.match(host)
    if m:
        return all(0 <= int(g) <= 255 for g in m.groups())
    if host.isdigit():
        return False
    return bool(_HOSTNAME_RE.match(host))


def _valid_port(port) -> int | None:
    """Port -> int 1-65535, atau None bila tidak sah."""
    try:
        p = int(str(port).strip())
    except (TypeError, ValueError):
        return None
    return p if 1 <= p <= 65535 else None


def _find_proxies(obj) -> list[ProxyInfo]:
    found: list[ProxyInfo] = []

    def walk(node):
        if isinstance(node, dict):
            # Bentuk shopsocks5 all_plan (terkonfirmasi): "sock_ip" adalah
            # string gabungan "host:port", sedangkan kredensialnya ada di
            # field sibling "user_name"/"password". Ketiganya WAJIB digabung
            # di sini — tanpa ini proxy keluar tanpa autentikasi.
            combined = _pick(node, ("sock_ip", "socks_ip", "proxy_ip"))
            if combined and ":" in combined:
                h, _, p = combined.rpartition(":")
                port = _valid_port(p)
                if h and port is not None and _valid_host(h):
                    found.append(
                        ProxyInfo(
                            host=h,
                            port=port,
                            username=_pick(node, _USER_KEYS) or "",
                            password=_pick(node, _PASS_KEYS) or "",
                        )
                    )
                    return
            host = _pick(node, _HOST_KEYS)
            port = _pick(node, _PORT_KEYS)
            port_ok = _valid_port(port) if port is not None else None
            if host and port_ok is not None and _valid_host(host):
                found.append(
                    ProxyInfo(
                        host=host,
                        port=port_ok,
                        username=_pick(node, _USER_KEYS) or "",
                        password=_pick(node, _PASS_KEYS) or "",
                    )
                )
                return
            # Bentuk string gabungan "host:port:user:pass"
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, str) and node.count(":") >= 1:
            parts = node.split(":")
            port = _valid_port(parts[1]) if len(parts) >= 2 else None
            if len(parts) >= 2 and port is not None \
                    and _valid_host(parts[0]):
                found.append(
                    ProxyInfo(
                        host=parts[0],
                        port=port,
                        username=parts[2] if len(parts) > 2 else "",
                        password=parts[3] if len(parts) > 3 else "",
                    )
                )

    walk(obj)
    return found


def fetch_proxies(
    country: str = "CA",
    sock_type: str = "residential",
    level: str = "1",
    qty: str = "1",
    timeout: float = 30.0,
    user_name: str | None = None,
    api_token: str | None = None,
) -> tuple[list[ProxyInfo], object]:
    """POST ke /socks/all_plan.

    Kredensial: bila `user_name`/`api_token` diberikan sebagai
    parameter, pakai itu; bila None, fallback ke environment
    SHOPSOCKS_USER_NAME/SHOPSOCKS_API_TOKEN seperti sebelumnya.
    GUI nanti mengoper kredensial sebagai parameter supaya token
    tidak ditaruh di os.environ (B4). Kredensial tidak pernah
    ditulis ke file/log oleh modul ini.

    Request WAJIB lewat httpx.Client(trust_env=False) eksplisit
    (B9) — jangan biarkan env proxy sistem merusak request.

    Mengembalikan (daftar_proxy, respons_mentah).

    Batas harian (aturan Ron, MAX_FETCH_PER_DAY): bila hitungan hari
    ini sudah >= batas, API TIDAK dipanggil — kembalikan
    ([], {"success": False, ...}).
    """
    if user_name is None:
        user_name = os.environ["SHOPSOCKS_USER_NAME"]
    if api_token is None:
        api_token = os.environ["SHOPSOCKS_API_TOKEN"]
    counter = _baca_counter()
    if counter["count"] >= MAX_FETCH_PER_DAY:
        return [], {"success": False,
                    "message": f"batas {MAX_FETCH_PER_DAY} proxy/hari (aturan Ron) tercapai — fetch tidak dilakukan"}
    # Clamp qty ke sisa kuota: fetch batch (qty>1) tidak boleh membuat
    # total hari ini melewati batas (overshoot terbukti 6 Des: 48+6=54).
    sisa = MAX_FETCH_PER_DAY - counter["count"]
    try:
        qty_int = int(str(qty).strip())
    except (TypeError, ValueError):
        qty_int = 1
    if qty_int > sisa:
        qty = str(sisa)
    with httpx.Client(trust_env=False, timeout=timeout) as client:
        resp = client.post(
            API_URL,
            data={
                "user_name": user_name,
                "api_token": api_token,
                "country": country,
                "sock_type": sock_type,
                "level": level,
                "qty": qty,
            },
        )
    resp.raise_for_status()
    data = resp.json()
    proxies = _find_proxies(data)
    if proxies:
        _simpan_counter(counter["count"] + len(proxies))
    return proxies, data

"""Watchdog koneksi proxy.

Perintah user (setelah dikoreksi): "jika proxy habis, tutup
PROFILE-nya saja" — bukan seluruh browser/aplikasi.

Cara kerja:
  - Satu thread per profile mengecek IP exit LEWAT proxy secara berkala
    (httpx + socks). Proxy sehat = IP exit yang sama seperti saat profile
    dibuka. Gagal konek ATAU IP berubah = dianggap disconnect.
  - Setelah `max_failures` kegagalan berturut-turut, event disconnect
    dinyalakan. Runner memeriksa event ini di semua titik tunggu
    (cek koneksi awal, saat makro berjalan); runner lalu menutup
    profile itu saja, mengambil proxy baru, dan mengulang flow-nya.
    Profile lain yang sedang jalan tidak disentuh.

Catatan B7: class ProxyWatchdog (threading.Thread) yang dulu ada di
file ini SUDAH DIHAPUS — dead code, tidak dipakai di mana pun; yang
dipakai adalah fungsi proxy_watchdog() di uiv_runner.py (cek / 15 dtk,
8x gagal = 120 dtk baru dianggap mati; sejak 27 Nov 2026, tadinya
4x/60 dtk — terlalu ketat, 2 run gugur karena outage jalur exit
~60 dtk+ padahal proxy hidup lagi sesudahnya). Jangan menghidupkannya
lagi tanpa menghapus yang di uiv_runner.py (dua implementasi dengan
parameter berbeda = sumber kebingungan).
"""
from __future__ import annotations


def _recv_exact(sock, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ConnectionError("sambungan putus")
        data += chunk
    return data


def _ip_via_socks5_manual(host, port, user, password,
                          target_host, timeout=10.0):
    """IP exit lewat SOCKS5 berkredensial, murni socket standar.

    httpx memerlukan paket socksio untuk proxy SOCKS5; tanpa paket itu
    cek berbasis httpx selalu gagal diam-diam. Jalur manual ini tidak
    butuh paket tambahan apa pun: jabat tangan SOCKS5 + auth, CONNECT
    ke target:80, lalu HTTP GET polos (kedua layanan cek IP melayani
    HTTP biasa) dan validasi bentuk IPv4 dari isi respons.
    """
    import socket

    with socket.create_connection((host, port), timeout=timeout) as s:
        s.settimeout(timeout)
        if user:
            s.sendall(b"\x05\x01\x02")
            resp = _recv_exact(s, 2)
            if resp[0] != 5 or resp[1] != 0x02:
                return None
            u = user.encode()
            p = password.encode()
            s.sendall(b"\x01" + bytes([len(u)]) + u
                      + bytes([len(p)]) + p)
            resp = _recv_exact(s, 2)
            if resp[1] != 0:
                return None
        else:
            s.sendall(b"\x05\x01\x00")
            resp = _recv_exact(s, 2)
            if resp[0] != 5 or resp[1] != 0x00:
                return None
        th = target_host.encode()
        s.sendall(b"\x05\x01\x00\x03" + bytes([len(th)]) + th
                  + (80).to_bytes(2, "big"))
        resp = _recv_exact(s, 4)
        if resp[1] != 0x00:
            return None
        atyp = resp[3]
        if atyp == 0x01:
            _recv_exact(s, 4)
        elif atyp == 0x03:
            _recv_exact(s, _recv_exact(s, 1)[0])
        elif atyp == 0x04:
            _recv_exact(s, 16)
        _recv_exact(s, 2)
        s.sendall(f"GET http://{target_host}/ HTTP/1.0\r\n"
                  f"Host: {target_host}\r\n\r\n".encode())
        data = b""
        while len(data) < 8192:
            chunk = s.recv(2048)
            if not chunk:
                break
            data += chunk
        body = data.split(b"\r\n\r\n", 1)[-1].decode(
            "utf-8", "replace").strip()
        parts = body.split(".")
        if len(parts) == 4 and all(
                p.isdigit() and 0 <= int(p) <= 255 for p in parts):
            return body
        return None


def fetch_exit_ip(proxy_url: str, timeout: float = 10.0) -> str | None:
    import httpx
    from urllib.parse import unquote, urlparse

    u = urlparse(proxy_url)
    if u.username:
        # Berkredensial: coba jalur manual bebas-socksio lebih dulu.
        for target in ("api.ipify.org", "checkip.amazonaws.com"):
            try:
                ip = _ip_via_socks5_manual(
                    u.hostname, u.port or 1080, unquote(u.username),
                    unquote(u.password or ""), target, timeout)
            except Exception:
                ip = None
            if ip:
                return ip
    for url in ("https://api.ipify.org", "https://checkip.amazonaws.com"):
        try:
            with httpx.Client(proxy=proxy_url, timeout=timeout) as client:
                r = client.get(url)
                r.raise_for_status()
                ip = r.text.strip()
                if ip:
                    return ip
        except Exception:
            continue
    return None


def fetch_exit_ip_patient(proxy_url: str, attempts: int = 3,
                          delay: float = 5.0) -> str | None:
    """fetch_exit_ip dengan beberapa percobaan.

    Sesi proxy yang baru diambil kadang perlu beberapa detik sebelum
    aktif; nyatakan mati hanya setelah semua percobaan gagal. Untuk
    pemantauan berjalan (watchdog) tetap pakai fetch_exit_ip biasa
    supaya deteksi kematian tidak tertunda.
    """
    import time

    for i in range(max(1, attempts)):
        ip = fetch_exit_ip(proxy_url)
        if ip:
            return ip
        if i + 1 < attempts:
            time.sleep(delay)
    return None


"""Relay SOCKS5 lokal tanpa-autentikasi -> upstream SOCKS5 ber-autentikasi.

Kenapa perlu: browser tidak bisa memakai SOCKS5 ber-autentikasi dari URL
proxy secara andal (terbukti di uji live 2026-10-23: auth langsung di URL
membuat semua trafik dalam browser gagal). Setiap profile menjalankan
satu relay di 127.0.0.1:<port bebas>: browser diarahkan ke relay (tanpa
auth), relay meneruskan ke gateway shopsocks5 dengan autentikasi
user/password (RFC 1929). Murni stdlib — tidak ada dependensi tambahan
yang harus dibundel ke .exe.
"""
from __future__ import annotations

import select
import socket
import threading
from urllib.parse import unquote, urlparse


def _recvn(sock: socket.socket, n: int) -> bytes:
    # v8: handshake berbatas — socket diberi timeout 30 dtk oleh
    # pemanggil; recv yang menggantung memicu socket.timeout.
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("socket tertutup")
        buf += chunk
    return buf


class SocksRelay:
    """Satu relay untuk satu profile. start() -> pakai .local_url -> stop()."""

    def __init__(self, upstream_url: str):
        u = urlparse(upstream_url)
        if u.scheme not in ("socks5", "socks5h"):
            raise ValueError(f"scheme proxy tidak didukung relay: {u.scheme}")
        self._host = u.hostname
        self._port = u.port or 1080
        self._user = unquote(u.username) if u.username else ""
        self._pass = unquote(u.password) if u.password else ""
        self._srv: socket.socket | None = None
        self.port: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def local_url(self) -> str:
        return f"socks5://127.0.0.1:{self.port}"

    def start(self) -> "SocksRelay":
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self.port = self._srv.getsockname()[1]
        self._srv.listen(64)
        self._srv.settimeout(0.5)
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        try:
            if self._srv:
                self._srv.close()
        except Exception:
            pass

    # -- internal ---------------------------------------------------------
    def _accept_loop(self):
        while not self._stop.is_set():
            try:
                client, _ = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    def _read_addr(self, sock: socket.socket, atyp: int) -> bytes:
        if atyp == 1:
            return _recvn(sock, 4)
        if atyp == 3:
            ln = _recvn(sock, 1)
            return ln + _recvn(sock, ln[0])
        if atyp == 4:
            return _recvn(sock, 16)
        raise ValueError(f"atyp tidak dikenal: {atyp}")

    def _handle(self, client: socket.socket):
        upstream: socket.socket | None = None
        try:
            # v8: timeout handshake sesudah connect (thread handler
            # tidak bocor selamanya).
            client.settimeout(30)
            # Handshake lokal (tanpa auth)
            ver, nmethods = _recvn(client, 2)
            if ver != 5:
                return
            _recvn(client, nmethods)
            client.sendall(b"\x05\x00")
            # Request CONNECT dari client
            ver, cmd, _rsv, atyp = _recvn(client, 4)
            if ver != 5 or cmd != 1:
                client.sendall(b"\x05\x07\x00\x01\x00\x00\x00\x00\x00\x00")
                return
            addr = self._read_addr(client, atyp)
            portb = _recvn(client, 2)
            request = bytes([5, 1, 0, atyp]) + addr + portb
            # Handshake upstream (tawarkan no-auth + user/pass)
            upstream = socket.create_connection((self._host, self._port), timeout=20)
            upstream.settimeout(30)
            methods = b"\x00\x02" if self._user else b"\x00"
            upstream.sendall(b"\x05" + bytes([len(methods)]) + methods)
            _v, method = _recvn(upstream, 2)
            if method == 2:
                ub = self._user.encode()
                pb = self._pass.encode()
                upstream.sendall(b"\x01" + bytes([len(ub)]) + ub + bytes([len(pb)]) + pb)
                _v2, status = _recvn(upstream, 2)
                if status != 0:
                    client.sendall(b"\x05\x01\x00\x01\x00\x00\x00\x00\x00\x00")
                    return
            elif method != 0:
                # B10: upstream menolak semua metode yang ditawarkan —
                # JANGAN diam (klien menggantung sampai timeout);
                # kirim \x05\xff (no acceptable methods) lalu tutup.
                try:
                    client.sendall(b"\x05\xff")
                except OSError:
                    pass
                return
            upstream.sendall(request)
            # Balasan upstream diteruskan apa adanya ke client
            _v, rep, _r, ratyp = _recvn(upstream, 4)
            raddr = self._read_addr(upstream, ratyp)
            rport = _recvn(upstream, 2)
            client.sendall(bytes([5, rep, 0, ratyp]) + raddr + rport)
            if rep != 0:
                return
            self._pipe(client, upstream)
        except Exception:
            pass
        finally:
            for s in (client, upstream):
                try:
                    if s:
                        s.close()
                except Exception:
                    pass

    def _pipe(self, a: socket.socket, b: socket.socket):
        # Pipe hidup lama diatur select 30 dtk; timeout handshake
        # 30 dtk dimatikan agar koneksi idle sah tidak putus.
        for _s in (a, b):
            try:
                _s.settimeout(None)
            except Exception:
                pass
        pair = [a, b]
        while not self._stop.is_set():
            try:
                readable, _, _ = select.select(pair, [], [], 30)
            except (OSError, ValueError):
                return
            if not readable:
                continue
            for src in readable:
                dst = b if src is a else a
                try:
                    data = src.recv(65536)
                except OSError:
                    return
                if not data:
                    try:
                        dst.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass
                    return
                try:
                    dst.sendall(data)
                except OSError:
                    return

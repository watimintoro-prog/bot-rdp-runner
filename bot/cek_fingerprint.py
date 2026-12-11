"""cek_fingerprint.py — Validation Lab Profile Bot Runner.

Tiga pemeriksaan memakai jalur launch yang sama dengan bot
(relay lokal + kunci fingerprint per profile + DNS via proxy):

1. FINGERPRINT (bawaan): ukur sidik jari nyata yang dilihat
   halaman dari folder profile.
     python cek_fingerprint.py --dir A --dir B
     python cek_fingerprint.py --dir A --dir B --proxy socks5://user:pass@host:port --exit-ip 1.2.3.4
   Folder PERTAMA diukur DUA KALI (dua launch terpisah): semua
   nilai identitas perangkat HARUS sama persis — bukti
   fingerprint profile itu STABIL. Folder berikutnya diukur
   sekali dan harus BERBEDA pada identitas GPU + layar
   (webglRenderer/webglDetail/screen) — bidang yang memang
   didiversifikasi Camoufox per perangkat. Canvas/fon/audio
   dilaporkan apa adanya: untuk dua profile ber-OS sama yang
   dirender mesin yang sama, nilainya bisa sah-sah saja mirip
   (mesin Windows asli pun begitu) — yang wajib adalah STABIL
   per profile, bukan berbeda di setiap bidang.
   Bidang lokasi (timezone/bahasa) mengikuti proxy (--exit-ip);
   tanpa proxy keduanya mengikuti mesin ini.

2. WEBRTC (--webrtc): kumpulkan kandidat ICE profile pertama.
   Kandidat host harus tersamar mDNS (*.local) — alamat IP LAN
   mentah yang terlihat = kebocoran. Dengan --proxy + --exit-ip,
   kandidat srflx harus sama dengan exit IP proxy.

4. DNS (--dns): uji DNS leak ala bash.ws lewat profile pertama —
   pemicu kueri DNS dari dalam browser, lalu server DNS yang
   terlihat dibandingkan dengan negara exit IP proxy. DNS yang
   bernegara lain dari proxy = tidak konsisten/bocor.

3. ISOLASI (--isolasi, tepat dua --dir): tulis cookie +
   localStorage + IndexedDB di profile A pada origin lokal,
   lalu buktikan: profile B TIDAK melihatnya sama sekali, dan
   profile A tetap melihatnya saat dibuka lagi. Inilah uji
   isolasi penyimpanan antarprofile (Master Prompt §12).

Keluar dengan kode 0 bila pemeriksaan yang diminta lulus.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import threading
import time
import urllib.request
from pathlib import Path

PROBE_JS = r"""async () => {
  const out = {};
  const n = navigator, s = screen;
  out.userAgent = n.userAgent;
  out.platform = n.platform;
  out.hardwareConcurrency = n.hardwareConcurrency;
  out.deviceMemory = (n.deviceMemory === undefined ? null : n.deviceMemory);
  out.screen = [s.width, s.height, s.availWidth, s.availHeight].join('x');
  out.dpr = String(window.devicePixelRatio);
  out.colorDepth = String(s.colorDepth);
  out.language = n.language;
  out.languages = (n.languages || []).join(',');
  out.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  out.webdriver = String(!!n.webdriver);
  try {
    const c = document.createElement('canvas');
    c.width = 280; c.height = 60;
    const x = c.getContext('2d');
    x.textBaseline = 'top';
    x.font = '14px Arial'; x.fillStyle = '#f60'; x.fillRect(10, 5, 80, 20);
    x.fillStyle = '#069'; x.font = '16px Georgia, serif';
    x.fillText('ProfileBot fp', 12, 22);
    x.font = '12px "Comic Sans MS", cursive';
    x.fillStyle = 'rgba(30,160,60,0.8)';
    x.fillText('cek fingerprint 12345', 12, 40);
    x.globalCompositeOperation = 'multiply';
    x.beginPath(); x.arc(230, 30, 18, 0, Math.PI * 2);
    x.fillStyle = '#39c'; x.fill();
    out.canvas = c.toDataURL();
  } catch (e) { out.canvas = 'ERR:' + e; }
  try {
    const glc = document.createElement('canvas');
    const gl = glc.getContext('webgl') || glc.getContext('experimental-webgl');
    if (gl) {
      const dbg = gl.getExtension('WEBGL_debug_renderer_info');
      out.webglVendor = String(dbg ? gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL)
                                   : gl.getParameter(gl.VENDOR));
      out.webglRenderer = String(dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL)
                                     : gl.getParameter(gl.RENDERER));
      const pnames = ['VERSION', 'SHADING_LANGUAGE_VERSION',
        'MAX_TEXTURE_SIZE', 'MAX_CUBE_MAP_TEXTURE_SIZE',
        'MAX_RENDERBUFFER_SIZE', 'MAX_VERTEX_ATTRIBS',
        'MAX_TEXTURE_IMAGE_UNITS', 'MAX_COMBINED_TEXTURE_IMAGE_UNITS',
        'MAX_FRAGMENT_UNIFORM_VECTORS', 'MAX_VERTEX_UNIFORM_VECTORS',
        'MAX_VARYING_VECTORS', 'RED_BITS', 'GREEN_BITS', 'BLUE_BITS',
        'ALPHA_BITS', 'DEPTH_BITS', 'STENCIL_BITS'];
      const vals = pnames.map(p => {
        try { return p + '=' + gl.getParameter(gl[p]); }
        catch (e) { return p + '=ERR'; }
      });
      const exts = (gl.getSupportedExtensions() || []).slice().sort();
      out.webglDetail = vals.join('|') + '##' + exts.join(',');
    } else {
      out.webglVendor = 'NO-WEBGL'; out.webglRenderer = 'NO-WEBGL';
      out.webglDetail = '';
    }
  } catch (e) {
    out.webglVendor = 'ERR'; out.webglRenderer = String(e);
    out.webglDetail = '';
  }
  try {
    const fc = document.createElement('canvas').getContext('2d');
    const text = 'mmmmmmmmmmlliWWww0123456789';
    const bases = ['monospace', 'sans-serif', 'serif'];
    const fams = ['Arial', 'Verdana', 'Georgia', 'Times New Roman',
      'Courier New', 'Tahoma', 'Trebuchet MS', 'Segoe UI', 'Calibri',
      'Cambria', 'Consolas', 'Helvetica', 'Roboto', 'Ubuntu',
      'DejaVu Sans', 'Liberation Sans', 'Comic Sans MS', 'Impact',
      'Palatino', 'Garamond', 'Candara', 'Menlo', 'Monaco',
      'Lucida Console'];
    const parts = [];
    for (const b of bases) {
      fc.font = '72px ' + b;
      parts.push(b + ':' + fc.measureText(text).width.toFixed(2));
    }
    for (const f of fams) {
      let detected = 0;
      for (const b of bases) {
        fc.font = '72px ' + b;
        const w0 = fc.measureText(text).width;
        fc.font = '72px "' + f + '",' + b;
        if (Math.abs(fc.measureText(text).width - w0) > 0.01) detected = 1;
      }
      fc.font = '72px "' + f + '",monospace';
      parts.push(f + ':' + detected + ':'
                 + fc.measureText(text).width.toFixed(2));
    }
    out.fonts = parts.join('|');
  } catch (e) { out.fonts = 'ERR:' + e; }
  try {
    const ctx = new OfflineAudioContext(1, 44100, 44100);
    const osc = ctx.createOscillator();
    osc.type = 'triangle'; osc.frequency.value = 10000;
    const comp = ctx.createDynamicsCompressor();
    comp.threshold.value = -50; comp.knee.value = 40; comp.ratio.value = 12;
    comp.attack.value = 0; comp.release.value = 0.25;
    osc.connect(comp); comp.connect(ctx.destination); osc.start(0);
    const buf = await ctx.startRendering();
    const d = buf.getChannelData(0);
    let acc = '';
    for (let i = 4000; i < 5000; i += 7) acc += d[i].toFixed(8) + ',';
    out.audio = acc;
  } catch (e) { out.audio = 'ERR:' + e; }
  return out;
}"""

WEBRTC_JS = r"""async () => {
  const cands = [];
  try {
    const pc = new RTCPeerConnection(
      {iceServers: [{urls: 'stun:74.125.250.129:19302'}]});
    pc.onicecandidate = (e) => {
      if (e.candidate) cands.push(e.candidate.candidate);
    };
    pc.createDataChannel('x');
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    await new Promise(r => setTimeout(r, 3500));
    pc.close();
  } catch (e) { return ['ERR:' + e]; }
  return cands;
}"""

ISO_SET_JS = r"""async () => {
  document.cookie = 'iso_cookie=RAHASIA-A; path=/; max-age=86400';
  localStorage.setItem('iso_ls', 'RAHASIA-A');
  await new Promise((res, rej) => {
    const rq = indexedDB.open('iso_db', 1);
    rq.onupgradeneeded = () => { rq.result.createObjectStore('kv'); };
    rq.onsuccess = () => {
      const tx = rq.result.transaction('kv', 'readwrite');
      tx.objectStore('kv').put('RAHASIA-A', 'kunci');
      tx.oncomplete = () => res();
      tx.onerror = () => rej(String(tx.error));
    };
    rq.onerror = () => rej(String(rq.error));
  });
  return true;
}"""

ISO_GET_JS = r"""async () => {
  const out = {cookie: document.cookie || '',
               ls: localStorage.getItem('iso_ls')};
  out.idb = await new Promise((res) => {
    try {
      const rq = indexedDB.open('iso_db', 1);
      rq.onupgradeneeded = () => { rq.result.createObjectStore('kv'); };
      rq.onsuccess = () => {
        try {
          const tx = rq.result.transaction('kv', 'readonly');
          const g = tx.objectStore('kv').get('kunci');
          g.onsuccess = () => res(
            g.result === undefined ? null : g.result);
          g.onerror = () => res('ERR');
        } catch (e) { res('ERR'); }
      };
      rq.onerror = () => res('ERR');
    } catch (e) { res('ERR'); }
  });
  return out;
}"""

HASH_FIELDS = ("canvas", "webglDetail", "fonts", "audio")
DISTINCT_FIELDS = ("webglRenderer", "webglDetail", "screen")
INFO_FIELDS = ("canvas", "fonts", "audio")
SHOW_FIELDS = ("userAgent", "platform", "hardwareConcurrency",
               "deviceMemory", "screen", "dpr", "colorDepth",
               "language", "languages", "timezone", "webdriver",
               "webglVendor", "webglRenderer",
               "canvas", "webglDetail", "fonts", "audio")


def _h(v) -> str:
    return hashlib.sha256(str(v).encode("utf-8", "replace")).hexdigest()[:12]


def _buka(profile_dir: Path, headless: bool, proxy_url=None,
          exit_ip=None):
    """Satu launch memakai jalur produksi bot.
    Mengembalikan (manager, page, relay, status_kunci)."""
    import uiv_runner as ur
    from camoufox import DefaultAddons
    from camoufox.sync_api import Camoufox
    from socks_relay import SocksRelay

    relay = None
    kwargs = dict(
        headless=headless,
        persistent_context=True,
        user_data_dir=str(profile_dir),
        os="windows",
        exclude_addons=[DefaultAddons.UBO],
        humanize=True,
        i_know_what_im_doing=True,
        firefox_user_prefs=ur.prefs_browser_dasar(),
    )
    fp, status = ur.muat_atau_buat_fingerprint(
        profile_dir, "windows", None, None)
    if fp is not None:
        kwargs["fingerprint"] = fp
    if proxy_url:
        relay = SocksRelay(proxy_url).start()
        kwargs["proxy"] = {"server": relay.local_url}
        if exit_ip:
            kwargs["geoip"] = exit_ip
    mgr = Camoufox(**kwargs)
    context = mgr.__enter__()
    page = context.pages[0] if context.pages else context.new_page()
    try:
        if not page.url.startswith("about:"):
            page.goto("about:blank")
        page.wait_for_load_state("load", timeout=10000)
    except Exception:
        pass  # halaman awal about:blank memang sedang dimuat
    return mgr, page, relay, status


def _tutup(mgr, relay) -> None:
    try:
        mgr.__exit__(None, None, None)
    except Exception:
        pass
    if relay is not None:
        relay.stop()


def ukur(profile_dir: Path, proxy_url, exit_ip, headless: bool,
         webrtc: bool = False):
    """Satu launch terukur. -> (dict_ukuran, status_kunci, kandidat)"""
    mgr, page, relay, status = _buka(profile_dir, headless,
                                     proxy_url, exit_ip)
    try:
        raw = page.evaluate(PROBE_JS)
        rtc = page.evaluate(WEBRTC_JS) if webrtc else []
        rtc = [c for c in rtc if c]
    finally:
        _tutup(mgr, relay)
    out = {}
    for k in SHOW_FIELDS:
        v = raw.get(k)
        out[k] = _h(v) if k in HASH_FIELDS else (
            "" if v is None else str(v))
    return out, status, rtc


def _iso_baca(profile_dir: Path, url: str, headless: bool,
              tulis: bool):
    mgr, page, relay, _st = _buka(profile_dir, headless)
    try:
        page.goto(url, wait_until="load", timeout=30000)
        if tulis:
            page.evaluate(ISO_SET_JS)
        return page.evaluate(ISO_GET_JS)
    finally:
        _tutup(mgr, relay)


def cek_isolasi(dir_a: Path, dir_b: Path, headless: bool) -> bool:
    """Uji isolasi penyimpanan antarprofile (cookie/LS/IndexedDB)."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class _H(BaseHTTPRequestHandler):
        def do_GET(self):
            body = (b"<html><head><title>iso</title></head>"
                    b"<body>isolasi</body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    try:
        print(f"menulis penanda di profile A ({dir_a.name}) ...",
              flush=True)
        a1 = _iso_baca(dir_a, url, headless, tulis=True)
        print(f"membaca dari profile B ({dir_b.name}) ...", flush=True)
        b = _iso_baca(dir_b, url, headless, tulis=False)
        print("membaca lagi dari profile A ...", flush=True)
        a2 = _iso_baca(dir_a, url, headless, tulis=False)
    finally:
        srv.shutdown()

    def berisi(v) -> bool:
        return bool(v) and "RAHASIA-A" in str(v)

    a_ok = berisi(a1.get("cookie")) and berisi(a1.get("ls")) \
        and berisi(a1.get("idb"))
    b_bersih = not berisi(b.get("cookie")) and not berisi(b.get("ls")) \
        and not berisi(b.get("idb"))
    a_tetap = berisi(a2.get("cookie")) and berisi(a2.get("ls")) \
        and berisi(a2.get("idb"))
    print("\n=== ISOLASI PENYIMPANAN ===")
    print(f"A menulis + membaca penandanya sendiri : "
          f"{'LULUS' if a_ok else 'GAGAL'}  {a1}")
    print(f"B TIDAK melihat penanda A (cookie/LS/IDB): "
          f"{'LULUS' if b_bersih else 'GAGAL'}  {b}")
    print(f"A tetap menyimpan penandanya            : "
          f"{'LULUS' if a_tetap else 'GAGAL'}  {a2}")
    ok = a_ok and b_bersih and a_tetap
    print(f"ISOLASI: {'LULUS' if ok else 'GAGAL'}")
    return ok


def _klasifikasi_webrtc(kandidat: list, exit_ip) -> tuple[bool, list]:
    """Nilai kandidat ICE. -> (aman, catatan). IP LAN mentah pada
    kandidat host = bocor; kandidat srflx harus == exit IP proxy
    bila exit IP diketahui."""
    catatan = []
    aman = True
    for k in kandidat:
        parts = str(k).split()
        alamat = parts[4] if len(parts) > 4 else ""
        tipe = parts[7] if len(parts) > 7 else "?"
        if tipe == "host":
            if alamat.endswith(".local"):
                catatan.append(f"host tersamar mDNS ({alamat}) — aman")
            elif alamat:
                aman = False
                catatan.append(
                    f"host MEMBOCORKAN IP lokal mentah: {alamat}")
        elif tipe == "srflx":
            if exit_ip and alamat != exit_ip:
                aman = False
                catatan.append(
                    f"srflx {alamat} != exit IP proxy {exit_ip}")
            else:
                catatan.append(f"srflx {alamat} — sesuai proxy")
    if not kandidat:
        catatan.append("tidak ada kandidat ICE terkumpul "
                       "(WebRTC tidak menghasilkan kandidat)")
    return aman, catatan


def _klasifikasi_dns(rows, negara_exit: str) -> tuple[bool, list]:
    """Klasifikasi hasil bash.ws. Lulus hanya bila ada server DNS
    terlihat DAN semuanya bernegara sama dengan negara exit IP."""
    dns = [r for r in rows
           if str(r.get("type", "")).lower() == "dns"]
    catatan: list[str] = []
    if not dns:
        return False, ["tidak ada server DNS yang terlihat \u2014 "
                       "uji tidak menghasilkan data (gagal)"]
    for r in dns:
        catatan.append(f"DNS terlihat: {r.get('ip')} \u2014 "
                       f"{r.get('country')} ({r.get('asn', '?')})")
    negara = sorted({str(r.get("country", "?")) for r in dns})
    if not negara_exit:
        catatan.append(
            "negara exit IP tidak diketahui \u2014 bandingkan manual: "
            "semua DNS harus bernegara sama dengan negara proxy")
        return False, catatan
    cocok = all(n.lower() == negara_exit.lower() for n in negara)
    catatan.append(
        "semua DNS se-negara dengan exit IP" if cocok else
        f"ADA DNS di luar negara exit ({', '.join(negara)} vs "
        f"{negara_exit}) \u2014 tidak konsisten/bocor")
    return cocok, catatan


def _negara_dari_ip(ip: str) -> str:
    """Nama negara sebuah IP dari ip-api (host-side, best-effort)."""
    try:
        with urllib.request.urlopen(
                f"http://ip-api.com/json/{ip}?fields=country",
                timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data.get("country", "") or "")
    except Exception:
        return ""


def cek_dns(profile_dir: Path, proxy_url, exit_ip,
            headless: bool) -> bool:
    """Uji DNS leak lewat SATU profile (jalur produksi _buka)."""
    try:
        return _cek_dns_inti(profile_dir, proxy_url, exit_ip,
                             headless)
    except Exception as exc:  # noqa: BLE001
        print(f"\n=== DNS LEAK ===\n  uji gagal dijalankan: {exc}")
        return False


def _cek_dns_inti(profile_dir: Path, proxy_url, exit_ip,
                  headless: bool) -> bool:
    mgr, page, relay, _st = _buka(profile_dir, headless,
                                  proxy_url, exit_ip)
    try:
        uji_id = str(random.randint(1_000_000_000, 9_999_999_999))
        for i in range(10):
            try:
                page.goto(f"http://{i}.{uji_id}.bash.ws/",
                          timeout=8000)
            except Exception:
                pass  # yang penting kueri DNS-nya, bukan halamannya
        time.sleep(2)
        js = ("async (id) => { const r = await fetch("
              "'https://bash.ws/dnsleak/test/' + id + '?json');"
              " return await r.text(); }")
        try:
            mentah = page.evaluate(js, uji_id)
        except Exception:
            page.goto("https://example.com", timeout=15000)
            mentah = page.evaluate(js, uji_id)
        rows = json.loads(mentah)
    finally:
        _tutup(mgr, relay)
    negara_exit = _negara_dari_ip(exit_ip) if exit_ip else ""
    ok, catatan = _klasifikasi_dns(
        rows if isinstance(rows, list) else [], negara_exit)
    print("\n=== DNS LEAK (profile pertama) ===")
    for c in catatan:
        print(f"  - {c}")
    print(f"DNS konsisten dengan proxy: "
          f"{'YA' if ok else 'TIDAK/BELUM KONKLUSIF'}")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", action="append", required=True,
                    help="folder profile (boleh diulang; yang pertama "
                         "diukur dua kali)")
    ap.add_argument("--proxy", default=None,
                    help="URL proxy socks5:// (opsional)")
    ap.add_argument("--exit-ip", default=None,
                    help="exit IP proxy untuk geoip (opsional)")
    ap.add_argument("--tampil", action="store_true",
                    help="tampilkan jendela browser (bawaan: headless)")
    ap.add_argument("--webrtc", action="store_true",
                    help="ikut kumpulkan kandidat ICE WebRTC "
                         "profile pertama")
    ap.add_argument("--isolasi", action="store_true",
                    help="mode uji isolasi penyimpanan "
                         "(tepat dua --dir)")
    ap.add_argument("--dns", action="store_true",
                    help="mode uji DNS leak lewat profile pertama "
                         "(bash.ws; bandingkan --exit-ip)")
    ap.add_argument("--json", default=None,
                    help="simpan laporan JSON ke path ini")
    args = ap.parse_args()

    dirs = [Path(d) for d in args.dir]
    headless = not args.tampil

    if args.isolasi:
        if len(dirs) != 2:
            print("--isolasi butuh tepat dua --dir")
            return 2
        return 0 if cek_isolasi(dirs[0], dirs[1], headless) else 1

    if args.dns:
        return 0 if cek_dns(dirs[0], args.proxy, args.exit_ip,
                            headless) else 1

    runs: list[tuple[str, dict]] = []
    rtc_pertama: list = []
    for i, d in enumerate(dirs):
        n = 2 if i == 0 else 1
        for r in range(n):
            label = f"{d.name}#{r + 1}"
            print(f"mengukur {label} ...", flush=True)
            m, st, rtc = ukur(d, args.proxy, args.exit_ip, headless,
                              webrtc=args.webrtc and i == 0 and r == 0)
            print(f"  kunci fingerprint: {st}")
            if rtc:
                rtc_pertama = rtc
            runs.append((label, m))

    a1 = runs[0][1]
    a2 = runs[1][1] if len(runs) > 1 and runs[1][0].startswith(
        runs[0][0].split("#")[0]) else None
    others = runs[2:] if a2 is not None else runs[1:]

    print("\n=== HASIL ===")
    stabil = True
    if a2 is not None:
        for k in SHOW_FIELDS:
            sama = a1[k] == a2[k]
            stabil = stabil and sama
            print(f"STABIL  {k:22} {'SAMA ' if sama else 'BEDA!'}  {a1[k][:64]}")
    terpisah = True
    for label, m in others:
        beda = [k for k in DISTINCT_FIELDS if m[k] != a1[k]]
        ok = len(beda) == len(DISTINCT_FIELDS)
        terpisah = terpisah and ok
        print(f"PISAH   {label:22} bidang beda: {len(beda)}/"
              f"{len(DISTINCT_FIELDS)} ({', '.join(beda)})")
        for k in ("userAgent", "webglRenderer", "canvas"):
            print(f"        {k:22} {m[k][:64]}")
        sama_info = [k for k in INFO_FIELDS if m[k] == a1[k]]
        if sama_info:
            print(f"        catatan: {', '.join(sama_info)} sama "
                  "dengan profile pertama — wajar untuk OS sama + "
                  "rendering mesin yang sama; yang wajib beda "
                  "adalah identitas GPU/layar di atas, dan yang "
                  "wajib sama adalah nilai profile itu sendiri "
                  "antar launch (STABIL).")
    print(f"\nFingerprint profile pertama STABIL antar launch: "
          f"{'YA' if stabil else 'TIDAK'}")
    print(f"Profile lain TERPISAH identitasnya: "
          f"{'YA' if terpisah else 'TIDAK'}")

    webrtc_ok = True
    if args.webrtc:
        webrtc_ok, catatan = _klasifikasi_webrtc(rtc_pertama,
                                                 args.exit_ip)
        print("\n=== WEBRTC (profile pertama) ===")
        for k in rtc_pertama:
            print(f"  kandidat: {k}")
        for c in catatan:
            print(f"  - {c}")
        print(f"WebRTC aman: {'YA' if webrtc_ok else 'TIDAK'}")

    if args.json:
        Path(args.json).write_text(json.dumps(
            {"runs": [{"label": l, "ukur": m} for l, m in runs],
             "stabil": stabil, "terpisah": terpisah,
             "webrtc_kandidat": rtc_pertama},
            indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"laporan JSON: {args.json}")
    return 0 if (stabil and terpisah and webrtc_ok) else 1


if __name__ == "__main__":
    sys.exit(main())

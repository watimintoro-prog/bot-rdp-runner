#!/usr/bin/env python3
"""Buat profil Camoufox BERSIH baru + konek ke proxy segar Ron (shopsocks).

Dipakai sekali (bukan loop): ambil proxy CA residential segar dari API
shopsocks, cek gate anti-captcha (IP ter-FLAG ditolak), generate +
bekukan fingerprint (windows, 1920x1080) di folder profil baru, launch
Camoufox HEADED (Xvfb, bukan headless) lewat relay SOCKS lokal, lalu
verifikasi live: exit IP di browser == exit IP proxy + Google kebuka
tanpa /sorry/.

Kredensial proxy dibaca dari file saja, TIDAK PERNAH dicetak/disimpan
di tempat lain (URL proxy lengkap hanya hidup di memori proses ini).
Jalankan dengan venv Camoufox di bawah xvfb-run, mis.:
  CAMOUFOX_VIRTUAL_DISPLAY_SIZE=1920x1080 xvfb-run -a \\
    ~/workspace/camoufox/.venv/bin/python buat_profile_baru.py --name ron-ca-02
"""
import argparse
import json
import sys
import time
from pathlib import Path

BOT_V3 = Path(__file__).resolve().parent
sys.path.insert(0, str(BOT_V3))
sys.path.insert(0, "/home/hatch/workspace/camoufox")

CAMOUFOX_DIR = Path("/home/hatch/workspace/camoufox")
BOT_V1 = Path("/home/hatch/workspace/bot-v1")


def fail(msg, code=1):
    print(f"GAGAL: {msg}", flush=True)
    raise SystemExit(code)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="ron-ca-02")
    ap.add_argument("--country", default="CA")
    args = ap.parse_args()

    profile_dir = CAMOUFOX_DIR / args.name
    if profile_dir.exists():
        fail(f"folder profil {profile_dir} SUDAH ADA — profil bersih "
             f"harus baru; pilih nama lain atau hapus manual dulu.")
    profile_dir.mkdir(parents=True)

    # 1) Proxy segar dari API shopsocks (kredensial transient dari file).
    from shopsocks_client import fetch_proxies, _find_proxies
    cfg = json.loads((BOT_V1 / "runner_config.json").read_text(encoding="utf-8"))
    user_name = cfg["shopsocks_user_name"]
    api_token = (BOT_V1 / "api.txt").read_text(encoding="utf-8").strip()
    try:
        proxies, raw = fetch_proxies(
            country=args.country, sock_type="residential", level="1",
            qty="1", user_name=user_name, api_token=api_token)
    except Exception as exc:
        fail(f"fetch proxy API gagal ({exc})")
    items = raw.get("response", []) if isinstance(raw, dict) else []
    if not items or not proxies:
        fail("API tidak mengembalikan proxy (respons kosong / plan tidak cocok)")
    proxy_url = proxies[0].url()
    item = items[0]
    print(f"proxy: {item.get('ip_real')} {item.get('city')}, "
          f"{item.get('country')} isp={item.get('isp_name')} "
          f"zip={item.get('zipcode')} order={item.get('order')}",
          flush=True)

    # 2) Exit IP + gate anti-captcha (IP ter-FLAG ditolak).
    import watchdog as watchdog_mod
    exit_ip = watchdog_mod.fetch_exit_ip_patient(proxy_url, attempts=3, delay=5.0)
    if not exit_ip:
        fail("proxy sesi mati — exit IP tidak bisa dicek")
    print(f"exit IP: {exit_ip}", flush=True)
    import anticaptcha
    gate = anticaptcha.pre_run_gate(args.name, exit_ip, macro_slot="script1")
    if not gate.get("allowed"):
        fail(f"gate anti-captcha menolak IP {exit_ip}: "
             f"{gate.get('reason')} (coba nama/IP lain)")
    if gate.get("warning"):
        print(f"PERINGATAN gate: {gate['warning']}", flush=True)

    # 3) Fingerprint: generate SEKALI + bekukan di profil (windows, 1920x1080).
    from camoufox.fingerprints import Screen, generate_fingerprint
    scr = Screen(min_width=1920, max_width=1920,
                 min_height=1080, max_height=1080)
    fp = generate_fingerprint(os="windows", screen=scr)
    if not isinstance(fp, dict):
        fail("generate_fingerprint gagal")
    fpath = profile_dir / "fingerprint.json"
    tmp = fpath.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(
        {"_pin": {"os": "windows", "screen": [1920, 1080], "mobile": None},
         "fingerprint": fp}), encoding="utf-8")
    tmp.replace(fpath)
    print("fingerprint: DIBUAT + dibekukan (windows, 1920x1080)", flush=True)

    # 4) Virtual display 1920x1080 (akar masalah v12: tanpa ini 1x1).
    import os
    venv = anticaptcha.virtual_display_env()
    os.environ["CAMOUFOX_VIRTUAL_DISPLAY_SIZE"] = \
        venv["CAMOUFOX_VIRTUAL_DISPLAY_SIZE"]
    vok, vmsg = anticaptcha.check_virtual_launch(
        env=venv, require_virtual_flag=False)
    if not vok:
        fail(f"launch virtual display ditolak: {vmsg}")
    print(f"virtual display: {vmsg}", flush=True)

    # 5) Launch HEADED via relay SOCKS lokal + verifikasi live.
    from socks_relay import SocksRelay
    from camoufox import DefaultAddons
    from camoufox.sync_api import Camoufox

    relay = SocksRelay(proxy_url).start()
    print(f"relay SOCKS lokal: {relay.local_url}", flush=True)
    shot = BOT_V3 / f"{args.name}-verifikasi.png"
    try:
        kwargs = dict(
            headless=False,
            persistent_context=True,
            user_data_dir=str(profile_dir),
            proxy={"server": relay.local_url},
            geoip=exit_ip,
            os="windows",
            exclude_addons=[DefaultAddons.UBO],
            humanize=True,
            i_know_what_im_doing=True,
            fingerprint=fp,
            screen=scr,
        )
        if args.country == "CA":
            kwargs["locale"] = "en-CA"
        mgr = Camoufox(**kwargs)
        context = mgr.__enter__()
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto("https://api.ipify.org", timeout=30000)
            page.wait_for_timeout(1500)
            ip_di_browser = page.inner_text("body").strip()
            print(f"IP di browser: {ip_di_browser}", flush=True)
            ip_cocok = (ip_di_browser == exit_ip)
            page.goto("https://www.google.com/", timeout=30000)
            page.wait_for_timeout(2500)
            title = page.title()
            url = page.url
            kena_sorry = "/sorry/" in url
            print(f"Google: title={title!r} url={url} sorry={kena_sorry}",
                  flush=True)
            page.screenshot(path=str(shot))
            print(f"screenshot: {shot}", flush=True)
        finally:
            mgr.__exit__(None, None, None)
    finally:
        relay.stop()

    ok = ip_cocok and (not kena_sorry) and ("Google" in (title or ""))
    (profile_dir / "README.md").write_text(
        f"# Profil {args.name}\n\n"
        f"- Dibuat: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}\n"
        f"- Proxy: {item.get('city')}, {item.get('country')} "
        f"(isp {item.get('isp_name')}, zip {item.get('zipcode')}, "
        f"order {item.get('order')})\n"
        f"- Exit IP: {exit_ip}\n"
        f"- Fingerprint: windows, 1920x1080, dibekukan di fingerprint.json\n"
        f"- Verifikasi: IP browser {'COCOK' if ip_cocok else 'TIDAK COCOK'}; "
        f"Google {'OK' if not kena_sorry else 'KENA /sorry/'}\n",
        encoding="utf-8")
    print(f"HASIL: {'OK' if ok else 'GAGAL-VERIFIKASI'} "
          f"profil={profile_dir} exit_ip={exit_ip} "
          f"ip_cocok={ip_cocok} google_ok={not kena_sorry}",
          flush=True)
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()

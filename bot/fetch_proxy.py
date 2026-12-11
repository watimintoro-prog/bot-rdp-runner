"""Alokasi 1 proxy shopsocks5 CA untuk live test V3 (dipakai loop kontinu).

Kredensial dibaca dari file saja (tidak pernah dicetak), urutan
placeholder-aware (nilai kosong / awalan "ISI_" = tidak ada):
username env SHOPSOCKS_USER_NAME > runner_config.json > VM bot-v1;
token env SHOPSOCKS_API_TOKEN > runner_config.json
["shopsocks_api_token"] > DPAPI ["shopsocks_api_token_dpapi"]
(Windows, token UI Layar Awal) > credentials.json > api.txt >
VM bot-v1. Lihat _read_credentials().
Respons mentah ditulis ke shopsocks_raw.json DI FOLDER BOT-V3 (tahan
VM restart — /tmp hilang saat restart, itu yang bikin fallback mati
29 Nov 01:45). File ini DIBACA uiv_runner.py sebagai fallback sesi
(RAW_SESSION) bila --proxy-url tidak diberikan.

Perbaikan 29 Nov: file HANYA ditimpa bila respons memuat >= 1 proxy.
Bila respons kosong (mis. plan error "API tidak cocok dengan plan")
file lama dipertahankan (fallback tetap hidup) dan skrip keluar 1 —
sebelumnya respons error ikut menimpa file bagus + keluar 0 sehingga
loop jalan tanpa proxy dan tanpa strike.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shopsocks_client import fetch_proxies  # noqa: E402

RAW_FILE = Path(__file__).resolve().parent / "shopsocks_raw.json"
COUNTRY_FILE = (Path(__file__).resolve().parent / "runs"
                / "held-country.txt")


def resolve_country(argv=None, env=None, country_file=None):
    """Negara proxy pegangan (§31, persiapan H1 GEO US vs CA).

    Urutan: argumen --country XX > env SHOPSOCKS_COUNTRY > file
    runs/held-country.txt > "CA". Nilai harus 2 huruf kapital;
    nilai tidak valid -> "CA" (jangan pernah fetch negara acak
    gara-gara file rusak). Loop §30 memanggil fetch_proxy.py tanpa
    argumen, jadi mengganti GEO run berikutnya cukup menulis "US"
    ke held-country.txt — tanpa mengubah loop.
    """
    import os
    argv = list(sys.argv[1:] if argv is None else argv)
    env = os.environ if env is None else env
    country_file = COUNTRY_FILE if country_file is None else country_file
    val = None
    if "--country" in argv:
        i = argv.index("--country")
        if i + 1 < len(argv):
            val = argv[i + 1]
    if not val:
        val = env.get("SHOPSOCKS_COUNTRY")
    if not val:
        try:
            val = Path(country_file).read_text(
                encoding="utf-8").strip()
        except OSError:
            val = None
    val = (val or "CA").strip().upper()
    return val if len(val) == 2 and val.isalpha() else "CA"

def _nilai_nyata(v) -> str:
    """Nilai kredensial yang benar-benar ada: bukan kosong dan bukan
    placeholder template paket (awalan "ISI_")."""
    s = str(v or "").strip()
    return s if s and not s.startswith("ISI_") else ""


def _baca_json(path) -> dict:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _dpapi_unprotect(b64: str) -> str:
    """Dekripsi DPAPI token tersimpan UI Layar Awal (Windows saja).

    Tiruan minimal layar_awal._dpapi. OS lain / gagal -> ""."""
    if sys.platform != "win32" or not b64:
        return ""
    try:
        import base64
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_char))]

        raw = base64.b64decode(str(b64).encode("ascii"))
        buf = ctypes.create_string_buffer(raw, len(raw))
        blob_in = DATA_BLOB(
            len(raw),
            ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        blob_out = DATA_BLOB()
        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None,
            0x1, ctypes.byref(blob_out))  # UI_FORBIDDEN
        if not ok:
            return ""
        try:
            return ctypes.string_at(
                blob_out.pbData, blob_out.cbData).decode("utf-8")
        finally:
            ctypes.windll.kernel32.LocalFree(blob_out.pbData)
    except Exception:
        return ""


def _read_credentials():
    """Kredensial shopsocks, placeholder-aware (cermin pair_pool.py):

    username: env > runner_config.json > fallback VM bot-v1.
    token: env > runner_config.json["shopsocks_api_token"]
           > DPAPI ["shopsocks_api_token_dpapi"] (Windows)
           > credentials.json > api.txt > fallback VM bot-v1.
    Nilai kosong / diawali "ISI_" dianggap tidak ada.
    """
    import os
    here = Path(__file__).resolve().parent
    vm = Path("/home/hatch/workspace/bot-v1")
    user_name = _nilai_nyata(os.environ.get("SHOPSOCKS_USER_NAME"))
    api_token = _nilai_nyata(os.environ.get("SHOPSOCKS_API_TOKEN"))
    cfg = _baca_json(here / "runner_config.json")
    if not user_name:
        user_name = _nilai_nyata(cfg.get("shopsocks_user_name"))
    if not api_token:
        api_token = _nilai_nyata(cfg.get("shopsocks_api_token"))
    if not api_token:
        api_token = _nilai_nyata(_dpapi_unprotect(
            cfg.get("shopsocks_api_token_dpapi") or ""))
    if not api_token:
        api_token = _nilai_nyata(_baca_json(
            here / "credentials.json").get("shopsocks_api_token"))
    if not api_token:
        try:
            api_token = _nilai_nyata(
                (here / "api.txt").read_text(encoding="utf-8"))
        except Exception:
            api_token = ""
    if not user_name:
        user_name = _nilai_nyata(_baca_json(
            vm / "runner_config.json").get("shopsocks_user_name"))
    if not api_token:
        try:
            api_token = _nilai_nyata(
                (vm / "api.txt").read_text(encoding="utf-8"))
        except Exception:
            api_token = ""
    if user_name and api_token:
        return user_name, api_token
    print("GAGAL: kredensial shopsocks tidak ditemukan — isi lewat "
          "UI Layar Awal (kolom API shopsocks5 lalu Submit API), "
          "atau runner_config.json (shopsocks_user_name) + api.txt "
          "di folder bot ini, atau set env SHOPSOCKS_USER_NAME/"
          "SHOPSOCKS_API_TOKEN.", file=sys.stderr)
    sys.exit(1)




def main() -> None:
    user_name, api_token = _read_credentials()

    COUNTRY = resolve_country()
    proxies, raw = fetch_proxies(country=COUNTRY, sock_type="residential",
                                 level="1", qty="1",
                                 user_name=user_name, api_token=api_token)
    items = raw.get("response", []) if isinstance(raw, dict) else []
    if not items:
        print("total: 0 — tidak ada proxy (respons API kosong / plan "
              "tidak cocok); file fallback lama dipertahankan.",
              file=sys.stderr)
        sys.exit(1)
    RAW_FILE.write_text(json.dumps(raw), encoding="utf-8")
    for it in items:
        print(f"proxy: {it.get('ip_real')} {it.get('city')}, "
              f"{it.get('country')} isp={it.get('isp_name')} "
              f"zip={it.get('zipcode')}")
    print(f"total: {len(proxies)}")


if __name__ == "__main__":
    main()

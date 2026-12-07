#!/usr/bin/env python
"""Fetch the NPPES weekly source zips listed in data/manifest.json into raw/weekly/.

Each file is verified against the SHA-256 recorded in the manifest (which was computed
from the original CMS download), so a wrong or truncated file is never accepted.

Sources, in order:
  1. CMS   https://download.cms.gov/nppes/<file>            (only the ~4 latest weeks)
  2. NBER  https://data.nber.org/npi/raw/weekly/<YYYY>/npi_weekly_<MMDDYYYY>_<MMDDYYYY>.zip
           (a public mirror that keeps the identical zips; checked byte-for-byte)

Usage: python fetch_sources.py [--dry-run] [only_this_file.zip ...]
"""
import argparse, hashlib, json, os, re, sys, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(ROOT, "raw", "weekly")
MANIFEST = os.path.join(ROOT, "data", "manifest.json")
UA = "registry-drift-ledger-fetch/1.0 (CMS NPPES weekly data; public domain)"
WEEKLY_RE = re.compile(r"NPPES_Data_Dissemination_(\d{6})_(\d{6})_Weekly_V2\.zip$")


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def urls_for(name):
    m = WEEKLY_RE.match(name)
    if not m:
        return []
    a, b = m.group(1), m.group(2)
    mdy = lambda s: f"{s[0:2]}{s[2:4]}20{s[4:6]}"       # MMDDYY -> MMDDYYYY
    yield f"https://download.cms.gov/nppes/{name}"
    year = f"20{a[4:6]}"
    yield f"https://data.nber.org/npi/raw/weekly/{year}/npi_weekly_{mdy(a)}_{mdy(b)}.zip"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("only", nargs="*")
    args = ap.parse_args()
    manifest = json.load(open(MANIFEST, encoding="utf-8"))
    os.makedirs(RAW, exist_ok=True)
    fetched = skipped = failed = 0
    for entry in manifest:
        name, want = entry["file"], entry["sha256"]
        if args.only and name not in args.only:
            continue
        dest = os.path.join(RAW, name)
        if os.path.exists(dest) and sha_file(dest) == want:
            skipped += 1
            continue
        if args.dry_run:
            print(f"would fetch {name}")
            continue
        ok = False
        for url in urls_for(name):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=300) as r, open(dest + ".part", "wb") as out:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        out.write(chunk)
                got = sha_file(dest + ".part")
                if got == want:
                    os.replace(dest + ".part", dest)
                    print(f"fetched {name} from {url.split('/')[2]}")
                    ok = True
                    break
                print(f"sha mismatch for {name} from {url.split('/')[2]}: {got[:12]} != {want[:12]}")
            except Exception as e:  # noqa: BLE001 - report and try the next source
                print(f"  {url.split('/')[2]}: {e}")
            finally:
                if os.path.exists(dest + ".part"):
                    os.remove(dest + ".part")
        if ok:
            fetched += 1
        else:
            failed += 1
            print(f"FAILED to obtain {name}")
    print(f"fetch_sources: fetched={fetched} already_present={skipped} failed={failed}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

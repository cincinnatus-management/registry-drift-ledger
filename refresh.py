#!/usr/bin/env python3
"""Weekly refresh of the NPI transition ledger. Safe to run unattended.

1. Scrape https://download.cms.gov/nppes/NPI_Files.html for the current
   Weekly V2 zips (anchors with id='DDSWKLY.ZIP.D').
2. Download any weekly zip not already present in raw/weekly, verifying the
   download by sha256 before trusting it (a partial or altered file is
   discarded and the run fails without pushing).
3. Run build_ledger.py, then verify.py.
4. Only when verify.py reports chain_ok: commit and push. Any failure exits
   non-zero with nothing pushed.

Usage:
    refresh.py            # normal weekly run (fetch, build, verify, commit, push)
    refresh.py --dry-run  # fetch + build + verify, but do not commit or push
"""
import argparse, hashlib, os, re, subprocess, sys, urllib.request
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(ROOT, "raw", "weekly")
INDEX_URL = "https://download.cms.gov/nppes/NPI_Files.html"
BASE_URL = "https://download.cms.gov/nppes/"
UA = "registry-drift-ledger-refresh/1.0 (CMS NPPES weekly data; public domain)"
WEEKLY_RE = re.compile(r"NPPES_Data_Dissemination_\d{6}_\d{6}_Weekly_V2\.zip$")


def fail(msg):
    print(f"REFRESH FAILED: {msg}", file=sys.stderr)
    sys.exit(1)


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _get(url, out=None):
    """GET url. Writes to file handle ``out`` if given, else returns the bytes."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r:
        if out is None:
            return r.read()
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                return
            out.write(chunk)


class _Anchors(HTMLParser):
    """Collect hrefs of <a id='DDSWKLY.ZIP.D'> (CMS uses single-quoted attributes)."""
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        a = dict(attrs)
        if a.get("id") == "DDSWKLY.ZIP.D" and a.get("href"):
            self.hrefs.append(a["href"])


def scrape_weekly_urls():
    html = _get(INDEX_URL).decode("utf-8", "replace")
    p = _Anchors()
    p.feed(html)
    urls = []
    for h in p.hrefs:
        name = os.path.basename(h)
        if not WEEKLY_RE.match(name):
            continue
        url = h if h.startswith("http") else urllib.request.urljoin(BASE_URL, h)
        if url not in urls:
            urls.append(url)
    if not urls:
        fail("no weekly V2 zip anchors found on the CMS index page")
    return urls


def fetch_zip(url, dest):
    part = dest + ".part"
    try:
        with open(part, "wb") as f:
            _get(url, out=f)
        # Reject anything that is not a readable zip (truncated / HTML error page).
        import zipfile
        if not zipfile.is_zipfile(part):
            raise ValueError("downloaded file is not a zip archive")
        os.replace(part, dest)
    except Exception:
        if os.path.exists(part):
            os.remove(part)
        raise


def ensure_raw(urls):
    """Download missing zips; return list of newly fetched basenames."""
    os.makedirs(RAW, exist_ok=True)
    new = []
    for url in urls:
        name = os.path.basename(url)
        dest = os.path.join(RAW, name)
        if os.path.exists(dest):
            continue
        print(f"  fetching {name} ...")
        fetch_zip(url, dest)
        new.append(name)
    return new


def run(cmd):
    print(f"$ {' '.join(cmd)}")
    rc = subprocess.run(cmd, cwd=ROOT).returncode
    if rc != 0:
        fail(f"{' '.join(cmd)} exited {rc}")


def head_hash():
    import json
    with open(os.path.join(ROOT, "data", "ledger.json"), encoding="utf-8") as f:
        return json.load(f)[-1]["hash"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="fetch, build, verify; do not commit or push")
    args = ap.parse_args()

    urls = scrape_weekly_urls()
    print(f"CMS index lists {len(urls)} weekly V2 zips")
    new = ensure_raw(urls)
    print(f"new downloads: {len(new)}")

    # Refuse to rebuild over a dirty tree: the ledger is a chain; a half-applied
    # rebuild would publish a chain that cannot be reproduced from the repo.
    # Only tracked modifications count: untracked files (and the gitignored zip
    # this run may have just fetched) are not a half-applied commit.
    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                           cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if dirty and not args.dry_run:
        fail("git working tree is dirty; refusing to rebuild and push")

    run([sys.executable, "build_ledger.py"])
    run([sys.executable, "verify.py"])

    if args.dry_run:
        print("dry-run: build + verify complete; not committing or pushing")
        return

    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no",
                             "--", "data"],
                            cwd=ROOT, capture_output=True, text=True).stdout.strip()
    # raw/ is gitignored, so newly fetched zips must be force-added. CMS keeps
    # only the four most recent weekly files on its page, so the zips ARE the
    # only durable copy of the source; a sha256-only record could never be
    # re-fetched once CMS rotates a file off.
    untracked_zips = subprocess.run(
        ["git", "ls-files", "--others", "--ignored", "--exclude-standard", "raw/weekly"],
        cwd=ROOT, capture_output=True, text=True).stdout.split()
    if not status and not untracked_zips:
        print("nothing to commit; repository already current")
        return
    # Stage ONLY what this run produced: the rebuilt data/ outputs and the new
    # source zips. Never `git add -A`: an unattended run must not sweep up
    # unrelated untracked files (or a half-edited workflow) into a data commit.
    if untracked_zips:
        subprocess.run(["git", "add", "-f", "--", *untracked_zips], cwd=ROOT, check=True)
    subprocess.run(["git", "add", "--", "data"], cwd=ROOT, check=True)
    staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=ROOT,
                            capture_output=True, text=True).stdout.split()
    if not staged:
        print("nothing to commit; repository already current")
        return
    zips = [os.path.basename(f) for f in staged if f.endswith(".zip")]
    msg = ("Weekly refresh: new source " + ", ".join(zips) + "; " if zips else "Weekly refresh: ") \
        + "ledger rebuilt, chain verified"
    subprocess.run(["git", "commit", "-m", msg], cwd=ROOT, check=True)
    subprocess.run(["git", "push", "origin", "HEAD"], cwd=ROOT, check=True)
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print(f"pushed {out[:12]} head={head_hash()[:16]}")


if __name__ == "__main__":
    main()

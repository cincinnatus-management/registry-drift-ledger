#!/usr/bin/env python3
"""Build a hash-chained weekly NPI transition ledger from CMS NPPES weekly incremental files.

Input : raw/weekly/NPPES_Data_Dissemination_<MMDDYY>_<MMDDYY>_Weekly_V2.zip  (public domain, CMS)
Output: docs/data/ledger.json          - ordered array of weekly blocks
        docs/data/ledger.csv          - flat CSV of all transitions (for the site's checker)
        docs/data/latest-summary.json - headline numbers for the index page
        docs/data/manifest.json       - file inventory + sha256 of each source zip

Chain: block[i].prev = block[i-1].hash ; block.hash = sha256(canonical_json(block sans hash))
"""
import csv, hashlib, io, json, os, re, sys, zipfile, glob

ROOT = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(ROOT, "raw", "weekly")
OUT = os.path.join(ROOT, "docs", "data")
os.makedirs(OUT, exist_ok=True)

# Fields that credentialing / provider-data teams actually track for drift
TRACKED = {
    "Provider Organization Name (Legal Business Name)": "org_name",
    "Provider Last Name (Legal Name)": "last_name",
    "Provider First Name": "first_name",
    "Provider Credential Text": "credential",
    "Provider Business Practice Location Address City Name": "practice_city",
    "Provider Business Practice Location Address State Name": "practice_state",
    "Provider Business Practice Location Address Postal Code": "practice_zip",
    "Provider Business Practice Location Address Telephone Number": "practice_phone",
    "Provider Business Mailing Address City Name": "mailing_city",
    "Provider Business Mailing Address State Name": "mailing_state",
    "Provider Business Mailing Address Postal Code": "mailing_zip",
    "Provider Enumeration Date": "enum_date",
    "NPI Deactivation Date": "deact_date",
    "NPI Deactivation Reason Code": "deact_reason",
    "NPI Reactivation Date": "react_date",
    "Provider License Number_1": "lic_num_1",
    "Provider License Number State Code_1": "lic_state_1",
    "Healthcare Provider Taxonomy Code_2": "tax_2",
    "Healthcare Provider Taxonomy Code_3": "tax_3",
    "Healthcare Provider Taxonomy Code_4": "tax_4",
    "Healthcare Provider Taxonomy Code_5": "tax_5",
    "Healthcare Provider Taxonomy Code_6": "tax_6",
    "Healthcare Provider Taxonomy Code_7": "tax_7",
    "Healthcare Provider Taxonomy Code_8": "tax_8",
    "Healthcare Provider Taxonomy Code_9": "tax_9",
    "Healthcare Provider Taxonomy Code_10": "tax_10",
    "Healthcare Provider Taxonomy Code_11": "tax_11",
    "Healthcare Provider Taxonomy Code_12": "tax_12",
    "Healthcare Provider Taxonomy Code_13": "tax_13",
    "Healthcare Provider Taxonomy Code_14": "tax_14",
    "Healthcare Provider Taxonomy Code_15": "tax_15",
}

def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()

def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def read_zip_csv(path, member_glob):
    with zipfile.ZipFile(path) as z:
        name = [n for n in z.namelist() if re.match(member_glob, n) and "header" not in n][0]
        with z.open(name) as f:
            text = io.TextIOWrapper(f, encoding="utf-8-sig", newline="")
            r = csv.DictReader(text)
            rows = list(r)
    return name, rows

def week_label(fn):
    m = re.search(r"(\d{6})_(\d{6})_Weekly", fn)
    a, b = m.group(1), m.group(2)
    fa = f"20{a[4:6]}-{a[0:2]}-{a[2:4]}"
    fb = f"20{b[4:6]}-{b[0:2]}-{b[2:4]}"
    return fa, fb

def main():
    zips = sorted(glob.glob(os.path.join(RAW, "*.zip")))
    if not zips:
        sys.exit("no weekly zips found")
    blocks = []
    flat_rows = []
    prev_hash = "0" * 64
    manifest = []
    for zp in zips:
        fn = os.path.basename(zp)
        start, end = week_label(fn)
        member, rows = read_zip_csv(zp, r"npidata_pfile_\d+-\d+\.csv")
        fh = sha_file(zp)
        manifest.append({"file": fn, "sha256": fh, "member": member, "rows": len(rows)})
        changed, deact, react, new_enum = 0, 0, 0, 0
        field_delta = {}
        states = {}
        tax = {}
        for r in rows:
            npi = (r.get("NPI") or "").strip()
            if not npi:
                continue
            changes = []
            deact_date = (r.get("NPI Deactivation Date") or "").strip()
            react_date = (r.get("NPI Reactivation Date") or "").strip()
            enum_date = (r.get("Provider Enumeration Date") or "").strip()
            if deact_date and deact_date != react_date:
                deact += 1
                changes.append({"field": "NPI Deactivation Date", "to": deact_date})
            if react_date:
                react += 1
                changes.append({"field": "NPI Reactivation Date", "to": react_date})
            enum_in_week = False
            if enum_date:
                try:
                    m, d, y = enum_date.split("/")
                    iso = f"{y}-{m}-{d}"
                    enum_in_week = (start <= iso <= end)
                except ValueError:
                    pass
            if enum_in_week:
                new_enum += 1
                changes.append({"field": "Provider Enumeration Date", "to": enum_date})
            # Any tracked field with a non-empty value is a reported current value for this NPI this week.
            # NPPES weekly file only includes NPIs that changed, so presence == a transition this week.
            for col, short in TRACKED.items():
                v = (r.get(col) or "").strip()
                if v and col not in ("NPI Deactivation Date", "NPI Reactivation Date", "Provider Enumeration Date"):
                    field_delta[short] = field_delta.get(short, 0) + 1
                    changes.append({"field": short, "to": v})
            changed += 1
            st = (r.get("Provider Business Practice Location Address State Name") or "").strip()
            if st:
                states[st] = states.get(st, 0) + 1
            tx = ""
            for k in range(1, 16):
                if (r.get(f"Healthcare Provider Taxonomy Switch_{k}") or r.get(f"Healthcare Provider Primary Taxonomy Switch_{k}") or "").strip() == "Y":
                    tx = (r.get(f"Healthcare Provider Taxonomy Code_{k}") or "").strip()
                    break
            if tx:
                tax[tx] = tax.get(tx, 0) + 1
            flat_rows.append({
                "week": f"{start}/{end}",
                "npi": npi,
                "entity_type": (r.get("Entity Type Code") or "").strip(),
                "last_updated": (r.get("Last Updated in Enumeration Date") or "").strip(),
                "deactivated": "Y" if (deact_date and not react_date) else "",
                "reactivated": "Y" if react_date else "",
                "new_enumeration": "Y" if enum_in_week else "",
                "state": st,
                "taxonomy": tx,
                "fields_changed": ";".join(c["field"] for c in changes),
            })
        block = {
            "index": len(blocks),
            "week_start": start,
            "week_end": end,
            "source_file": fn,
            "source_sha256": fh,
            "source_member": member,
            "source_rows": len(rows),
            "prev_hash": prev_hash,
            "stats": {
                "npis_changed": changed,
                "deactivated": deact,
                "reactivated": react,
                "new_enumerations": new_enum,
                "top_states": dict(sorted(states.items(), key=lambda x: -x[1])[:10]),
                "top_taxonomies": dict(sorted(tax.items(), key=lambda x: -x[1])[:10]),
                "field_presence": field_delta,
            },
        }
        block["hash"] = sha(canon(block))
        prev_hash = block["hash"]
        blocks.append(block)
        print(f"  {fn}: rows={len(rows)} deact={deact} react={react} new={new_enum} hash={block['hash'][:16]}")

    with open(os.path.join(OUT, "ledger.json"), "w", encoding="utf-8") as f:
        json.dump(blocks, f, indent=1, ensure_ascii=False)
    with open(os.path.join(OUT, "ledger.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(flat_rows[0].keys()))
        w.writeheader()
        w.writerows(flat_rows)
    latest = blocks[-1]
    summary = {
        "generated_from": "CMS NPPES Weekly Incremental NPI Files (V.2), public domain",
        "weeks": len(blocks),
        "first_week": blocks[0]["week_start"],
        "latest_week_start": latest["week_start"],
        "latest_week_end": latest["week_end"],
        "latest_source_file": latest["source_file"],
        "latest_source_sha256": latest["source_sha256"],
        "latest_head_hash": latest["hash"],
        "total_npis_changed": sum(b["stats"]["npis_changed"] for b in blocks),
        "latest": {
            "npis_changed": latest["stats"]["npis_changed"],
            "deactivated": latest["stats"]["deactivated"],
            "reactivated": latest["stats"]["reactivated"],
            "new_enumerations": latest["stats"]["new_enumerations"],
            "top_states": latest["stats"]["top_states"],
            "top_taxonomies": latest["stats"]["top_taxonomies"],
        },
    }
    with open(os.path.join(OUT, "latest-summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=1)
    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    # Compact browser payload: npi -> {week_index: flags} ; small enough to fetch client-side.
    idx = {}
    for r in flat_rows:
        e = idx.setdefault(r["npi"], {})
        w = r["week"].split("/")[0]
        flags = "".join(c for c, on in (("D", r["deactivated"]), ("R", r["reactivated"]), ("N", r["new_enumeration"])) if on)
        e[w] = flags or "U"
    with open(os.path.join(OUT, "npi-index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, separators=(",", ":"))
    print(f"npi-index: {len(idx)} distinct NPIs")
    print(f"ledger: {len(blocks)} blocks, {len(flat_rows)} flat rows, head={prev_hash[:16]}")

if __name__ == "__main__":
    main()

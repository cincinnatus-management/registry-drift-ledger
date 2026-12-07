#!/usr/bin/env python3
"""Independently verify data/shards against data/ledger.csv. Exit 0 = lossless.

Uses only the lookup the browser performs: shard = "s" + npi[1:5], and index.json's
"present" table decides whether that bucket exists at all.

  1. every NPI in ledger.csv has its bucket in "present" and appears exactly once in it;
  2. that row carries exactly the same (week index, flags) events as the CSV;
  3. every NPI in every shard exists in ledger.csv (no extras);
  4. every bucket listed in "present" has a file and every shard file is listed;
  5. every bucket NOT listed has no NPIs in ledger.csv and no file.

Usage: python verify_shards.py [path/to/data]
"""
import csv, json, os, sys

D = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
SD = os.path.join(D, "shards")
idx = json.load(open(os.path.join(SD, "index.json"), encoding="utf-8"))
weeks = idx["weeks"]
present = idx["present"]

expected = {}
with open(os.path.join(D, "ledger.csv"), encoding="utf-8", newline="") as f:
    for row in csv.DictReader(f):
        npi = row["npi"].strip()
        if len(npi) != 10 or not npi.isdigit():
            continue
        flags = "".join(c for c, on in (("D", row.get("deactivated")), ("R", row.get("reactivated")),
                                        ("N", row.get("new_enumeration"))) if on) or "U"
        expected.setdefault(npi, []).append([weeks.index(row["week"].split("/")[0]), flags])

errors = 0
def err(msg):
    global errors
    errors += 1
    if errors <= 8:
        print(msg)

buckets = {}
for npi in expected:
    buckets.setdefault(npi[1:5], []).append(npi)

# 1 + 2: every expected NPI is found in exactly one shard row with identical events.
checked_rows = 0
for pre, npis in buckets.items():
    if pre not in present:
        err(f"BUCKET {pre} missing from index.json but has {len(npis)} NPIs in ledger.csv")
        continue
    path = os.path.join(SD, f"s{pre}.json")
    if not os.path.exists(path):
        err(f"FILE s{pre}.json listed but absent")
        continue
    body = json.load(open(path, encoding="utf-8"))
    if body.get("v") != 1:
        err(f"s{pre}.json bad version")
    rows = {r[0]: r[1] for r in body["rows"]}
    checked_rows += len(rows)
    if len(rows) != len(body["rows"]):
        err(f"s{pre}.json contains duplicate NPIs")
    for npi in npis:
        if npi not in rows:
            err(f"MISSING {npi} in s{pre}.json")
        elif sorted(rows[npi]) != sorted(expected[npi]):
            err(f"MISMATCH {npi}: shard={rows[npi]} csv={expected[npi]}")
    # 3: no extras
    for npi in rows:
        if npi not in expected:
            err(f"EXTRA {npi} in s{pre}.json")
    if present[pre][0] != len(rows):
        err(f"s{pre}.json count {present[pre][0]} != rows {len(rows)}")

# 4 + 5: index.json and the directory agree exactly.
files = {f[1:5] for f in os.listdir(SD) if f.startswith("s") and f.endswith(".json")}
if files != set(present):
    err(f"DIRECTORY/INDEX mismatch: only_in_dir={sorted(files - set(present))[:5]} "
        f"only_in_index={sorted(set(present) - files)[:5]}")

print(f"shards_ok={errors == 0} expected_npis={len(expected)} rows_in_shards={checked_rows} "
      f"buckets={len(present)} weeks={len(weeks)} errors={errors}")
sys.exit(0 if errors == 0 else 1)

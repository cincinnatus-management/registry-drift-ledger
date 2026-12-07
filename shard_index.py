#!/usr/bin/env python3
"""Build a sharded browser index from ledger.csv so the checker scales to years of history.

Why: the original single npi-index.json grew ~1 MB per week of coverage and was fetched
whole on page load. Shard by NPI digits 1-4 and load only the shards a user's pasted
list actually touches.

Fixed 4-digit bucket using digits 1-4 of the NPI (skipping the first digit) keeps lookup
trivial and exact:
  shard = "s" + npi[1:5]
Why skip digit 0: every NPI issued since 2016 starts with "1" and older ones with "2" or "3",
so bucketing on the leading digits collapses into a handful of huge buckets. Digits 1-4
are spread by the issuer prefix and are much more even.
A roster of R NPIs touches at most R shards and in practice far fewer.

Shard file format (compact, versioned):
  {"v": 1, "rows": [[npi, [wi, "flags"], [wi, "flags"], ...], ...]}
  wi is an index into the week list in index.json (sent once, not per shard).

index.json: {"v":1,"weeks":[...],"present":{"0000":[npis,bytes],...}}   only non-empty buckets.
Only "present" buckets are fetched; an empty bucket means no transitions for that prefix.

Usage: python shard_index.py [path/to/data]   (default: ./data)
"""
import csv, json, os, sys

D = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
SRC = os.path.join(D, "ledger.csv")
OUT = os.path.join(D, "shards")
os.makedirs(OUT, exist_ok=True)
for old in os.listdir(OUT):  # never leave stale shards behind
    if old.endswith(".json"):
        os.remove(os.path.join(OUT, old))

BUCKET_START, BUCKET_LEN = 1, 4      # npi[1:5]
bucket_of = lambda npi: npi[BUCKET_START:BUCKET_START + BUCKET_LEN]


def main():
    weeks = []
    widx = {}
    per_npi = {}
    n_rows = 0
    bad = 0

    with open(SRC, encoding="utf-8", newline="") as f:
        r = csv.DictReader(f)
        for row in r:
            npi = (row.get("npi") or "").strip()
            if len(npi) != 10 or not npi.isdigit():
                bad += 1
                continue
            w = row["week"].split("/")[0]
            if w not in widx:
                widx[w] = len(weeks)
                weeks.append(w)
            flags = "".join(c for c, on in (("D", row.get("deactivated")), ("R", row.get("reactivated")),
                                            ("N", row.get("new_enumeration"))) if on) or "U"
            per_npi.setdefault(npi, []).append((widx[w], flags))
            n_rows += 1

    if weeks and weeks != sorted(weeks):
        sys.exit("ledger.csv weeks are not in ascending order; rebuild ledger first")
    if not per_npi:
        sys.exit("no rows in ledger.csv")

    index = {"v": 1, "weeks": weeks, "present": {}}
    total = 0
    all_sizes = []
    groups = {}                      # one linear pass; never rescan per bucket
    for n, ev in per_npi.items():
        groups.setdefault(bucket_of(n), []).append(n)
    for pre in sorted(groups):
        ns = sorted(groups[pre])
        packed = [[n, per_npi[n]] for n in ns]
        text = json.dumps({"v": 1, "rows": packed}, separators=(",", ":"))
        name = f"s{pre}"
        with open(os.path.join(OUT, f"{name}.json"), "w", encoding="utf-8") as f:
            f.write(text)
        b = len(text.encode("utf-8"))
        total += b
        all_sizes.append(b)
        index["present"][pre] = [len(ns), b]
    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, separators=(",", ":"))

    all_sizes.sort()
    print(f"shards: {len(all_sizes)} | rows={n_rows} distinct_npi={len(per_npi)} weeks={len(weeks)} "
          f"bad_rows={bad} bucket=npi[{BUCKET_START}:{BUCKET_START + BUCKET_LEN}]")
    print(f"shard bytes: min={all_sizes[0]:,} median={all_sizes[len(all_sizes)//2]:,} "
          f"max={all_sizes[-1]:,} total={total:,} "
          f"index={os.path.getsize(os.path.join(OUT,'index.json')):,}")


if __name__ == "__main__":
    main()

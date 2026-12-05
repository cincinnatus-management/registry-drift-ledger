#!/usr/bin/env python3
"""Independently re-verify the published hash chain. Exit 0 = chain intact."""
import hashlib, json, os, sys
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "data")
blocks = json.load(open(os.path.join(D, "ledger.json"), encoding="utf-8"))
canon = lambda o: json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
prev, bad = "0" * 64, 0
for i, b in enumerate(blocks):
    h = b["hash"]
    body = {k: v for k, v in b.items() if k != "hash"}
    if b["prev_hash"] != prev:
        print(f"block {i}: prev_hash mismatch"); bad += 1
    if hashlib.sha256(canon(body).encode("utf-8")).hexdigest() != h:
        print(f"block {i}: hash mismatch"); bad += 1
    prev = h
print(f"chain_ok={bad == 0} blocks={len(blocks)} head={prev}")
sys.exit(0 if bad == 0 else 1)

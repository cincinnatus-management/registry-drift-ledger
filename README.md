# Registry Drift Ledger

A hash-chained, week-by-week record of what changed in the National Provider Identifier (NPI) registry: deactivations, reactivations, new enumerations, and field-level drift to names, credentials, practice addresses, phone numbers, licenses and taxonomies.

Live site: https://cincinnatus-management.github.io/registry-drift-ledger/
Related (same publisher): [UPS/FedEx Surcharge Effective-Date Checker](https://github.com/cincinnatus-management/ups-surcharge-audit) with an opt-in prepaid batch verification API (live beta).

## Why this exists

CMS NPPES publishes a weekly incremental file but only keeps the four most recent weeks on its download page, and the monthly file is a current-state snapshot with no history. A provider whose record changed three weeks ago and again last week looks identical to one that never changed.

Raw weekly files are not secret: the NBER mirror (`data.nber.org/npi/raw/weekly/`) keeps most weeks back to 2015 (52/52 for 2025; 46/47 for 2026 as of December 2026), and the files are byte-identical to CMS's. What has not existed in ready-to-use form is a **reconciled, per-NPI transition history**: one row per NPI per week, with the transition type and the fields that moved, chained so any edit to an old week is detectable, and checkable in a browser against your own roster. That is what this ledger builds, and it keeps building it every week so there is no gap from here on.

## How it works

1. `build_ledger.py` reads every `NPPES_Data_Dissemination_<MMDDYY>_<MMDDYY>_Weekly_V2.zip` in `raw/weekly/`, computes per-week transition statistics, and emits `data/ledger.json`, `ledger.csv` (the full flat record), `latest-summary.json`, and `manifest.json` (source file SHA-256s).
2. `shard_index.py` turns `ledger.csv` into a sharded browser index under `data/shards/`: 1,000 buckets keyed on NPI digits 1-4, each holding only the NPIs in that bucket.
3. Each block stores `prev_hash`; its own `hash` is the SHA-256 of the canonical JSON of the block minus `hash`. Editing any historical block breaks every later one.
4. `verify.py` recomputes the full chain and `verify_shards.py` proves the shard set is lossless (every transition in `ledger.csv` is in exactly one shard, and nothing else is). Both exit non-zero on any mismatch.
5. The static site fetches `ledger.json`, `latest-summary.json` and the small `shards/index.json`, then fetches only the shards a pasted NPI list touches and checks the list entirely in the browser. No list is transmitted anywhere.

With 45 weeks of coverage the old single index was a 46 MB download on every page load; sharded, the page loads about 13 KB and a typical roster check fetches a few shards of 20-175 KB each.

## Reproduce

The source zips are committed under `raw/weekly/` (CMS keeps only the four most recent weekly files on its page, so the repo is the durable copy). To reproduce from source:

```bash
python build_ledger.py
python verify.py
python shard_index.py
python verify_shards.py
```

## Weekly refresh

`refresh.py` is designed to run unattended every week (CMS posts the weekly file on a Monday), or by hand:

```bash
python refresh.py            # fetch, build, verify, shard, verify shards, commit, push
python refresh.py --dry-run  # fetch, build, verify, shard; no commit or push
```

It scrapes the CMS page for the current weekly zips, downloads any that are missing from `raw/weekly/`, rebuilds the ledger, verifies the chain, rebuilds the sharded index, and verifies that too. It pushes **only** when every check passes; any failure exits non-zero with nothing pushed. It commits only what it produced (the rebuilt `data/` and the new zips), never other untracked files.

Scheduling: as of December 2026 the repository has no GitHub Actions workflow; `refresh.py` is run from the operator's machine on the host's scheduler. The script itself has no dependency on where it runs.

**Status:** live site and data current through the week of 2026-11-23. Coverage is calendar-year 2026 (45 weekly blocks) and extends every week.

## Flags in the browser checker

| Flag | Meaning |
|---|---|
| `D` | Deactivated in that week's file |
| `R` | Reactivated in that week's file |
| `N` | Enumeration date falls inside that week (newly enumerated) |
| `U` | Record otherwise updated (name / address / phone / license / taxonomy) |

## Source and license

Source data: CMS NPPES Data Dissemination Files V.2 weekly updates, public domain U.S. Government data, https://download.cms.gov/nppes/NPI_Files.html. Per CMS: issuance of an NPI does not ensure or validate that a provider is licensed or credentialed. Not affiliated with CMS.

Code in this repository is released under the MIT License.

Maintained by Cincinnatus Management LLC, 12060 Trotwood Dr, Austin, TX 78753-6967 — info@cincinnatusmanagement.com


## Inference

Inference supported by [bf16.ai](https://bf16.ai) (1M-context uncensored LLM API · Zero Data Retention)

## Sponsor

This ledger is maintained on company time by Cincinnatus Management LLC. Quarterly sponsorship terms are at <https://cincinnatus-management.github.io/trade-bom-normalizer/sponsor/>.

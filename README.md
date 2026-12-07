# Registry Drift Ledger

A hash-chained, week-by-week record of what changed in the National Provider Identifier (NPI) registry: deactivations, reactivations, new enumerations, and field-level drift to names, credentials, practice addresses, phone numbers, licenses and taxonomies.

Live site: https://cincinnatus-management.github.io/registry-drift-ledger/

## Why this exists

CMS NPPES publishes a weekly incremental file but only keeps the four most recent weeks on its download page, and the monthly file is a current-state snapshot with no history. A provider whose record changed three weeks ago and again last week looks identical to one that never changed. Provider-data owners who need an audit trail of registry drift have nowhere to get it after the window closes. This ledger starts the record and keeps it.

## How it works

1. `build_ledger.py` reads every `NPPES_Data_Dissemination_<MMDDYY>_<MMDDYY>_Weekly_V2.zip` in `raw/weekly/`, computes per-week transition statistics, and emits `docs/data/ledger.json`, `ledger.csv`, `npi-index.json` (compact browser payload), `latest-summary.json`, and `manifest.json` (source file SHA-256s).
2. Each block stores `prev_hash`; its own `hash` is the SHA-256 of the canonical JSON of the block minus `hash`. Editing any historical block breaks every later one.
3. `verify.py` recomputes the full chain and exits non-zero on any mismatch.
4. The static site fetches `ledger.json` and `npi-index.json` and checks a pasted NPI list entirely in the browser. No list is transmitted anywhere.

## Reproduce

The source zips are committed under `raw/weekly/` (CMS keeps only the four most recent weekly files on its page, so the repo is the durable copy). To reproduce from source:

```bash
python build_ledger.py
python verify.py
```

## Weekly refresh

`refresh.py` is designed to run unattended every Wednesday 12:00 UTC via GitHub Actions (`.github/workflows/weekly-refresh.yml`), or by hand:

```bash
python refresh.py            # fetch, build, verify, commit, push
python refresh.py --dry-run  # fetch, build, verify; no commit or push
```

It scrapes the CMS page for the current weekly zips, downloads any that are missing from `raw/weekly/`, rebuilds the ledger, and verifies the chain. It pushes **only** when `verify.py` reports `chain_ok`; any failure exits non-zero with nothing pushed. It commits only what it produced (the rebuilt `data/` and the new zips), never other untracked files. The workflow uses the repository's own `GITHUB_TOKEN` - no personal credentials.

**Status:** the workflow file is not on `main` yet. Pushing it requires a token with the `workflow` scope; until it lands, run `python refresh.py` by hand.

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


## Sponsor

This ledger is maintained on company time by Cincinnatus Management LLC. Quarterly sponsorship terms are at <https://cincinnatus-management.github.io/trade-bom-normalizer/sponsor/>.

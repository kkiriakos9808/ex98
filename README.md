# FEC IE-only PAC donors — 2025-26 House cycle

Extracts aggregated donor totals for Super PACs and hybrid PACs that ran
independent expenditures about **more than one U.S. House candidate** in the
2025-26 cycle (FEC bulk data).

## Qualifying rule

A committee qualifies if any of:
- It supports (Schedule E `support_oppose_indicator='S'`) **≥2 distinct
  House candidates**, OR
- It supports ≥1 House candidate AND opposes (`'O'`) ≥1 *different* House
  candidate.

Committee scope: `committee_type` in `{O, V, W}` — IE-only Super PACs plus
Carey hybrid PACs.

## Outputs

Committed to the repo:

- `data/interim/committees.csv` — every O/V/W committee in `cm26.zip`.
- `data/interim/qualifying_committees.csv` — the 101 committees that meet
  the rule, with totals + supported/opposed candidate lists.
- `data/interim/ie_summary.csv` — long form: one row per
  (committee, candidate, S/O) with total IE amount.
- `data/output/donors_aggregated.csv` — one row per donor (cycle-wide
  totals across all qualifying committees they backed).
- `data/output/donors_by_committee.csv` — long form: one row per
  (donor, recipient committee).

Donor key is `(donor_name, employer, occupation, city, state, zip5)` for
individuals; `giver_committee_id` for committee-to-committee transfers.

## Snapshot of latest run

```
total committees of type O/V/W           : 3,335
Schedule E rows targeting H candidates    : 3,275
qualifying committees (rule above)        : 101
total IE spend by qualifiers              : ~$141.8M
unique donors (aggregated)                : 52,911
top donor (cycle-to-date)                 : Elon Musk, $59.8M across 3 PACs
```

Top 10 donors by total to qualifying committees:

| donor | total | recipient PACs |
|---|---:|---:|
| MUSK, ELON | $59,842,911 | 3 |
| FORIS DAX, INC. | $35,000,000 | 1 |
| AMERICAN ISRAEL PUBLIC AFFAIRS COMMITTEE | $30,000,000 | 1 |
| YASS, JEFF MR. | $29,500,000 | 3 |
| AMERICAN ACTION NETWORK | $24,266,262 | 1 |
| LEADING THE FUTURE | $20,000,000 | 2 |
| LEAGUE OF CONSERVATION VOTERS, INC. | $18,000,000 | 1 |
| YASS, JEFF | $16,000,000 | 1 |
| SECURING AMERICAN GREATNESS, INC. | $13,750,000 | 1 |
| ENERGY TRANSFER LP | $12,500,000 | 1 |

## How to re-run

The pipeline runs against the FEC S3 mirror (no API key required):

```
pip install -r requirements.txt
python fec_extract.py all
```

Or stage-by-stage:

```
python fec_extract.py download    # ~1.7 GB of bulk files into data/raw/
python fec_extract.py committees  # filter cm.txt to O/V/W
python fec_extract.py qualify     # apply rule -> qualifying_committees.csv
python fec_extract.py donors      # aggregate -> donors_aggregated.csv
```

Each stage caches its output; `download` skips files already on disk. Force a
fresh fetch with `--force`.

Cycle freshness: the bulk Schedule E file is refreshed every few days by FEC.
For intraday updates, swap stage 3 to the OpenFEC API (`/v1/schedules/schedule_e/`).

## Data sources

All from the FEC bulk-downloads S3 mirror at:

```
https://cg-519a459a-0ea3-42c2-b7bc-fa1143481f74.s3-us-gov-west-1.amazonaws.com/bulk-downloads/2026/
```

| File | Used for |
|---|---|
| `independent_expenditure_2026.csv` | which committees ran IEs about which candidates |
| `cm26.zip` (cm.txt) | committee names + type filter |
| `cn26.zip` (cn.txt) | candidate name/state/district enrichment |
| `indiv26.zip` (itcont.txt) | individual itemized contributions |
| `pas226.zip` (itpas2.txt) | committee-to-committee transfers |
| `oth26.zip` (itoth.txt) | other receipts (orgs, transfers, etc.) |

## Caveats

- FEC's `itcont.txt` mixes individual donors with some organizational receipts
  filed under `entity_tp='ORG'`; we keep them as-is and tag with `donor_type='I'`.
  You'll see things like "AIPAC" and "AMERICAN ACTION NETWORK" in the
  individual stream.
- Donor names are not fuzzy-matched: `YASS, JEFF MR.` and `YASS, JEFF` are
  separate rows because their employer values differ.
- We drop refund transaction types (TT starting `20*`) but keep all standard
  receipt types (`10*`, `11*`, `15*`, `19`, `22Y`, `24K`/`24Z`, `30`-`32`).
- `index.html` in this repo is an unrelated life-expectancy visualization
  from a previous session and is unrelated to FEC work.

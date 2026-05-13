"""Generate per-topic Markdown sources for NotebookLM upload.

Writes 7 .md files into notebooklm/sources/. Each is a discrete, well-titled
source so NotebookLM can cross-reference them.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "sources"
OUT.mkdir(exist_ok=True)

INTERIM = ROOT.parent / "data" / "interim"
OUTPUT = ROOT.parent / "data" / "output"


def write(name: str, body: str) -> None:
    (OUT / name).write_text(body.strip() + "\n", encoding="utf-8")
    print(f"  wrote {name} ({len(body):,} chars)")


def md_table(df: pd.DataFrame, money_cols: list[str] = (), pct_cols: list[str] = ()) -> str:
    """Render a DataFrame as a GitHub-flavored markdown table."""
    df = df.copy()
    for c in money_cols:
        if c in df.columns:
            df[c] = df[c].map(lambda v: f"${float(v):,.0f}" if pd.notna(v) else "")
    for c in pct_cols:
        if c in df.columns:
            df[c] = df[c].map(lambda v: f"{float(v)*100:.1f}%" if pd.notna(v) else "")
    header = "| " + " | ".join(df.columns) + " |"
    sep = "| " + " | ".join("---" for _ in df.columns) + " |"
    rows = [
        "| " + " | ".join(str(v) if pd.notna(v) else "" for v in r) + " |"
        for r in df.itertuples(index=False, name=None)
    ]
    return "\n".join([header, sep, *rows])


# 1. Project overview ---------------------------------------------------------

write("01_project_overview.md", """
# FEC 2025-26 House IE-only PAC donor extraction — Project overview

## Goal
Identify Super PACs and hybrid PACs (FEC committee types O, V, W) that made
independent expenditures (IEs) in 2025-26 U.S. House races, classify them by
the partisan effect of their House IE spending, and surface aggregated donor
totals for the Dem-aligned subset.

## Cycle
2025-26 (election year 2026; two-year transaction period 2025-01-01 through
2026-12-31). Snapshot date: 2026-05-12.

## Repository
GitHub: `kkiriakos9808/ex98`
Branch: `claude/extract-fec-donor-data-U5Fcl`

## Decisions made up-front (via Q&A)
- **Committee scope.** IE-only Super PACs + Carey hybrid PACs
  (`committee_type` in {O, V, W}).
- **Multi-candidate rule (initial pass).** A committee qualifies if it
  supported >=2 distinct House candidates, OR supported >=1 House candidate
  and opposed >=1 *different* House candidate (Schedule E
  `support_oppose_indicator` = `S` / `O`).
- **Partisan refinement (follow-up).** Classify each committee by the
  partisan effect of its House IE dollars; treat a committee as "Dem-aligned"
  when pro-Dem dollars / total House IE >= 0.90.
- **Donor output.** Aggregated totals per donor across the cycle, not
  per-transaction.
- **Data sources.** Hybrid — bulk FEC files for the heavy data, OpenFEC API
  for metadata enrichment.
- **Execution.** Pipeline runs entirely inside a Linux sandbox; FEC's primary
  host (`www.fec.gov`) was network-firewalled, so the FEC S3 mirror
  (`cg-519a459a-...s3-us-gov-west-1.amazonaws.com`) was used instead.

## What was built
- `fec_extract.py` — CLI pipeline with stages `download / committees / qualify
  / donors / all`.
- `analyze_dem_alignment.py` — partisan-effect classifier + donor aggregation
  for the Dem-aligned subset.
- Output CSVs under `data/interim/` and `data/output/`.
- Bulk raw files cached locally; gitignored (`indiv26.zip` alone is ~1.67 GB).

## How this set of NotebookLM sources fits together
1. **Project overview (this file)** — what and why.
2. **Methodology** — exactly how each number was computed.
3. **Findings summary** — headline counts and threshold sensitivity.
4. **Dem-aligned committees table** — the 92 committees that meet the
   >=90% pro-Dem threshold.
5. **Top donors table** — top 200 individual + org donors with cycle totals.
6. **Caveats and limitations** — what to be careful about.
7. **Data dictionary** — column-by-column reference for every output CSV.
""")


# 2. Methodology --------------------------------------------------------------

write("02_methodology.md", """
# Methodology

## Data sources

All bulk files live under the FEC S3 mirror:
`https://cg-519a459a-0ea3-42c2-b7bc-fa1143481f74.s3-us-gov-west-1.amazonaws.com/bulk-downloads/2026/`

| File | Purpose | Key columns |
|---|---|---|
| `independent_expenditure_2026.csv` | Schedule E IEs | `spe_id` (spender), `cand_id`, `can_office`, `cand_pty_aff`, `sup_opp`, `exp_amo` |
| `cm26.zip` -> `cm.txt` | Committee master | `CMTE_ID`, `CMTE_NM`, `CMTE_TP`, `CMTE_DSGN`, `ORG_TP` |
| `cn26.zip` -> `cn.txt` | Candidate master | `CAND_ID`, `CAND_NAME`, `CAND_PTY_AFFILIATION`, `CAND_OFFICE`, `CAND_OFFICE_ST`, `CAND_OFFICE_DISTRICT` |
| `indiv26.zip` -> `itcont.txt` | Itemized individual contributions | `CMTE_ID` (recipient), `NAME`, `CITY`, `STATE`, `ZIP_CODE`, `EMPLOYER`, `OCCUPATION`, `TRANSACTION_AMT`, `TRANSACTION_TP` |
| `pas226.zip` -> `itpas2.txt` | Committee-to-candidate contributions | `CMTE_ID` (giver), `OTHER_ID` (recipient), `NAME`, `TRANSACTION_AMT` |
| `oth26.zip` -> `itoth.txt` | Misc receipts (org / 501c4 / PAC->Super-PAC transfers) | `CMTE_ID` (filer / recipient), `OTHER_ID`, `NAME`, `TRANSACTION_AMT` |

## Committee scope filter
Keep rows in `cm.txt` where `CMTE_TP` is in {O, V, W}:
- **O** — Independent expenditure-only ("Super PAC").
- **V** — Carey hybrid PAC, qualified.
- **W** — Carey hybrid PAC, nonqualified.

## Partisan-effect classifier (per Schedule E row about a House candidate)
For each row in `independent_expenditure_2026.csv` where `can_office == 'H'`
and `sup_opp` in {S, O}:

| Support/Oppose | Candidate party | Effect |
|---|---|---|
| S | Democratic | pro-D |
| O | Republican | pro-D |
| S | Republican | pro-R |
| O | Democratic | pro-R |
| any | Independent / Other / unknown | other |

Sum `exp_amo` by committee × effect:
- `pro_dem` = sum of pro-D dollars
- `pro_rep` = sum of pro-R dollars
- `other`   = sum of other-effect dollars
- `total_house_ie` = pro_dem + pro_rep + other
- `dem_share` = pro_dem / total_house_ie

Party backfill: ~509 of 3,749 House Schedule E rows had blank `cand_pty_aff`;
these are filled from `cn.txt` `CAND_PTY_AFFILIATION` by `CAND_ID`. A few
candidates remain "INDEPENDENT" or "OTHER" and stay in the "other" bucket.

## Dem-aligned definition
A committee is Dem-aligned when `dem_share >= 0.90`. Sensitivity reported at
0.50, 0.75, 0.90, 0.95, 1.00 so reviewers can see how the count moves.

## Multi-candidate rule (used by the original `qualify` stage, separate from
the Dem-aligned analysis)
For each committee, build:
- `supported = {cand_id where support_oppose_indicator == 'S'}`
- `opposed   = {cand_id where support_oppose_indicator == 'O'}`

Qualifies iff `len(supported) >= 2` OR
`(len(supported) >= 1 AND len(opposed - supported) >= 1)`.

The 101 committees that meet this rule are in
`data/interim/qualifying_committees.csv`. Independent of the Dem-aligned
analysis (which uses the broader "any House IE" baseline of 232 committees).

## Donor aggregation

For each receipt file:
- `itcont.txt` (individuals) — filter to rows where `CMTE_ID` is in the
  target committee set.
- `itpas2.txt` (committee->candidate) — filter to rows where `OTHER_ID` is in
  the target set (committee-to-Super-PAC transfers don't typically appear
  here, see caveats).
- `itoth.txt` (misc) — filter to rows where `CMTE_ID` (filer) is in the
  target set.

Keep only receipt-type transactions (TT prefixes 10-19, 22Y, 24K, 24Z, 30,
31, 32); drop refund types.

Concatenate. Aggregate by donor key:
- Individuals: `(NAME, CITY, STATE, ZIP_CODE[:5], EMPLOYER, OCCUPATION)`,
  `donor_type='I'`.
- Committees (itpas2): `(CMTE_ID_giver,)`, `donor_type='C'`.
- Other (itoth): `(NAME, CITY, STATE)`, `donor_type='O'`.

For each donor compute `total_amount`, `num_contributions`,
`num_recipient_committees`, plus joined `recipient_committee_ids` and names.

## Pipeline stages
```
python fec_extract.py download     # cache bulk files
python fec_extract.py committees   # filter cm.txt to O/V/W
python fec_extract.py qualify      # multi-candidate rule
python fec_extract.py donors       # aggregate per-donor totals
python analyze_dem_alignment.py    # partisan classifier + Dem-aligned donors
```
""")


# 3. Findings summary ---------------------------------------------------------

write("03_findings_summary.md", """
# Findings — Dem-aligned House IE PACs, 2025-26 cycle

## Baseline universe
**232** O/V/W committees made at least one House independent expenditure
(support or oppose) in the 2025-26 cycle.

## Threshold sensitivity
Number of committees by share of House IE dollars that count as pro-Dem
or pro-Rep:

| pro-X share threshold | Dem-aligned | Rep-aligned |
|---|---|---|
| >= 50% | 117 | 86 |
| >= 75% | 102 | 80 |
| **>= 90% (chosen default)** | **92** | 75 |
| >= 95% | 89 | 73 |
| 100%   | 84 | 69 |

## At the chosen >=90% threshold

- **Dem-aligned committees:** 92
- **Total House IE spending by those 92:** $222,609,747
- **Unique donors that funded them this cycle:** 63,156
  - Individuals: 61,803
  - Orgs / other (via `itoth.txt`): 1,353
  - Traditional PACs in `itpas2.txt`: 0 (see caveats — Super PAC inflows
    don't typically appear in this file)

## Where the money goes — top 15 Dem-aligned spenders

| Committee | Type | Total House IE | pro-Dem | pro-Rep | dem_share |
|---|---|---:|---:|---:|---:|
| PROTECT PROGRESS (C00848440) | O | $9,002,217 | $8,946,172 | $56,045 | 99.4% |
| 314 ACTION FUND (C00633248) | W | $5,983,552 | $5,783,552 | $200,000 | 96.7% |
| KENTUCKY 4TH PAC (C00943753) | O | $5,098,000 | $5,098,000 | $0 | 100% |
| STAND FOR NEW YORK PAC (C00936591) | O | $4,699,163 | $4,699,163 | $0 | 100% |
| AFFORDABLE CHICAGO NOW (C00935049) | O | $4,379,243 | $4,379,243 | $0 | 100% |
| YOU CAN PUSH BACK (C00946830) | O | $3,799,200 | $3,799,200 | $0 | 100% |
| LCV VICTORY FUND (C00486845) | O | $2,876,057 | $2,804,680 | $0 | 97.5% |
| AMERICAN PRIORITIES (C00932723) | O | $2,870,073 | $2,870,073 | $0 | 100% |
| AMERICANS 4 SECURITY PAC (C00733352) | O | $2,558,813 | $2,308,813 | $250,000 | 90.2% |
| NEW LEADERSHIP NOW (C00900993) | O | $2,325,277 | $2,207,930 | $117,347 | 95.0% |
| VOTEVETS (C00418897) | V | $2,167,951 | $2,167,951 | $0 | 100% |
| DLGA (C00685719) | W | $1,720,986 | $1,720,986 | $0 | 100% |
| WORKING FAMILIES PARTY PAC (C00606962) | W | $1,680,120 | $1,680,120 | $0 | 100% |
| LEADERS WE DESERVE (C00843110) | W | $1,574,176 | $1,574,176 | $0 | 100% |
| BDA PAC (C00908707) | V | $1,459,381 | $1,459,381 | $0 | 100% |

See the full 92-row list in the **Dem-aligned committees** source.
""")


# 4. Dem-aligned committees table --------------------------------------------

dem = pd.read_csv(OUTPUT / "dem_aligned_committees.csv")
dem = dem.sort_values("total_house_ie", ascending=False).reset_index(drop=True)
dem_table_cols = [
    "spender_committee_id", "CMTE_NM", "CMTE_TP",
    "total_house_ie", "pro_dem", "pro_rep", "other", "dem_share",
    "n_distinct_cands", "n_supported", "n_opposed",
]
dem_for_md = dem[dem_table_cols].rename(columns={
    "spender_committee_id": "CMTE_ID",
    "CMTE_NM": "name",
    "CMTE_TP": "type",
})
dem_md = md_table(
    dem_for_md,
    money_cols=["total_house_ie", "pro_dem", "pro_rep", "other"],
    pct_cols=["dem_share"],
)

write("04_dem_aligned_committees.md", f"""
# Dem-aligned committees (>= 90% pro-Dem share)

All {len(dem)} O/V/W committees whose House IE spending in 2025-26 is at
least 90% pro-Dem (Support-D dollars + Oppose-R dollars / total).

- `type`: O = Super PAC, V = Carey hybrid PAC qualified, W = Carey hybrid
  PAC nonqualified.
- `dem_share`: pro_dem / total_house_ie. A 100% share means every House IE
  dollar from this committee supported a Dem or opposed an R.
- `n_distinct_cands`: distinct House candidates touched (S + O combined).
- `n_supported`: distinct candidates this committee supported.
- `n_opposed`: distinct candidates this committee opposed.

{dem_md}
""")


# 5. Top donors table ---------------------------------------------------------

donors = pd.read_csv(OUTPUT / "dem_aligned_donors_aggregated.csv")
donors = donors.sort_values("total_amount", ascending=False).reset_index(drop=True)
TOP_N = 200
top = donors.head(TOP_N).copy()
top.insert(0, "rank", range(1, len(top) + 1))
top_cols = [
    "rank", "donor_type", "donor_name", "employer", "occupation",
    "city", "state", "total_amount", "num_contributions",
    "num_recipient_committees",
]
top_md = md_table(top[top_cols], money_cols=["total_amount"])

# Also produce a small summary by donor type for context.
totals_by_type = (
    donors.groupby("donor_type")
          .agg(donors=("donor_name", "count"),
               dollars=("total_amount", "sum"))
          .reset_index()
)
totals_by_type["dollars"] = totals_by_type["dollars"].map(lambda v: f"${v:,.0f}")
type_md = md_table(totals_by_type)

write("05_top_donors.md", f"""
# Top {TOP_N} donors to Dem-aligned House IE PACs (2025-26)

Aggregated cycle-to-date totals across the {len(dem):,} Dem-aligned
committees. Donor identity is keyed on (name, city, state, zip5, employer,
occupation) for individuals; on giver CMTE_ID for committees; on (name,
city, state) for other / org. No fuzzy matching is performed.

## Totals by donor type

- `I` = individual (from `itcont.txt`)
- `C` = committee (from `itpas2.txt`)
- `O` = other / organization / 501c4 transfer (from `itoth.txt`)

{type_md}

## Top {TOP_N} donors

{top_md}

For the full {len(donors):,}-row list, see
`data/output/dem_aligned_donors_aggregated.csv` on the branch.
""")


# 6. Caveats ------------------------------------------------------------------

write("06_caveats_and_limitations.md", """
# Caveats and limitations

## Data freshness
The Schedule E bulk file refreshes every few days, not in real time. All
numbers are a snapshot as of the run date (2026-05-12). Late filings,
amendments, and 24/48-hour reports filed after that date are not reflected.

## Party backfill
~509 of 3,749 House Schedule E rows had blank `cand_pty_aff`. These are
filled from `cn.txt` (candidate master) by `CAND_ID`. The handful of
candidates whose party is genuinely "INDEPENDENT" or "OTHER" stay in the
"other" bucket of the partisan classifier rather than being shoehorned into
Dem or Rep.

## Threshold sensitivity
A committee at 89% pro-Dem share would fall just outside the >=90% cutoff
and not be counted in the 92. See the threshold table in the **Findings**
source — at 50% the Dem-aligned count is 117; at 100% it's 84.

## Donor identity
The donor key is exact-match: `(NAME, CITY, STATE, ZIP_CODE[:5], EMPLOYER,
OCCUPATION)` for individuals. No fuzzy matching, so:
- "JOHN SMITH" and "SMITH, JOHN" count as two donors.
- A donor who changed employer mid-cycle splits into two rows.
- Misspelled occupations split rows.

For high-value analysis, name normalization with a tool like dedupe.io
would consolidate further.

## "C" (committee) donor count reads zero
`itpas2.txt` is *contributions from committees to candidates and party
committees*. Transfers from one Super PAC to another, or from a 501c4 to a
Super PAC, are filed on Schedule A line 11c and end up in `itoth.txt`,
which is why those donors land in the "O" (other) bucket instead of "C".

## Committee scope
We include hybrid PACs (V, W) alongside pure Super PACs (O). Pure Super
PACs only would shrink the universe slightly. Traditional PACs (N, Q),
candidate committees (H, S, P), and party committees (X, Y) are excluded.

## "Dem-aligned" is dollar-weighted, not self-declared
This is an inference from the partisan effect of IE spending, not a label
the committee assigns to itself. A committee whose IEs happened to be
balanced (e.g., 50/50 in a contested swing-state primary) shows up below
the threshold even if its donors view it as a Dem-aligned vehicle.

## Network constraints during execution
The Claude Code sandbox couldn't reach `www.fec.gov` or
`api.open.fec.gov` directly (host allowlist returned 403). The FEC's
S3 GovCloud mirror was reachable and was used instead. Both serve
the same files.
""")


# 7. Data dictionary ----------------------------------------------------------

write("07_data_dictionary.md", """
# Data dictionary — output files on the branch

All files live under
`https://github.com/kkiriakos9808/ex98/tree/claude/extract-fec-donor-data-U5Fcl/data/`.

## data/interim/committees.csv (3,335 rows)
Every O/V/W committee from `cm.txt`.
- `CMTE_ID` — FEC committee ID
- `CMTE_NM` — committee name
- `CMTE_TP` — type: O / V / W
- `CMTE_DSGN` — designation (e.g., U = unauthorized, P = principal, etc.)
- `ORG_TP` — sponsoring org type
- (other columns from FEC committee master verbatim)

## data/interim/committee_partisan_alignment.csv (232 rows)
One row per O/V/W committee that filed a Schedule E IE about a House candidate.
- `spender_committee_id`, `CMTE_NM`, `CMTE_TP`
- `pro_dem` — dollars where (Support Dem) or (Oppose Rep)
- `pro_rep` — dollars where (Support Rep) or (Oppose Dem)
- `other`   — dollars where candidate party is Independent / unknown
- `total_house_ie` — sum of the three
- `dem_share` — pro_dem / total_house_ie
- `rep_share` — pro_rep / total_house_ie
- `n_distinct_cands` — distinct House candidates touched
- `n_supported`, `n_opposed` — distinct candidates supported / opposed

## data/interim/ie_summary.csv (540 rows)
Long form: committee x candidate x S/O, for the multi-candidate rule.

## data/interim/qualifying_committees.csv (101 rows)
The 101 committees that pass the multi-candidate rule (>=2 supported OR
>=1 supported + >=1 different opposed). Used by the original donor
aggregation; independent of the Dem-aligned analysis.

## data/output/dem_aligned_committees.csv (92 rows)
Subset of `committee_partisan_alignment.csv` with `dem_share >= 0.90`.
Same columns.

## data/output/dem_aligned_donors_aggregated.csv (63,156 rows)
One row per unique donor across the 92 Dem-aligned committees.
- `donor_type` — I (individual) / C (committee) / O (other/org)
- `donor_name`, `employer`, `occupation`, `city`, `state`, `zip`
- `giver_committee_id` — set only for type C; CMTE_ID of giving committee
- `total_amount` — sum of contributions this cycle
- `num_contributions` — count of receipt rows
- `num_recipient_committees` — distinct Dem-aligned committees that received from this donor
- `recipient_committee_ids` — semicolon-separated FEC IDs
- `recipient_committee_names` — semicolon-separated names

## data/output/dem_aligned_summary.txt
Plain-text headline (cycle counts at each threshold + donor breakdown).

## data/output/donors_aggregated.csv (52,911 rows)
Aggregated donors for the 101 multi-candidate qualifying committees
(union, not just Dem-aligned). Same column shape as
`dem_aligned_donors_aggregated.csv`.

## data/output/donors_by_committee.csv (55,108 rows)
Long form donor x recipient committee (one row per pair) for the multi-
candidate qualifying universe.

## data/output/thread_summary.csv (65 rows)
Section / key / value layout of the entire project summary, suitable for
flat-CSV import to Google Sheets.
""")


print("\nAll sources written to", OUT)

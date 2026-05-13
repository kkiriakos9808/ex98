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

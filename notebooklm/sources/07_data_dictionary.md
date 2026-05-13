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

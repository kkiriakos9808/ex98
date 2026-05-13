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

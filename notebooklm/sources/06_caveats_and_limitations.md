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

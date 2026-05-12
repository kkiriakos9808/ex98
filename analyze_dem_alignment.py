"""Classify O/V/W committees by partisan alignment of their House IE spending,
report counts of Dem-aligned committees + their donors for the 2025-26 cycle.

Inputs (already cached by fec_extract.py download stage):
    data/raw/independent_expenditure_2026.csv
    data/raw/cn.txt, cm.txt, itcont.txt, itpas2.txt, itoth.txt
    data/interim/committees.csv

Outputs:
    data/interim/committee_partisan_alignment.csv   one row per committee with
        pro-D / pro-R / other dollar splits and dem_share.
    data/output/dem_aligned_committees.csv          Dem-aligned subset (>=90%).
    data/output/dem_aligned_donors_aggregated.csv   donor totals across that subset.
    data/output/dem_aligned_summary.txt             headline counts at multiple
        thresholds (50/75/90/95/100% pro-D) for the cycle.

Partisan-effect classification per Schedule E row:
    pro-D  := (sup_opp='S' & DEMOCRATIC PARTY) or (sup_opp='O' & REPUBLICAN PARTY)
    pro-R  := (sup_opp='S' & REPUBLICAN PARTY) or (sup_opp='O' & DEMOCRATIC PARTY)
    other  := anything else (independent / unknown party, or sup_opp blank)
"""

from __future__ import annotations

from pathlib import Path
import pandas as pd

from fec_extract import (
    RAW, INTERIM, OUTPUT,
    CN_COLS, CM_COLS,
    _aggregate_indiv, _aggregate_pas2, _aggregate_oth,
)

DEM_THRESHOLD = 0.90  # default cutoff for "Dem-aligned"


def _load_schedule_e_with_party() -> pd.DataFrame:
    se = pd.read_csv(
        RAW / "independent_expenditure_2026.csv",
        dtype=str, encoding="latin-1", on_bad_lines="warn", low_memory=False,
    )
    se.columns = [c.lower() for c in se.columns]
    se.rename(columns={
        "spe_id": "spender_committee_id",
        "spe_nam": "spender_committee_name",
        "can_office": "cand_office",
        "sup_opp": "support_oppose_indicator",
        "exp_amo": "expenditure_amount",
    }, inplace=True)
    se["expenditure_amount"] = pd.to_numeric(se["expenditure_amount"], errors="coerce").fillna(0.0)

    # Backfill party from cn.txt where Schedule E has it blank.
    cn = pd.read_csv(
        RAW / "cn.txt", sep="|", header=None, names=CN_COLS,
        dtype=str, encoding="latin-1", on_bad_lines="warn",
    )
    cn_party = cn.set_index("CAND_ID")["CAND_PTY_AFFILIATION"].to_dict()
    se["cand_pty_aff"] = se["cand_pty_aff"].where(
        se["cand_pty_aff"].notna() & (se["cand_pty_aff"].str.strip() != ""),
        se["cand_id"].map(cn_party),
    )
    return se


def classify_partisan_effect(se: pd.DataFrame) -> pd.DataFrame:
    """Return one row per spender committee with pro-D / pro-R / other totals."""
    house = se[se["cand_office"].fillna("").str.upper() == "H"].copy()
    house = house[house["support_oppose_indicator"].isin({"S", "O"})]
    party = house["cand_pty_aff"].fillna("").str.upper()
    is_dem = party.str.contains("DEMOCRATIC", regex=False)
    is_rep = party.str.contains("REPUBLICAN", regex=False)
    sup = house["support_oppose_indicator"]

    house["effect"] = "other"
    house.loc[((sup == "S") & is_dem) | ((sup == "O") & is_rep), "effect"] = "pro_dem"
    house.loc[((sup == "S") & is_rep) | ((sup == "O") & is_dem), "effect"] = "pro_rep"

    pivot = (
        house.groupby(["spender_committee_id", "effect"])["expenditure_amount"]
             .sum().unstack(fill_value=0.0)
             .rename_axis(columns=None)
             .reset_index()
    )
    for col in ("pro_dem", "pro_rep", "other"):
        if col not in pivot.columns:
            pivot[col] = 0.0
    pivot["total_house_ie"] = pivot["pro_dem"] + pivot["pro_rep"] + pivot["other"]
    pivot["dem_share"] = pivot["pro_dem"] / pivot["total_house_ie"]
    pivot["rep_share"] = pivot["pro_rep"] / pivot["total_house_ie"]

    # Add multi-candidate stats (S, O, distinct candidates) for context.
    grp = house.groupby("spender_committee_id")
    extras = pd.DataFrame({
        "n_distinct_cands": grp["cand_id"].nunique(),
        "n_supported": grp.apply(lambda g: g.loc[g["support_oppose_indicator"] == "S", "cand_id"].nunique(), include_groups=False),
        "n_opposed":   grp.apply(lambda g: g.loc[g["support_oppose_indicator"] == "O", "cand_id"].nunique(), include_groups=False),
    }).reset_index()
    pivot = pivot.merge(extras, on="spender_committee_id", how="left")
    return pivot


def main() -> int:
    print("Loading Schedule E (+ party backfill from cn.txt)...")
    se = _load_schedule_e_with_party()
    print(f"  total Schedule E rows: {len(se):,}")

    print("Classifying partisan effect per spender committee...")
    align = classify_partisan_effect(se)

    # Restrict to O/V/W committees (Super PAC + hybrid).
    committees = pd.read_csv(INTERIM / "committees.csv", dtype=str)
    ovw = set(committees["CMTE_ID"])
    align = align[align["spender_committee_id"].isin(ovw)].copy()
    align = align.merge(
        committees[["CMTE_ID", "CMTE_NM", "CMTE_TP", "CMTE_DSGN", "ORG_TP"]],
        left_on="spender_committee_id", right_on="CMTE_ID", how="left",
    ).drop(columns=["CMTE_ID"])

    align = align.sort_values("total_house_ie", ascending=False).reset_index(drop=True)
    out_align = INTERIM / "committee_partisan_alignment.csv"
    align.to_csv(out_align, index=False)
    print(f"  per-committee alignment -> {out_align}  ({len(align):,} committees did House IE)")

    # Counts at multiple thresholds.
    print("\n=== Counts of O/V/W committees doing any House IE in 2025-26 ===")
    print(f"  total such committees: {len(align):,}")
    thresholds = [0.50, 0.75, 0.90, 0.95, 1.00]
    rows = []
    for t in thresholds:
        dem = align[align["dem_share"] >= t]
        rep = align[align["rep_share"] >= t]
        rows.append({"threshold": t, "dem_aligned": len(dem), "rep_aligned": len(rep)})
    counts_df = pd.DataFrame(rows)
    print(counts_df.to_string(index=False))

    dem_committees = align[align["dem_share"] >= DEM_THRESHOLD].copy()
    out_dem = OUTPUT / "dem_aligned_committees.csv"
    dem_committees.to_csv(out_dem, index=False)
    print(f"\nDem-aligned (>= {DEM_THRESHOLD:.0%} pro-D share) committees: {len(dem_committees):,}")
    print(f"  -> {out_dem}")

    # Aggregate donors across the Dem-aligned subset using existing helpers.
    qual_ids = set(dem_committees["spender_committee_id"])
    print(f"\nAggregating donors across {len(qual_ids):,} Dem-aligned committees...")
    parts = [
        _aggregate_indiv(qual_ids),
        _aggregate_pas2(qual_ids),
        _aggregate_oth(qual_ids),
    ]
    receipts = pd.concat(parts, ignore_index=True)
    cmte_name = pd.read_csv(INTERIM / "committees.csv", dtype=str).set_index("CMTE_ID")["CMTE_NM"].to_dict()
    receipts["recipient_committee_name"] = receipts["recipient_committee_id"].map(cmte_name)

    by_committee = (
        receipts.groupby([
            "donor_type", "donor_name", "employer", "occupation",
            "city", "state", "zip", "giver_committee_id",
            "recipient_committee_id", "recipient_committee_name",
        ], dropna=False, as_index=False)
        .agg(amount=("amount", "sum"), num_contributions=("amount", "size"))
    )

    def _join_unique(s: pd.Series) -> str:
        seen: dict[str, None] = {}
        for v in s:
            if pd.isna(v) or v == "":
                continue
            seen.setdefault(str(v), None)
        return ";".join(seen)

    donors = (
        by_committee.groupby([
            "donor_type", "donor_name", "employer", "occupation",
            "city", "state", "zip", "giver_committee_id",
        ], dropna=False, as_index=False)
        .agg(
            total_amount=("amount", "sum"),
            num_contributions=("num_contributions", "sum"),
            num_recipient_committees=("recipient_committee_id", "nunique"),
            recipient_committee_ids=("recipient_committee_id", _join_unique),
            recipient_committee_names=("recipient_committee_name", _join_unique),
        )
        .sort_values("total_amount", ascending=False)
        .reset_index(drop=True)
    )
    out_donors = OUTPUT / "dem_aligned_donors_aggregated.csv"
    donors.to_csv(out_donors, index=False)
    print(f"  -> {out_donors}  ({len(donors):,} unique donor rows)")

    # Donor counts by type.
    print("\nDonor counts (Dem-aligned subset):")
    print(f"  total unique donors: {len(donors):,}")
    by_type = donors["donor_type"].value_counts().to_dict()
    print(f"    individuals (I): {by_type.get('I', 0):,}")
    print(f"    committees  (C): {by_type.get('C', 0):,}")
    print(f"    other/org   (O): {by_type.get('O', 0):,}")
    print(f"  total dollars contributed: ${donors['total_amount'].sum():,.0f}")

    # Headline summary file.
    summary_path = OUTPUT / "dem_aligned_summary.txt"
    with summary_path.open("w") as f:
        f.write("FEC 2025-26 cycle — IE-only / hybrid PACs (committee_type O/V/W)\n")
        f.write("doing House independent expenditures, classified by partisan effect\n\n")
        f.write(f"Total O/V/W committees with any House IE: {len(align):,}\n\n")
        f.write("Counts at pro-D share threshold:\n")
        f.write(counts_df.to_string(index=False))
        f.write("\n\n")
        f.write(f"Dem-aligned (>= {DEM_THRESHOLD:.0%}): {len(dem_committees):,} committees\n")
        f.write(f"Donors across those committees: {len(donors):,} unique\n")
        f.write(f"  individuals: {by_type.get('I', 0):,}\n")
        f.write(f"  committees:  {by_type.get('C', 0):,}\n")
        f.write(f"  other/org:   {by_type.get('O', 0):,}\n")
        f.write(f"Total donated: ${donors['total_amount'].sum():,.0f}\n")
    print(f"\nSummary written to {summary_path}")

    # Preview top Dem-aligned committees.
    with pd.option_context("display.max_columns", None, "display.width", 200,
                           "display.float_format", "{:,.0f}".format):
        print("\nTop 15 Dem-aligned committees by House IE spending:")
        cols = ["spender_committee_id", "CMTE_NM", "CMTE_TP",
                "total_house_ie", "pro_dem", "pro_rep", "dem_share",
                "n_supported", "n_opposed"]
        print(dem_committees.head(15)[cols].to_string(index=False))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

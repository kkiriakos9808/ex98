"""Extract donor totals for IE-only / hybrid PACs that backed multiple House
candidates in the 2025-26 cycle.

Stages (each is a CLI subcommand and caches output):

    download    fetch bulk FEC files from S3 mirror into data/raw/
    committees  filter cm.txt to committee_type in {O,V,W}
    qualify     apply the multi-House-candidate rule -> qualifying_committees.csv
    donors      aggregate per-donor totals -> donors_aggregated.csv
    all         run the above in order

Qualifying rule (from plan):
    A committee qualifies if it filed Schedule E independent expenditures
    referencing 2+ distinct House candidates with support_oppose_indicator='S',
    OR if it supported >=1 H candidate AND opposed >=1 *different* H candidate.

Data is the FEC S3 mirror (fec.gov hosts are not reachable from some sandboxes):
    https://cg-519a459a-0ea3-42c2-b7bc-fa1143481f74.s3-us-gov-west-1.amazonaws.com/bulk-downloads/2026/
"""

from __future__ import annotations

import argparse
import sys
import time
import zipfile
from pathlib import Path

import pandas as pd
import requests
from tqdm import tqdm

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
OUTPUT = ROOT / "data" / "output"

BASE_URL = (
    "https://cg-519a459a-0ea3-42c2-b7bc-fa1143481f74"
    ".s3-us-gov-west-1.amazonaws.com/bulk-downloads/2026"
)

FILES = {
    "schedule_e": "independent_expenditure_2026.csv",
    "cm": "cm26.zip",
    "cn": "cn26.zip",
    "indiv": "indiv26.zip",
    "pas2": "pas226.zip",
    "oth": "oth26.zip",
}

# FEC committee master columns
# https://www.fec.gov/campaign-finance-data/committee-master-file-description/
CM_COLS = [
    "CMTE_ID", "CMTE_NM", "TRES_NM", "CMTE_ST1", "CMTE_ST2", "CMTE_CITY",
    "CMTE_ST", "CMTE_ZIP", "CMTE_DSGN", "CMTE_TP", "CMTE_PTY_AFFILIATION",
    "CMTE_FILING_FREQ", "ORG_TP", "CONNECTED_ORG_NM", "CAND_ID",
]

# Candidate master columns
# https://www.fec.gov/campaign-finance-data/candidate-master-file-description/
CN_COLS = [
    "CAND_ID", "CAND_NAME", "CAND_PTY_AFFILIATION", "CAND_ELECTION_YR",
    "CAND_OFFICE_ST", "CAND_OFFICE", "CAND_OFFICE_DISTRICT", "CAND_ICI",
    "CAND_STATUS", "CAND_PCC", "CAND_ST1", "CAND_ST2", "CAND_CITY",
    "CAND_ST", "CAND_ZIP",
]

# Individuals (itcont.txt) columns
# https://www.fec.gov/campaign-finance-data/contributions-individuals-file-description/
INDIV_COLS = [
    "CMTE_ID", "AMNDT_IND", "RPT_TP", "TRANSACTION_PGI", "IMAGE_NUM",
    "TRANSACTION_TP", "ENTITY_TP", "NAME", "CITY", "STATE", "ZIP_CODE",
    "EMPLOYER", "OCCUPATION", "TRANSACTION_DT", "TRANSACTION_AMT",
    "OTHER_ID", "TRAN_ID", "FILE_NUM", "MEMO_CD", "MEMO_TEXT", "SUB_ID",
]

# pas2 (itpas2.txt) committee->committee/candidate columns
# https://www.fec.gov/campaign-finance-data/contributions-committees-candidates-file-description/
PAS2_COLS = [
    "CMTE_ID", "AMNDT_IND", "RPT_TP", "TRANSACTION_PGI", "IMAGE_NUM",
    "TRANSACTION_TP", "ENTITY_TP", "NAME", "CITY", "STATE", "ZIP_CODE",
    "EMPLOYER", "OCCUPATION", "TRANSACTION_DT", "TRANSACTION_AMT",
    "OTHER_ID", "CAND_ID", "TRAN_ID", "FILE_NUM", "MEMO_CD", "MEMO_TEXT",
    "SUB_ID",
]

# oth (itoth.txt) misc receipts (orgs, transfers, 501c4, etc.)
# https://www.fec.gov/campaign-finance-data/any-transaction-from-one-committee-to-another-file-description/
# Same as PAS2 but without CAND_ID (21 cols vs 22).
OTH_COLS = [
    "CMTE_ID", "AMNDT_IND", "RPT_TP", "TRANSACTION_PGI", "IMAGE_NUM",
    "TRANSACTION_TP", "ENTITY_TP", "NAME", "CITY", "STATE", "ZIP_CODE",
    "EMPLOYER", "OCCUPATION", "TRANSACTION_DT", "TRANSACTION_AMT",
    "OTHER_ID", "TRAN_ID", "FILE_NUM", "MEMO_CD", "MEMO_TEXT", "SUB_ID",
]

# Receipt transaction types we keep as "donations to the recipient".
# Source: https://www.fec.gov/campaign-finance-data/transaction-type-code-descriptions/
# 10-19  contributions (10, 11, 15, 15C, 15E, 15J, 15T, 15Z, 16C, 16F, etc.)
# 19, 22Y, 24K, 24Z (PAC to PAC), 30/31/32 (party/other transfers), etc.
# Drop refunds (20*) and offsets to operating expenditures.
RECEIPT_TT_PREFIXES = ("10", "11", "12", "13", "14", "15", "16", "17", "18", "19",
                       "22Y", "24K", "24Z", "30", "31", "32")

# Hard-coded sanity check for qualifying set
EXPECTED_QUALIFIERS = {
    "C00504530": "CONGRESSIONAL LEADERSHIP FUND",
    "C00487470": "CLUB FOR GROWTH ACTION",
}


# ---------- helpers ----------

def _ensure_dirs() -> None:
    for p in (RAW, INTERIM, OUTPUT):
        p.mkdir(parents=True, exist_ok=True)


def _download(url: str, dest: Path, force: bool = False) -> None:
    if dest.exists() and not force:
        print(f"  cached: {dest.name} ({dest.stat().st_size:,} bytes)")
        return
    print(f"  fetching {url}")
    headers = {"User-Agent": "fec-research-script/1.0"}
    with requests.get(url, headers=headers, stream=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("Content-Length", 0))
        tmp = dest.with_suffix(dest.suffix + ".part")
        with tmp.open("wb") as f, tqdm(
            total=total, unit="B", unit_scale=True, unit_divisor=1024,
            desc=dest.name, mininterval=1.0,
        ) as bar:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
                bar.update(len(chunk))
        tmp.rename(dest)


def _extract_zip(zip_path: Path) -> Path:
    """Extract a single-file FEC zip; return the extracted .txt path."""
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if n.endswith(".txt")]
        if not names:
            raise RuntimeError(f"no .txt inside {zip_path}")
        member = names[0]
        out = RAW / member
        if not out.exists():
            print(f"  extracting {zip_path.name} -> {member}")
            zf.extract(member, RAW)
        return out


# ---------- stages ----------

def stage_download(force: bool = False) -> None:
    _ensure_dirs()
    print("[1/4] download")
    for key, name in FILES.items():
        _download(f"{BASE_URL}/{name}", RAW / name, force=force)
    for key in ("cm", "cn", "indiv", "pas2", "oth"):
        _extract_zip(RAW / FILES[key])


def stage_committees() -> pd.DataFrame:
    _ensure_dirs()
    print("[2/4] committees")
    cm = pd.read_csv(
        RAW / "cm.txt",
        sep="|",
        header=None,
        names=CM_COLS,
        dtype=str,
        encoding="latin-1",
        on_bad_lines="warn",
    )
    keep = cm[cm["CMTE_TP"].isin({"O", "V", "W"})].copy()
    out = INTERIM / "committees.csv"
    keep.to_csv(out, index=False)
    print(f"  {len(cm):,} total committees, {len(keep):,} of type O/V/W -> {out}")
    return keep


def stage_qualify(committees: pd.DataFrame | None = None) -> pd.DataFrame:
    _ensure_dirs()
    print("[3/4] qualify")
    if committees is None:
        committees = pd.read_csv(INTERIM / "committees.csv", dtype=str)
    cn = pd.read_csv(
        RAW / "cn.txt",
        sep="|",
        header=None,
        names=CN_COLS,
        dtype=str,
        encoding="latin-1",
        on_bad_lines="warn",
    )
    cand_name = cn.set_index("CAND_ID")["CAND_NAME"].to_dict()
    cand_state = cn.set_index("CAND_ID")["CAND_OFFICE_ST"].to_dict()
    cand_district = cn.set_index("CAND_ID")["CAND_OFFICE_DISTRICT"].to_dict()

    # Schedule E bulk CSV uses Form-F24 short column names; map them to our internal names.
    # Header: cand_id, cand_name, spe_id (spender), spe_nam, ele_type, can_office_state,
    #         can_office_dis, can_office, cand_pty_aff, exp_amo, exp_date, agg_amo, sup_opp,
    #         pur, pay, file_num, amndt_ind, tran_id, image_num, receipt_dat, fec_election_yr,
    #         prev_file_num, dissem_dt
    se = pd.read_csv(
        RAW / "independent_expenditure_2026.csv",
        dtype=str,
        encoding="latin-1",
        on_bad_lines="warn",
        low_memory=False,
    )
    se.columns = [c.lower() for c in se.columns]
    se.rename(columns={
        "spe_id": "spender_committee_id",
        "spe_nam": "spender_committee_name",
        "can_office": "cand_office",
        "sup_opp": "support_oppose_indicator",
        "exp_amo": "expenditure_amount",
        "exp_date": "expenditure_date",
    }, inplace=True)
    se["expenditure_amount"] = pd.to_numeric(se["expenditure_amount"], errors="coerce").fillna(0.0)

    target_committees = set(committees["CMTE_ID"])
    se = se[se["cand_office"].fillna("").str.upper() == "H"]
    se = se[se["spender_committee_id"].isin(target_committees)]
    se = se[se["support_oppose_indicator"].isin({"S", "O"})]
    print(f"  Schedule E rows targeting H candidates by O/V/W committees: {len(se):,}")

    # long-form: committee x candidate x S/O totals
    summary = (
        se.groupby(["spender_committee_id", "cand_id", "support_oppose_indicator"], dropna=False)
          .agg(amount=("expenditure_amount", "sum"), rows=("expenditure_amount", "size"))
          .reset_index()
    )
    summary["cand_name"] = summary["cand_id"].map(cand_name)
    summary["cand_state"] = summary["cand_id"].map(cand_state)
    summary["cand_district"] = summary["cand_id"].map(cand_district)
    summary.rename(columns={"spender_committee_id": "CMTE_ID"}, inplace=True)
    summary = summary.merge(committees[["CMTE_ID", "CMTE_NM", "CMTE_TP"]], on="CMTE_ID", how="left")
    summary.to_csv(INTERIM / "ie_summary.csv", index=False)

    # qualifying rule
    rows = []
    for cmte_id, grp in se.groupby("spender_committee_id"):
        supported = set(grp.loc[grp["support_oppose_indicator"] == "S", "cand_id"].dropna())
        opposed = set(grp.loc[grp["support_oppose_indicator"] == "O", "cand_id"].dropna())
        opposed_distinct = opposed - supported
        qualifies = (len(supported) >= 2) or (len(supported) >= 1 and len(opposed_distinct) >= 1)
        if not qualifies:
            continue
        rows.append({
            "CMTE_ID": cmte_id,
            "total_ie_amount": float(grp["expenditure_amount"].sum()),
            "n_supported_candidates": len(supported),
            "n_opposed_candidates": len(opposed),
            "n_opposed_distinct_from_supported": len(opposed_distinct),
            "supported_cand_ids": ";".join(sorted(supported)),
            "opposed_cand_ids": ";".join(sorted(opposed)),
            "supported_cand_names": ";".join(sorted(filter(None, (cand_name.get(c) for c in supported)))),
            "opposed_cand_names": ";".join(sorted(filter(None, (cand_name.get(c) for c in opposed)))),
        })

    qual = pd.DataFrame(rows)
    qual = qual.merge(committees[["CMTE_ID", "CMTE_NM", "CMTE_TP", "CMTE_DSGN", "ORG_TP"]],
                      on="CMTE_ID", how="left")
    qual = qual.sort_values("total_ie_amount", ascending=False).reset_index(drop=True)
    out = INTERIM / "qualifying_committees.csv"
    qual.to_csv(out, index=False)
    print(f"  qualifying committees: {len(qual):,} -> {out}")

    # sanity check
    qualset = set(qual["CMTE_ID"])
    for cid, nm in EXPECTED_QUALIFIERS.items():
        flag = "OK" if cid in qualset else "MISSING (warn)"
        print(f"    sanity {cid} {nm}: {flag}")
    return qual


def _aggregate_indiv(qualifying: set[str]) -> pd.DataFrame:
    print("  indiv.txt (chunked)")
    rows: list[pd.DataFrame] = []
    iterator = pd.read_csv(
        RAW / "itcont.txt",
        sep="|",
        header=None,
        names=INDIV_COLS,
        dtype=str,
        encoding="latin-1",
        on_bad_lines="warn",
        chunksize=500_000,
        low_memory=False,
    )
    for i, chunk in enumerate(iterator):
        chunk = chunk[chunk["CMTE_ID"].isin(qualifying)]
        if chunk.empty:
            continue
        chunk = chunk[chunk["TRANSACTION_TP"].fillna("").str.startswith(RECEIPT_TT_PREFIXES)]
        if chunk.empty:
            continue
        chunk["TRANSACTION_AMT"] = pd.to_numeric(chunk["TRANSACTION_AMT"], errors="coerce").fillna(0.0)
        keep = chunk[[
            "CMTE_ID", "NAME", "CITY", "STATE", "ZIP_CODE",
            "EMPLOYER", "OCCUPATION", "TRANSACTION_AMT",
        ]].copy()
        keep["ZIP5"] = keep["ZIP_CODE"].fillna("").str.slice(0, 5)
        rows.append(keep)
        if (i + 1) % 10 == 0:
            print(f"    chunk {i+1}: matches so far = {sum(len(r) for r in rows):,}")
    if not rows:
        return pd.DataFrame(columns=[
            "donor_type", "donor_name", "employer", "occupation", "city", "state", "zip",
            "giver_committee_id", "recipient_committee_id", "amount",
        ])
    df = pd.concat(rows, ignore_index=True)
    df["donor_type"] = "I"
    df.rename(columns={
        "NAME": "donor_name",
        "EMPLOYER": "employer",
        "OCCUPATION": "occupation",
        "CITY": "city",
        "STATE": "state",
        "ZIP5": "zip",
        "TRANSACTION_AMT": "amount",
        "CMTE_ID": "recipient_committee_id",
    }, inplace=True)
    df["giver_committee_id"] = ""
    return df[[
        "donor_type", "donor_name", "employer", "occupation", "city", "state", "zip",
        "giver_committee_id", "recipient_committee_id", "amount",
    ]]


def _aggregate_pas2(qualifying: set[str]) -> pd.DataFrame:
    print("  pas2.txt")
    df = pd.read_csv(
        RAW / "itpas2.txt",
        sep="|",
        header=None,
        names=PAS2_COLS,
        dtype=str,
        encoding="latin-1",
        on_bad_lines="warn",
        low_memory=False,
    )
    df = df[df["OTHER_ID"].isin(qualifying)]
    df = df[df["TRANSACTION_TP"].fillna("").str.startswith(RECEIPT_TT_PREFIXES)]
    if df.empty:
        return pd.DataFrame(columns=[
            "donor_type", "donor_name", "employer", "occupation", "city", "state", "zip",
            "giver_committee_id", "recipient_committee_id", "amount",
        ])
    df["TRANSACTION_AMT"] = pd.to_numeric(df["TRANSACTION_AMT"], errors="coerce").fillna(0.0)
    df["donor_type"] = "C"
    df["ZIP5"] = df["ZIP_CODE"].fillna("").str.slice(0, 5)
    df.rename(columns={
        "NAME": "donor_name",
        "EMPLOYER": "employer",
        "OCCUPATION": "occupation",
        "CITY": "city",
        "STATE": "state",
        "ZIP5": "zip",
        "TRANSACTION_AMT": "amount",
        "CMTE_ID": "giver_committee_id",
        "OTHER_ID": "recipient_committee_id",
    }, inplace=True)
    return df[[
        "donor_type", "donor_name", "employer", "occupation", "city", "state", "zip",
        "giver_committee_id", "recipient_committee_id", "amount",
    ]]


def _aggregate_oth(qualifying: set[str]) -> pd.DataFrame:
    print("  oth.txt (chunked)")
    # itoth recipient context: filer is CMTE_ID; OTHER_ID is "other" party.
    # Keep rows where the qualifying committee is the FILER (i.e. recipient of
    # the misc receipt), matching how indiv.txt is structured.
    rows: list[pd.DataFrame] = []
    iterator = pd.read_csv(
        RAW / "itoth.txt",
        sep="|",
        header=None,
        names=OTH_COLS,
        dtype=str,
        encoding="latin-1",
        on_bad_lines="warn",
        chunksize=500_000,
        low_memory=False,
    )
    for i, chunk in enumerate(iterator):
        chunk = chunk[chunk["CMTE_ID"].isin(qualifying)]
        if chunk.empty:
            continue
        chunk = chunk[chunk["TRANSACTION_TP"].fillna("").str.startswith(RECEIPT_TT_PREFIXES)]
        if chunk.empty:
            continue
        chunk["TRANSACTION_AMT"] = pd.to_numeric(chunk["TRANSACTION_AMT"], errors="coerce").fillna(0.0)
        keep = chunk[[
            "CMTE_ID", "OTHER_ID", "NAME", "CITY", "STATE", "ZIP_CODE",
            "EMPLOYER", "OCCUPATION", "TRANSACTION_AMT",
        ]].copy()
        keep["ZIP5"] = keep["ZIP_CODE"].fillna("").str.slice(0, 5)
        rows.append(keep)
        if (i + 1) % 5 == 0:
            print(f"    chunk {i+1}: matches so far = {sum(len(r) for r in rows):,}")
    if not rows:
        return pd.DataFrame(columns=[
            "donor_type", "donor_name", "employer", "occupation", "city", "state", "zip",
            "giver_committee_id", "recipient_committee_id", "amount",
        ])
    df = pd.concat(rows, ignore_index=True)
    df["donor_type"] = "O"
    df.rename(columns={
        "NAME": "donor_name",
        "EMPLOYER": "employer",
        "OCCUPATION": "occupation",
        "CITY": "city",
        "STATE": "state",
        "ZIP5": "zip",
        "TRANSACTION_AMT": "amount",
        "OTHER_ID": "giver_committee_id",
        "CMTE_ID": "recipient_committee_id",
    }, inplace=True)
    return df[[
        "donor_type", "donor_name", "employer", "occupation", "city", "state", "zip",
        "giver_committee_id", "recipient_committee_id", "amount",
    ]]


def stage_donors(qualifying_df: pd.DataFrame | None = None) -> pd.DataFrame:
    _ensure_dirs()
    print("[4/4] donors")
    if qualifying_df is None:
        qualifying_df = pd.read_csv(INTERIM / "qualifying_committees.csv", dtype=str)
    qualifying = set(qualifying_df["CMTE_ID"])
    committees = pd.read_csv(INTERIM / "committees.csv", dtype=str)
    cmte_name = committees.set_index("CMTE_ID")["CMTE_NM"].to_dict()

    parts = [
        _aggregate_indiv(qualifying),
        _aggregate_pas2(qualifying),
        _aggregate_oth(qualifying),
    ]
    receipts = pd.concat(parts, ignore_index=True)
    receipts["recipient_committee_name"] = receipts["recipient_committee_id"].map(cmte_name)

    # long-form donor x recipient (one row per source row, but at this point each is a receipt)
    by_committee = (
        receipts
        .groupby([
            "donor_type", "donor_name", "employer", "occupation",
            "city", "state", "zip", "giver_committee_id",
            "recipient_committee_id", "recipient_committee_name",
        ], dropna=False, as_index=False)
        .agg(amount=("amount", "sum"), num_contributions=("amount", "size"))
        .sort_values("amount", ascending=False)
    )
    by_committee.to_csv(OUTPUT / "donors_by_committee.csv", index=False)
    print(f"  donors_by_committee.csv rows: {len(by_committee):,}")

    # aggregated: one row per donor
    def _join_unique(series: pd.Series) -> str:
        seen: dict[str, None] = {}
        for v in series:
            if pd.isna(v) or v == "":
                continue
            seen.setdefault(str(v), None)
        return ";".join(seen.keys())

    grouped = (
        by_committee
        .groupby([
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
    out = OUTPUT / "donors_aggregated.csv"
    grouped.to_csv(out, index=False)
    print(f"  donors_aggregated.csv rows: {len(grouped):,} -> {out}")

    # quick top-20 preview to stdout
    preview_cols = ["donor_type", "donor_name", "total_amount", "num_contributions",
                    "num_recipient_committees", "employer", "occupation", "state"]
    with pd.option_context("display.max_columns", None, "display.width", 200,
                           "display.float_format", "{:,.2f}".format):
        print("\nTop 20 donors by total_amount:")
        print(grouped.head(20)[preview_cols].to_string(index=False))

    return grouped


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["download", "committees", "qualify", "donors", "all"])
    p.add_argument("--force", action="store_true", help="re-download even if cached")
    args = p.parse_args(argv)

    t0 = time.time()
    if args.stage == "download":
        stage_download(force=args.force)
    elif args.stage == "committees":
        stage_committees()
    elif args.stage == "qualify":
        stage_qualify()
    elif args.stage == "donors":
        stage_donors()
    elif args.stage == "all":
        stage_download(force=args.force)
        cm = stage_committees()
        qual = stage_qualify(cm)
        stage_donors(qual)
    print(f"\ndone in {time.time() - t0:,.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

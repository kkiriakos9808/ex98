"""Snapshot the highest-value page-level hits from Internet Archive locally."""
from __future__ import annotations
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from search_utils import USER_AGENT, safe_filename

OUT = Path("vastine_search/phase6_authorship/source_pages")
OUT.mkdir(parents=True, exist_ok=True)
META = Path("vastine_search/phase6_authorship/source_pages/index.txt")

# (identifier, hit_term, note)
ITEMS = [
    ("sim_armed-forces-journal_1951-03-17_88_29",
     "John E Vastine",
     "Birth of daughter Deborah Sue, USAFH Scott AFB, 9 Mar 1951"),
    ("sim_armed-forces-journal_1952-09-13_90_2",
     "Vastine, John E",
     "Promotion / transfer list"),
    ("sim_armed-forces-journal_1953-11-07_91_10",
     "Vastine, John E",
     "Promotion / transfer list"),
    ("sim_armed-forces-journal_1964-11-21_102_12",
     "VASTINE, J E",
     "Promotion list (likely to Lt Col)"),
    ("sim_air-force-times_1966-11-30_27_16",
     "Vastine John E",
     "Vietnam unit (4th Air Commando Sq.) coverage referencing him"),
    ("sim_air-force-times_1967-06-07_27_43",
     "J E Vastine",
     "Vietnam → Bolling AFB transfer + daughter Vastine-Kennedy marriage"),
    ("sim_air-force-times_1967-10-11_28_9",
     "John E. Vastine",
     "Lt. Col. Vastine (also Air Medal); 4th Air Commando Sq. C-47 service confirmed"),
    ("sim_air-force-times_1969-08-13_30_1",
     "J E Vastine",
     "Transfer to APO SF 96301 (Saigon/Tan Son Nhut area)"),
    ("sim_air-force-times_1970-04-29_30_38",
     "Vastine J E",
     "'currently serving as temporary' role"),
    ("telephonedirecto1964unit",
     "Vastine J E Maj AFOCE 5D400 Pnt",
     "Pentagon room 5D400, AFOCE Asst Exec; the major-rank Pentagon assignment"),
    ("telephonedirecto1965unit",
     "Vastine J E Maj AFOCE 5D400 Pnt",
     "Pentagon room 5D400, AFOCE Project Engineer"),
    ("us_congress_83",
     "John E. Vastine, AO1911620",
     "Senate confirmation/officer-promotion list, original serial AO1911620"),
    ("airforceregister1954wash",
     "VASTINE JOHN E 24458 A",
     "Air Force Register 1954, lists his serial 24458A as 1LT"),
    ("airforceregister1955wash",
     "VASTINE JOHN E 24458 A",
     "Air Force Register 1955"),
    ("airforceregister1956wash",
     "VASTINE JOHN E",
     "Air Force Register 1956 (during Northeast Air Command/Pepperrell tour)"),
    ("airforceregister1957wash",
     "VASTINE JOHN E",
     "Air Force Register 1957 (during 64th Air Division Pepperrell tour)"),
    ("per_washington-post_1974-10-12_311",
     "J. E. Vastine",
     "Post-retirement real estate transaction"),
    ("congressionalrec99aunit",
     "John E. Vastlne, AO1911620",
     "Congressional Record vol. 99 - serial number listed in confirmation"),
]


def fetch_metadata_url(ident: str) -> str:
    return f"https://archive.org/details/{ident}"


def fetch_djvu_url(ident: str) -> str:
    """Find the _djvu.txt for an item via its metadata."""
    r = requests.get(
        f"https://archive.org/metadata/{ident}",
        headers={"User-Agent": USER_AGENT}, timeout=60,
    )
    d = r.json()
    for f in d.get("files", []):
        n = f.get("name", "")
        if n.endswith("_djvu.txt"):
            return f"https://archive.org/download/{ident}/{n}"
    return ""


def main():
    lines = [
        "# Source pages snapshot index",
        "",
        "Each row records: IA identifier, hit term, brief note, and local files saved.",
        "",
    ]
    for ident, term, note in ITEMS:
        details = fetch_metadata_url(ident)
        djvu = fetch_djvu_url(ident)
        local_path = ""
        if djvu:
            try:
                r = requests.get(
                    djvu, headers={"User-Agent": USER_AGENT}, timeout=120,
                )
                if r.status_code == 200:
                    name = safe_filename(djvu)
                    out = OUT / name
                    out.write_text(r.text, encoding="utf-8", errors="replace")
                    local_path = str(out)
                    print(f"OK   {ident}: {len(r.text)} chars")
                else:
                    print(f"FAIL {ident}: {r.status_code}")
            except Exception as e:
                print(f"ERR  {ident}: {e}")
        time.sleep(1.0)
        lines.append(f"## {ident}")
        lines.append(f"- IA details page: {details}")
        lines.append(f"- djvu.txt: {djvu or 'NOT FOUND'}")
        lines.append(f"- hit term: `{term}`")
        lines.append(f"- note: {note}")
        if local_path:
            lines.append(f"- local file: `{local_path}`")
        lines.append("")
    META.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nIndex written to {META}")


if __name__ == "__main__":
    main()

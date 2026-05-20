"""Phase 6: Authorship / signature search.

Goal: find any document John Edward Vastine authored, signed, drafted, or
appears in as a signatory/responsible officer (not just UFO context).

Strategy:
  1) Internet Archive: query the FTS API for phrases that signal authorship
     near "Vastine" tokens — e.g. "signed:", "by John E. Vastine", "Vastine, John",
     "/s/ Vastine", "Vastine,\nLt Col", etc.
  2) Internet Archive metadata: creator:Vastine / author:Vastine
  3) Govinfo.gov public search for "Vastine" in the Congressional Record /
     Federal Register (publicly indexed, no login).
  4) Library of Congress (loc.gov) catalog search for Vastine as author.
  5) Google Scholar / Books we cannot programmatically query without API keys
     — we'll note this in the search log.
"""
from __future__ import annotations
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from search_utils import RateLimiter, USER_AGENT, append_jsonl

BASE = Path("vastine_search/phase6_authorship")
BASE.mkdir(parents=True, exist_ok=True)
LOG = BASE / "phase6.jsonl"
HITS = BASE / "hits.jsonl"


def ia_fts(q: str, size: int = 50) -> dict:
    r = requests.get(
        "https://be-api.us.archive.org/ia-pub-fts-api",
        params={"q": q, "size": size}, timeout=45,
        headers={"User-Agent": USER_AGENT},
    )
    return r.json()


def ia_adv(q: str, fl: list[str], rows: int = 50) -> dict:
    params = [("q", q), ("rows", str(rows)), ("output", "json")]
    for f in fl:
        params.append(("fl[]", f))
    r = requests.get(
        "https://archive.org/advancedsearch.php",
        params=params, timeout=45,
        headers={"User-Agent": USER_AGENT},
    )
    return r.json()


def main():
    rate = RateLimiter(min_gap=1.0)
    print("[phase6] author/signature search via Internet Archive FTS", flush=True)

    # IA full-text queries that hint at authorship
    author_queries = [
        '"Vastine, John"',
        '"Vastine, J E"',
        '"Vastine, J. E."',
        '"by Lt Col Vastine"',
        '"by Lt. Col. Vastine"',
        '"by Maj Vastine"',
        '"by John E. Vastine"',
        '"signed Vastine"',
        '"/s/ Vastine"',
        '"/s/ John E. Vastine"',
        '"John E. Vastine, Lt Col"',
        '"John E. Vastine, Capt"',
        '"John E. Vastine, Major"',
        '"Lt. Col. Vastine"',
        '"Capt. Vastine"',
        '"Maj. Vastine"',
        # Likely report-type phrasings around his unit assignments
        '"Vastine" "intelligence officer"',
        '"Vastine" "operations officer"',
        '"Vastine" "flight commander"',
        '"Vastine" "staff pilot"',
        '"Vastine" "chief of programs"',
        '"Vastine" "AC-47"',
        '"Vastine" Spooky',
        # Unit + name
        '"Vastine" "4th Air Commando"',
        '"Vastine" "Pepperrell"',
        '"Vastine" "64th Air Division"',
        '"Vastine" "Northeast Air Command"',
        '"Vastine" "Scott AFB"',
        '"Vastine" "Bolling"',
        '"Vastine" "Nha Trang"',
        '"Vastine" "Air Medal"',
        # Variant initials
        '"J. Edward Vastine"',
        '"J E Vastine"',
        # Combined with his original officer serial number AO1911620 (the WWII-style
        # serial, distinct from the regular AF FR-series number FR24458 we have).
        # We discovered this in the 83rd Congress journal hit.
        '"AO1911620"',
        '"FR-24458"',
        '"AO 1911620"',
        '"FR24458"',
    ]

    total_hits = 0
    by_query: dict[str, list[dict]] = {}
    for q in author_queries:
        try:
            d = ia_fts(q, size=30)
        except Exception as e:
            append_jsonl(LOG, {"event": "fts_error", "q": q, "error": str(e)})
            continue
        n = d.get("hits", {}).get("total", 0)
        items = d.get("hits", {}).get("hits", [])
        relevant = []
        for h in items:
            f = h.get("fields", {})
            ident = (f.get("identifier") or ["?"])[0]
            title = (f.get("meta_title") or [""])[0]
            year = (f.get("meta_year") or [None])
            coll = f.get("meta_collection", [])
            creator = (f.get("meta_creator") or [""])[0]
            snippets = h.get("highlight", {}).get("text", []) or []
            relevant.append({
                "identifier": ident, "title": title, "year": year,
                "collections": coll[:4], "creator": creator,
                "snippets": [s[:300] for s in snippets[:3]],
            })
        by_query[q] = relevant
        append_jsonl(LOG, {"event": "fts_query", "q": q, "total": n, "kept": len(relevant)})
        print(f"  '{q[:60]}' => {n} total", flush=True)
        time.sleep(0.5)

    # IA metadata creator search
    print("[phase6] IA metadata creator search", flush=True)
    creator_q = ia_adv(
        "creator:Vastine",
        fl=["identifier", "title", "creator", "year", "collection"],
        rows=100,
    )
    creator_items = creator_q.get("response", {}).get("docs", [])
    print(f"  IA creator:Vastine => {len(creator_items)} items", flush=True)
    append_jsonl(LOG, {"event": "creator_search", "count": len(creator_items)})

    # Persist all results
    results = {
        "fts_by_query": by_query,
        "ia_creator_results": creator_items,
    }
    (BASE / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))

    # 2) Govinfo search - publicly indexed
    print("[phase6] Govinfo (govinfo.gov) search", flush=True)
    try:
        r = requests.get(
            "https://www.govinfo.gov/wssearch/search",
            params={"query": "Vastine", "pageSize": 50, "offsetMark": "*"},
            timeout=30,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        if r.status_code == 200 and r.text:
            try:
                d = r.json()
                results_count = d.get("resultSetSize") or d.get("total") or len(d.get("results", []))
                append_jsonl(LOG, {"event": "govinfo_search", "count": results_count})
                # Save raw
                (BASE / "govinfo_raw.json").write_text(json.dumps(d, indent=2))
                print(f"  govinfo => {results_count} results", flush=True)
            except Exception as e:
                append_jsonl(LOG, {"event": "govinfo_parse_error", "error": str(e)})
                (BASE / "govinfo_raw.txt").write_text(r.text)
        else:
            append_jsonl(LOG, {"event": "govinfo_http_error", "status": r.status_code})
    except Exception as e:
        append_jsonl(LOG, {"event": "govinfo_error", "error": str(e)})

    # 3) LoC catalog search
    print("[phase6] Library of Congress catalog search", flush=True)
    try:
        r = requests.get(
            "https://www.loc.gov/search/",
            params={"q": '"John E. Vastine" OR "John Edward Vastine"', "fo": "json", "c": 50},
            timeout=30,
            headers={"User-Agent": USER_AGENT},
        )
        if r.status_code == 200:
            try:
                d = r.json()
                n = (d.get("pagination") or {}).get("total", 0)
                results_l = d.get("results", [])
                append_jsonl(LOG, {"event": "loc_search", "count": n})
                (BASE / "loc_raw.json").write_text(json.dumps(d, indent=2)[:200000])
                print(f"  loc => {n} results, {len(results_l)} returned", flush=True)
            except Exception as e:
                append_jsonl(LOG, {"event": "loc_parse_error", "error": str(e)})
                (BASE / "loc_raw.txt").write_text(r.text[:200000])
    except Exception as e:
        append_jsonl(LOG, {"event": "loc_error", "error": str(e)})

    append_jsonl(LOG, {"event": "phase_complete", "phase": "phase6"})
    print("[phase6] DONE.", flush=True)


if __name__ == "__main__":
    main()

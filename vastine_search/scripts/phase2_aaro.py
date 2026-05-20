"""Phase 2: war.gov / DoD AARO UAP release.

war.gov is blocked at the Akamai edge for this network, so we pull the
Internet Archive mirror:
  - dod-aaro-uap-declassified-release-1
  - declassified-aaro

IA pre-computes _djvu.txt OCR output for every scanned PDF; we use that
instead of downloading 2.4 GB of source PDFs and re-OCRing them. We also
download the source PDF *only* for files that have a hit (so the user has
a local copy of the source for review).
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from search_utils import (
    RateLimiter,
    USER_AGENT,
    safe_filename,
    scan_pages,
    append_jsonl,
)

BASE = Path("vastine_search/phase2_war_gov")
BASE.mkdir(parents=True, exist_ok=True)
PDF_DIR = BASE / "pdfs"
PDF_DIR.mkdir(parents=True, exist_ok=True)
TEXT_DIR = BASE / "extracted_text"
TEXT_DIR.mkdir(parents=True, exist_ok=True)

LOG = BASE / "phase2.jsonl"
HITS = BASE / "hits.jsonl"

IA_IDENTIFIERS = [
    "dod-aaro-uap-declassified-release-1",
    "declassified-aaro",
]


def ia_metadata(ident: str) -> dict:
    r = requests.get(
        f"https://archive.org/metadata/{ident}",
        headers={"User-Agent": USER_AGENT},
        timeout=60,
    )
    return r.json()


def download_text(ident: str, name: str, rate: RateLimiter, dest_dir: Path) -> Path | None:
    """Download a single file from an IA item."""
    url = f"https://archive.org/download/{ident}/{name}"
    dest = dest_dir / safe_filename(url)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    rate.wait(url)
    try:
        with requests.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
            timeout=180,
            stream=True,
        ) as r:
            if r.status_code != 200:
                append_jsonl(LOG, {"event": "download_failed", "url": url, "status": r.status_code})
                return None
            with open(dest, "wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
        return dest
    except Exception as e:
        append_jsonl(LOG, {"event": "download_error", "url": url, "error": str(e)})
        return None


def djvu_to_pages(text: str) -> list[str]:
    """djvu.txt files contain markers like '(PAGE N ... )'. Split on them."""
    # IA's djvu.txt is typically a single concatenated text. Split on form feed
    # (\x0c) which IA uses between pages.
    if "\x0c" in text:
        return text.split("\x0c")
    # Fallback: chunk into ~3000-char "pages" to assign approximate page numbers
    chunks = []
    for i in range(0, len(text), 3000):
        chunks.append(text[i:i+3000])
    return chunks


def main():
    append_jsonl(LOG, {
        "event": "war_gov_blocked",
        "note": "https://www.war.gov/UFO/ and uap-release001.csv return HTTP 403 "
                "Access Denied at the Akamai edge for this network. Using Internet "
                "Archive mirrors instead. Pulling IA-precomputed OCR text "
                "(_djvu.txt) for efficiency.",
    })
    rate = RateLimiter(min_gap=1.5)

    # Build file list: for each AARO item, identify PDFs and their _djvu.txt
    items: list[tuple[str, str, str]] = []  # (identifier, pdf_name, djvu_name)
    for ident in IA_IDENTIFIERS:
        meta = ia_metadata(ident)
        files = meta.get("files", [])
        pdfs = [
            f["name"] for f in files
            if f.get("name", "").lower().endswith(".pdf")
            and "_text" not in f.get("name", "").lower()
        ]
        djvus = {
            f["name"].replace("_djvu.txt", ""): f["name"]
            for f in files if f.get("name", "").lower().endswith("_djvu.txt")
        }
        n = 0
        for pdf in pdfs:
            stem = pdf.rsplit(".", 1)[0]
            djvu = djvus.get(stem)
            if djvu:
                items.append((ident, pdf, djvu))
                n += 1
            else:
                # No precomputed text; we'll OCR on demand later
                items.append((ident, pdf, ""))
        print(f"[phase2] {ident}: {len(pdfs)} PDFs ({n} with djvu.txt)", flush=True)
        append_jsonl(LOG, {"event": "ia_index", "identifier": ident, "pdf_count": len(pdfs), "djvu_count": n})

    total_hits = 0
    for i, (ident, pdf, djvu) in enumerate(items, 1):
        url = f"https://archive.org/download/{ident}/{pdf}"
        print(f"[phase2] ({i}/{len(items)}) {pdf}", flush=True)

        # If we have djvu text, use it
        if djvu:
            txt_path = download_text(ident, djvu, rate, TEXT_DIR)
            if not txt_path:
                continue
            text = txt_path.read_text(encoding="utf-8", errors="replace")
            pages = djvu_to_pages(text)
            mode = "djvu_txt"
        else:
            # Fall back to OCR — but warn
            append_jsonl(LOG, {"event": "no_djvu_skipping_to_pdf_ocr", "name": pdf})
            from search_utils import extract_text_quick
            pdf_path = download_text(ident, pdf, rate, PDF_DIR)
            if not pdf_path:
                continue
            pages, mode = extract_text_quick(pdf_path)

        hits = scan_pages(pages)
        for h in hits:
            h.update({
                "source_url": url,
                "ia_identifier": ident,
                "pdf_name": pdf,
                "extraction_mode": mode,
                "phase": "phase2_war_gov",
            })
            append_jsonl(HITS, h)
        if hits:
            # also pull the source PDF for any hit so user has the file
            pdf_path = download_text(ident, pdf, rate, PDF_DIR)
            for h in hits:
                h["pdf_path"] = str(pdf_path) if pdf_path else None
            print(f"   -> {len(hits)} hits in {pdf}", flush=True)
        append_jsonl(LOG, {
            "event": "processed", "url": url, "pages": len(pages),
            "extraction": mode, "hits": len(hits),
        })
        total_hits += len(hits)

    append_jsonl(LOG, {"event": "phase_complete", "phase": "phase2", "files": len(items), "total_hits": total_hits})
    print(f"[phase2] DONE. Total hits: {total_hits}", flush=True)


if __name__ == "__main__":
    main()

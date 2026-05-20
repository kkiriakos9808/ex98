"""Phase 1: Crawl Black Vault Blue Book corpus, download PDFs, search."""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

import bs4
import requests

sys.path.insert(0, str(Path(__file__).parent))
from search_utils import (
    RateLimiter,
    USER_AGENT,
    extract_text_quick,
    http_get,
    robots_allowed,
    safe_filename,
    scan_pages,
    append_jsonl,
)

BASE = Path("vastine_search/phase1_blackvault")
BASE.mkdir(parents=True, exist_ok=True)
PDF_DIR = BASE / "pdfs"
PDF_DIR.mkdir(parents=True, exist_ok=True)
TEXT_DIR = BASE / "extracted_text"
TEXT_DIR.mkdir(parents=True, exist_ok=True)

INDEX_URL = "https://www.theblackvault.com/documentarchive/project-blue-book/"
TAG_BASE = "https://www.theblackvault.com/documentarchive/tag/project-blue-book/"

LOG = BASE / "phase1.jsonl"
HITS = BASE / "hits.jsonl"

# Also include other Blue Book-relevant tags / categories we want to cover.
EXTRA_TAGS = [
    "https://www.theblackvault.com/documentarchive/tag/ufo/",
    # Tag: 64th air division / NEAC - we'll add later if found
]


def discover_tag_posts(tag_base: str, rate: RateLimiter, max_pages: int = 50) -> list[tuple[str, str]]:
    """Return list of (title, url) for posts under a tag."""
    entries: list[tuple[str, str]] = []
    seen_first: tuple[str, str] | None = None
    for page in range(1, max_pages + 1):
        url = tag_base if page == 1 else f"{tag_base.rstrip('/')}/page/{page}/"
        try:
            r = http_get(url, rate)
        except Exception as e:
            append_jsonl(LOG, {"event": "tag_page_error", "url": url, "error": str(e)})
            break
        if r.status_code != 200:
            break
        soup = bs4.BeautifulSoup(r.text, "lxml")
        new = []
        for h in soup.find_all(["h2", "h3"]):
            a = h.find("a", href=True)
            if a and "/documentarchive/" in a["href"]:
                title = a.get_text(strip=True)
                if title:
                    new.append((title, a["href"]))
        new = list(dict.fromkeys(new))
        if not new:
            break
        if seen_first and new and new[0] == seen_first:
            break
        if not seen_first:
            seen_first = new[0]
        entries.extend(new)
        append_jsonl(LOG, {"event": "tag_page", "url": url, "count": len(new)})
    # Dedupe while preserving order
    out = []
    seen = set()
    for t, u in entries:
        if u not in seen:
            seen.add(u)
            out.append((t, u))
    return out


PDF_RX = re.compile(r"\.pdf(?:$|[?#])", re.IGNORECASE)


def extract_pdfs_from_post(post_url: str, rate: RateLimiter) -> list[str]:
    try:
        r = http_get(post_url, rate)
    except Exception as e:
        append_jsonl(LOG, {"event": "post_error", "url": post_url, "error": str(e)})
        return []
    if r.status_code != 200:
        return []
    soup = bs4.BeautifulSoup(r.text, "lxml")
    pdfs: list[str] = []
    for a in soup.find_all("a", href=True):
        href = urljoin(post_url, a["href"])
        if PDF_RX.search(href):
            pdfs.append(href)
    return list(dict.fromkeys(pdfs))


def download_pdf(url: str, rate: RateLimiter) -> Path | None:
    if not robots_allowed(url):
        append_jsonl(LOG, {"event": "robots_blocked", "url": url})
        return None
    fname = safe_filename(url)
    if not fname.endswith(".pdf"):
        fname += ".pdf"
    dest = PDF_DIR / fname
    if dest.exists() and dest.stat().st_size > 1024:
        return dest
    try:
        rate.wait(url)
        with requests.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
            timeout=180,
            stream=True,
        ) as r:
            if r.status_code != 200:
                append_jsonl(LOG, {
                    "event": "download_failed", "url": url, "status": r.status_code,
                })
                return None
            with open(dest, "wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
        size = dest.stat().st_size
        append_jsonl(LOG, {"event": "downloaded", "url": url, "path": str(dest), "size": size})
        return dest
    except Exception as e:
        append_jsonl(LOG, {"event": "download_error", "url": url, "error": str(e)})
        return None


def process_pdf(pdf_path: Path, source_url: str, source_post: str | None = None) -> int:
    """Extract text + search; return number of hits."""
    try:
        pages, mode = extract_text_quick(pdf_path)
    except Exception as e:
        append_jsonl(LOG, {"event": "extract_error", "path": str(pdf_path), "error": str(e)})
        return 0
    # Save raw text alongside
    text_path = TEXT_DIR / (pdf_path.stem + ".txt")
    with open(text_path, "w", encoding="utf-8") as f:
        for i, t in enumerate(pages, 1):
            f.write(f"\n===== PAGE {i} =====\n")
            f.write(t)
    hits = scan_pages(pages)
    for h in hits:
        h.update({
            "source_url": source_url,
            "source_post": source_post,
            "pdf_path": str(pdf_path),
            "text_path": str(text_path),
            "extraction_mode": mode,
            "phase": "phase1_blackvault",
        })
        append_jsonl(HITS, h)
    append_jsonl(LOG, {
        "event": "processed", "url": source_url, "path": str(pdf_path),
        "pages": len(pages), "extraction": mode, "hits": len(hits),
    })
    return len(hits)


def main():
    rate = RateLimiter(min_gap=2.5)
    # 1) PDFs directly on the curated index page
    print("[phase1] Fetching curated index ...", flush=True)
    try:
        r = http_get(INDEX_URL, rate)
    except Exception as e:
        print(f"index fetch failed: {e}")
        return
    soup = bs4.BeautifulSoup(r.text, "lxml")
    direct_pdfs = []
    for a in soup.find_all("a", href=True):
        h = urljoin(INDEX_URL, a["href"])
        if PDF_RX.search(h):
            direct_pdfs.append(h)
    direct_pdfs = list(dict.fromkeys(direct_pdfs))
    append_jsonl(LOG, {"event": "index_pdfs_found", "count": len(direct_pdfs)})
    print(f"  direct PDFs on index: {len(direct_pdfs)}", flush=True)

    # Plus links from the index page to sub-pages (post URLs) — these contain
    # additional PDFs inside individual case write-ups.
    sub_posts = []
    for a in soup.find_all("a", href=True):
        h = urljoin(INDEX_URL, a["href"])
        if "/documentarchive/" in h and not h.endswith("/project-blue-book/"):
            # only post-like links, not category/tag pages
            if "/category/" in h or "/tag/" in h or "/page/" in h:
                continue
            if h == INDEX_URL:
                continue
            sub_posts.append(h)
    sub_posts = list(dict.fromkeys(sub_posts))

    # 2) Posts under #project-blue-book tag
    print("[phase1] Discovering blue-book tag posts ...", flush=True)
    tag_posts = discover_tag_posts(TAG_BASE, rate)
    print(f"  tag posts: {len(tag_posts)}", flush=True)

    # Merge: all (title, url) we want to visit
    posts: dict[str, str | None] = {}
    for url in sub_posts:
        posts.setdefault(url, None)
    for t, u in tag_posts:
        posts[u] = t

    # 3) For each post, extract PDF links
    pdf_to_post: dict[str, str] = {}
    for url in list(posts.keys()):
        pdfs = extract_pdfs_from_post(url, rate)
        for p in pdfs:
            pdf_to_post.setdefault(p, url)
        append_jsonl(LOG, {"event": "post_scanned", "url": url, "pdfs_found": len(pdfs)})
    print(f"[phase1] Total unique PDFs from posts: {len(pdf_to_post)}", flush=True)

    # Combine with direct index PDFs
    all_pdfs: dict[str, str | None] = {}
    for p in direct_pdfs:
        all_pdfs[p] = INDEX_URL
    for p, post in pdf_to_post.items():
        all_pdfs.setdefault(p, post)
    print(f"[phase1] Total PDFs to download: {len(all_pdfs)}", flush=True)

    # 4) Download + process each
    total_hits = 0
    for i, (url, post) in enumerate(all_pdfs.items(), 1):
        print(f"[phase1] ({i}/{len(all_pdfs)}) {url}", flush=True)
        path = download_pdf(url, rate)
        if not path:
            continue
        n = process_pdf(path, url, post)
        total_hits += n
        if n:
            print(f"    -> {n} hits", flush=True)
    print(f"[phase1] DONE. Total hits: {total_hits}", flush=True)
    append_jsonl(LOG, {"event": "phase_complete", "phase": "phase1", "total_hits": total_hits, "pdfs": len(all_pdfs)})


if __name__ == "__main__":
    main()

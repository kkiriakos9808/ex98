"""Shared utilities for Vastine UFO archive search."""
from __future__ import annotations
import json
import os
import re
import time
import hashlib
from pathlib import Path
from typing import Iterable, Iterator
from urllib.parse import urlparse

import requests
from rapidfuzz import fuzz

USER_AGENT = (
    "VastineArchiveResearch/1.0 (private genealogical research; "
    "contact via repository owner)"
)

# Primary surname; we will fuzzy-match this allowing 1-2 char OCR errors.
SURNAME = "Vastine"

# Phrase patterns (case-insensitive exact match)
EXACT_TERMS = [
    "John Vastine",
    "John E. Vastine",
    "John E Vastine",
    "John Edward Vastine",
    "J. E. Vastine",
    "J.E. Vastine",
    "J E Vastine",
    "FR24458",
    "FR-24458",
    "FR 24458",
]

# Contextual terms (only logged if also seen near a Vastine fuzzy hit, but we
# still scan for them so we can recognise context-only documents)
CONTEXT_TERMS = [
    "Pepperrell",
    "64th Air Division",
    "Northeast Air Command",
    "NEAC",
    "4th Air Commando",
    "Nha Trang",
    "Scott AFB",
    "ATRC",
]

ALL_TERMS = [SURNAME] + EXACT_TERMS + CONTEXT_TERMS


class RateLimiter:
    """Polite per-domain rate limiter (>= 2 second gap)."""

    def __init__(self, min_gap: float = 2.5):
        self.min_gap = min_gap
        self.last: dict[str, float] = {}

    def wait(self, url: str) -> None:
        host = urlparse(url).netloc
        now = time.time()
        prev = self.last.get(host, 0)
        delta = now - prev
        if delta < self.min_gap:
            time.sleep(self.min_gap - delta)
        self.last[host] = time.time()


_ROBOTS_CACHE: dict[str, list[tuple[str, list[tuple[str, str]]]]] = {}


def _pattern_to_regex(pat: str) -> re.Pattern:
    """Convert a robots.txt path pattern to a regex.

    Supports the de facto wildcards: '*' (any sequence) and '$' (end of URL).
    """
    out = []
    i = 0
    while i < len(pat):
        c = pat[i]
        if c == "*":
            out.append(".*")
        elif c == "$" and i == len(pat) - 1:
            out.append("$")
        else:
            out.append(re.escape(c))
        i += 1
    return re.compile("^" + "".join(out))


def _parse_robots(text: str) -> list[tuple[str, list[tuple[str, str]]]]:
    """Parse robots.txt into list of (user_agent, [(rule_type, pattern), ...]) groups."""
    groups: list[tuple[str, list[tuple[str, str]]]] = []
    current_uas: list[str] = []
    current_rules: list[tuple[str, str]] = []
    last_was_ua = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if ":" not in line:
            continue
        field, _, value = line.partition(":")
        field = field.strip().lower()
        value = value.strip()
        if field == "user-agent":
            if not last_was_ua and current_rules:
                # flush previous group
                for ua in current_uas:
                    groups.append((ua, current_rules))
                current_uas = []
                current_rules = []
            current_uas.append(value)
            last_was_ua = True
        elif field in ("disallow", "allow"):
            current_rules.append((field, value))
            last_was_ua = False
    if current_uas and current_rules:
        for ua in current_uas:
            groups.append((ua, current_rules))
    return groups


def robots_allowed(url: str) -> bool:
    """Check robots.txt for the host of url. Permissive on errors.

    Properly handles wildcards (* and $) used in modern robots.txt files,
    which Python's stdlib robotparser does not.
    """
    parsed = urlparse(url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    path = parsed.path + (("?" + parsed.query) if parsed.query else "")
    if not path:
        path = "/"
    if base not in _ROBOTS_CACHE:
        try:
            r = requests.get(
                f"{base}/robots.txt",
                headers={"User-Agent": USER_AGENT},
                timeout=15,
            )
            if r.status_code >= 400:
                _ROBOTS_CACHE[base] = []
            else:
                _ROBOTS_CACHE[base] = _parse_robots(r.text)
        except Exception:
            _ROBOTS_CACHE[base] = []
    groups = _ROBOTS_CACHE[base]
    if not groups:
        return True

    # Find the most specific UA match. Prefer exact substring match over '*'.
    ua_lower = USER_AGENT.lower()
    candidate_rules: list[tuple[str, str]] | None = None
    for ua, rules in groups:
        ua_l = ua.lower()
        if ua_l == "*":
            continue
        if ua_l in ua_lower:
            candidate_rules = rules
            break
    if candidate_rules is None:
        for ua, rules in groups:
            if ua == "*":
                candidate_rules = rules
                break
    if not candidate_rules:
        return True

    # Apply longest-match-wins between Allow and Disallow per Google's spec.
    best_match_len = -1
    best_rule = "allow"
    for rule, pat in candidate_rules:
        if not pat:
            # Empty Disallow means allow everything; empty Allow has no effect.
            continue
        rx = _pattern_to_regex(pat)
        if rx.match(path):
            # Effective length = number of literal chars (approximate)
            mlen = len(pat)
            if mlen > best_match_len:
                best_match_len = mlen
                best_rule = rule
    return best_rule == "allow"


def http_get(url: str, rate: RateLimiter, **kwargs) -> requests.Response:
    """Polite GET with rate limit, robots check, common headers."""
    if not robots_allowed(url):
        raise RuntimeError(f"robots.txt disallows: {url}")
    rate.wait(url)
    headers = kwargs.pop("headers", {})
    headers.setdefault("User-Agent", USER_AGENT)
    headers.setdefault(
        "Accept",
        "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    )
    return requests.get(url, headers=headers, timeout=60, **kwargs)


def safe_filename(url: str) -> str:
    """Build a filesystem-safe filename from a URL."""
    parsed = urlparse(url)
    name = os.path.basename(parsed.path) or "index"
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:8]
    if len(name) > 80:
        name = name[:80]
    return f"{digest}_{name}"


# -- OCR / text extraction --------------------------------------------------

def extract_pdf_text(pdf_path: Path) -> list[str]:
    """Return list of page texts. Falls back to OCR if native extraction is sparse."""
    pages: list[str] = []
    native_chars = 0
    try:
        import pdfplumber
        with pdfplumber.open(str(pdf_path)) as pdf:
            for page in pdf.pages:
                t = page.extract_text() or ""
                pages.append(t)
                native_chars += len(t)
    except Exception as e:
        pages = []
        native_chars = 0

    # If native extraction yielded very little text, fall back to OCR.
    if native_chars < 200 or (pages and native_chars / max(1, len(pages)) < 50):
        try:
            from pdf2image import convert_from_path
            import pytesseract
            images = convert_from_path(str(pdf_path), dpi=200)
            ocr_pages = []
            for img in images:
                ocr_pages.append(pytesseract.image_to_string(img))
            # Use OCR if it yielded more text than native
            ocr_chars = sum(len(p) for p in ocr_pages)
            if ocr_chars > native_chars:
                return ocr_pages
        except Exception:
            pass
    return pages


def extract_text_quick(pdf_path: Path) -> tuple[list[str], str]:
    """Quick text extraction using pdftotext (per page). Returns (pages, mode).
    mode in {"native", "ocr", "mixed"}.
    """
    import subprocess
    # Try pdftotext per page; very fast.
    try:
        info = subprocess.run(
            ["pdfinfo", str(pdf_path)], capture_output=True, text=True, timeout=30
        )
        npages = 0
        for line in info.stdout.splitlines():
            if line.startswith("Pages:"):
                npages = int(line.split()[-1])
                break
    except Exception:
        npages = 0

    pages: list[str] = []
    total_chars = 0
    if npages:
        for p in range(1, npages + 1):
            try:
                r = subprocess.run(
                    [
                        "pdftotext", "-layout",
                        "-f", str(p), "-l", str(p),
                        str(pdf_path), "-",
                    ],
                    capture_output=True, text=True, timeout=60,
                )
                t = r.stdout or ""
            except Exception:
                t = ""
            pages.append(t)
            total_chars += len(t)
    else:
        try:
            r = subprocess.run(
                ["pdftotext", "-layout", str(pdf_path), "-"],
                capture_output=True, text=True, timeout=120,
            )
            pages = [r.stdout]
            total_chars = len(r.stdout)
        except Exception:
            pages = []

    avg = total_chars / max(1, len(pages))
    if total_chars < 100 or avg < 40:
        # Fallback to OCR
        try:
            from pdf2image import convert_from_path
            import pytesseract
            images = convert_from_path(str(pdf_path), dpi=200)
            ocr_pages = [pytesseract.image_to_string(img) for img in images]
            ocr_chars = sum(len(p) for p in ocr_pages)
            if ocr_chars > total_chars:
                return ocr_pages, "ocr"
        except Exception:
            pass
        return pages, "native_sparse"
    return pages, "native"


# -- Search -----------------------------------------------------------------

def find_hits_in_text(text: str) -> list[dict]:
    """Find all hits in a single page of text. Returns list of dicts."""
    hits: list[dict] = []
    if not text:
        return hits

    # For short acronyms (<= 5 chars, all uppercase), require word boundary
    # AND exact case to avoid OCR garbage like "NIGAE" → "neac".
    def is_short_acronym(t: str) -> bool:
        return len(t) <= 5 and t.isupper() and t.isalpha()

    # Exact phrase hits
    for term in EXACT_TERMS + CONTEXT_TERMS:
        if is_short_acronym(term):
            pattern = re.compile(r"\b" + re.escape(term) + r"\b")
        else:
            pattern = re.compile(re.escape(term), re.IGNORECASE)
        for m in pattern.finditer(text):
            start, end = m.span()
            ctx_start = max(0, start - 100)
            ctx_end = min(len(text), end + 100)
            hits.append({
                "term": term,
                "matched": text[start:end],
                "context": text[ctx_start:ctx_end],
                "offset": start,
                "kind": "exact",
            })

    # Fuzzy surname hits: scan word-like tokens
    # Tokens of length 5-10 are candidates.
    surname_lower = SURNAME.lower()
    for m in re.finditer(r"[A-Za-z][A-Za-z0-9.'-]{4,12}", text):
        token = m.group(0)
        # cheap pre-filter
        tl = token.lower()
        if abs(len(tl) - len(surname_lower)) > 2:
            continue
        score = fuzz.ratio(tl, surname_lower)
        if score >= 85:
            # If it's an exact case-insensitive match for the surname, mark it
            kind = "exact" if tl == surname_lower else "fuzzy"
            # avoid double-listing the exact "Vastine" already found by the
            # case-insensitive scan below; we only emit fuzzy here if not exact.
            if kind == "exact":
                # We'll dedupe later by (offset, term).
                pass
            start, end = m.span()
            ctx_start = max(0, start - 100)
            ctx_end = min(len(text), end + 100)
            hits.append({
                "term": SURNAME,
                "matched": token,
                "context": text[ctx_start:ctx_end],
                "offset": start,
                "kind": kind,
                "score": score,
            })

    # Dedupe (term, offset)
    seen = set()
    deduped = []
    for h in hits:
        key = (h["term"], h["offset"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(h)
    return deduped


def scan_pages(pages: list[str]) -> list[dict]:
    """Scan a list of page texts; attach page numbers (1-indexed)."""
    out = []
    for i, t in enumerate(pages):
        for h in find_hits_in_text(t):
            h["page"] = i + 1
            out.append(h)
    return out


# -- Disk I/O ---------------------------------------------------------------

def append_jsonl(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def already_processed(log_path: Path, url: str) -> bool:
    if not log_path.exists():
        return False
    needle = json.dumps(url)
    with open(log_path, "r", encoding="utf-8") as f:
        for line in f:
            if needle in line:
                try:
                    obj = json.loads(line)
                    if obj.get("url") == url and obj.get("status") in {
                        "processed", "downloaded"
                    }:
                        return True
                except Exception:
                    continue
    return False

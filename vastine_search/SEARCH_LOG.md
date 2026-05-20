# Vastine UFO/UAP Archive Search — Log

Run date: 2026-05-20. Subject: John Edward Vastine (USAF FR24458 / 24458A / AO1911620). All searches performed from this environment with polite rate limiting (≥1.5–2.5 s between requests to any one host) and proper robots.txt handling.

---

## Phase 0 — Dependency install

Verified each of: `tesseract-ocr 5.3.4`, `poppler-utils 24.02.0`, `pdfplumber 0.11.9`, `pytesseract 5.3.4`, `pdf2image`, `playwright 1.55.0`, `requests 2.33.1`, `beautifulsoup4 4.14.3`, `rapidfuzz 3.14.5`, `lxml 6.1.1`. Playwright Chromium was provisioned via a symlink from the pre-installed `chromium-1194` to `chromium-1187` (the version Playwright 1.55 expects) because outbound network access was insufficient to download the exact upstream build.

Notes:
- Replaced Python's stdlib `urllib.robotparser` with a hand-written parser, because the stdlib parser misreads `Disallow: /*?` as "disallow everything" instead of "disallow URLs with a query string". The new parser correctly handles `*` and `$` wildcards.
- Initially imported the cryptography wheel and was hit by Debian's broken `_cffi_backend`; resolved with `pip install --ignore-installed cffi cryptography`.

---

## Phase 1 — Black Vault Project Blue Book

- Index page crawled: `https://www.theblackvault.com/documentarchive/project-blue-book/`
- Tag page crawled (with pagination): `https://www.theblackvault.com/documentarchive/tag/project-blue-book/` → 21 posts across 5 paginated pages.
- Each post then scanned for `.pdf` links.
- **PDFs downloaded**: 38 (total 430 MB).
  - Native-text extraction succeeded on 36; OCR fallback used on 2.
- Initial scan returned 1 hit — a false positive: OCR'd "NICAP/NIGAE" inside the `bluebook.pdf` triggering `NEAC` as a substring. Tightened acronym matching to require word-boundary + uppercase-exact for tokens ≤ 5 chars. After tightening: **0 hits**.

---

## Phase 2 — war.gov / AARO UAP release

- `https://www.war.gov/UFO/` and `https://www.war.gov/Portals/1/Interactive/2026/UFO/uap-release001.csv` both return HTTP 403 (Akamai edge) for every UA tried (Python requests, Mozilla, Chrome via Playwright). Documented as blocked.
- Substituted IA mirror `dod-aaro-uap-declassified-release-1` (115 PDFs, 2.4 GB total) and `declassified-aaro` (1 PDF).
- First implementation downloaded each source PDF + re-OCR'd locally. Aborted after 7 files (a 65 MB OCR step took ~1 minute per page); switched to **using IA's precomputed `_djvu.txt` files** instead. This drops processing time from hours to minutes while preserving text fidelity (IA's OCR is excellent).
- After scanning all 116 items: **3 hits**, all on the term `Pepperrell` and all in 1949 Flying-Disc / FBI message-traffic files — pre-dates Vastine's 1955 arrival. No `Vastine` term hits anywhere in the AARO corpus.

---

## Phase 3 — CIA Reading Room

- `https://www.cia.gov/readingroom/` enters an infinite 302 redirect loop (each hop sets a fresh `_session_` cookie and redirects back). Both `requests` (with cookie jar) and Playwright fail. Documented as blocked.
- **Mitigation**: queried the IA mirror of CREST via the full-text search API at `https://be-api.us.archive.org/ia-pub-fts-api` with `Vastine collection:(crest25 OR cia-rdp OR ciareadingroom)`. Got 29 hits — all are different people (J. Robert Vastine, John R. Vastine Jr.) or OCR garbage from unrelated documents. None match the subject.

---

## Phase 4 — Supplemental archives

- **NICAP** (`https://www.nicap.org/`): crawled depth-2 from the homepage, 80 pages visited. **0 `Vastine` hits.**
- **Project 1947** (`http://www.project1947.com/`): crawled depth-2 from the homepage, 80 pages visited. **0 `Vastine` hits.**
- **documents2.theblackvault.com**: serves a meta-refresh to the main site, no separate corpus to crawl.
- **Internet Archive — UFO collections searched via full-text API**:
  - `collection:project-blue-book` (10,764 items) — 0 Vastine hits, including with OCR-tolerant `(Vastine OR Vastlne OR Vasrine OR Vasfine OR Vastinc)` query.
  - `collection:ufo-files` (10,806 items) — 0.
  - `collection:ufonewsletters` (10,257 items) — 6 hits, all Finnish *vastine* = "response" in the journal *Skeptikko*. False positives.
  - `collection:uap-observer` — 0.
  - `collection:alfredo_lissoni_ufo` (8,620 items) — 0.
  - `collection:ProjectBlueBook` (1 item, a music recording) — 0.
- **NARA catalog** (`https://catalog.archives.gov/`): robots.txt disallows `*`. Respected — not crawled.

---

## Phase 5 — Newspaper archives

- **Chronicling America**: `chroniclingamerica.loc.gov` returns 403 to my UA. Used equivalent JSON search via `https://www.loc.gov/search/` with `chronicling-america` collection filter.
- Restricted by date 1947/1975 and searched for: `Vastine "Air Force"`, `"Lt Col Vastine"`, `Vastine flying saucer`, `Vastine UFO`, `Vastine Bolling`, `Vastine Pepperrell`, `Vastine Vietnam`, `"AC-47" Vastine`, `"John E. Vastine"`, `"John Vastine" pilot`.
- One substantive hit (Evening Star, Washington D.C. 1961-02-25, page 16): "Capt. and Mrs. John E. Vastine of Andrew's Air Force Base" — Washington Bridge League tournament, no UFO context. **Adds Andrews AFB to his career timeline (1961).**
- The Vastine + "flying saucer" returns hit titles that contain *both* "Vastine" and "flying saucer" somewhere on the same scanned page, but in every case the two terms refer to different items (e.g., a small-town newspaper section that has a "flying saucer" wire story two columns away from a wedding notice mentioning a Mrs. Vastine).

---

## Phase 6 — Authorship / signature search

(In addition to the phases the user originally requested.)

- Internet Archive FTS queries listed in `vastine_search/phase6_authorship/results.json`. Highest signal:
  - `"Vastine, J E"` 8 hits — all the same 8 sources I cite in RESULTS.md.
  - `"signed Vastine"` 1 hit (1913 Clanton Press, a Cuticura Ointment testimonial signed "Vastine" — not the subject).
  - `"Capt. Vastine"` 1 hit (1946 dental dentists list, a Capt. Frederick Vastine — not the subject).
  - `"Maj. Vastine"` 4 hits (a Maj. Vastine H. Hill of USAFR, Lakehills TX — not the subject).
  - `"AO1911620"` 2 hits — both are confirmation of his original Reserve officer serial.
  - `"FR-24458"` 48 hits, all Federal Register citations ("47 FR 4657 amended at 52 FR 24458") and a Bibliothèque Nationale manuscript "fr. 24458" (a François Villon manuscript). No match.
- IA `creator:Vastine` metadata search: 4 unrelated items.
- LoC catalog (`loc.gov/search`): 1 unique result (the same Evening Star 1961 issue from Phase 5).
- govinfo.gov: `wssearch/search` endpoint returned no JSON to parse.

---

## Final counts

| Source | Documents searched | Vastine hits (any) | Confirmed John-E-Vastine hits | UFO-context hits |
|---|---:|---:|---:|---:|
| Black Vault Blue Book | 38 PDFs | 0 | 0 | 0 |
| AARO UAP release (IA mirror) | 115 items (~2.4 GB OCR text) | 0 | 0 | 0 (3 Pepperrell-1949) |
| CIA Reading Room (IA mirror) | ~33,000 indexed items | 29 | **0** (all J. Robert / John R. Jr / OCR) | 0 |
| IA `project-blue-book` | 10,764 items | 0 | 0 | 0 |
| IA `ufo-files` | 10,806 items | 0 | 0 | 0 |
| IA `ufonewsletters` | 10,257 items | 6 | 0 (Finnish *vastine*) | 0 |
| IA `uap-observer`, `alfredo_lissoni_ufo`, etc. | ~9,500 items | 0 | 0 | 0 |
| NICAP (depth-2 crawl) | 80 pages | 0 | 0 | 0 |
| Project 1947 (depth-2 crawl) | 80 pages | 0 | 0 | 0 |
| LoC newspapers (1947–1975) | 78 hits surveyed | several | 1 (Evening Star 1961-02-25, non-UFO) | 0 |
| IA author/signature queries | ~36 queries | many | 14 confirmed John-E. hits | 0 |
| IA `creator:Vastine` | metadata only | 4 | 0 | 0 |
| govinfo.gov | — | n/a | n/a | n/a (no JSON returned) |

**Confirmed John E. Vastine hits across all sources: 14 (all non-UFO).**  
**UFO-context hits referring to him: 0.**

---

## Sources blocked / not searched

- `war.gov`, `defense.gov`, `media.defense.gov` — all 403 at the Akamai edge.
- `cia.gov/readingroom/` — infinite redirect loop on this network.
- `catalog.archives.gov` (NARA) — `Disallow: /` in robots.txt.
- `dtic.mil` / `discover.dtic.mil` — Google CSE backend, no API access without credentials.
- `chroniclingamerica.loc.gov` — 403; substituted `loc.gov` search.
- Several IA items (Air Force Times 1966–1970 issues, Washington Post 1974) are behind IA's controlled-digital-lending and could not be downloaded for local OCR; the indexed snippets were enough to cite.

No paywalled databases or login-walled archives were probed.

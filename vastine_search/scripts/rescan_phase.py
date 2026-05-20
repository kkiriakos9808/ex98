"""Re-scan a phase's already-extracted text for hits (without re-downloading)."""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from search_utils import scan_pages, find_hits_in_text


def split_pages(text: str) -> list[str]:
    """Split a saved text dump (with '===== PAGE N =====' markers) back into pages."""
    parts = re.split(r"\n===== PAGE \d+ =====\n", text)
    # First element is the empty string before the first marker.
    if parts and not parts[0].strip():
        parts = parts[1:]
    return parts


def main(phase_dir: str, phase_name: str):
    base = Path(phase_dir)
    text_dir = base / "extracted_text"
    out_hits = base / "hits.jsonl"
    if not text_dir.exists():
        print(f"no text dir at {text_dir}")
        return
    # Pre-load existing log so we can map text file -> source URL
    log_path = base / "phase1.jsonl"
    if not log_path.exists():
        # Look for *.jsonl process logs
        for p in base.glob("*.jsonl"):
            if p.name != "hits.jsonl":
                log_path = p
                break
    url_for_text: dict[str, dict] = {}
    if log_path.exists():
        with open(log_path) as f:
            for line in f:
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                if d.get("event") == "processed":
                    path = d.get("path", "")
                    stem = Path(path).stem
                    url_for_text[stem] = d
    out_hits.write_text("")
    total = 0
    for txt in text_dir.glob("*.txt"):
        content = txt.read_text(encoding="utf-8", errors="replace")
        pages = split_pages(content)
        hits = scan_pages(pages)
        meta = url_for_text.get(txt.stem, {})
        for h in hits:
            h.update({
                "source_url": meta.get("url"),
                "pdf_path": meta.get("path"),
                "text_path": str(txt),
                "extraction_mode": meta.get("extraction"),
                "phase": phase_name,
            })
            with open(out_hits, "a", encoding="utf-8") as f:
                f.write(json.dumps(h, ensure_ascii=False) + "\n")
            total += 1
    print(f"[rescan] {phase_name}: {total} hits across {len(list(text_dir.glob('*.txt')))} text files")


if __name__ == "__main__":
    phase_dir = sys.argv[1] if len(sys.argv) > 1 else "vastine_search/phase1_blackvault"
    phase_name = sys.argv[2] if len(sys.argv) > 2 else "phase1_blackvault"
    main(phase_dir, phase_name)

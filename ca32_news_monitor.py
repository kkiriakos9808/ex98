"""Daily news monitor for the CA-32 primary candidates Brad Sherman and Jake Levine.

Queries NewsAPI.org for each candidate, filters out previously-seen articles, and
emails a digest of new hits. Designed to be run once per day from cron/launchd.

Required environment variables:
    NEWSAPI_KEY        API key from https://newsapi.org
    SMTP_HOST          e.g. smtp.gmail.com
    SMTP_PORT          e.g. 587
    SMTP_USER          SMTP login
    SMTP_PASSWORD      SMTP password or app password
    EMAIL_FROM         From address
    EMAIL_TO           Recipient (comma-separated for multiple)

Optional:
    STATE_FILE         Path to JSON state file (default: ~/.ca32_news_state.json)
    LOOKBACK_HOURS     Hours to look back (default: 24)
    DRY_RUN            If set to "1", print digest to stdout instead of emailing
"""

from __future__ import annotations

import json
import os
import smtplib
import sys
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

CANDIDATES = [
    {
        "name": "Brad Sherman",
        "query": '"Brad Sherman" AND (CA-32 OR Congress OR California OR primary OR election)',
    },
    {
        "name": "Jake Levine",
        "query": '"Jake Levine" AND (CA-32 OR Congress OR California OR primary OR election)',
    },
]

NEWSAPI_URL = "https://newsapi.org/v2/everything"


def fetch_articles(query: str, api_key: str, since: datetime) -> list[dict]:
    params = {
        "q": query,
        "from": since.strftime("%Y-%m-%dT%H:%M:%S"),
        "sortBy": "publishedAt",
        "language": "en",
        "pageSize": 50,
    }
    url = f"{NEWSAPI_URL}?{urlencode(params)}"
    req = Request(url, headers={"X-Api-Key": api_key, "User-Agent": "ca32-news-monitor/1.0"})
    with urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if payload.get("status") != "ok":
        raise RuntimeError(f"NewsAPI error: {payload.get('code')} {payload.get('message')}")
    return payload.get("articles", [])


def load_state(path: Path) -> set[str]:
    if not path.exists():
        return set()
    try:
        return set(json.loads(path.read_text()))
    except (json.JSONDecodeError, OSError):
        return set()


def save_state(path: Path, seen: set[str]) -> None:
    path.write_text(json.dumps(sorted(seen)))


def format_digest(hits_by_candidate: dict[str, list[dict]], since: datetime) -> tuple[str, str]:
    plain_lines: list[str] = []
    html_parts: list[str] = []
    total = sum(len(v) for v in hits_by_candidate.values())

    header = f"CA-32 news digest — {datetime.now(timezone.utc).strftime('%Y-%m-%d')} ({total} new since {since:%Y-%m-%d %H:%M UTC})"
    plain_lines.append(header)
    plain_lines.append("=" * len(header))
    html_parts.append(f"<h2>{header}</h2>")

    for candidate, articles in hits_by_candidate.items():
        plain_lines.append("")
        plain_lines.append(f"## {candidate} ({len(articles)})")
        html_parts.append(f"<h3>{candidate} ({len(articles)})</h3>")
        if not articles:
            plain_lines.append("  (no new articles)")
            html_parts.append("<p><em>no new articles</em></p>")
            continue
        html_parts.append("<ul>")
        for art in articles:
            title = art.get("title") or "(untitled)"
            url = art.get("url") or ""
            source = (art.get("source") or {}).get("name") or "unknown"
            published = art.get("publishedAt") or ""
            description = (art.get("description") or "").strip()
            plain_lines.append(f"- [{source}] {title}")
            plain_lines.append(f"    {published}")
            plain_lines.append(f"    {url}")
            if description:
                plain_lines.append(f"    {description}")
            html_parts.append(
                f'<li><strong>[{source}]</strong> <a href="{url}">{title}</a>'
                f"<br><small>{published}</small>"
                + (f"<br>{description}" if description else "")
                + "</li>"
            )
        html_parts.append("</ul>")

    return "\n".join(plain_lines), "\n".join(html_parts)


def send_email(subject: str, plain: str, html: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.environ["EMAIL_FROM"]
    msg["To"] = os.environ["EMAIL_TO"]
    msg.set_content(plain)
    msg.add_alternative(html, subtype="html")

    host = os.environ["SMTP_HOST"]
    port = int(os.environ["SMTP_PORT"])
    user = os.environ["SMTP_USER"]
    password = os.environ["SMTP_PASSWORD"]

    with smtplib.SMTP(host, port, timeout=30) as smtp:
        smtp.starttls()
        smtp.login(user, password)
        smtp.send_message(msg)


def main() -> int:
    api_key = os.environ.get("NEWSAPI_KEY")
    if not api_key:
        print("NEWSAPI_KEY is required", file=sys.stderr)
        return 2

    lookback = int(os.environ.get("LOOKBACK_HOURS", "24"))
    since = datetime.now(timezone.utc) - timedelta(hours=lookback)
    state_path = Path(os.environ.get("STATE_FILE", Path.home() / ".ca32_news_state.json"))
    seen = load_state(state_path)
    dry_run = os.environ.get("DRY_RUN") == "1"

    hits: dict[str, list[dict]] = {}
    new_urls: list[str] = []

    for candidate in CANDIDATES:
        articles = fetch_articles(candidate["query"], api_key, since)
        fresh = [a for a in articles if a.get("url") and a["url"] not in seen]
        hits[candidate["name"]] = fresh
        new_urls.extend(a["url"] for a in fresh)

    total = sum(len(v) for v in hits.values())
    if total == 0:
        print(f"No new articles since {since.isoformat()}")
        return 0

    plain, html = format_digest(hits, since)
    subject = f"CA-32 news: {total} new article{'s' if total != 1 else ''}"

    if dry_run:
        print(subject)
        print(plain)
    else:
        send_email(subject, plain, html)
        print(f"Sent digest with {total} new articles")

    seen.update(new_urls)
    save_state(state_path, seen)
    return 0


if __name__ == "__main__":
    sys.exit(main())

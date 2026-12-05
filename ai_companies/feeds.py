"""Indian startup/tech news feeds, read once per run and matched to every company.

Only feeds whose robots.txt allows us are read (the fetcher checks). Not used: YourStory (its robots.txt
shuts out AI agents by name), Moneycontrol (403 to bots), Entrackr/Inc42 feed paging (disallowed).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from datetime import date

from .dates import is_fresh, parse_date
from .news import BANNED_SOURCES, NewsItem, clean_name, parse_rss

ET_TECH = "https://economictimes.indiatimes.com/tech/{}/rssfeeds/{}.cms"
FEEDS = (
    ("Inc42", "rss", "https://inc42.com/feed/"),
    ("Inc42", "rss", "https://inc42.com/buzz/feed/"),
    ("Inc42", "rss", "https://inc42.com/features/feed/"),
    ("Inc42", "rss", "https://inc42.com/category/startups/feed/"),
    ("Entrackr", "rss", "https://entrackr.com/rss"),
    ("Entrackr", "rss", "https://entrackr.com/rss/categories/snippets"),
    ("Entrackr", "rss", "https://entrackr.com/rss/categories/exclusive"),
    ("ET Tech", "rss", "https://economictimes.indiatimes.com/tech/rssfeeds/13357270.cms"),
    ("ET Tech", "rss", ET_TECH.format("startups", 78570540)),
    ("ET Tech", "rss", ET_TECH.format("funding", 78570550)),
    ("ET Tech", "rss", ET_TECH.format("technology", 78570561)),
    ("ET Tech", "rss", ET_TECH.format("information-tech", 78570530)),
    ("ET Tech", "rss", ET_TECH.format("artificial-intelligence", 119215726)),
    ("ET Tech", "rss", ET_TECH.format("artificial-intelligence", 110870909)),
    ("ET Tech", "rss", ET_TECH.format("catalysts", 78615775)),
    ("VCCircle", "sitemap", "https://www.vccircle.com/sitemap/news-sitemap.xml"),
    ("Moneycontrol", "rss", "https://www.moneycontrol.com/rss/business.xml"),
)
NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9", "news": "http://www.google.com/schemas/sitemap-news/0.9"}
SHORT_SINGLE_WORD = 5  # one-word names shorter than this match too many headlines


def parse_news_sitemap(xml_text: str) -> list[NewsItem] | None:
    """Google News sitemap entries (<news:title>, <news:publication_date>)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    items = []
    for url in root.findall("sm:url", NS):
        title = url.findtext("news:news/news:title", default="", namespaces=NS).strip()
        when = url.findtext("news:news/news:publication_date", default="", namespaces=NS)
        items.append(NewsItem(title, url.findtext("sm:loc", default="", namespaces=NS).strip(), parse_date(when), "", ""))
    return items


def collect(fetcher, cutoff: date, today: date, stats) -> tuple[NewsItem, ...]:
    """Fresh items from every feed, de-duplicated by URL, tagged with their outlet."""
    seen: dict[str, NewsItem] = {}
    for outlet, kind, url in FEEDS:
        resp = fetcher.get(url)
        items = (parse_news_sitemap if kind == "sitemap" else parse_rss)(resp.text) if resp.ok else None
        if items is None:
            label = "robots.txt disallows" if resp.status == -1 else f"failed ({resp.status})"
            stats.add(f"feeds: {outlet} {label}")
            continue
        fresh = [replace(i, source=outlet, india_outlet=True) for i in items
                 if is_fresh(i.published, cutoff, today) and not BANNED_SOURCES.search(i.url)]
        stats.add(f"feeds: {outlet} fresh items", len(fresh))
        for item in fresh:
            seen.setdefault(item.url, item)
    return tuple(sorted(seen.values(), key=lambda i: i.published, reverse=True))


def mentions(item: NewsItem, company: str) -> bool:
    """The company's name, as written (case-sensitive, whole words), in the headline or summary."""
    name = clean_name(company)
    if not name or (" " not in name and len(name) < SHORT_SINGLE_WORD):
        return False
    pattern = r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])"
    return re.search(pattern, f"{item.title} {item.summary}") is not None


def for_company(items: tuple[NewsItem, ...], company: str) -> tuple[NewsItem, ...]:
    return tuple(i for i in items if mentions(i, company))

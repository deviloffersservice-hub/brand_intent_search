"""Google News RSS (free, no key): recent items naming the company, with dates."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from urllib.parse import quote_plus

from .ats import INDIA_RE, LEGAL_SUFFIX_RE
from .dates import is_fresh, parse_date

BANNED_SOURCES = re.compile(r"linkedin\.com|(?:^|[/.])x\.com|twitter\.com", re.I)


@dataclass(frozen=True)
class NewsItem:
    title: str
    url: str
    published: date | None
    source: str
    source_url: str
    summary: str = ""
    india_outlet: bool = False  # from an India-focused outlet: the story is about the Indian market

    @property
    def mentions_india(self) -> bool:
        return self.india_outlet or bool(INDIA_RE.search(self.title))


def rss_url(company: str) -> str:
    return f"https://news.google.com/rss/search?q={quote_plus(chr(34) + company + chr(34))}+India&hl=en-IN&gl=IN&ceid=IN:en"


def clean_name(name: str) -> str:
    return re.sub(r"\s+", " ", LEGAL_SUFFIX_RE.sub(" ", name)).strip(" ,.-")


def parse_rss(xml_text: str) -> list[NewsItem] | None:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    items = []
    for it in root.iter("item"):
        src = it.find("source")
        items.append(NewsItem((it.findtext("title") or "").strip(), (it.findtext("link") or "").strip(),
                              parse_date(it.findtext("pubDate")), (src.text or "").strip() if src is not None else "",
                              src.get("url", "") if src is not None else "",
                              re.sub(r"<[^>]+>", " ", it.findtext("description") or "")[:1000]))
    return items


def names_company(title: str, company: str) -> bool:
    name = clean_name(company)
    return bool(name) and re.search(r"(?<![a-z0-9])" + re.escape(name.lower()) + r"(?![a-z0-9])",
                                    title.lower()) is not None


def fresh_items(items: list[NewsItem], company: str, cutoff: date, today: date) -> list[NewsItem]:
    """Items in the window that name the company, not from LinkedIn or X, newest first."""
    keep = [i for i in items
            if is_fresh(i.published, cutoff, today) and names_company(i.title, company)
            and not BANNED_SOURCES.search(i.url) and not BANNED_SOURCES.search(i.source_url)]
    return sorted(keep, key=lambda i: i.published, reverse=True)

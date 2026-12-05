"""Turn the evidence for one company into qualifies / small / unsure / reject with a one-line reason."""
from __future__ import annotations

from dataclasses import dataclass

from .ats import IndiaJobs
from .classify import PRODUCT, SERVICES, MIN_TEXT_FOR_NEGATIVE, PageClass
from .news import NewsItem

QUALIFIES, SMALL, UNSURE, REJECT = "qualifies", "small", "unsure", "reject"
INDIA_HQ_SEGMENT = "seg2"
SMALL_BUCKET = "11-50"


@dataclass(frozen=True)
class Evidence:
    segment: str
    size_bucket: str
    page: PageClass | None  # None when the homepage couldn't be read
    jobs: IndiaJobs | None
    news: tuple[NewsItem, ...]  # fresh items naming the company


@dataclass(frozen=True)
class Verdict:
    verdict: str
    reason: str
    freshness: str  # fresh | stale


def india_news(ev: Evidence) -> tuple[NewsItem, ...]:
    """India-HQ companies: any fresh news counts. Others: the headline must mention India or an Indian city."""
    if ev.segment == INDIA_HQ_SEGMENT:
        return ev.news
    return tuple(n for n in ev.news if n.mentions_india)


def india_signal(ev: Evidence) -> str:
    parts = []
    if ev.jobs and ev.jobs.india_fresh:
        parts.append(f"{ev.jobs.india_fresh} India job(s) on {ev.jobs.provider}, newest {ev.jobs.newest}")
    news = india_news(ev)
    if news:
        parts.append(f"{len(news)} news item(s), newest {news[0].published}")
    return "; ".join(parts)


def decide(ev: Evidence) -> Verdict:
    signal = india_signal(ev)
    freshness = "fresh" if signal else "stale"
    page = ev.page
    if page and page.business == SERVICES:
        return Verdict(REJECT, "services firm (homepage: " + ", ".join(page.services_hits[:3]) + ")", freshness)
    if page and not page.is_ai and page.text_len >= MIN_TEXT_FOR_NEGATIVE:
        return Verdict(REJECT, "homepage shows no AI product", freshness)
    if not signal:
        return Verdict(UNSURE, "no dated India evidence since the cutoff (stale)", freshness)
    if page is None:
        return Verdict(UNSURE, f"homepage unreadable; {signal}", freshness)
    if page.business != PRODUCT or not page.is_ai:
        return Verdict(UNSURE, f"product/AI not confirmed on homepage; {signal}", freshness)
    bucket = SMALL if ev.size_bucket == SMALL_BUCKET else QUALIFIES
    return Verdict(bucket, f"AI product; {signal}", freshness)

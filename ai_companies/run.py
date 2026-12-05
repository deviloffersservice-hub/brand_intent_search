"""Research every seed: homepage, job boards, news; write candidates.csv, clean_list.csv and summary.md.

    python -m ai_companies.run --seeds seeds.csv --leaveout leaveout.csv --out DIR [--overrides overrides.csv]

Data stays local: the output folder must be outside this repo or in a git-ignored data folder.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import ats, classify, config, feeds, india_ats, leaveout, news, overrides
from .dates import cutoff_for
from .jsonld import job_postings
from .net import PoliteFetcher
from .output import write_outputs
from .seeds import Seed, read_seeds
from .verdict import APOLLO_NOTE, APOLLO_ONLY, EVIDENCE_APOLLO, EVIDENCE_JOBS, EVIDENCE_NEWS, QUALIFIES, SMALL, \
    Evidence, decide, india_news

log = logging.getLogger("ai_companies")

REPO_ROOT = Path(__file__).resolve().parents[1]
IGNORED_DATA_DIRS = {"ai_companies_data", "local_data"}  # listed in .gitignore
NEWS_MAX_REFUSALS = 3  # Google News answering 429/503 this many times in a row: stop asking this run
FIT_DEFAULT = "AI product"
FIT_CHECK = "AI product (check: possible services firm)"


class Stats:
    def __init__(self):
        self._lock = threading.Lock()
        self.counts: Counter = Counter()

    def add(self, key: str, n: int = 1) -> None:
        with self._lock:
            self.counts[key] += n


class NewsGate:
    """Stops news lookups after repeated refusals (we never try to get around a block)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._refusals = 0

    @property
    def open(self) -> bool:
        return self._refusals < NEWS_MAX_REFUSALS

    def record(self, status: int) -> None:
        with self._lock:
            self._refusals = self._refusals + 1 if status in (429, 503) else 0


@dataclass(frozen=True)
class Site:
    page: classify.PageClass | None
    status: str
    boards: tuple  # (provider, token) on the global job boards
    india_boards: tuple  # (provider, board) on Keka / Zoho / Freshteam / Darwinbox
    site_jobs: tuple  # JobPostings (schema.org) on the homepage or careers page


def homepage(fetcher, seed: Seed, stats: Stats) -> Site:
    if not seed.domain:
        stats.add("homepage: no domain")
        return Site(None, "no domain", (), (), ())
    resp = fetcher.get(f"https://{seed.domain}")
    if resp.status == -1:
        stats.add("homepage: robots.txt disallows")
        return Site(None, "robots.txt disallows", (), (), ())
    if not resp.ok:
        stats.add("homepage: failed")
        return Site(None, f"failed ({resp.status})", (), (), ())
    stats.add("homepage: ok")
    page = classify.classify_text(classify.page_text(resp.text), seed.name)
    html = resp.text
    link = classify.careers_link(resp.text, resp.url)
    if link:
        careers = fetcher.get(link)
        html += " " + careers.url + " " + careers.text
        stats.add("careers page: fetched")
    boards = tuple(classify.ats_tokens_from_html(html))
    india_boards = tuple(india_ats.india_boards_from_html(html))
    site_jobs = tuple(job_postings(html))
    for label, found in (("ATS link found on site", boards), ("India ATS link found on site", india_boards),
                         ("JobPosting on own site", site_jobs)):
        if found:
            stats.add(label)
    return Site(page, "ok", boards, india_boards, site_jobs)


def board_is_theirs(fetcher, seed: Seed, text: str, jobs) -> bool:
    """A guessed board is the company's when its data, a job URL or the first job page names the domain."""
    domain = seed.domain.lower()
    if not domain:
        return False
    if domain in text.lower() or any(domain in j.url.lower() for j in jobs):
        return True
    first = next((j.url for j in jobs if j.url), "")
    return bool(first) and domain in fetcher.get(first).text.lower()


def find_jobs(fetcher, seed: Seed, boards, cutoff: date, today: date, stats: Stats):
    """The first global board (linked ones first, then guessed names) that returns this company's jobs."""
    guesses = [(p, t) for t in ats.token_guesses(seed.name, seed.domain, config.MAX_TOKEN_GUESSES)
               for p in ats.GUESS_PROVIDERS]
    for provider, token in list(dict.fromkeys(list(boards) + guesses)):
        resp = fetcher.get(ats.api_url(provider, token))
        if not resp.ok:
            continue
        jobs = ats.parse_jobs(provider, resp.text, token)
        if not jobs:
            continue
        if (provider, token) not in boards and not board_is_theirs(fetcher, seed, resp.text, jobs):
            stats.add("ATS: guessed board not confirmed as theirs, skipped")
            continue
        stats.add(f"ATS: {provider} board found")
        summary = ats.summarize(provider, token, jobs, cutoff, today)
        if summary.india_fresh:
            stats.add(f"ATS: {provider} fresh India jobs")
        return summary
    return None


def find_india_jobs(fetcher, seed: Seed, linked, cutoff: date, today: date, stats: Stats):
    """Keka / Zoho Recruit / Freshteam / Darwinbox: linked boards first, then guesses from the domain."""
    stem = seed.domain.split(".")[0] if seed.domain else ""
    for provider, board in list(dict.fromkeys(list(linked) + india_ats.guesses(stem))):
        jobs, org, site = india_ats.fetch_board(fetcher, provider, board)
        if not jobs:
            continue
        if (provider, board) not in linked and not india_ats.same_company(org, site, seed.name, seed.domain):
            stats.add("India ATS: guessed board not confirmed as theirs, skipped")
            continue
        stats.add(f"India ATS: {provider} board found")
        summary = ats.summarize(provider, board, jobs, cutoff, today)
        if summary.india_fresh:
            stats.add(f"India ATS: {provider} fresh India jobs")
        return summary
    return None


def find_news(fetcher, seed: Seed, gate: NewsGate, cutoff: date, today: date, stats: Stats):
    name = news.clean_name(seed.name)
    if len(name) < config.NEWS_MIN_NAME_LEN:
        stats.add("news: name too short, skipped")
        return ()
    if not gate.open:
        stats.add("news: stopped after refusals")
        return ()
    resp = fetcher.get(news.rss_url(name))
    gate.record(resp.status)
    items = news.parse_rss(resp.text) if resp.ok else None
    if items is None:
        stats.add("news: robots.txt disallows" if resp.status == -1 else f"news: failed ({resp.status})")
        return ()
    stats.add("news: ok")
    fresh = tuple(news.fresh_items(items, seed.name, cutoff, today))
    if fresh:
        stats.add("news: fresh items found")
    return fresh


def best_jobs(*found):
    """The first source with fresh India jobs, else the first source that had any jobs."""
    found = [f for f in found if f]
    return next((f for f in found if f.india_fresh), found[0] if found else None)


def evidence_text(jobs, items) -> str:
    parts = [f"{jobs.newest} {jobs.url}"] if jobs and jobs.india_fresh else []
    return " | ".join(parts + [f"{n.published} {n.url}" for n in items[:3]])


def research(seed: Seed, fetcher, gate: NewsGate, pool, cutoff: date, today: date, stats: Stats) -> dict:
    site = homepage(fetcher, seed, stats)
    site_jobs = ats.summarize("careers page", seed.domain, list(site.site_jobs), cutoff, today) \
        if site.site_jobs else None
    jobs = best_jobs(find_jobs(fetcher, seed, site.boards, cutoff, today, stats),
                     find_india_jobs(fetcher, seed, site.india_boards, cutoff, today, stats), site_jobs)
    feed_items = feeds.for_company(pool, seed.name)
    if feed_items:
        stats.add("feeds: company mentioned")
    items = tuple(feed_items) + find_news(fetcher, seed, gate, cutoff, today, stats)
    ev = Evidence(seed.segment, seed.size_bucket, site.page, jobs, items)
    v = decide(ev)
    shown = india_news(ev) or items
    return build_row(seed, site, jobs, shown, v, cutoff, today)


def fit_for(seed: Seed, page) -> str:
    """'AI product', or a flag for a manual check when the page or name hints at a services firm."""
    if (page and page.services_hits) or classify.SERVICES_LIKE_NAME_RE.search(seed.name):
        return FIT_CHECK
    return FIT_DEFAULT


def build_row(seed: Seed, site: Site, jobs, shown, v, cutoff: date, today: date) -> dict:
    page, top = site.page, (shown[0] if shown else None)
    if v.evidence_type == EVIDENCE_JOBS:
        ev_date, ev_url = jobs.newest, jobs.url
    elif v.evidence_type == EVIDENCE_NEWS:
        ev_date, ev_url = top.published, top.url
    elif v.evidence_type == EVIDENCE_APOLLO:
        ev_date, ev_url = f"{cutoff}..{today}", ""
    else:
        ev_date, ev_url = "", ""
    return {
        "name": seed.name, "domain": seed.domain, "segment": seed.segment, "size_bucket": seed.size_bucket,
        "verdict": v.verdict, "fit": fit_for(seed, page) if v.verdict in (QUALIFIES, SMALL, APOLLO_ONLY) else "",
        "reason": v.reason, "freshness": v.freshness, "evidence_type": v.evidence_type,
        "evidence_date": ev_date or "", "evidence_url": ev_url or "",
        "notes": APOLLO_NOTE if v.verdict == APOLLO_ONLY else "",
        "business": page.business if page else "", "is_ai": page.is_ai if page else "",
        "services_hits": "; ".join(page.services_hits) if page else "",
        "product_hits": "; ".join(page.product_hits) if page else "", "homepage_status": site.status,
        "ats_provider": jobs.provider if jobs else "", "ats_token": jobs.token if jobs else "",
        "ats_total_jobs": jobs.total_jobs if jobs else "", "india_jobs_fresh": jobs.india_fresh if jobs else "",
        "india_job_newest": (jobs.newest or "") if jobs else "", "india_job_title": jobs.title if jobs else "",
        "india_job_url": jobs.url if jobs else "", "news_fresh": len(shown),
        "news_newest": top.published if top else "", "news_title": top.title if top else "",
        "news_url": top.url if top else "", "news_source": top.source if top else "",
        "evidence": evidence_text(jobs, list(shown)), "queries": seed.query,
    }


def seed_key(seed: Seed) -> str:
    return f"{seed.segment}|{seed.domain or seed.name.lower()}"


def check_out_dir(out: Path) -> None:
    """Refuse to write company data where git could pick it up."""
    try:
        rel = out.resolve().relative_to(REPO_ROOT)
    except ValueError:
        return
    if not rel.parts or rel.parts[0] not in IGNORED_DATA_DIRS:
        sys.exit(f"--out {out} is inside the repo; use a folder outside it or {sorted(IGNORED_DATA_DIRS)}")


def load_done(path: Path, redo: set[str]) -> dict[str, dict]:
    """Cached rows, minus those whose verdict is listed in --redo (they get researched again)."""
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {r["_key"]: r for r in rows if r["verdict"] not in redo}


def split_left_out(seeds, skip):
    left_out, todo = [], []
    for s in seeds:
        how = skip.match(s.name, s.domain)
        if how:
            left_out.append({"name": s.name, "domain": s.domain, "segment": s.segment,
                             "size_bucket": s.size_bucket, "matched_on": how})
        else:
            todo.append(s)
    return left_out, todo


def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", required=True)
    ap.add_argument("--leaveout", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--overrides", help="local CSV of manual decisions: domain,verdict,fit,notes")
    ap.add_argument("--redo", default="", help="comma-separated cached verdicts to research again")
    ap.add_argument("--today", default=date.today().isoformat(), help="YYYY-MM-DD (default: today)")
    ap.add_argument("--limit", type=int, default=0, help="research only the first N seeds (testing)")
    return ap.parse_args(argv)


def main(argv=None) -> None:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    out = Path(args.out)
    check_out_dir(out)
    out.mkdir(parents=True, exist_ok=True)
    today = date.fromisoformat(args.today)
    cutoff = cutoff_for(today, config.MAX_AGE_DAYS)
    left_out, todo = split_left_out(read_seeds(args.seeds)[: args.limit or None], leaveout.load(args.leaveout))
    cache = out / "results.jsonl"
    done = load_done(cache, {v.strip() for v in args.redo.split(",") if v.strip()})
    if args.redo:  # rewrite the cache without the rows that will be redone
        cache.write_text("".join(json.dumps(r, default=str) + "\n" for r in done.values()), encoding="utf-8")
    pending = [s for s in todo if seed_key(s) not in done]
    log.info("%d seeds, %d left out, %d cached, %d to research (cutoff %s)",
             len(todo) + len(left_out), len(left_out), len(todo) - len(pending), len(pending), cutoff)

    fetcher, gate, stats, lock = PoliteFetcher(), NewsGate(), Stats(), threading.Lock()
    pool = feeds.collect(fetcher, cutoff, today, stats) if pending else ()
    log.info("%d fresh items from Indian news feeds", len(pool))

    def work(seed: Seed) -> None:
        try:
            row = research(seed, fetcher, gate, pool, cutoff, today, stats)
        except Exception as exc:  # one bad site must not stop the run; logged and counted
            log.warning("%s: %s", seed.name, exc)
            stats.add("errors")
            return
        with lock:
            done[seed_key(seed)] = {**row, "_key": seed_key(seed)}
            with open(cache, "a", encoding="utf-8") as f:
                f.write(json.dumps(done[seed_key(seed)], default=str) + "\n")
            if len(done) % 25 == 0:
                log.info("%d researched", len(done))

    with ThreadPoolExecutor(max_workers=config.WORKERS) as pool_exec:
        list(pool_exec.map(work, pending))

    manual = overrides.load(args.overrides)
    rows = [overrides.apply(done[seed_key(s)], manual) for s in todo if seed_key(s) in done]
    write_outputs(rows, left_out, stats.counts, out, cutoff)
    log.info("wrote %s", out / "candidates.csv")
    print((out / "summary.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()

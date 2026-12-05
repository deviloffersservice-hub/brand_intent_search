"""Research every seed: homepage, public job boards, Google News; write candidates.csv and summary.md.

    python -m ai_companies.run --seeds seeds.csv --leaveout leaveout.csv --out DIR

Data stays local: the output folder must be outside this repo or in a git-ignored data folder.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from . import ats, classify, config, leaveout, news
from .dates import cutoff_for
from .net import PoliteFetcher
from .seeds import Seed, read_seeds
from .verdict import QUALIFIES, REJECT, SMALL, UNSURE, Evidence, decide, india_news

log = logging.getLogger("ai_companies")

REPO_ROOT = Path(__file__).resolve().parents[1]
IGNORED_DATA_DIRS = {"ai_companies_data", "local_data"}  # listed in .gitignore
VERDICT_ORDER = {QUALIFIES: 0, SMALL: 1, UNSURE: 2, REJECT: 3}
NEWS_MAX_REFUSALS = 3  # Google News answering 429/503 this many times in a row: stop asking this run
FIELDS = ["name", "domain", "segment", "size_bucket", "verdict", "reason", "freshness", "business", "is_ai",
          "services_hits", "product_hits", "homepage_status", "ats_provider", "ats_token", "ats_total_jobs",
          "india_jobs_fresh", "india_job_newest", "india_job_title", "india_job_url", "news_fresh",
          "news_newest", "news_title", "news_url", "news_source", "evidence", "queries"]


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


def homepage(fetcher, seed: Seed, stats: Stats):
    """(PageClass or None, status label, linked ATS boards)."""
    if not seed.domain:
        stats.add("homepage: no domain")
        return None, "no domain", []
    resp = fetcher.get(f"https://{seed.domain}")
    if resp.status == -1:
        stats.add("homepage: robots.txt disallows")
        return None, "robots.txt disallows", []
    if not resp.ok:
        stats.add("homepage: failed")
        return None, f"failed ({resp.status})", []
    stats.add("homepage: ok")
    page = classify.classify_text(classify.page_text(resp.text), seed.name)
    boards = classify.ats_tokens_from_html(resp.text)
    if not boards:
        link = classify.careers_link(resp.text, resp.url)
        if link:
            careers = fetcher.get(link)
            boards = classify.ats_tokens_from_html(careers.url + " " + careers.text)
            stats.add("careers page: fetched")
    if boards:
        stats.add("ATS link found on site")
    return page, "ok", boards


def find_jobs(fetcher, seed: Seed, boards, cutoff: date, today: date, stats: Stats):
    """The first board (linked ones first, then guessed names) that returns jobs."""
    guesses = [(p, t) for t in ats.token_guesses(seed.name, seed.domain, config.MAX_TOKEN_GUESSES)
               for p in ats.GUESS_PROVIDERS]
    for provider, token in list(dict.fromkeys(list(boards) + guesses)):
        resp = fetcher.get(ats.api_url(provider, token))
        if not resp.ok:
            continue
        jobs = ats.parse_jobs(provider, resp.text, token)
        if jobs and (provider, token) not in boards and not ats.board_matches(resp.text, seed.name, seed.domain):
            stats.add("ATS: guessed board is another company, skipped")
            continue
        if jobs:
            stats.add(f"ATS: {provider} board found")
            summary = ats.summarize(provider, token, jobs, cutoff, today)
            if summary.india_fresh:
                stats.add(f"ATS: {provider} fresh India jobs")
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


def evidence_text(jobs, items) -> str:
    parts = []
    if jobs and jobs.india_fresh:
        parts.append(f"{jobs.newest} {jobs.url}")
    parts += [f"{n.published} {n.url}" for n in items[:3]]
    return " | ".join(parts)


def research(seed: Seed, fetcher, gate: NewsGate, cutoff: date, today: date, stats: Stats) -> dict:
    page, status, boards = homepage(fetcher, seed, stats)
    jobs = find_jobs(fetcher, seed, boards, cutoff, today, stats)
    items = find_news(fetcher, seed, gate, cutoff, today, stats)
    ev = Evidence(seed.segment, seed.size_bucket, page, jobs, items)
    v = decide(ev)
    shown = india_news(ev) or items  # India-relevant items first in the news columns
    top = shown[0] if shown else None
    return {
        "name": seed.name, "domain": seed.domain, "segment": seed.segment, "size_bucket": seed.size_bucket,
        "verdict": v.verdict, "reason": v.reason, "freshness": v.freshness,
        "business": page.business if page else "", "is_ai": page.is_ai if page else "",
        "services_hits": "; ".join(page.services_hits) if page else "",
        "product_hits": "; ".join(page.product_hits) if page else "", "homepage_status": status,
        "ats_provider": jobs.provider if jobs else "", "ats_token": jobs.token if jobs else "",
        "ats_total_jobs": jobs.total_jobs if jobs else "", "india_jobs_fresh": jobs.india_fresh if jobs else "",
        "india_job_newest": jobs.newest or "" if jobs else "", "india_job_title": jobs.title if jobs else "",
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


def load_done(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    done = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            done[row["_key"]] = row
    return done


def write_outputs(rows: list[dict], left_out: list[dict], stats: Stats, out: Path, cutoff: date) -> None:
    rows = sorted(rows, key=lambda r: (VERDICT_ORDER.get(r["verdict"], 9), r["segment"], r["name"].lower()))
    with open(out / "candidates.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    with open(out / "left_out.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["name", "domain", "segment", "size_bucket", "matched_on"])
        w.writeheader()
        w.writerows(left_out)
    (out / "summary.md").write_text(summary_text(rows, left_out, stats, cutoff), encoding="utf-8")


def summary_text(rows: list[dict], left_out: list[dict], stats: Stats, cutoff: date) -> str:
    segs = sorted({r["segment"] for r in rows} | {r["segment"] for r in left_out})
    lines = [f"# AI company research (evidence on/after {cutoff})", "",
             "| Segment | Seeds | Left out | qualifies | small | unsure | reject |", "|---|---|---|---|---|---|---|"]
    for s in segs:
        c = Counter(r["verdict"] for r in rows if r["segment"] == s)
        lo = sum(1 for r in left_out if r["segment"] == s)
        total = lo + sum(c.values())
        lines.append(f"| {s} | {total} | {lo} | {c[QUALIFIES]} | {c[SMALL]} | {c[UNSURE]} | {c[REJECT]} |")
    lines += ["", "## Sources", "", "| Source result | Count |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(stats.counts.items())]
    reasons = Counter(r["reason"].split(";")[0].split(" (")[0] for r in rows)
    lines += ["", "## Top reasons", ""] + [f"- {k}: {v}" for k, v in reasons.most_common(10)]
    return "\n".join(lines) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", required=True)
    ap.add_argument("--leaveout", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--today", default=date.today().isoformat(), help="YYYY-MM-DD (default: today)")
    ap.add_argument("--limit", type=int, default=0, help="research only the first N seeds (testing)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    out = Path(args.out)
    check_out_dir(out)
    out.mkdir(parents=True, exist_ok=True)
    today = date.fromisoformat(args.today)
    cutoff = cutoff_for(today, config.MAX_AGE_DAYS)
    skip = leaveout.load(args.leaveout)
    seeds = read_seeds(args.seeds)[: args.limit or None]

    left_out, todo = [], []
    for s in seeds:
        how = skip.match(s.name, s.domain)
        if how:
            left_out.append({"name": s.name, "domain": s.domain, "segment": s.segment,
                             "size_bucket": s.size_bucket, "matched_on": how})
        else:
            todo.append(s)
    cache = out / "results.jsonl"
    done = load_done(cache)
    pending = [s for s in todo if seed_key(s) not in done]
    log.info("%d seeds, %d left out, %d already done, %d to research (cutoff %s)",
             len(seeds), len(left_out), len(todo) - len(pending), len(pending), cutoff)

    fetcher, gate, stats, lock = PoliteFetcher(), NewsGate(), Stats(), threading.Lock()

    def work(seed: Seed) -> None:
        try:
            row = research(seed, fetcher, gate, cutoff, today, stats)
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

    with ThreadPoolExecutor(max_workers=config.WORKERS) as pool:
        list(pool.map(work, pending))

    rows = [done[seed_key(s)] for s in todo if seed_key(s) in done]
    write_outputs(rows, left_out, stats, out, cutoff)
    log.info("wrote %s", out / "candidates.csv")
    print((out / "summary.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()

import csv
import json
from datetime import date

import pytest

from ai_companies import run
from ai_companies.ats import IndiaJobs
from ai_companies.classify import classify_text
from ai_companies.net import Response
from ai_companies.news import NewsItem
from ai_companies.seeds import Seed
from ai_companies.verdict import Evidence, decide

TODAY, CUTOFF = date(2026, 12, 5), date(2026, 11, 5)
PRODUCT = classify_text("Acme AI: the generative AI platform. Pricing. Book a demo. " * 20, "Acme AI")
SERVICES = classify_text("IT services, consulting, staffing and outsourcing for AI. " * 20, "Globex")
JOBS = IndiaJobs("greenhouse", "acme", 12, 2, date(2026, 11, 20), "https://example.test/j", "ML Engineer")
NEWS_US = (NewsItem("Acme AI launches in Singapore", "https://example.test/n", date(2026, 12, 1), "Ex", ""),)


def test_verdicts():
    assert decide(Evidence("seg1", "51-500", PRODUCT, JOBS, ())).verdict == "qualifies"
    assert decide(Evidence("seg1", "11-50", PRODUCT, JOBS, ())).verdict == "small"
    assert decide(Evidence("seg1", "51-500", SERVICES, JOBS, ())).verdict == "reject"
    assert decide(Evidence("seg1", "51-500", None, JOBS, ())).verdict == "unsure"
    assert decide(Evidence("seg1", "51-500", PRODUCT, JOBS, ())).evidence_type == "jobs"


def test_ai_product_without_fresh_evidence_is_apollo_signal_only():
    v = decide(Evidence("seg1", "51-500", PRODUCT, None, ()))
    assert (v.verdict, v.freshness, v.evidence_type) == ("qualifies (Apollo signal only)", "stale", "apollo_job_filter")
    assert "not independently verified" in v.reason
    unclear = classify_text("Welcome to Acme AI", "Acme AI")
    assert decide(Evidence("seg1", "51-500", unclear, None, ())).verdict == "unsure"
    assert decide(Evidence("seg1", "51-500", SERVICES, None, ())).verdict == "reject"


def test_news_must_mention_india_outside_india_hq():
    assert decide(Evidence("seg1", "51-500", PRODUCT, None, NEWS_US)).verdict == "qualifies (Apollo signal only)"
    v = decide(Evidence("seg2", "51-500", PRODUCT, None, NEWS_US))
    assert (v.verdict, v.evidence_type) == ("qualifies", "news")
    from dataclasses import replace
    indian_outlet = (replace(NEWS_US[0], india_outlet=True),)
    assert decide(Evidence("seg1", "51-500", PRODUCT, None, indian_outlet)).verdict == "qualifies"


class FakeFetcher:
    """Serves synthetic responses by URL; everything else is a 404."""

    def __init__(self, pages):
        self.pages = pages
        self.seen = []

    def get(self, url):
        self.seen.append(url)
        return Response(url, 200, self.pages[url]) if url in self.pages else Response(url, 404, "")


def test_pipeline_end_to_end(tmp_path, monkeypatch):
    gh = json.dumps({"jobs": [{"title": "ML Engineer", "location": {"name": "Pune, India"},
                               "first_published": "2026-11-25T00:00:00Z", "absolute_url": "https://example.test/gh/7"}]})
    pages = {
        "https://acme.test": '<p>Generative AI platform. Pricing. Sign up.</p>'
                             '<a href="https://boards.greenhouse.io/acmejobs">Jobs</a>' + " filler" * 100,
        "https://boards-api.greenhouse.io/v1/boards/acmejobs/jobs?content=true": gh,
        "https://globex.test": "<p>IT services and consulting, staff augmentation, outsourcing. AI too.</p>",
    }
    fake = FakeFetcher(pages)
    monkeypatch.setattr(run, "PoliteFetcher", lambda: fake)
    seeds = tmp_path / "seeds.csv"
    seeds.write_text("name,domain,segment,size_bucket,query\nAcme AI,acme.test,seg1,51-500,q\n"
                     "Globex Consulting,globex.test,seg2,51-500,q\nHooli,hooli.test,seg3,11-50,q\n")
    leave = tmp_path / "leave.csv"
    leave.write_text("name,domain,source\nHooli,,x\n")
    out = tmp_path / "out"
    run.main(["--seeds", str(seeds), "--leaveout", str(leave), "--out", str(out), "--today", "2026-12-05"])
    rows = {r["name"]: r for r in csv.DictReader(open(out / "candidates.csv"))}
    assert rows["Acme AI"]["verdict"] == "qualifies" and rows["Acme AI"]["india_job_url"] == "https://example.test/gh/7"
    assert rows["Acme AI"]["india_job_newest"] == "2026-11-25"
    assert rows["Globex Consulting"]["verdict"] == "reject"
    assert "Hooli" not in rows and "Hooli" in (out / "left_out.csv").read_text()
    assert not any("hooli" in u for u in fake.seen)
    assert "| seg1 | 1 | 0 | 1 |" in (out / "summary.md").read_text()
    clean = list(csv.DictReader(open(out / "clean_list.csv")))
    assert [c["company"] for c in clean] == ["Acme AI"]
    assert clean[0]["evidence_type"] == "jobs" and clean[0]["evidence_url"] == "https://example.test/gh/7"
    assert clean[0]["fit"] == "AI product"


def test_out_dir_inside_repo_is_refused():
    with pytest.raises(SystemExit):
        run.check_out_dir(run.REPO_ROOT / "brand_intent")
    run.check_out_dir(run.REPO_ROOT / "ai_companies_data" / "x")  # git-ignored folder is fine


class RobotsFetcher(run.PoliteFetcher):
    """PoliteFetcher with canned robots.txt answers per host (no network)."""

    def __init__(self, robots):
        super().__init__(gap=0)
        self._canned = robots

    def _raw_get(self, url):
        host = url.split("/")[2]
        if not url.endswith("/robots.txt"):
            return Response(url, 200, "{}")
        status, text = self._canned[host]
        return Response(url, status, text)


def test_robots_rules():
    f = RobotsFetcher({"a.test": (200, "User-agent: LinkedInBot\nAllow: /v1/\nUser-agent: *\nDisallow: /\n"),
                       "b.test": (401, ""), "c.test": (503, ""), "d.test": (200, "User-agent: *\nDisallow: /rss/\n")})
    assert f.get("https://a.test/v1/x").status == -1
    assert f.get("https://b.test/x").status == 200  # 4xx robots.txt = no rules
    assert f.get("https://c.test/x").status == -1  # server error = stay away
    assert f.get("https://d.test/rss/search").status == -1 and f.get("https://d.test/topics").status == 200


def test_read_capped_stops_at_byte_limit(monkeypatch):
    from ai_companies import config, net

    class Slow:
        encoding = "utf-8"

        def iter_content(self, size):
            while True:
                yield b"a" * 10

    monkeypatch.setattr(config, "MAX_BYTES", 35)
    assert len(net._read_capped(Slow())) == 40


def test_workable_is_not_guessed_only_followed_from_links():
    fake = FakeFetcher({})
    run.find_jobs(fake, Seed("Acme AI", "acme.test", "seg1", "51-500", "q"), [], CUTOFF, TODAY, run.Stats())
    assert fake.seen and not any("workable" in u or "smartrecruiters" in u for u in fake.seen)
    fake = FakeFetcher({})
    run.find_jobs(fake, Seed("Acme AI", "acme.test", "seg1", "51-500", "q"), [("workable", "acme-ai")],
                  CUTOFF, TODAY, run.Stats())
    assert fake.seen[0] == "https://apply.workable.com/api/v1/widget/accounts/acme-ai"


def test_guessed_board_of_another_company_is_skipped():
    other = json.dumps({"jobs": [{"title": "Dev", "location": {"name": "Pune"}, "first_published": "2026-11-25",
                                  "absolute_url": "u", "content": "Globex Technology Services"}]})
    fake = FakeFetcher({"https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true": other})
    seed = Seed("Acme AI", "acme.test", "seg1", "51-500", "q")
    assert run.find_jobs(fake, seed, [], CUTOFF, TODAY, run.Stats()) is None
    linked = run.find_jobs(fake, seed, [("greenhouse", "acme")], CUTOFF, TODAY, run.Stats())
    assert linked is not None and linked.india_fresh == 1  # a board the site links to is trusted

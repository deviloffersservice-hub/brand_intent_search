"""Public job-board APIs (no key): Greenhouse, Lever, Ashby, Workable, SmartRecruiters."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date

from .dates import is_fresh, parse_date

API_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{token}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{token}",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{token}",
    "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{token}/postings",
}
PROVIDERS = tuple(API_URLS)
# Boards whose names are guessed. Workable rate-limits guessing (429) and SmartRecruiters' robots.txt
# disallows its API for other bots, so those two are used only when the company's site links to them.
GUESS_PROVIDERS = ("greenhouse", "lever", "ashby")

INDIA_RE = re.compile(
    r"\bindia\b|\bbengaluru\b|\bbangalore\b|\bmumbai\b|\bnew delhi\b|\bdelhi\b|\bncr\b|\bgurugram\b|\bgurgaon\b|"
    r"\bnoida\b|\bhyderabad\b|\bchennai\b|\bpune\b|\bkolkata\b|\bahmedabad\b|\bjaipur\b|\bkochi\b|\bcochin\b|"
    r"\bchandigarh\b|\bindore\b|\bcoimbatore\b|\bthiruvananthapuram\b|\btrivandrum\b|\bmysuru\b|\bmysore\b|"
    r"\bvadodara\b|\bnagpur\b|\bbhubaneswar\b|\bvisakhapatnam\b|\bmohali\b|\blucknow\b|\bsurat\b", re.I)
INDIA_COUNTRY_CODES = {"in", "ind"}
LEGAL_SUFFIX_RE = re.compile(r"\b(?:inc|llc|ltd|limited|pvt|private|corp|corporation|co|gmbh|plc|pte|bv|ag|sa)\b\.?",
                             re.I)


@dataclass(frozen=True)
class Job:
    title: str
    location: str
    posted: date | None
    url: str
    country: str = ""

    @property
    def in_india(self) -> bool:
        return self.country.lower() in INDIA_COUNTRY_CODES or bool(INDIA_RE.search(self.location))


@dataclass(frozen=True)
class IndiaJobs:
    provider: str
    token: str
    total_jobs: int
    india_fresh: int
    newest: date | None
    url: str
    title: str


def api_url(provider: str, token: str) -> str:
    return API_URLS[provider].format(token=token)


def _load(text: str):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _greenhouse(data) -> list[Job]:
    jobs = data.get("jobs") if isinstance(data, dict) else None
    return [Job(j.get("title", ""), (j.get("location") or {}).get("name", ""),
                parse_date(j.get("first_published") or j.get("updated_at")), j.get("absolute_url", ""))
            for j in jobs or []]


def _lever(data) -> list[Job]:
    if not isinstance(data, list):
        return []
    out = []
    for j in data:
        cats = j.get("categories") or {}
        where = " / ".join([cats.get("location") or ""] + list(cats.get("allLocations") or []))
        out.append(Job(j.get("text", ""), where, parse_date(j.get("createdAt")), j.get("hostedUrl", ""),
                       j.get("country") or ""))
    return out


def _ashby(data) -> list[Job]:
    jobs = data.get("jobs") if isinstance(data, dict) else None
    out = []
    for j in jobs or []:
        where = [j.get("location") or ""] + [s.get("location", "") for s in j.get("secondaryLocations") or []]
        country = ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry") or ""
        out.append(Job(j.get("title", ""), " / ".join(where), parse_date(j.get("publishedAt")),
                       j.get("jobUrl", ""), "in" if INDIA_RE.search(country) else ""))
    return out


def _workable(data) -> list[Job]:
    jobs = data.get("jobs") if isinstance(data, dict) else None
    out = []
    for j in jobs or []:
        places = [j.get("city", ""), j.get("state", ""), j.get("country", "")]
        places += [f"{p.get('city', '')} {p.get('country', '')}" for p in j.get("locations") or []]
        out.append(Job(j.get("title", ""), " / ".join(p for p in places if p),
                       parse_date(j.get("published_on") or j.get("created_at")),
                       j.get("url") or j.get("shortlink") or "", j.get("country_code", "") or ""))
    return out


def _smartrecruiters(data, token: str) -> list[Job]:
    jobs = data.get("content") if isinstance(data, dict) else None
    out = []
    for j in jobs or []:
        loc = j.get("location") or {}
        where = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("country")) if x)
        out.append(Job(j.get("name", ""), where or "", parse_date(j.get("releasedDate")),
                       f"https://jobs.smartrecruiters.com/{token}/{j.get('id', '')}", loc.get("country") or ""))
    return out


def parse_jobs(provider: str, text: str, token: str = "") -> list[Job] | None:
    """Jobs from an API response body; None when the body isn't that board's JSON (wrong token)."""
    data = _load(text)
    if data is None:
        return None
    if provider == "greenhouse":
        return _greenhouse(data) if isinstance(data, dict) and "jobs" in data else None
    if provider == "lever":
        return _lever(data) if isinstance(data, list) else None
    if provider == "ashby":
        return _ashby(data) if isinstance(data, dict) and "jobs" in data else None
    if provider == "workable":
        return _workable(data) if isinstance(data, dict) and "jobs" in data else None
    if provider == "smartrecruiters":
        return _smartrecruiters(data, token) if isinstance(data, dict) and "content" in data else None
    raise ValueError(f"unknown provider {provider}")


def summarize(provider: str, token: str, jobs: list[Job], cutoff: date, today: date) -> IndiaJobs:
    india = [j for j in jobs if j.in_india and is_fresh(j.posted, cutoff, today)]
    newest = max(india, key=lambda j: j.posted, default=None)
    return IndiaJobs(provider, token, len(jobs), len(india), newest.posted if newest else None,
                     newest.url if newest else "", newest.title if newest else "")


def board_matches(text: str, name: str, domain: str) -> bool:
    """A guessed board belongs to the company only if its jobs mention the company's domain or name."""
    low = text.lower()
    if domain and domain.lower() in low:
        return True
    bare = re.sub(r"\s+", " ", LEGAL_SUFFIX_RE.sub(" ", name)).strip(" ,.-").lower()
    return bool(bare) and re.search(r"(?<![a-z0-9])" + re.escape(bare) + r"(?![a-z0-9])", low) is not None


def token_guesses(name: str, domain: str, limit: int) -> list[str]:
    """Likely board names: the domain's first label ('acme' from acme.ai) and the name squashed ('acmeai')."""
    stem = (domain or "").lower().removeprefix("www.").split(".")[0]
    bare = LEGAL_SUFFIX_RE.sub(" ", name.lower())
    squashed = re.sub(r"[^a-z0-9]", "", bare)
    hyphened = re.sub(r"[^a-z0-9]+", "-", bare).strip("-")
    out: list[str] = []
    for t in (stem, squashed, hyphened):
        if t and len(t) >= 2 and t not in out:
            out.append(t)
    return out[:limit]

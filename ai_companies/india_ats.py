"""Job boards common in India (no key): Keka, Zoho Recruit, Freshteam; Darwinbox only via JSON-LD."""
from __future__ import annotations

import html as htmllib
import json
import re

from .ats import Job
from .dates import parse_date
from .jsonld import hiring_org, job_postings
from .leaveout import normalize_domain, normalize_name

INDIA_LINK_RE = re.compile(
    r"https?://(?P<keka>[a-z0-9-]+)\.keka\.com/careers|"
    r"https?://(?P<zoho>[a-z0-9-]+\.zohorecruit\.(?:in|com))|"
    r"https?://(?P<freshteam>[a-z0-9-]+)\.freshteam\.com|"
    r"https?://(?P<darwinbox>[a-z0-9-]+\.darwinbox\.in)[^\"'\s<>]*", re.I)
IGNORED_SUBDOMAINS = {"www", "cdn", "app", "help", "support", "careers", "api", "static"}
FRESHTEAM_DETAIL_PAGES = 6  # job pages read per Freshteam board (each carries a dated JobPosting)
ZOHO_JOBS_RE = re.compile(r'<input type="hidden" value="([^"]*)" id="jobs"')
ZOHO_WEBSITE_RE = re.compile(r'"website"\s*:\s*"([^"]*)"')
ZOHO_NAME_RE = re.compile(r'"company_name"\s*:\s*"([^"]*)"')


def india_boards_from_html(html: str) -> list[tuple[str, str]]:
    """(provider, board) pairs linked from a page: keka sub, zoho host, freshteam sub, darwinbox URL."""
    found: list[tuple[str, str]] = []
    for m in INDIA_LINK_RE.finditer(html):
        provider = m.lastgroup
        value = m.group(0) if provider == "darwinbox" else m.group(provider)
        sub = value.split("//")[-1].split(".")[0].lower()
        if sub not in IGNORED_SUBDOMAINS and (provider, value) not in found:
            found.append((provider, value))
    return found


def guesses(stem: str) -> list[tuple[str, str]]:
    """Likely boards for a company whose domain starts with `stem`."""
    if not stem:
        return []
    return [("keka", stem), ("zoho", f"{stem}.zohorecruit.in"), ("zoho", f"{stem}.zohorecruit.com"),
            ("freshteam", stem)]


def same_company(other_name: str, other_site: str, name: str, domain: str) -> bool:
    """A board's own company name/site agrees with the seed (domain equal, or names equal/contained)."""
    if other_site and domain and normalize_domain(other_site) == normalize_domain(domain):
        return True
    a, b = normalize_name(other_name), normalize_name(name)
    return bool(a and b) and (a == b or f" {b} " in f" {a} " or f" {a} " in f" {b} ")


def parse_keka(jobs_json: str, sub: str) -> list[Job] | None:
    try:
        data = json.loads(jobs_json)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, list):
        return None
    out = []
    for j in data:
        locs = j.get("jobLocations") or []
        where = " / ".join(", ".join(x for x in (l.get("city"), l.get("state"), l.get("countryName")) if x)
                           for l in locs)
        country = next((l.get("countryCode", "") for l in locs if l.get("countryCode")), "")
        out.append(Job(j.get("title", ""), where, parse_date(j.get("publishedOn")),
                       f"https://{sub}.keka.com/careers/jobdetails/{j.get('id', '')}", country or ""))
    return out


def keka_org_name(info_json: str) -> str:
    try:
        return str(json.loads(info_json).get("name", ""))
    except (TypeError, ValueError, AttributeError):
        return ""


def parse_zoho(page: str, host: str) -> tuple[list[Job] | None, str, str]:
    """(jobs, website, company name) from a Zoho Recruit careers page; jobs None if not such a page."""
    m = ZOHO_JOBS_RE.search(page)
    if not m:
        return None, "", ""
    try:
        data = json.loads(htmllib.unescape(m.group(1)))
    except ValueError:
        return None, "", ""
    text = htmllib.unescape(page)
    site = ZOHO_WEBSITE_RE.search(text)
    name = ZOHO_NAME_RE.search(text)
    jobs = [Job(j.get("Posting_Title") or j.get("Job_Opening_Name", ""),
                ", ".join(x for x in (j.get("City"), j.get("State"), j.get("Country")) if x),
                parse_date(j.get("Date_Opened")), f"https://{host}/jobs/Careers/{j.get('id', '')}",
                "in" if (j.get("Country") or "").lower() == "india" else "")
            for j in data if isinstance(j, dict) and j.get("Publish", True)]
    return jobs, site.group(1) if site else "", name.group(1) if name else ""


def freshteam_job_links(page: str, sub: str) -> list[str]:
    links = dict.fromkeys(re.findall(r'href="(/jobs/[A-Za-z0-9_-]{6,}/[^"#?]+)"', page))
    return [f"https://{sub}.freshteam.com{p}" for p in links][:FRESHTEAM_DETAIL_PAGES]


def fetch_board(fetcher, provider: str, board: str) -> tuple[list[Job] | None, str, str]:
    """(jobs, board's company name, board's website) for one board; jobs None when it doesn't exist."""
    if provider == "keka":
        resp = fetcher.get(f"https://{board}.keka.com/careers/api/jobs/default/active")
        jobs = parse_keka(resp.text, board) if resp.ok else None
        if not jobs:
            return jobs, "", ""
        info = fetcher.get(f"https://{board}.keka.com/careers/api/organization/default/careerportalinfo")
        return jobs, keka_org_name(info.text) if info.ok else "", ""
    if provider == "zoho":
        resp = fetcher.get(f"https://{board}/jobs/Careers")
        if not resp.ok:
            return None, "", ""
        jobs, site, name = parse_zoho(resp.text, board)
        return jobs, name, site
    if provider == "freshteam":
        resp = fetcher.get(f"https://{board}.freshteam.com/jobs")
        links = freshteam_job_links(resp.text, board) if resp.ok else []
        jobs, org = [], ""
        for link in links:
            page = fetcher.get(link)
            if page.ok:
                jobs += job_postings(page.text, link)
                org = org or hiring_org(page.text)
        return (jobs or None), org, ""
    if provider == "darwinbox":
        resp = fetcher.get(board)
        jobs = job_postings(resp.text, board) if resp.ok else []
        return (jobs or None), hiring_org(resp.text) if resp.ok else "", ""
    raise ValueError(f"unknown provider {provider}")

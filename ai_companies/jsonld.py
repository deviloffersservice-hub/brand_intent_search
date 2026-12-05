"""schema.org JobPosting objects from <script type="application/ld+json"> blocks."""
from __future__ import annotations

import html as htmllib
import json
import re

from .ats import Job
from .dates import parse_date

LD_RE = re.compile(r"""(?is)<script[^>]+type=["']application/ld\+json["'][^>]*>(.*?)</script>""")


def _blocks(html: str):
    """Parsed JSON-LD blocks; raw first, then HTML-unescaped (some sites escape the whole block)."""
    for block in LD_RE.findall(html):
        for text in (block.strip(), htmllib.unescape(block.strip())):
            try:
                yield json.loads(text, strict=False)
                break
            except ValueError:
                continue


def _walk(node):
    """Every dict inside a JSON-LD value (lists, @graph and nesting included)."""
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)
    elif isinstance(node, dict):
        yield node
        for key in ("@graph", "itemListElement", "item"):
            if key in node:
                yield from _walk(node[key])


def _is_job(node: dict) -> bool:
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    return "JobPosting" in kinds


def _location(node: dict) -> tuple[str, str]:
    """(readable location, country) from jobLocation (one place or a list)."""
    places = node.get("jobLocation") or []
    places = places if isinstance(places, list) else [places]
    parts, country = [], ""
    for place in places:
        addr = place.get("address", {}) if isinstance(place, dict) else {}
        if isinstance(addr, str):
            parts.append(addr)
            continue
        c = addr.get("addressCountry") or ""
        c = c.get("name", "") if isinstance(c, dict) else c
        country = country or c
        parts.append(", ".join(x for x in (addr.get("addressLocality"), addr.get("addressRegion"), c) if x))
    if node.get("jobLocationType") == "TELECOMMUTE":
        req = node.get("applicantLocationRequirements") or {}
        req = req if isinstance(req, list) else [req]
        parts += [r.get("name", "") for r in req if isinstance(r, dict)]
    return " / ".join(p for p in parts if p), country


def job_postings(html: str, page_url: str = "") -> list[Job]:
    """JobPostings on a page, with title, location, datePosted and URL."""
    jobs = []
    for data in _blocks(html):
        for node in _walk(data):
            if not _is_job(node):
                continue
            where, country = _location(node)
            jobs.append(Job(str(node.get("title", "")), where, parse_date(node.get("datePosted")),
                            str(node.get("url") or page_url), "in" if re.search(r"(?i)^(in|ind|india)$", country)
                            else ""))
    return jobs


def hiring_org(html: str) -> str:
    """The hiringOrganization name of the first JobPosting on a page ('' if none)."""
    for data in _blocks(html):
        for node in _walk(data):
            org = node.get("hiringOrganization") if _is_job(node) else None
            if isinstance(org, dict) and org.get("name"):
                return str(org["name"])
    return ""

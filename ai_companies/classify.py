"""Homepage text -> product vs services, and is it an AI company. Plain regular expressions, easy to tune."""
from __future__ import annotations

import html as htmllib
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

PRODUCT = "product"
SERVICES = "services"
UNCLEAR = "unclear"

# Each pattern counts once, however often it appears.
SERVICES_PATTERNS = [
    r"\bstaffing\b", r"\bstaff augmentation\b", r"\bconsult(?:ing|ancy|ants?)\b", r"\bit services\b",
    r"\boutsourc(?:ing|e)\b", r"\boffshore\b", r"\b(?:software |app |web )?development company\b",
    r"\bsolutions? provider\b", r"\brecruit(?:ment|ing)\b", r"\btraining (?:institute|courses?|programs?)\b",
    r"\bcorporate training\b", r"\bbootcamps?\b", r"\bhire (?:dedicated |remote )?developers\b",
    r"\bcustom software development\b", r"\bsystem integrators?\b", r"\b(?:digital|marketing|creative) agency\b",
    r"\btalent solutions\b", r"\bmanaged services\b",
    # training institutes / education programmes
    r"\bupskill(?:ing)?\b", r"\b(?:executive|certification|certificate|pg|post ?graduate|degree) "
    r"(?:programs?|programmes?|courses?)\b", r"\benrol(?:l)? now\b", r"\badmissions?\b",
    # IT services / consulting phrasing
    r"\bdigital transformation\b", r"\btechnology partner\b", r"\bdevelopment services\b", r"\bour services\b",
    r"\bservices we offer\b", r"\bdedicated (?:development )?teams?\b", r"\bnearshore\b",
    r"\b(?:data|digital|product|software|cloud|ai) engineering services\b",
    r"\b(?:ai|data|analytics|cloud|salesforce|microsoft|sap) consult", r"\bit solutions\b",
    r"\b(?:microsoft|salesforce|aws|google cloud|sap|servicenow) (?:gold |solutions |consulting )?partner\b",
    r"\bend-to-end (?:software|it|digital|technology) (?:services|solutions)\b",
    r"\bservices\s*(?:&|and)\s*solutions\b", r"\bsolutions\s*(?:&|and)\s*services\b",
    r"\bhire (?:an? )?(?:ai|ml|python|react|full[- ]stack) (?:developers?|engineers?)\b",
]
PRODUCT_PATTERNS = [
    r"\bplatform\b", r"\bpricing\b", r"\b(?:book|request|get|schedule) a demo\b", r"\bapi\b",
    r"\bsign ?up\b", r"\bfree trial\b", r"\bstart (?:for )?free\b", r"\btry (?:it )?(?:for )?free\b",
]
AI_RE = re.compile(r"\bai\b|\ba\.i\.|artificial intelligence|machine learning|\bml\b|\bllms?\b|generative|"
                   r"\bgen ?ai\b|agentic|\bai[- ]agents?\b|computer vision|\bnlp\b|deep learning|neural|"
                   r"conversational|copilot|large language model", re.I)
# Names that already say "services firm" (counts as one services signal).
SERVICES_NAME_RE = re.compile(r"\b(?:staffing|consult(?:ing|ancy|ants?)|infotech|it services|outsourcing|"
                              r"recruit(?:ment|ers)|training|academy|institute|agency)\b", re.I)

_SERVICES = [re.compile(p, re.I) for p in SERVICES_PATTERNS]
_PRODUCT = [re.compile(p, re.I) for p in PRODUCT_PATTERNS]
MIN_TEXT_FOR_NEGATIVE = 400  # below this the page is probably rendered by JavaScript; don't judge "not AI"

ATS_LINK_RE = re.compile(
    r"https?://(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?(?P<greenhouse>[A-Za-z0-9_-]+)|"
    r"https?://jobs\.(?:eu\.)?lever\.co/(?P<lever>[A-Za-z0-9_.-]+)|"
    r"https?://jobs\.ashbyhq\.com/(?P<ashby>[A-Za-z0-9_.%-]+)|"
    r"https?://apply\.workable\.com/(?P<workable>[A-Za-z0-9_-]+)|"
    r"https?://(?:careers|jobs)\.smartrecruiters\.com/(?P<smartrecruiters>[A-Za-z0-9_-]+)", re.I)
HREF_RE = re.compile(r"""href\s*=\s*["']([^"'#]+)["']""", re.I)
CAREERS_HREF_RE = re.compile(r"career|jobs|join-us|joinus|work-with-us|hiring", re.I)
IGNORED_ATS_TOKENS = {"embed", "api", "v1", "jobs", "job_board", "en", "en-us"}


@dataclass(frozen=True)
class PageClass:
    business: str  # product | services | unclear
    is_ai: bool
    services_hits: tuple[str, ...]
    product_hits: tuple[str, ...]
    text_len: int


def page_text(html: str) -> str:
    """Visible-ish text: title, meta description and body text without scripts/styles/tags."""
    meta = " ".join(re.findall(r"""<meta[^>]+(?:name|property)=["'](?:description|og:description)["'][^>]*"""
                               r"""content=["']([^"']*)["']""", html, re.I))
    body = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", html)
    body = re.sub(r"(?s)<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", htmllib.unescape(f"{meta} {body}")).strip()


def _hits(patterns, text: str) -> tuple[str, ...]:
    """The first matched words of each pattern that appears (each pattern counts once)."""
    found = (p.search(text) for p in patterns)
    return tuple(m.group(0).lower() for m in found if m)


SERVICES_WORD_RE = re.compile(r"\bservices?\b", re.I)
PRODUCT_WORD_RE = re.compile(r"\bplatform\b|\bproducts?\b|\bpricing\b|\bdemo\b|\bsign ?up\b|\bfree trial\b|\bapi\b",
                             re.I)
SERVICES_HEAVY_MIN = 6  # "services" said at least this often...
SERVICES_HEAVY_RATIO = 0.75  # ...and nearly as often as product words: one more services signal
# Words common in IT-services firm names; only used to flag rows for a manual check.
SERVICES_LIKE_NAME_RE = re.compile(r"\b(?:technologies|technology|solutions|systems|infotech|infosystems|softech|"
                                   r"software|labs|global|it|consultants?|services|innovations)\b", re.I)


def services_heavy(text: str) -> bool:
    s, p = len(SERVICES_WORD_RE.findall(text)), len(PRODUCT_WORD_RE.findall(text))
    return s >= SERVICES_HEAVY_MIN and s >= SERVICES_HEAVY_RATIO * p


def classify_text(text: str, name: str = "") -> PageClass:
    services = _hits(_SERVICES, text) + (("services-heavy page",) if services_heavy(text) else ())
    if name and SERVICES_NAME_RE.search(name):
        services = services + ("name:" + SERVICES_NAME_RE.search(name).group(0).lower(),)
    product = _hits(_PRODUCT, text)
    s, p = len(services), len(product)
    if s >= 2 and s >= p:
        business = SERVICES
    elif p >= 2 or (p == 1 and s == 0):
        business = PRODUCT
    else:
        business = UNCLEAR
    is_ai = bool(AI_RE.search(text) or AI_RE.search(name))
    return PageClass(business, is_ai, services, product, len(text))


def ats_tokens_from_html(html: str) -> list[tuple[str, str]]:
    """(provider, board token) pairs linked from a page, in order, without duplicates."""
    found: list[tuple[str, str]] = []
    for m in ATS_LINK_RE.finditer(html):
        provider = m.lastgroup
        token = m.group(provider)
        if token and token.lower() not in IGNORED_ATS_TOKENS and (provider, token) not in found:
            found.append((provider, token))
    return found


def careers_link(html: str, base_url: str) -> str | None:
    """The first same-site link that looks like a careers page."""
    base_host = urlsplit(base_url).netloc.lower().removeprefix("www.")
    for href in HREF_RE.findall(html):
        if not CAREERS_HREF_RE.search(href) or href.startswith(("mailto:", "javascript:")):
            continue
        url = urljoin(base_url, href)
        host = urlsplit(url).netloc.lower().removeprefix("www.")
        if host == base_host or host.endswith("." + base_host):
            return url
    return None

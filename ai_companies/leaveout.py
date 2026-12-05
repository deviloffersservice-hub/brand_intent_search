"""Companies already in outreach: match on domain first, then on the normalized name (exact)."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

LEGAL_WORDS = {"inc", "llc", "ltd", "limited", "pvt", "private", "corp", "corporation", "co", "company",
               "gmbh", "plc", "pte", "bv", "ag", "sa", "the"}
TWO_PART_SUFFIXES = {"co.in", "co.uk", "com.au", "co.jp", "com.sg", "co.za", "com.br", "org.in", "net.in",
                     "firm.in", "gen.in", "ind.in", "co.nz", "com.mx"}


def normalize_domain(value: str) -> str:
    """'https://www.App.Acme.ai/x' -> 'acme.ai' (the registrable part)."""
    v = (value or "").strip().lower()
    if "@" in v:
        v = v.split("@", 1)[1]
    v = re.sub(r"^[a-z]+://", "", v).split("/")[0].split("?")[0].split(":")[0].strip(".")
    v = v.removeprefix("www.")
    parts = [p for p in v.split(".") if p]
    if len(parts) < 2:
        return ""
    keep = 3 if ".".join(parts[-2:]) in TWO_PART_SUFFIXES and len(parts) >= 3 else 2
    return ".".join(parts[-keep:])


def normalize_name(value: str) -> str:
    """'Acme AI, Inc.' -> 'acme ai'. Only legal suffixes are dropped, so 'Acme AI Labs' != 'Acme'."""
    words = re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).split()
    return " ".join(w for w in words if w not in LEGAL_WORDS)


@dataclass(frozen=True)
class LeaveOut:
    domains: frozenset[str]
    names: frozenset[str]

    def match(self, name: str, domain: str) -> str:
        """'' when not in the list, else 'domain' or 'name'."""
        d = normalize_domain(domain)
        if d and d in self.domains:
            return "domain"
        n = normalize_name(name)
        if n and n in self.names:
            return "name"
        return ""


def build(rows) -> LeaveOut:
    """rows: iterable of dicts with 'name' and/or 'domain'."""
    rows = list(rows)
    domains = {normalize_domain(r.get("domain", "")) for r in rows}
    names = {normalize_name(r.get("name", "")) for r in rows}
    return LeaveOut(frozenset(d for d in domains if d), frozenset(n for n in names if n))


def load(path: str | Path) -> LeaveOut:
    with open(path, newline="", encoding="utf-8") as f:
        return build(list(csv.DictReader(f)))

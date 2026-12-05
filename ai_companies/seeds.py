"""Merge raw seed TSVs (name, domain, segment, size_bucket, query, apollo_id) into one seeds CSV.

    python -m ai_companies.seeds RAW.tsv [RAW2.tsv ...] --out seeds.csv
"""
from __future__ import annotations

import argparse
import csv
import html
from dataclasses import dataclass, replace

from .leaveout import normalize_domain, normalize_name

FIELDS = ["name", "domain", "segment", "size_bucket", "query"]


@dataclass(frozen=True)
class Seed:
    name: str
    domain: str
    segment: str
    size_bucket: str
    query: str


def parse_tsv_line(line: str) -> Seed | None:
    cols = line.rstrip("\n").split("\t")
    if len(cols) < 5 or not cols[0].strip():
        return None
    return Seed(html.unescape(cols[0]).strip(), normalize_domain(cols[1]), cols[2].strip(), cols[3].strip(), cols[4].strip())


def merge(seeds) -> list[Seed]:
    """One row per company per segment (by domain, else name); queries joined with '; '."""
    merged: dict[tuple[str, str], Seed] = {}
    for s in seeds:
        key = (s.segment, s.domain or "name:" + normalize_name(s.name))
        old = merged.get(key)
        if old is None:
            merged[key] = s
        elif s.query not in old.query.split("; "):
            merged[key] = replace(old, query=f"{old.query}; {s.query}")
    return list(merged.values())


def read_seeds(path: str) -> list[Seed]:
    with open(path, newline="", encoding="utf-8") as f:
        return [Seed(r["name"], r.get("domain", ""), r["segment"], r.get("size_bucket", ""), r.get("query", ""))
                for r in csv.DictReader(f)]


def write_seeds(seeds: list[Seed], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        w.writerows([s.name, s.domain, s.segment, s.size_bucket, s.query] for s in seeds)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("raw", nargs="+")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    raw = []
    for path in args.raw:
        with open(path, encoding="utf-8") as f:
            raw += [s for s in map(parse_tsv_line, f) if s]
    seeds = merge(raw)
    write_seeds(seeds, args.out)
    print(f"{len(raw)} raw rows -> {len(seeds)} seeds -> {args.out}")


if __name__ == "__main__":
    main()

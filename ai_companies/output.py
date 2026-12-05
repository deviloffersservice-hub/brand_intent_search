"""Write candidates.csv, clean_list.csv, left_out.csv and summary.md."""
from __future__ import annotations

import csv
from collections import Counter
from datetime import date
from pathlib import Path

from .verdict import APOLLO_ONLY, QUALIFIES, REJECT, SMALL, UNSURE

VERDICT_ORDER = {QUALIFIES: 0, SMALL: 1, APOLLO_ONLY: 2, UNSURE: 3, REJECT: 4}
VERDICTS = (QUALIFIES, APOLLO_ONLY, SMALL, UNSURE, REJECT)
FIELDS = ["name", "domain", "segment", "size_bucket", "verdict", "fit", "reason", "freshness", "evidence_type",
          "evidence_date", "evidence_url", "notes", "business", "is_ai", "services_hits", "product_hits",
          "homepage_status", "ats_provider", "ats_token", "ats_total_jobs", "india_jobs_fresh", "india_job_newest",
          "india_job_title", "india_job_url", "news_fresh", "news_newest", "news_title", "news_url", "news_source",
          "evidence", "queries", "manual"]
CLEAN_FIELDS = ["company", "domain", "segment", "size_bucket", "fit", "verdict", "evidence_type", "evidence_date",
                "evidence_url", "notes"]
CLEAN_VERDICTS = {QUALIFIES, SMALL, APOLLO_ONLY}


def sort_rows(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: (VERDICT_ORDER.get(r["verdict"], 9), r["segment"], r["name"].lower()))


def clean_rows(rows: list[dict]) -> list[dict]:
    return [{"company": r["name"], **{k: r.get(k, "") for k in CLEAN_FIELDS if k != "company"}}
            for r in sort_rows(rows) if r["verdict"] in CLEAN_VERDICTS]


def _write(path: Path, fields: list[str], rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def write_outputs(rows: list[dict], left_out: list[dict], counts: Counter, out: Path, cutoff: date) -> None:
    _write(out / "candidates.csv", FIELDS, sort_rows(rows))
    _write(out / "clean_list.csv", CLEAN_FIELDS, clean_rows(rows))
    _write(out / "left_out.csv", ["name", "domain", "segment", "size_bucket", "matched_on"], left_out)
    (out / "summary.md").write_text(summary_text(rows, left_out, counts, cutoff), encoding="utf-8")


def summary_text(rows: list[dict], left_out: list[dict], counts: Counter, cutoff: date) -> str:
    segs = sorted({r["segment"] for r in rows} | {r["segment"] for r in left_out})
    head = " | ".join(VERDICTS)
    lines = [f"# AI company research (evidence on/after {cutoff})", "",
             f"| Segment | Seeds | Left out | {head} |", "|" + "---|" * (3 + len(VERDICTS))]
    for s in segs:
        c = Counter(r["verdict"] for r in rows if r["segment"] == s)
        lo = sum(1 for r in left_out if r["segment"] == s)
        cells = " | ".join(str(c[v]) for v in VERDICTS)
        lines.append(f"| {s} | {lo + sum(c.values())} | {lo} | {cells} |")
    kinds = Counter(r.get("evidence_type") or "-" for r in rows if r["verdict"] in CLEAN_VERDICTS)
    lines += ["", "## Evidence behind the clean list", ""] + [f"- {k}: {v}" for k, v in kinds.most_common()]
    lines += ["", "## Sources (this run)", "", "| Source result | Count |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(counts.items())]
    reasons = Counter(r["reason"].split(";")[0].split(" (")[0] for r in rows)
    lines += ["", "## Top reasons", ""] + [f"- {k}: {v}" for k, v in reasons.most_common(10)]
    return "\n".join(lines) + "\n"

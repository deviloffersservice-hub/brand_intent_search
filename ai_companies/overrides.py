"""Manual review decisions kept in a local CSV (never in the repo): domain,verdict,fit,notes.

An empty cell leaves that field as the pipeline set it; notes are added to the row's notes.
"""
from __future__ import annotations

import csv
from pathlib import Path

from .leaveout import normalize_domain

FIELDS = ("verdict", "fit", "notes")


def load(path: str | Path | None) -> dict[str, dict]:
    if not path:
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {normalize_domain(r["domain"]): {k: (r.get(k) or "").strip() for k in FIELDS}
                for r in csv.DictReader(f) if normalize_domain(r.get("domain", ""))}


def apply(row: dict, overrides: dict[str, dict]) -> dict:
    """A new row with the manual decision for its domain applied."""
    o = overrides.get(normalize_domain(row.get("domain", "")))
    if not o:
        return row
    notes = "; ".join(x for x in (row.get("notes", ""), o["notes"]) if x)
    return {**row, "verdict": o["verdict"] or row["verdict"], "fit": o["fit"] or row.get("fit", ""),
            "notes": notes, "manual": "yes"}

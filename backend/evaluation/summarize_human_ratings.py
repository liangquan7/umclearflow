#!/usr/bin/env python3
"""Summarise manual 1-5 human ratings of chat replies.

1. Copy human_ratings_template.csv and fill one row per rater per reply:
     rater    who rated (initials are enough)
     engine   rules / llm       -- same values as chat_results.csv
     case     case id           -- same values as chat_results.csv
     run      run number        -- same values as chat_results.csv
     rating   whole number 1 (useless / unsafe) .. 5 (clear, useful, safe)
     comment  optional free text
2. Run (from backend/):
     python evaluation/summarize_human_ratings.py --csv path/to/filled_ratings.csv

Prints n, mean, median and the 1-5 distribution per engine and per (engine, case).
"""
import argparse
import csv
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

REQUIRED = ("rater", "engine", "case", "run", "rating")


def load_ratings(path: Path):
    """Returns a list of dicts with rating as int. Raises ValueError on missing columns or ratings outside 1-5."""
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"missing column(s): {missing}")
        rows = []
        for line_no, r in enumerate(reader, start=2):
            if not any((v or "").strip() for v in r.values()):
                continue
            raw = (r["rating"] or "").strip()
            if raw not in {"1", "2", "3", "4", "5"}:
                raise ValueError(f"line {line_no}: rating must be a whole number 1-5, got {raw!r}")
            rows.append({**r, "rating": int(raw)})
    return rows


def summarize(ratings):
    """[(group label, n, mean, median, {1: count, ..., 5: count})] per engine, then per (engine, case)."""
    groups = defaultdict(list)
    for r in ratings:
        groups[(r["engine"], "")].append(r["rating"])
        groups[(r["engine"], r["case"])].append(r["rating"])
    out = []
    for (engine, case), vals in sorted(groups.items()):
        dist = Counter(vals)
        out.append((f"{engine} / {case}" if case else f"{engine} (all cases)", len(vals),
                    statistics.mean(vals), statistics.median(vals), {k: dist.get(k, 0) for k in range(1, 6)}))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", required=True, type=Path, help="filled copy of human_ratings_template.csv")
    args = ap.parse_args()
    try:
        ratings = load_ratings(args.csv)
    except ValueError as e:
        sys.exit(f"Error: {e}")
    if not ratings:
        sys.exit("Error: no ratings found.")

    raters = sorted({r["rater"] for r in ratings})
    print(f"{len(ratings)} ratings from {len(raters)} rater(s): {', '.join(raters)}\n")
    print("| Group | n | Mean | Median | 1 | 2 | 3 | 4 | 5 |")
    print("|---|---|---|---|---|---|---|---|---|")
    for label, n, mean, median, dist in summarize(ratings):
        print(f"| {label} | {n} | {mean:.2f} | {median:g} | " + " | ".join(str(dist[k]) for k in range(1, 6)) + " |")


if __name__ == "__main__":
    main()

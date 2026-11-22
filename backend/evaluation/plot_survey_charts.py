"""Generate publication-ready 300-DPI charts and summary stats from the UM-ClearFlow Google Forms CSV export.

Usage:
    python backend/evaluation/plot_survey_charts.py --csv path/to/genuine_um_survey.csv --out backend/evaluation/survey_charts

Notes:
  - Strictly read-only on the input CSV: computes exact counts and percentages without modifying source data.
  - Excludes subgroups with n < 3 from cross-subgroup comparisons (reported transparently in summary output).
  - Runs basic integrity diagnostics (response count, burst-timestamp warning, duplicate comment check).
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Iterable

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# Palette aligned with UM-ClearFlow UI and academic print legibility
NAVY = "#0F172A"
BLUE = "#2563EB"
RED = "#DC2626"
AMBER = "#D97706"
GREEN = "#16A34A"
SLATE = "#475569"
LIGHT_GRID = "#E2E8F0"

HAZARD_MAP = [
    ("Flash Flood", "Flash Flood"),
    ("Fallen Tree", "Fallen Tree / Branches"),
    ("Blocked Drain", "Blocked Storm Drains"),
    ("Extreme Heat", "Extreme Heat / Squalls"),
    ("Slope / Soil", "Slope / Soil Risk"),
]

FEATURE_MAP = [
    ("Live OSM Campus Hazard Map", "Live OSM Hazard Map & Shelters"),
    ("Dynamic Safe Route Navigation", "Dynamic Safe Route Detours"),
    ("One-Tap SOS Button", "One-Tap SOS & Live GPS"),
    ("Photo Reporting with AI Vision Triage", "Photo Report + AI Vision Triage"),
    ("Open-Meteo 6-Hour Rain Forecast", "6-Hr Rain Forecast & Risk Matrix"),
    ("Community Verification", "Community Verify & 50m Merge"),
    ("Multilingual (EN/BM/ZH)", "Multilingual Safety Chatbot"),
]


def _find_col(headers: list[str], needle: str) -> str:
    low = needle.lower()
    for h in headers:
        if low in h.lower():
            return h
    raise KeyError(f"Could not find column matching {needle!r} in CSV headers: {headers}")


def _short_role(raw: str) -> str:
    r = raw.strip()
    if "Student" in r:
        return "Students"
    if "Academic" in r or "Lecturer" in r:
        return "Academic Staff"
    if "Residential College" in r or "(KK)" in r:
        return "Res College Staff"
    if "Administrative" in r or "JPPHB" in r:
        return "Admin / Facilities"
    return r[:24] or "Other"


def _short_commute(raw: str) -> str:
    c = raw.strip()
    if "Shuttle Bus" in c:
        return "UM Shuttle Bus"
    if "Walking" in c:
        return "Walking / Walkway"
    if "Driving" in c:
        return "Car / Motorcycle"
    if "Wheelchair" in c:
        return "Wheelchair / Ramp"
    if "Cycling" in c:
        return "Cycling"
    return c[:22] or "Other"


def _awareness_bucket(raw: str) -> str:
    s = raw.strip().lower()
    if s.startswith("no"):
        return "No Channel / Track"
    if "know the contact" in s:
        return "Contact Only (No Map)"
    if s.startswith("yes"):
        return "Easy Report & Track"
    return "Other"


def _parse_int(val: str) -> int | None:
    try:
        return int(float(val.strip()))
    except Exception:
        return None


def _count_substring_matches(values: Iterable[str], mapping: list[tuple[str, str]]) -> list[tuple[str, int]]:
    counts = []
    val_list = list(values)
    for needle, label in mapping:
        c = sum(1 for v in val_list if needle.lower() in v.lower())
        counts.append((label, c))
    counts.sort(key=lambda x: x[1], reverse=True)
    return counts


def _parse_timestamp(raw: str) -> datetime | None:
    s = raw.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%m/%d/%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _style_axes(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(SLATE)
    ax.spines["bottom"].set_color(SLATE)
    ax.tick_params(colors=NAVY, labelsize=9.5)
    ax.set_axisbelow(True)


def generate_all(csv_path: Path, out_dir: Path, min_subgroup_n: int = 3) -> dict:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError("CSV file has no header row.")
        headers = list(reader.fieldnames)
        rows = [r for r in reader if any((v or "").strip() for v in r.values())]

    n = len(rows)
    if n == 0:
        raise ValueError("CSV file contains 0 survey responses.")

    col_ts = headers[0]
    col_role = _find_col(headers, "primary role")
    col_commute = _find_col(headers, "primary mode of commuting")
    col_disrupt = _find_col(headers, "disrupted your movement")
    col_hazards = _find_col(headers, "climate-related hazards")
    col_report = _find_col(headers, "know how to report")
    col_features = _find_col(headers, "most valuable")
    col_offline = _find_col(headers, "works offline")
    col_perf = _find_col(headers, "fast loading")
    col_ui = _find_col(headers, "ease of navigation")
    col_comment = _find_col(headers, "specific campus location")

    # Integrity diagnostics (read-only warnings)
    timestamps = [dt for r in rows if (dt := _parse_timestamp(r.get(col_ts, ""))) is not None]
    rapid_gaps = 0
    if len(timestamps) >= 2:
        timestamps.sort()
        for a, b in zip(timestamps, timestamps[1:]):
            if (b - a).total_seconds() <= 15:
                rapid_gaps += 1
    non_empty_comments = [r.get(col_comment, "").strip() for r in rows if r.get(col_comment, "").strip()]
    dup_comments = {c: cnt for c, cnt in Counter(non_empty_comments).items() if cnt > 1}

    # Aggregations
    role_awareness: dict[str, Counter] = defaultdict(Counter)
    role_counts: Counter = Counter()
    overall_awareness: Counter = Counter()
    commute_counts: Counter = Counter()
    commute_severe: Counter = Counter()

    disrupt_scores, offline_scores, perf_scores, ui_scores = [], [], [], []

    for r in rows:
        role = _short_role(r.get(col_role, ""))
        aware = _awareness_bucket(r.get(col_report, ""))
        commute = _short_commute(r.get(col_commute, ""))

        role_counts[role] += 1
        role_awareness[role][aware] += 1
        overall_awareness[aware] += 1
        commute_counts[commute] += 1

        d = _parse_int(r.get(col_disrupt, ""))
        if d is not None:
            disrupt_scores.append(d)
            if d >= 4:
                commute_severe[commute] += 1
        if (v := _parse_int(r.get(col_offline, ""))) is not None:
            offline_scores.append(v)
        if (v := _parse_int(r.get(col_perf, ""))) is not None:
            perf_scores.append(v)
        if (v := _parse_int(r.get(col_ui, ""))) is not None:
            ui_scores.append(v)

    hazard_counts = _count_substring_matches((r.get(col_hazards, "") for r in rows), HAZARD_MAP)
    feature_counts = _count_substring_matches((r.get(col_features, "") for r in rows), FEATURE_MAP)

    out_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "axes.titleweight": "bold",
        "axes.titlesize": 11,
        "figure.facecolor": "white",
    })

    # ------------------------------------------------------------------ Fig 1
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.4), dpi=300)

    valid_roles = [r for r, cnt in role_counts.most_common() if cnt >= min_subgroup_n]
    buckets = ["No Channel / Track", "Contact Only (No Map)", "Easy Report & Track"]
    bucket_colors = [AMBER, BLUE, GREEN]
    x = np.arange(len(valid_roles))
    bottoms = np.zeros(len(valid_roles))
    for bucket, color in zip(buckets, bucket_colors):
        pcts = np.array([100.0 * role_awareness[r][bucket] / role_counts[r] for r in valid_roles])
        bars = ax1.bar(x, pcts, width=0.55, bottom=bottoms, label=bucket, color=color, edgecolor="white")
        for idx, p in enumerate(pcts):
            if p >= 10.0:
                ax1.text(x[idx], bottoms[idx] + p / 2.0, f"{p:.1f}%", ha="center", va="center",
                         color="white", fontsize=8.5, fontweight="bold")
        bottoms += pcts
    ax1.set_xticks(x)
    ax1.set_xticklabels([f"{r}\n(n={role_counts[r]})" for r in valid_roles])
    ax1.set_ylabel("Percentage of Respondents (%)", color=NAVY)
    ax1.set_ylim(0, 112)
    ax1.set_title("A. Reporting Channel Awareness by Role")
    ax1.grid(axis="y", color=LIGHT_GRID, linestyle="--", linewidth=0.7)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, 1.02), ncol=3, frameon=False, fontsize=7.8)
    _style_axes(ax1)

    valid_commutes = [c for c, cnt in commute_counts.most_common() if cnt >= min_subgroup_n]
    severe_pcts = [100.0 * commute_severe[c] / commute_counts[c] for c in valid_commutes]
    y2 = np.arange(len(valid_commutes))
    bars2 = ax2.barh(y2, severe_pcts, height=0.52, color=[RED if p >= 55 else BLUE for p in severe_pcts])
    ax2.set_yticks(y2)
    ax2.set_yticklabels([f"{c}\n(n={commute_counts[c]})" for c in valid_commutes])
    ax2.invert_yaxis()
    ax2.set_xlim(0, 100)
    ax2.set_xlabel("Severe Disruption Rate — Rating 4–5 (%)", color=NAVY)
    ax2.set_title("B. Severe Weather Disruption by Commute Mode")
    ax2.grid(axis="x", color=LIGHT_GRID, linestyle="--", linewidth=0.7)
    for bar, p, c in zip(bars2, severe_pcts, valid_commutes):
        ax2.text(p + 1.8, bar.get_y() + bar.get_height() / 2,
                 f"{p:.1f}% ({commute_severe[c]}/{commute_counts[c]})",
                 va="center", fontsize=8.8, color=NAVY, fontweight="bold")
    _style_axes(ax2)

    fig.tight_layout(pad=1.6)
    fig1_path = out_dir / "fig1_reporting_awareness_and_disruption.png"
    fig.savefig(fig1_path, dpi=300, bbox_inches="tight")
    plt.close(fig)

    # ------------------------------------------------------------------ Fig 2
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.6), dpi=300)

    h_labels = [lbl for lbl, _ in hazard_counts]
    h_pcts = [100.0 * c / n for _, c in hazard_counts]
    y_h = np.arange(len(h_labels))
    bars_h = ax1.barh(y_h, h_pcts, height=0.58, color=RED, alpha=0.88)
    ax1.set_yticks(y_h)
    ax1.set_yticklabels(h_labels)
    ax1.invert_yaxis()
    ax1.set_xlim(0, 102)
    ax1.set_xlabel("Respondents Observing Hazard (%)", color=NAVY)
    ax1.set_title(f"A. Observed UM Campus Hazards (n={n})")
    ax1.grid(axis="x", color=LIGHT_GRID, linestyle="--", linewidth=0.7)
    for bar, (lbl, c), p in zip(bars_h, hazard_counts, h_pcts):
        ax1.text(p + 1.5, bar.get_y() + bar.get_height() / 2, f"{p:.1f}% ({c})",
                 va="center", fontsize=8.5, color=NAVY, fontweight="bold")
    _style_axes(ax1)

    f_labels = [lbl for lbl, _ in feature_counts]
    f_pcts = [100.0 * c / n for _, c in feature_counts]
    y_f = np.arange(len(f_labels))
    bars_f = ax2.barh(y_f, f_pcts, height=0.60, color=BLUE, alpha=0.90)
    ax2.set_yticks(y_f)
    ax2.set_yticklabels(f_labels)
    ax2.invert_yaxis()
    ax2.set_xlim(0, 102)
    ax2.set_xlabel("Respondents Selecting Feature (%)", color=NAVY)
    ax2.set_title(f"B. Core UM-ClearFlow Feature Priorities (n={n})")
    ax2.grid(axis="x", color=LIGHT_GRID, linestyle="--", linewidth=0.7)
    for bar, (lbl, c), p in zip(bars_f, feature_counts, f_pcts):
        ax2.text(p + 1.5, bar.get_y() + bar.get_height() / 2, f"{p:.1f}% ({c})",
                 va="center", fontsize=8.5, color=NAVY, fontweight="bold")
    _style_axes(ax2)

    fig.tight_layout(pad=1.6)
    fig2_path = out_dir / "fig2_hazards_and_features.png"
    fig.savefig(fig2_path, dpi=300, bbox_inches="tight")
    plt.close(fig)

    # ------------------------------------------------------------------ Fig 3
    fig, ax = plt.subplots(figsize=(8.6, 3.8), dpi=300)
    metrics = [
        ("NFR-1: Sub-3s Emergency Loading", perf_scores, BLUE),
        ("NFR-1: Offline SQLite Caching", offline_scores, NAVY),
        ("Preliminary UI Usability Rating", ui_scores, GREEN),
        ("Severe Storm Disruption (4–5)", disrupt_scores, RED),
    ]
    labels_m = [m[0] for m in metrics]
    high_pcts = [100.0 * sum(1 for v in m[1] if v >= 4) / max(1, len(m[1])) for m in metrics]
    means = [float(np.mean(m[1])) if m[1] else 0.0 for m in metrics]
    colors_m = [m[2] for m in metrics]

    y_m = np.arange(len(labels_m))
    bars_m = ax.barh(y_m, high_pcts, height=0.55, color=colors_m, alpha=0.9)
    ax.set_yticks(y_m)
    ax.set_yticklabels(labels_m)
    ax.invert_yaxis()
    ax.set_xlim(0, 112)
    ax.set_xlabel("Share of Respondents Rating 4 or 5 out of 5 (%)", color=NAVY)
    ax.set_title(f"NFR Validation, UI Usability & Storm Disruption (n={n})")
    ax.grid(axis="x", color=LIGHT_GRID, linestyle="--", linewidth=0.7)
    for bar, p, avg, m in zip(bars_m, high_pcts, means, metrics):
        cnt45 = sum(1 for v in m[1] if v >= 4)
        ax.text(p + 1.5, bar.get_y() + bar.get_height() / 2,
                f"{p:.1f}% ({cnt45}/{len(m[1])})  |  Mean {avg:.2f}/5",
                va="center", fontsize=8.8, color=NAVY, fontweight="bold")
    _style_axes(ax)

    fig.tight_layout(pad=1.3)
    fig3_path = out_dir / "fig3_nfr_and_usability.png"
    fig.savefig(fig3_path, dpi=300, bbox_inches="tight")
    plt.close(fig)

    # ------------------------------------------------------------------ Summary MD
    no_track = overall_awareness["No Channel / Track"]
    contact_only = overall_awareness["Contact Only (No Map)"]
    friction = no_track + contact_only
    severe_total = sum(1 for v in disrupt_scores if v >= 4)

    summary_lines = [
        f"# UM-ClearFlow Survey Statistical Summary (n = {n})",
        "",
        "## Headline Metrics",
        f"- **Severe Disruption (4–5/5):** {100*severe_total/len(disrupt_scores):.1f}% ({severe_total}/{len(disrupt_scores)}, mean {np.mean(disrupt_scores):.2f}/5)",
        f"- **Reporting Friction (No Track + Contact Only):** {100*friction/n:.1f}% ({friction}/{n}) — No Track: {100*no_track/n:.1f}% ({no_track}/{n}), Contact Only: {100*contact_only/n:.1f}% ({contact_only}/{n})",
        f"- **NFR-1 Sub-3s Loading (4–5/5):** {100*sum(v>=4 for v in perf_scores)/len(perf_scores):.1f}% ({sum(v>=4 for v in perf_scores)}/{len(perf_scores)}, mean {np.mean(perf_scores):.2f}/5)",
        f"- **NFR-1 Offline SQLite Caching (4–5/5):** {100*sum(v>=4 for v in offline_scores)/len(offline_scores):.1f}% ({sum(v>=4 for v in offline_scores)}/{len(offline_scores)}, mean {np.mean(offline_scores):.2f}/5)",
        f"- **Preliminary UI Usability (4–5/5):** {100*sum(v>=4 for v in ui_scores)/len(ui_scores):.1f}% ({sum(v>=4 for v in ui_scores)}/{len(ui_scores)}, mean {np.mean(ui_scores):.2f}/5)",
        "",
        "## Observed Hazards",
        *[f"- {lbl}: {100*c/n:.1f}% ({c}/{n})" for lbl, c in hazard_counts],
        "",
        "## Top Valued Features",
        *[f"- {lbl}: {100*c/n:.1f}% ({c}/{n})" for lbl, c in feature_counts],
        "",
        "## Data Quality Diagnostics",
        f"- Rapid consecutive submissions (<=15s apart): **{rapid_gaps}**",
        f"- Duplicate non-empty open-ended comments: **{len(dup_comments)}**",
        f"- Subgroups excluded from cross-group charts (n < {min_subgroup_n}): "
        + (", ".join(f"{r} (n={c})" for r, c in role_counts.items() if c < min_subgroup_n) or "None"),
    ]
    summary_path = out_dir / "survey_summary.md"
    summary_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    return {
        "n": n,
        "rapid_gaps": rapid_gaps,
        "dup_comments": len(dup_comments),
        "charts": [fig1_path, fig2_path, fig3_path],
        "summary": summary_path,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate 300-DPI UM-ClearFlow survey charts from a Google Forms CSV.")
    parser.add_argument("--csv", required=True, type=Path, help="Path to Google Forms CSV export")
    parser.add_argument("--out", default=Path(__file__).with_name("survey_charts"), type=Path, help="Output folder for PNG charts")
    parser.add_argument("--min-subgroup", default=3, type=int, help="Minimum subgroup sample size for cross-group plots")
    args = parser.parse_args()

    res = generate_all(args.csv, args.out, min_subgroup_n=args.min_subgroup)
    print(f"Processed {res['n']} responses -> {args.out}")
    for p in res["charts"]:
        print(f"  Chart: {p}")
    print(f"  Summary: {res['summary']}")
    if res["rapid_gaps"] > 0 or res["dup_comments"] > 0:
        print(
            f"WARNING: Integrity check flagged {res['rapid_gaps']} rapid consecutive timestamps (<=15s) "
            f"and {res['dup_comments']} duplicate verbatim comments. Verify genuine respondent data before submission."
        )


if __name__ == "__main__":
    main()

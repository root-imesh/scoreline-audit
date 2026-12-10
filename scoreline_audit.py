"""Audit exact-score picks from a CSV file or an FPAI selected-forecast export."""

import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path


CSV_FIELDS = ("match_id", "pred_home", "pred_away", "actual_home", "actual_away")


def goals(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdigit():
        return int(value.strip())
    raise ValueError("goals must be nonnegative integers")


def probability(value):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("pick_probability must be a number between 0 and 1")
    p = float(value)
    if not math.isfinite(p) or not 0 <= p <= 1:
        raise ValueError("pick_probability must be a number between 0 and 1")
    return p


def csv_rows(stream):
    rows = csv.DictReader(stream, strict=True)
    fields = rows.fieldnames or []
    missing = set(CSV_FIELDS) - set(fields)
    if missing:
        raise ValueError("missing CSV columns: " + ", ".join(sorted(missing)))
    if len(fields) != len(set(fields)):
        raise ValueError("duplicate CSV column names")
    for row in rows:
        if None in row:
            raise ValueError(f"CSV line {rows.line_num} has extra fields")
        yield (*(row[key] for key in CSV_FIELDS), row.get("pick_probability"))


def fpai_rows(stream):
    forecasts = json.load(stream)
    if not isinstance(forecasts, list):
        raise ValueError("expected a list of forecasts such as selected_predictions.json")
    for index, row in enumerate(forecasts, 1):
        try:
            # The export ranks scorelines from most to least likely.
            top = row["summary"]["top_scores"][0]
            yield row["match_id"], top["home"], top["away"], row["hg"], row["ag"], top.get("p")
        except (TypeError, KeyError, IndexError, AttributeError) as exc:
            raise ValueError(f"forecast {index} has a missing or invalid field: {exc}") from exc


def label(score):
    return f"{score[0]}-{score[1]}"


def evaluate(rows):
    seen = set()
    picks, results, hits = Counter(), Counter(), Counter()
    sum_p = 0.0
    with_p = hits_with_p = 0
    for index, (match_id, ph, pa, ah, aa, raw_p) in enumerate(rows, 1):
        try:
            if not isinstance(match_id, str) or not match_id.strip():
                raise ValueError("match_id is required")
            match_id = match_id.strip()
            if match_id in seen:
                raise ValueError(f"duplicate match_id {match_id!r}")
            pick = goals(ph), goals(pa)
            result = goals(ah), goals(aa)
            p = probability(raw_p)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"record {index}: {exc}") from exc
        seen.add(match_id)
        picks[pick] += 1
        results[result] += 1
        hits[pick] += int(pick == result)
        if p is not None:
            with_p += 1
            sum_p += p
            hits_with_p += int(pick == result)
    n = len(seen)
    if not n:
        raise ValueError("no completed fixtures supplied")
    distribution = []
    for score in sorted(picks.keys() | results.keys(), key=lambda s: (-picks[s], -results[s], s)):
        distribution.append({
            "score": label(score), "picked": picks[score], "actual": results[score],
            "correct": hits[score], "pick_rate": picks[score] / n,
            "actual_rate": results[score] / n, "gap_pp": 100 * (picks[score] - results[score]) / n,
        })
    return {
        "matches": n, "correct": sum(hits.values()), "exact_accuracy": sum(hits.values()) / n,
        "always_1_1_correct": results[(1, 1)], "always_1_1_accuracy": results[(1, 1)] / n,
        "probability_check": {
            "matches": with_p, "expected_hits": sum_p, "observed_hits": hits_with_p,
        } if with_p else None,
        "distribution": distribution,
    }


def render(report):
    n = report["matches"]
    lines = [
        f"Completed fixtures: {n}",
        f"Exact picks correct: {report['correct']}/{n} ({report['exact_accuracy']:.1%})",
        f"Always pick 1-1: {report['always_1_1_correct']}/{n} ({report['always_1_1_accuracy']:.1%})",
    ]
    check = report["probability_check"]
    if check:
        lines.append(f"Top-pick confidence across {check['matches']} fixtures: "
                     f"{check['expected_hits']:.1f} expected hits, {check['observed_hits']} observed")
    lines.extend(("", "Score   Picks  Actual   Hits    Pick %  Actual %   Gap (pp)"))
    for row in report["distribution"]:
        lines.append(f"{row['score']:>5} {row['picked']:7} {row['actual']:7} {row['correct']:6} "
                     f"{row['pick_rate']:9.1%} {row['actual_rate']:9.1%} {row['gap_pp']:+10.1f}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="completed fixtures in CSV or FPAI .json format")
    parser.add_argument("--json", action="store_true", help="write a machine-readable report")
    args = parser.parse_args(argv)
    try:
        with args.input.open(encoding="utf-8-sig", newline="") as stream:
            read_rows = fpai_rows if args.input.suffix.lower() == ".json" else csv_rows
            report = evaluate(read_rows(stream))
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(2, f"scoreline-audit: {exc}\n")
    print(json.dumps(report, indent=2, allow_nan=False) if args.json else render(report))


if __name__ == "__main__":
    sys.exit(main())

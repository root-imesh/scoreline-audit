"""Compare football forecast models and generate offline evaluation dashboards."""

import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path


CSV_FIELDS = ("match_id", "pred_home", "pred_away", "actual_home", "actual_away")
VERSION = "0.2.0"
TOP_K = (1, 3, 5, 10)
OUTCOMES = ("Home", "Draw", "Away")
EPSILON = 1e-15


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


def csv_records(stream):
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
        yield row


def csv_rows(stream):
    for row in csv_records(stream):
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


def missing(value):
    return value is None or isinstance(value, str) and not value.strip()


def optional_probability(value):
    return None if missing(value) else probability(value)


def optional_text(value):
    if missing(value):
        return ""
    if not isinstance(value, str):
        raise ValueError("fixture metadata must be text")
    return value.strip()


def nonnegative_loss(value):
    if missing(value):
        return None
    if isinstance(value, bool):
        raise ValueError("exact score loss must be finite and nonnegative")
    loss = float(value)
    if not math.isfinite(loss) or loss < 0:
        raise ValueError("exact score loss must be finite and nonnegative")
    return loss


def validate_scores(raw):
    if isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, list) or not raw:
        raise ValueError("ranked_scores must be a nonempty array")
    scores = []
    seen = set()
    last_probability = 1.0
    for item in raw:
        home, away = goals(item["home"]), goals(item["away"])
        if (home, away) in seen:
            raise ValueError(f"duplicate ranked score {home}-{away}")
        seen.add((home, away))
        p = optional_probability(item.get("p"))
        if p is not None:
            if p > last_probability + 1e-9:
                raise ValueError("ranked score probabilities must be in descending order")
            last_probability = p
        scores.append({"home": home, "away": away, "p": p})
    if math.fsum(s["p"] for s in scores if s["p"] is not None) > 1 + 1e-6:
        raise ValueError("ranked score probabilities sum to more than one")
    return scores


def validate_outcomes(raw):
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
        raise ValueError("outcome probabilities must contain home, draw and away")
    values = [optional_probability(p) for p in raw]
    if all(p is None for p in values):
        return None
    if any(p is None for p in values) or not math.isclose(sum(values), 1.0, abs_tol=1e-6):
        raise ValueError("outcome probabilities must all be present and sum to one")
    return values


def negative_log(p):
    return -math.log(max(p, EPSILON))


def normalize_prediction(row):
    if not isinstance(row, dict):
        raise ValueError("forecast must be an object")
    match_id = optional_text(row["match_id"])
    if not match_id:
        raise ValueError("match_id is required")
    if "summary" in row:
        summary = row["summary"]
        actual = [goals(row["hg"]), goals(row["ag"])]
        scores = validate_scores(summary["top_scores"])
        outcomes = validate_outcomes(summary.get("outcomes"))
        score_loss = nonnegative_loss(row.get("loss"))
    else:
        actual = [goals(row["actual_home"]), goals(row["actual_away"])]
        pick = goals(row["pred_home"]), goals(row["pred_away"])
        confidence = optional_probability(row.get("pick_probability"))
        raw_scores = row.get("ranked_scores")
        if missing(raw_scores):
            raw_scores = [{"home": pick[0], "away": pick[1], "p": confidence}]
        scores = validate_scores(raw_scores)
        if (scores[0]["home"], scores[0]["away"]) != pick:
            raise ValueError("first ranked score must match the exact-score pick")
        if confidence is not None:
            if scores[0]["p"] is not None and not math.isclose(scores[0]["p"], confidence, abs_tol=1e-9):
                raise ValueError("pick_probability disagrees with the first ranked score")
            scores[0]["p"] = confidence
            scores = validate_scores(scores)
        raw_outcomes = row.get("outcomes")
        if missing(raw_outcomes):
            raw_outcomes = [row.get(key) for key in ("p_home", "p_draw", "p_away")]
        outcomes = validate_outcomes(raw_outcomes)
        score_loss = nonnegative_loss(row.get("exact_score_loss"))
        actual_probability = optional_probability(row.get("actual_score_probability"))
        if actual_probability is not None:
            calculated = negative_log(actual_probability)
            if score_loss is not None and not math.isclose(score_loss, calculated, abs_tol=1e-6):
                raise ValueError("exact_score_loss disagrees with actual_score_probability")
            score_loss = calculated
    fixture = {
        "match_id": match_id, "actual": actual,
        **{key: optional_text(row.get(key)) for key in ("season", "home", "away", "kickoff")},
    }
    prediction = {"scores": scores, "outcomes": outcomes, "score_loss": score_loss}
    return fixture, prediction


def read_groups(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix.lower() == ".csv":
            rows = list(csv_records(stream))
            yield None, rows
        elif path.suffix.lower() == ".json":
            data = json.load(stream)
            if isinstance(data, list):
                yield None, data
            elif isinstance(data, dict) and data:
                for name, rows in data.items():
                    if not isinstance(rows, list):
                        raise ValueError("expected a mapping from model names to forecast arrays")
                    yield name, rows
            else:
                raise ValueError("expected a forecast array or a mapping of model names to forecast arrays")
        else:
            raise ValueError("input must have a .csv or .json extension")


def load_dataset(paths):
    fixtures = {}
    models = {}
    for path in map(Path, paths):
        try:
            for group_name, rows in read_groups(path):
                if not rows:
                    raise ValueError("no completed fixtures supplied")
                for index, row in enumerate(rows, 1):
                    try:
                        fixture, prediction = normalize_prediction(row)
                        explicit_model = optional_text(row.get("model"))
                        if group_name and explicit_model and group_name != explicit_model:
                            raise ValueError("model name disagrees with the surrounding JSON group")
                        model = group_name or explicit_model or path.stem
                        if not model.strip():
                            raise ValueError("model name must not be blank")
                        models[model] = None
                        match_id = fixture["match_id"]
                        current = fixtures.setdefault(match_id, {**fixture, "predictions": {}})
                        if current["actual"] != fixture["actual"]:
                            raise ValueError(f"conflicting actual score for {match_id!r}")
                        if model in current["predictions"]:
                            raise ValueError(f"duplicate match_id {match_id!r} in model {model!r}")
                        for key in ("season", "home", "away", "kickoff"):
                            if current[key] and fixture[key] and current[key] != fixture[key]:
                                raise ValueError(f"conflicting {key} for {match_id!r}")
                            current[key] = current[key] or fixture[key]
                        current["predictions"][model] = prediction
                    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
                        raise ValueError(f"record {index}: {exc}") from exc
        except (OSError, ValueError, csv.Error) as exc:
            raise ValueError(f"{path}: {exc}") from exc
    if not fixtures:
        raise ValueError("no completed fixtures supplied")
    return {"models": list(models), "fixtures": sorted(
        fixtures.values(), key=lambda f: (f["kickoff"], f["match_id"])
    )}


def outcome_index(score):
    return 0 if score[0] > score[1] else 2 if score[0] < score[1] else 1


def score_pair(score):
    return score["home"], score["away"]


def calibration_bins(observations):
    bins = [[] for _ in range(10)]
    for confidence, hit in observations:
        bins[min(9, int(confidence * 10))].append((confidence, hit))
    return [
        {"lower": index / 10, "upper": (index + 1) / 10, "matches": len(bucket),
         "mean_probability": sum(p for p, _ in bucket) / len(bucket),
         "hit_rate": sum(hit for _, hit in bucket) / len(bucket)}
        for index, bucket in enumerate(bins) if bucket
    ]


def model_report(fixtures, model):
    if not fixtures:
        return None
    top_k = {str(k): {"matches": 0, "hits": 0} for k in TOP_K}
    confidence = []
    confusion = [[0] * 3 for _ in range(3)]
    expected = [0.0] * 3
    outcome_losses, brier_scores, score_losses = [], [], []
    rows = []
    for fixture in fixtures:
        prediction = fixture["predictions"][model]
        actual = tuple(fixture["actual"])
        scores = prediction["scores"]
        ranked = [score_pair(score) for score in scores]
        pick = ranked[0]
        p = scores[0]["p"]
        rows.append((fixture["match_id"], *pick, *actual, p))
        for k in TOP_K:
            if len(ranked) >= k:
                top_k[str(k)]["matches"] += 1
                top_k[str(k)]["hits"] += int(actual in ranked[:k])
        if p is not None:
            confidence.append((p, int(pick == actual)))
        probabilities = prediction["outcomes"]
        if probabilities is not None:
            observed = outcome_index(actual)
            chosen = max(range(3), key=probabilities.__getitem__)
            confusion[observed][chosen] += 1
            for index, prob in enumerate(probabilities):
                expected[index] += prob
            outcome_losses.append(negative_log(probabilities[observed]))
            brier_scores.append(sum((prob - int(index == observed)) ** 2
                                    for index, prob in enumerate(probabilities)))
        if prediction["score_loss"] is not None:
            score_losses.append(prediction["score_loss"])
    report = evaluate(rows)
    for metric in top_k.values():
        metric["accuracy"] = metric["hits"] / metric["matches"] if metric["matches"] else None
    n = len(outcome_losses)
    outcome_hits = sum(confusion[index][index] for index in range(3))
    report.update({
        "top_k": top_k,
        "calibration": calibration_bins(confidence),
        "top_pick_brier": (sum((p - hit) ** 2 for p, hit in confidence) / len(confidence)
                           if confidence else None),
        "outcome": {
            "matches": n, "hits": outcome_hits, "accuracy": outcome_hits / n if n else None,
            "confusion": confusion, "expected": expected,
            "log_loss": sum(outcome_losses) / n if n else None,
            "brier": sum(brier_scores) / n if n else None,
        },
        "score_log_loss": {
            "matches": len(score_losses),
            "mean": sum(score_losses) / len(score_losses) if score_losses else None,
        },
    })
    return report


def compare(dataset, models=None, season=None, team=None):
    if models is None:
        models = dataset["models"]
    if not models or not set(models).issubset(dataset["models"]) or len(models) != len(set(models)):
        raise ValueError("select at least one unique known model")
    eligible = [f for f in dataset["fixtures"] if (not season or f["season"] == season)
                and (not team or team in (f["home"], f["away"]))]
    coverage = {m: sum(m in f["predictions"] for f in eligible) for m in models}
    cohort = [f for f in eligible if all(m in f["predictions"] for m in models)]
    reports = {m: model_report(cohort, m) for m in models}
    return {
        "schema_version": VERSION, "scope": {"season": season, "team": team, "models": models,
        "eligible_fixtures": len(eligible), "common_fixtures": len(cohort), "coverage": coverage},
        "models": reports,
    }


def format_comparison(comparison):
    scope = comparison["scope"]
    lines = [f"Comparable fixtures: {scope['common_fixtures']} of {scope['eligible_fixtures']}", ""]
    if not scope["common_fixtures"]:
        return "\n".join(lines + ["No shared fixtures. Select a different model or filter."])
    for name, report in comparison["models"].items():
        k = report["top_k"]
        def accuracy(metric):
            return f"{metric['accuracy']:.1%} ({metric['matches']} fixtures)" if metric["matches"] else "N/A"
        loss = report["score_log_loss"]
        lines.extend([
            name, render(report),
            *(f"Top {key}: {accuracy(k[key])}" for key in ("3", "5", "10")),
            f"Outcome accuracy: {accuracy(report['outcome'])}",
            f"Score log loss: {loss['mean']:.5f} ({loss['matches']} fixtures)" if loss["matches"]
            else "Score log loss: N/A", "",
        ])
    return "\n".join(lines).rstrip()


def csv_safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + value
    return value


def write_csv_report(path, comparison):
    fields = ["model", "available", "common", "exact_accuracy", "always_1_1_accuracy",
              "top3_accuracy", "top3_n", "top5_accuracy", "top5_n", "top10_accuracy", "top10_n",
              "outcome_accuracy", "outcome_n", "outcome_log_loss", "outcome_brier",
              "score_log_loss", "score_loss_n", "top_pick_brier", "confidence_n"]
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        for name, report in comparison["models"].items():
            coverage = comparison["scope"]["coverage"][name]
            if report is None:
                writer.writerow([csv_safe(name), coverage, 0] + [""] * (len(fields) - 3))
                continue
            values = [name, coverage, report["matches"], report["exact_accuracy"], report["always_1_1_accuracy"]]
            for k in ("3", "5", "10"):
                metric = report["top_k"][k]
                values.extend([metric["accuracy"], metric["matches"]])
            outcome, loss = report["outcome"], report["score_log_loss"]
            values.extend([outcome["accuracy"], outcome["matches"], outcome["log_loss"], outcome["brier"],
                           loss["mean"], loss["matches"], report["top_pick_brier"],
                           (report["probability_check"] or {}).get("matches", 0)])
            writer.writerow([csv_safe(value) for value in values])


def write_dashboard(path, dataset):
    source = Path(__file__).resolve().parent
    template = (source / "dashboard.html").read_text(encoding="utf-8")
    for marker, filename in (("/* DASHBOARD_CSS */", "dashboard.css"),
                             ("/* AUDIT_METRICS */", "audit_metrics.js"),
                             ("/* DASHBOARD_JS */", "dashboard.js")):
        template = template.replace(marker, (source / filename).read_text(encoding="utf-8"), 1)
    # Escape HTML-significant characters inside the script's JSON text.
    data = json.dumps(dataset, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    template = template.replace("__AUDIT_DATA__", data, 1)
    path.write_text(template, encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="+", help="completed fixtures in one or more CSV or JSON files")
    parser.add_argument("--json", action="store_true", help="write a machine-readable report")
    parser.add_argument("--csv", type=Path, help="save a model-comparison CSV")
    parser.add_argument("--html", type=Path, help="generate a standalone interactive browser dashboard")
    parser.add_argument("--open", action="store_true", help="open the generated HTML in your browser")
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    if args.open and not args.html:
        parser.error("--open requires --html")
    try:
        paths = [p.resolve() for p in args.input]
        outputs = [p.resolve() for p in (args.csv, args.html) if p is not None]
        if any(p in paths for p in outputs) or len(outputs) != len(set(outputs)):
            raise ValueError("input and output paths must be distinct")
        dataset = load_dataset(args.input)
        comparison = compare(dataset)
        if not comparison["scope"]["common_fixtures"] and not args.html:
            raise ValueError("models have no shared fixtures; generate an HTML report to inspect them separately")
        if args.csv:
            write_csv_report(args.csv, comparison)
        if args.html:
            write_dashboard(args.html, dataset)
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(2, f"scoreline-audit: {exc}\n")
    if args.json:
        # Preserve the original single-model JSON keys.
        if len(dataset["models"]) == 1:
            comparison = {**next(iter(comparison["models"].values())), **comparison}
        print(json.dumps(comparison, indent=2, allow_nan=False))
    elif args.html or args.csv:
        for output in (args.html, args.csv):
            if output:
                print(f"Saved {output.resolve()}")
        print(f"Models: {len(dataset['models'])} | Common fixtures: {comparison['scope']['common_fixtures']}")
    else:
        print(format_comparison(comparison))
    if args.open:
        import webbrowser
        webbrowser.open(args.html.resolve().as_uri())


if __name__ == "__main__":
    sys.exit(main())

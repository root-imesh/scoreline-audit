# Scoreline Audit

Scoreline Audit 0.2 evaluates completed football forecasts. Compare models by exact-score and ranked-score accuracy, scoreline distribution, outcome probabilities and confidence calibration. It produces a self-contained interactive HTML report and runs offline.

## Quick start

Use Python 3.9 or newer. All Python dependencies are in the standard library. Extract or clone the repository, then run these commands from its directory:

```sh
python scoreline_audit.py example_models.json --html report.html --open
python scoreline_audit.py example_models.json --csv summary.csv
python scoreline_audit.py example_models.json --json > report.json
python -m unittest -v
```

The dashboard compares the fictional reference and challenger models. Select any combination of models, filter by season or team, inspect individual matches and export the filtered metrics as CSV or JSON. The HTML includes the normalized match data, so it can be opened on another device without a server.

The original CSV format and command still work:

```sh
python scoreline_audit.py example.csv
python scoreline_audit.py example.csv --json
```

The six fictional CSV fixtures include four 1-1 picks, two actual 1-1 results, and two correct exact-score picks. The old single-model JSON keys remain available, along with the extended report.

## Audit your own predictions

Use a UTF-8 CSV with one row per completed fixture. The first five columns below are required. Column order can vary. Use a unique match ID, a forecast recorded before kickoff, and the same scoring convention for the prediction and the result (for example, goals after 90 minutes).

```csv
match_id,pred_home,pred_away,actual_home,actual_away,pick_probability
match-001,1,1,2,0,0.12
```

Optional columns:

| Column | Meaning |
| --- | --- |
| `model` | Model name; defaults to the input filename without its extension |
| `season`, `home`, `away`, `kickoff` | Fixture metadata used by dashboard filters and inspection |
| `pick_probability` | Probability of the top exact score, from 0 to 1 |
| `ranked_scores` | JSON array of score objects containing `home`, `away` and optionally `p`, ranked from highest to lowest |
| `p_home`, `p_draw`, `p_away` | Home, draw and away probabilities; provide all three or leave all blank |
| `actual_score_probability` | Probability assigned to the observed full-time score; use this for exact-score log loss |
| `exact_score_loss` | An optional precomputed exact-score negative log likelihood |

Generic JSON accepts the same fields as the CSV, with an array of records or an object mapping model names to record arrays. JSON also accepts the `outcomes` array in home, draw, away order. See `example_models.json` for a complete example. Ranked score lists must begin with the submitted top pick, and published probabilities must be nonnegative, finite, at most one, and in descending order. Their total can be less than one when the list omits other scores.

One or more files can be supplied:

```sh
python scoreline_audit.py reference.csv challenger.csv --html comparison.html
```

FPAI users can pass a `selected_predictions.json` or `evaluation_predictions.json` export directly. The reader uses `summary.top_scores`, `summary.outcomes`, final goals `hg` and `ag`, and the archived `loss` value when available.

```sh
python scoreline_audit.py evaluation_predictions.json --html fpai-report.html --open
```

Comparison uses the intersection of match IDs after the season and team filters. Selecting one model uses that model's own fixtures. Duplicate match IDs in one model, inconsistent results or nonempty metadata across models, invalid probabilities and incomplete results produce errors.

## Read the report

| Column | Meaning |
| --- | --- |
| Picks | Fixtures where this was the model's first-choice score |
| Actual | Fixtures that ended with this score |
| Hits | Fixtures where the pick and final score both equal this score |
| Gap (pp) | Pick frequency minus result frequency, in percentage points |

A score can be the most likely individual outcome in many fixtures while having a small chance of occurring in each. Use the frequency gap to spot repetitive picks. Use exact hits and the probability check to see how those picks performed. The probability check is an aggregate comparison and can hide differences across confidence levels.

Additional metrics:

- **Top K accuracy:** the actual score appears in the first K ranked entries. The denominator includes only forecasts with at least K entries, and missing coverage is displayed explicitly.
- **Outcome accuracy:** the most likely of home win, draw and away win equals the observed result. Ties use the order home, draw, away. The confusion matrix retains individual outcome counts.
- **Outcome Brier score:** the sum of squared errors over the three mutually exclusive outcome probabilities, averaged across covered fixtures.
- **Outcome log loss:** the average negative natural logarithm of the probability assigned to the observed outcome. Zero probabilities use a floor of 1e-15.
- **Exact-score log loss:** uses the explicitly supplied probability of the observed score or archived precomputed loss. An observed score missing from a partial top-K export is insufficient for computing this metric.
- **Top-pick calibration:** mean first-pick probability versus empirical exact hit rate in each decile of confidence. The binary Brier score is the average squared probability error.

Log loss and Brier scores are better when lower. Coverage counts appear beside each optional metric because partial ranked lists and missing probabilities can affect comparability. This is a retrospective evaluation tool. Use forecasts stored before kickoff and reserve untouched future fixtures for prospective assessment.

All numbers are computed from the supplied records. The HTML needs no internet connection and contains no external scripts. The included samples are fictional. Generated HTML reports embed input-derived fixture details, so review them before sharing.

## Tests

`python -m unittest -v` exercises input validation, coverage, metrics, filter scope and safe HTML generation. If Node.js is installed, it also checks that the browser calculation engine agrees with Python. The GitHub Actions workflow runs the suite and generates a demo dashboard.

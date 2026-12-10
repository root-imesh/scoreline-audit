# Scoreline Audit

Does your football model keep picking 1-1? Scoreline Audit counts how often each score is the model's first choice, how often it happens, and how often the pick is right for that particular fixture. It also compares exact-score accuracy with always choosing 1-1 on the same matches.

## Run the example

Use Python 3.9 or newer. All dependencies are in the standard library.

```sh
python scoreline_audit.py example.csv
python scoreline_audit.py example.csv --json
python -m unittest -v
```

The six fictional fixtures include four 1-1 picks. Two matches actually finished 1-1, and only one of those two had a 1-1 pick. The model got two exact scores right overall. Always picking 1-1 would also get two right, on a different pair of fixtures.

## Audit your own predictions

Use a UTF-8 CSV with one row per completed fixture. The first five columns below are required. Column order can vary. Use a unique match ID, a forecast recorded before kickoff, and the same scoring convention for the prediction and the result (for example, goals after 90 minutes).

```csv
match_id,pred_home,pred_away,actual_home,actual_away,pick_probability
match-001,1,1,2,0,0.12
```

The optional `pick_probability` is the model's probability of its exact-score pick, from 0 to 1. The report sums those probabilities and counts actual hits on the same subset. Blank probability cells are skipped for this calculation. Duplicate match IDs, missing results, and invalid probabilities produce an error.

FPAI users can pass a `selected_predictions.json` export directly. The reader uses the first entry in each forecast's ranked `summary.top_scores` list and the final goals in `hg` and `ag`.

```sh
python scoreline_audit.py selected_predictions.json
```

## Read the report

| Column | Meaning |
| --- | --- |
| Picks | Fixtures where this was the model's first-choice score |
| Actual | Fixtures that ended with this score |
| Hits | Fixtures where the pick and final score both equal this score |
| Gap (pp) | Pick frequency minus result frequency, in percentage points |

A score can be the most likely individual outcome in many fixtures while having a small chance of occurring in each. Use the frequency gap to spot repetitive picks. Use exact hits and the probability check to see how those picks performed. The probability check is an aggregate comparison and can hide differences across confidence levels.

The tool runs locally and sends no match data over the network.

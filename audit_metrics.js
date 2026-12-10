/* Evaluation functions for the offline report. Tested against the Python engine. */
const AuditMetrics = (() => {
  const ranks = [1, 3, 5, 10];
  const outcomes = ["Home", "Draw", "Away"];
  const scoreLabel = (h, a) => h + "-" + a;
  const outcomeIndex = ([h, a]) => h > a ? 0 : h < a ? 2 : 1;
  const mean = values => values.length ? values.reduce((sum, x) => sum + x, 0) / values.length : null;
  const hasModel = (fixture, model) => Object.prototype.hasOwnProperty.call(fixture.predictions, model);

  function modelReport(fixtures, model) {
    if (!fixtures.length) return null;
    const n = fixtures.length;
    const distribution = new Map();
    const topK = Object.fromEntries(ranks.map(k => [k, {matches: 0, hits: 0}]));
    const confidence = [];
    const expected = [0, 0, 0];
    const confusion = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
    const outcomeLosses = [];
    const outcomeBrier = [];
    const scoreLosses = [];
    const getScore = score => {
      if (!distribution.has(score)) {
        distribution.set(score, {score, picked: 0, actual: 0, correct: 0});
      }
      return distribution.get(score);
    };
    let correct = 0;
    let alwaysDrawCorrect = 0;
    for (const fixture of fixtures) {
      const prediction = fixture.predictions[model];
      const predicted = prediction.scores.map(s => scoreLabel(s.home, s.away));
      const actual = scoreLabel(...fixture.actual);
      const hit = Number(predicted[0] === actual);
      correct += hit;
      alwaysDrawCorrect += Number(actual === "1-1");
      getScore(actual).actual++;
      getScore(predicted[0]).picked++;
      getScore(predicted[0]).correct += hit;
      for (const rank of ranks) {
        if (predicted.length >= rank) {
          topK[rank].matches++;
          topK[rank].hits += Number(predicted.slice(0, rank).includes(actual));
        }
      }
      const p = prediction.scores[0].p;
      if (p !== null) confidence.push({p, hit});
      if (prediction.outcomes !== null) {
        const probs = prediction.outcomes;
        const observed = outcomeIndex(fixture.actual);
        const chosen = probs.indexOf(Math.max(...probs));
        confusion[observed][chosen]++;
        probs.forEach((prob, index) => expected[index] += prob);
        outcomeLosses.push(-Math.log(Math.max(probs[observed], 1e-15)));
        outcomeBrier.push(probs.reduce((sum, prob, index) => sum + (prob - Number(index === observed)) ** 2, 0));
      }
      if (prediction.score_loss !== null) scoreLosses.push(prediction.score_loss);
    }
    Object.values(topK).forEach(metric => {
      metric.accuracy = metric.matches ? metric.hits / metric.matches : null;
    });
    const bins = Array.from({length: 10}, () => []);
    confidence.forEach(obs => bins[Math.min(9, Math.floor(obs.p * 10))].push(obs));
    const calibration = bins.flatMap((bucket, i) => bucket.length ? [{
      lower: i / 10, upper: (i + 1) / 10, matches: bucket.length,
      mean_probability: mean(bucket.map(obs => obs.p)), hit_rate: mean(bucket.map(obs => obs.hit)),
    }] : []);
    const rows = [...distribution.values()].sort((a, b) => {
      const [ah, aa] = a.score.split("-").map(Number);
      const [bh, ba] = b.score.split("-").map(Number);
      return b.picked - a.picked || b.actual - a.actual || ah - bh || aa - ba;
    }).map(row => ({
      ...row, pick_rate: row.picked / n, actual_rate: row.actual / n,
      gap_pp: 100 * (row.picked - row.actual) / n,
    }));
    const outcomeHits = confusion.reduce((sum, row, index) => sum + row[index], 0);
    return {
      matches: n, correct, exact_accuracy: correct / n,
      always_1_1_correct: alwaysDrawCorrect, always_1_1_accuracy: alwaysDrawCorrect / n,
      probability_check: confidence.length ? {
        matches: confidence.length,
        expected_hits: confidence.reduce((sum, obs) => sum + obs.p, 0),
        observed_hits: confidence.reduce((sum, obs) => sum + obs.hit, 0),
      } : null,
      distribution: rows, top_k: topK, calibration,
      top_pick_brier: mean(confidence.map(obs => (obs.p - obs.hit) ** 2)),
      outcome: {
        matches: outcomeLosses.length, hits: outcomeHits,
        accuracy: outcomeLosses.length ? outcomeHits / outcomeLosses.length : null,
        confusion, expected, log_loss: mean(outcomeLosses), brier: mean(outcomeBrier),
      },
      score_log_loss: {matches: scoreLosses.length, mean: mean(scoreLosses)},
    };
  }

  function compare(dataset, models, season = null, team = null) {
    const eligible = dataset.fixtures.filter(f =>
      (!season || f.season === season) && (!team || f.home === team || f.away === team));
    const coverage = Object.fromEntries(models.map(m => [m, eligible.filter(f => hasModel(f, m)).length]));
    const cohort = models.length ? eligible.filter(f => models.every(m => hasModel(f, m))) : [];
    const reports = Object.fromEntries(models.map(m => [m, modelReport(cohort, m)]));
    return {
      report: {
        schema_version: "0.2.0",
        scope: {season, team, models, eligible_fixtures: eligible.length, common_fixtures: cohort.length, coverage},
        models: reports,
      },
      cohort,
    };
  }

  return {compare, modelReport, outcomes, scoreLabel};
})();

if (typeof module !== "undefined" && module.exports) module.exports = AuditMetrics;

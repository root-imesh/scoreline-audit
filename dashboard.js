(() => {
  "use strict";
  const data = JSON.parse(document.getElementById("audit-data").textContent);
  const $ = id => document.getElementById(id);
  const percent = value => value == null ? "—" : (value * 100).toFixed(1) + "%";
  const decimal = value => value == null ? "—" : value.toFixed(3);
  const score = AuditMetrics.scoreLabel;
  const outcomeNames = AuditMetrics.outcomes;
  const PAGE_SIZE = 15;
  let report;
  let cohort = [];
  let focus = data.models[0];
  let page = 0;
  let selectedMatch = null;
  const selectedModels = new Set(data.models);

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = String(text);
    if (className) node.className = className;
    return node;
  }

  function table(id, headers, rows, rowClasses = []) {
    const target = typeof id === "string" ? $(id) : id;
    const head = element("thead");
    const header = element("tr");
    headers.forEach(label => {
      const th = element("th", label);
      th.scope = "col";
      header.append(th);
    });
    head.append(header);
    const body = element("tbody");
    rows.forEach((values, index) => {
      const row = element("tr", null, rowClasses[index]);
      values.forEach(value => {
        const cell = element("td");
        if (value instanceof Node) cell.append(value);
        else if (value != null) cell.textContent = String(value);
        row.append(cell);
      });
      body.append(row);
    });
    if (!rows.length) {
      const row = element("tr");
      const cell = element("td", "No data in this selection.");
      cell.colSpan = headers.length;
      row.append(cell);
      body.append(row);
    }
    target.replaceChildren(head, body);
  }

  function metric(value, n, format = percent) {
    const cell = element("span", n ? format(value) : "—");
    if (n) cell.append(element("small", "n = " + n));
    return cell;
  }

  function addOptions(target, values) {
    for (const value of values) {
      const option = element("option", value);
      option.value = value;
      target.append(option);
    }
  }

  function uniqueText(values) {
    return [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b));
  }

  function initializeFilters() {
    for (const name of data.models) {
      const checkbox = element("input");
      checkbox.type = "checkbox";
      checkbox.value = name;
      checkbox.checked = true;
      checkbox.addEventListener("change", () => {
        checkbox.checked ? selectedModels.add(name) : selectedModels.delete(name);
        update();
      });
      const label = element("label");
      label.append(checkbox, document.createTextNode(name));
      $("model-options").append(label);
    }
    addOptions($("season"), uniqueText(data.fixtures.map(f => f.season)));
    addOptions($("team"), uniqueText(data.fixtures.flatMap(f => [f.home, f.away])));
    $("season").addEventListener("change", update);
    $("team").addEventListener("change", update);
    $("focus").addEventListener("change", () => {
      focus = $("focus").value;
      renderFocus();
      renderComparison();
    });
    $("reset").addEventListener("click", () => {
      selectedModels.clear();
      data.models.forEach(name => selectedModels.add(name));
      $("model-options").querySelectorAll("input").forEach(input => input.checked = true);
      ["season", "team", "search", "match-result"].forEach(id => $(id).value = "");
      focus = data.models[0];
      update();
    });
    $("dataset-description").textContent =
      data.fixtures.length.toLocaleString() + " unique completed fixtures · " +
      data.models.length + " model" + (data.models.length === 1 ? "" : "s") + " loaded";
  }

  function update() {
    const names = data.models.filter(name => selectedModels.has(name));
    const result = AuditMetrics.compare(data, names, $("season").value || null, $("team").value || null);
    report = result.report;
    cohort = result.cohort;
    if (!names.includes(focus)) focus = names[0];
    $("focus").replaceChildren();
    addOptions($("focus"), names);
    $("focus").value = focus || "";
    const scope = report.scope;
    const modelCoverage = names.map(name => name + ": " + scope.coverage[name]).join(" · ");
    $("coverage").textContent = scope.common_fixtures + " shared / " + scope.eligible_fixtures +
      " eligible fixtures" + (modelCoverage ? " | Available by model: " + modelCoverage : "");
    $("empty-state").hidden = cohort.length > 0;
    $("report").hidden = !cohort.length;
    $("export-csv").disabled = !names.length;
    $("export-json").disabled = !names.length;
    if (!cohort.length) return;
    renderComparison();
    renderFocus();
  }

  function renderComparison() {
    const names = report.scope.models;
    const headers = ["Model", "Exact", "Top 3", "Top 5", "Top 10", "1X2 accuracy", "Score log loss ↓",
      "1X2 log loss ↓", "1X2 Brier ↓"];
    const rows = names.map(name => {
      const r = report.models[name];
      const outcome = r.outcome;
      return [name, metric(r.exact_accuracy, r.matches),
        ...["3", "5", "10"].map(k => metric(r.top_k[k].accuracy, r.top_k[k].matches)),
        metric(outcome.accuracy, outcome.matches),
        metric(r.score_log_loss.mean, r.score_log_loss.matches, decimal),
        metric(outcome.log_loss, outcome.matches, decimal), metric(outcome.brier, outcome.matches, decimal)];
    });
    table("comparison-table", headers, rows, names.map(name => name === focus ? "focus-row" : ""));
  }

  function renderCards(r) {
    const gap = r.exact_accuracy - r.always_1_1_accuracy;
    const stats = [
      ["Exact score", percent(r.exact_accuracy), r.correct + " / " + r.matches + " matches",
        gap < 0 ? "warning" : "good"],
      ["Always 1-1", percent(r.always_1_1_accuracy), r.always_1_1_correct + " baseline hits", ""],
      ["Top 5 accuracy", percent(r.top_k["5"].accuracy),
        r.top_k["5"].matches + " fixtures with 5 ranked scores", ""],
      ["Outcome accuracy", percent(r.outcome.accuracy), r.outcome.matches + " fixtures with 1X2 probabilities", ""],
    ];
    $("cards").replaceChildren(...stats.map(([label, value, desc, cls]) => {
      const card = element("article", null, "stat");
      card.append(element("span", label), element("strong", value, cls), element("small", desc));
      return card;
    }));
  }

  function pairedBars(target, rows, firstLabel, secondLabel) {
    target.replaceChildren();
    for (const row of rows) {
      const group = element("div", null, "bar-group");
      const pair = element("div", null, "bar-pair");
      for (const [key, color, desc] of [["first", "predicted", firstLabel], ["second", "actual", secondLabel]]) {
        const line = element("div", null, "bar-line");
        const track = element("div", null, "bar-track");
        const fill = element("div", null, "bar-fill " + color);
        fill.style.width = Math.max(0, Math.min(100, row[key] * 100)) + "%";
        track.append(fill);
        track.setAttribute("aria-hidden", "true");
        const value = element("span", percent(row[key]), "bar-value");
        value.setAttribute("aria-label", desc + ": " + percent(row[key]));
        line.append(track, value);
        pair.append(line);
      }
      group.append(element("span", row.label, "bar-label"), pair);
      target.append(group);
    }
    if (!rows.length) target.append(element("p", "No observations available."));
  }

  function renderScorelines(r) {
    const draw = r.distribution.find(row => row.score === "1-1");
    $("score-insight").textContent = draw ?
      "1-1 was picked in " + percent(draw.pick_rate) + " of fixtures and occurred in " +
      percent(draw.actual_rate) + ". Eight largest categories by predicted or actual frequency." :
      "No 1-1 picks or results in this selection. Eight largest categories by frequency.";
    const biggest = [...r.distribution].sort((a, b) =>
      Math.max(b.picked, b.actual) - Math.max(a.picked, a.actual)).slice(0, 8);
    pairedBars($("score-chart"), biggest.map(row => ({
      label: row.score, first: row.pick_rate, second: row.actual_rate,
    })), "Predicted", "Actual");
    table("score-table", ["Score", "Picked", "Actual", "Hits", "Gap (pp)"],
      r.distribution.map(row => [
        row.score, row.picked, row.actual, row.correct,
        (row.gap_pp > 0 ? "+" : "") + row.gap_pp.toFixed(1),
      ]));
  }

  function renderOutcomes(r) {
    const outcome = r.outcome;
    if (!outcome.matches) {
      $("outcome-insight").textContent = "This model did not supply home, draw and away probabilities.";
      $("outcome-chart").replaceChildren(element("p", "Outcome evaluation unavailable."));
      table("confusion-table", ["Actual / Pick", ...outcomeNames], []);
      return;
    }
    const actual = outcome.confusion.map(row => row.reduce((a, b) => a + b, 0));
    const picks = outcomeNames.map((_, i) => outcome.confusion.reduce((sum, row) => sum + row[i], 0));
    $("outcome-insight").textContent = picks[1] + " draw picks; " + actual[1] + " actual draws. " +
      "Evaluated on " + outcome.matches + " fixtures with outcome probabilities.";
    const rows = outcomeNames.map((name, i) => [
      name, picks[i], actual[i], outcome.expected[i].toFixed(1),
      actual[i] ? percent(outcome.confusion[i][i] / actual[i]) : "—",
    ]);
    const totals = element("table");
    table(totals, ["Outcome", "Picks", "Actual", "Expected", "Recall"], rows);
    $("outcome-chart").replaceChildren(totals);
    table("confusion-table", ["Actual / Pick", ...outcomeNames],
      outcomeNames.map((name, i) => [name, ...outcome.confusion[i].map((value, j) =>
        element("span", value, i === j ? "diagonal" : ""))]));
  }

  function renderConfidence(r) {
    const check = r.probability_check;
    $("confidence-insight").textContent = check ?
      check.expected_hits.toFixed(1) + " expected hits versus " + check.observed_hits +
      " observed across " + check.matches + " fixtures. Top-pick Brier: " + decimal(r.top_pick_brier) + "." :
      "No first-choice probabilities supplied for these fixtures.";
    const rows = r.calibration.map(bin => ({
      label: Math.round(bin.lower * 100) + "–" + Math.round(bin.upper * 100) + "%",
      first: bin.mean_probability, second: bin.hit_rate, matches: bin.matches,
    }));
    pairedBars($("confidence-chart"), rows, "Mean probability", "Observed hit rate");
    table("calibration-table", ["Confidence bin", "Fixtures", "Mean forecast", "Observed", "Gap (pp)"],
      rows.map(row => [row.label, row.matches, percent(row.first), percent(row.second),
        ((row.first - row.second) * 100).toFixed(1)]));
  }

  function fixtureName(fixture) {
    return fixture.home && fixture.away ? fixture.home + " vs " + fixture.away : fixture.match_id;
  }

  function isHit(fixture) {
    const first = fixture.predictions[focus].scores[0];
    return score(first.home, first.away) === score(...fixture.actual);
  }

  function renderMatchDetail(fixture) {
    const target = $("match-detail");
    if (!fixture) {
      target.replaceChildren(element("p", "No fixture selected."));
      return;
    }
    const prediction = fixture.predictions[focus];
    const title = element("h3", fixtureName(fixture));
    const context = element("p", [fixture.season, fixture.kickoff].filter(Boolean).join(" · "), "caption");
    const actual = element("p", score(...fixture.actual), "detail-score");
    const ranked = element("table");
    table(ranked, ["Rank", "Score", "Probability"], prediction.scores.map((s, i) => {
      const label = score(s.home, s.away);
      return [i + 1, label + (label === score(...fixture.actual) ? " ✓" : ""), percent(s.p)];
    }));
    target.replaceChildren(title, context, element("p", "Final result"), actual,
      element("p", focus + " ranked scores", "caption"), ranked);
    if (prediction.outcomes !== null) {
      const outcomes = element("table");
      table(outcomes, outcomeNames, [prediction.outcomes.map(percent)]);
      target.append(element("h3", "Outcome probabilities"), outcomes);
    }
    if (prediction.score_loss !== null) {
      target.append(element("p", "Exact-score log loss: " + decimal(prediction.score_loss), "caption"));
    }
  }

  function renderExplorer() {
    const query = $("search").value.trim().toLowerCase();
    const filter = $("match-result").value;
    const matches = cohort.filter(fixture =>
      (!query || [fixture.match_id, fixture.home, fixture.away, fixture.season].some(t => t.toLowerCase().includes(query))) &&
      (!filter || (filter === "hit" ? isHit(fixture) : !isHit(fixture))));
    const pages = Math.max(1, Math.ceil(matches.length / PAGE_SIZE));
    page = Math.min(page, pages - 1);
    const visible = matches.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);
    if (!visible.some(f => f.match_id === selectedMatch)) selectedMatch = visible[0]?.match_id || null;
    const rows = visible.map(fixture => {
      const first = fixture.predictions[focus].scores[0];
      const button = element("button", fixtureName(fixture), "match-link");
      button.type = "button";
      button.setAttribute("aria-current", String(fixture.match_id === selectedMatch));
      button.addEventListener("click", () => {
        selectedMatch = fixture.match_id;
        $("match-table").querySelectorAll("button").forEach(node =>
          node.setAttribute("aria-current", String(node === button)));
        renderMatchDetail(fixture);
      });
      const hit = isHit(fixture);
      return [button, score(first.home, first.away), score(...fixture.actual), percent(first.p),
        element("span", hit ? "Hit" : "Miss", "match-result " + (hit ? "hit" : "miss"))];
    });
    table("match-table", ["Fixture", "Pick", "Actual", "Confidence", "Result"], rows);
    $("page-status").textContent = matches.length ?
      (page * PAGE_SIZE + 1) + "–" + Math.min((page + 1) * PAGE_SIZE, matches.length) + " of " + matches.length :
      "0 fixtures";
    $("previous").disabled = page === 0;
    $("next").disabled = page >= pages - 1;
    renderMatchDetail(visible.find(f => f.match_id === selectedMatch));
  }

  function renderFocus() {
    const r = report.models[focus];
    renderCards(r);
    renderScorelines(r);
    renderOutcomes(r);
    renderConfidence(r);
    page = 0;
    selectedMatch = null;
    renderExplorer();
  }

  function download(filename, contents, mimeType) {
    const url = URL.createObjectURL(new Blob([contents], {type: mimeType}));
    const link = element("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function exportCSV() {
    const rows = [["model", "available", "common", "exact_accuracy", "always_1_1_accuracy",
      "top3_accuracy", "top3_n", "top5_accuracy", "top5_n", "top10_accuracy", "top10_n",
      "outcome_accuracy", "outcome_n", "outcome_log_loss", "outcome_brier", "score_log_loss",
      "score_loss_n", "top_pick_brier", "confidence_n"]];
    for (const name of report.scope.models) {
      const r = report.models[name];
      const prefix = [name, report.scope.coverage[name], r?.matches || 0];
      if (!r) {
        rows.push([...prefix, ...Array(rows[0].length - prefix.length).fill(null)]);
        continue;
      }
      rows.push([...prefix, r.exact_accuracy, r.always_1_1_accuracy,
        ...["3", "5", "10"].flatMap(k => [r.top_k[k].accuracy, r.top_k[k].matches]),
        r.outcome.accuracy, r.outcome.matches, r.outcome.log_loss, r.outcome.brier,
        r.score_log_loss.mean, r.score_log_loss.matches, r.top_pick_brier, r.probability_check?.matches || 0]);
    }
    const csvCell = value => {
      let text = value == null ? "" : String(value);
      if (typeof value === "string" && /^[\s]*[=+\-@]/.test(text)) text = "'" + text;
      return '"' + text.replaceAll('"', '""') + '"';
    };
    download("scoreline-audit-summary.csv", "\uFEFF" + rows.map(row => row.map(csvCell).join(",")).join("\r\n"), "text/csv;charset=utf-8");
  }

  $("export-csv").addEventListener("click", exportCSV);
  $("export-json").addEventListener("click", () =>
    download("scoreline-audit-report.json", JSON.stringify(report, null, 2), "application/json"));
  $("search").addEventListener("input", () => { page = 0; renderExplorer(); });
  $("match-result").addEventListener("change", () => { page = 0; renderExplorer(); });
  $("previous").addEventListener("click", () => { page--; renderExplorer(); });
  $("next").addEventListener("click", () => { page++; renderExplorer(); });
  initializeFilters();
  update();
})();

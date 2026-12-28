"use strict";

// The Lab replays the requested prefix. Only a finished response contains the simulated condition.
const element = id => document.getElementById(id);
const initial = ["zero", "mid", "high"];
const optical = new Set(["zero", "low", "mid", "high"]);
const causes = {
  specimen: "Spring stiffness",
  sensor: "Sensor drift",
  mount: "Mount compliance",
  model: "Model mismatch",
};
const labels = {
  nominal: "No change", unresolved: "Unresolved", specimen: "Spring", sensor: "Sensor",
  mount: "Mount", model: "Model mismatch",
};
const diagnosis = code => code.split("+").map(name => labels[name]).join(" + ");
const measurement = (value, unit, digits) => value == null ? "—" : value.toFixed(digits) + " " + unit;
// An approximate probability rounding to 100% would imply certainty.
const probability = value => value >= .9995 ? ">99.9%" : value < .0005 ? "<0.1%" : (100 * value).toFixed(1) + "%";
const scenarios = { mixed: "Mixed conditions", standard: "Standard spring", carryover: "Drift and previous load", rattle: "RATTLE" };
const preset = (seed, policy, prefill = true, kind = "standard") => ({
  request: { seed, policy, kind, actions: prefill ? [...initial] : [], finish: false },
  prefill,
  choices: prefill ? initial.map(() => "opening") : [],
});

let trial;
let selected = -1;
let pending = false;
let playing = false;
let timer;
let failed;
const setting = id => trial.response.actions.find(action => action.id === id);

function controls() {
  const data = trial?.response;
  const locked = pending || playing || !data;
  const next = data?.recommendation.action;
  const stopped = !next || !setting(next)?.available;
  for (const id of ["new", "again", "reset", "download", "policy", "finish", "compare"]) {
    element(id).disabled = locked;
  }
  element("step").disabled = locked || stopped;
  element("auto").disabled = !playing && (locked || stopped);
  element("auto").textContent = playing ? "Pause" : "Run policy";
  element("action").disabled = locked || !data.actions.some(action => action.available);
  element("apply").disabled = locked || !setting(element("action").value)?.available;
  element("retry").disabled = pending;
  element("workspace").setAttribute("aria-busy", String(pending));
}

function pause() {
  clearTimeout(timer);
  playing = false;
  controls();
}

async function replay(candidate) {
  if (pending) return;
  pending = true;
  const previous = trial;
  const previousSelection = selected;
  element("feedback").hidden = true;
  controls();
  try {
    const response = await fetch("/api/arena", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(candidate.request),
      signal: AbortSignal.timeout(20000),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "The Lab could not replay this sequence.");
    if (data.source_kind !== "simulation" || data.seed !== candidate.request.seed ||
        data.policy !== candidate.request.policy || data.kind !== candidate.request.kind ||
        data.records.length !== candidate.request.actions.length ||
        data.records.some((r, i) => r.action !== candidate.request.actions[i] ||
          !data.actions.some(a => a.id === r.action && r.cost_s === a.cost_s)) ||
        data.spent_s !== data.records.reduce((sum, r) => sum + r.cost_s, 0) ||
        data.remaining_s < 0 || data.remaining_s + data.spent_s !== data.budget_s ||
        (data.recommendation.action && !data.actions.some(a => a.id === data.recommendation.action && a.available)) ||
        Boolean(data.result) !== candidate.request.finish || (!candidate.request.finish && data.result !== null)) {
      throw new Error("The reply does not match the requested trial.");
    }
    trial = { ...candidate, response: data };
    selected = data.records.length - 1;
    failed = null;
    render();
    if (data.result) element("verdict").focus();
    if (playing && data.recommendation.action && setting(data.recommendation.action).available) {
      timer = setTimeout(takeStep, 650);
    } else {
      pause();
    }
  } catch (error) {
    if (trial !== previous) {
      trial = previous;
      selected = previousSelection;
      if (trial) render();
    }
    pause();
    failed = candidate;
    if (trial) element("policy").value = trial.request.policy;
    element("error").textContent = "Trial update failed. " + error.message +
      (trial ? " The last completed step is still shown." : "");
    element("feedback").hidden = false;
  } finally {
    pending = false;
    controls();
    if (failed) element("retry").focus();
  }
}

function takeStep(manual = false) {
  const action = manual ? element("action").value : trial.response.recommendation.action;
  if (!setting(action)?.available || trial.response.result || pending) return;
  replay({
    request: { ...trial.request, actions: [...trial.request.actions, action] },
    prefill: trial.prefill,
    choices: [...trial.choices, manual ? "manual" : trial.request.policy],
  });
}

function describe() {
  const action = setting(element("action").value);
  element("description").textContent = action?.available ? action.description :
    "No further action fits this trial.";
}

function render() {
  const { seed, policy, records, budget_s, spent_s, remaining_s, recommendation, estimate, result } = trial.response;
  element("trial").textContent = "Seed " + seed + (result ? " · Revealed" : " · Condition hidden") +
    " · " + scenarios[trial.request.kind];
  element("allowance").textContent = budget_s + " s";
  element("budget").max = budget_s;
  element("budget").value = spent_s;
  element("spent").textContent = spent_s + " s spent";
  element("remaining").textContent = remaining_s + " s left";
  element("jump").textContent = (result ? "View score" : "Trial controls · " + remaining_s + " s left") + " ↓";
  element("choices").hidden = Boolean(result);
  element("verdict").hidden = !result;
  element("phase").textContent = result ? "Final diagnosis" : "Working diagnosis";
  element("policy").value = policy;
  const next = setting(recommendation.action);
  element("suggestion").textContent = next?.label ?? "Ready to score";
  element("rationale").textContent = recommendation.reason;
  element("cost").textContent = next ? next.cost_s + " s" : "";
  element("finish").classList.toggle("primary", !next);
  const actionSelect = element("action");
  const previous = actionSelect.value;
  actionSelect.replaceChildren();
  for (const action of trial.response.actions) {
    const option = new Option(action.label + " · " + action.cost_s + " s", action.id);
    option.disabled = !action.available;
    actionSelect.add(option);
  }
  actionSelect.value = setting(previous)?.available ? previous :
    trial.response.actions.find(a => a.available && a.id !== recommendation.action)?.id ?? recommendation.action ?? "";
  describe();
  if (result) {
    const ambiguous = result.truth === "unresolved";
    element("score").textContent = result.score.toFixed(2);
    element("match").textContent = result.false_confident ? "Incorrect with high confidence" :
      result.correct ? "Diagnosis matched" : "Diagnosis differed";
    element("truth").textContent = diagnosis(result.truth);
    element("actual").textContent = ambiguous ? "—" : measurement(result.stiffness_n_m, "N/m", 2);
    element("check").textContent = ambiguous ? "—" : measurement(result.reference.stiffness_n_m, "N/m", 2);
    element("relative").textContent = result.relative_error == null ? "—" :
      (result.relative_error * 100).toFixed(2) + "%";
    element("covered").textContent = result.interval_covered == null ? "—" : result.interval_covered ? "Yes" : "No";
    element("explanation").textContent = result.explanation;
    element("scoring").textContent = ambiguous
      ? "An unresolved diagnosis without a stiffness estimate earns full credit here."
      : "The score uses the simulated condition and stiffness. The separate simulated readout is a held-out check.";
  } else {
    for (const id of ["score", "match", "truth", "actual", "check", "relative", "covered", "explanation", "scoring"]) {
      element(id).textContent = "";
    }
  }
  element("diagnosis").textContent = diagnosis(estimate.diagnosis);
  element("support").textContent = estimate.diagnosis === "unresolved" ? "" :
    probability(estimate.confidence) + " support";
  element("reason").textContent = estimate.reason;
  const history = element("history");
  history.hidden = policy !== "bracket";
  history.textContent = history.hidden ? "" : "Within-trial drift " + probability(estimate.drift_probability) +
    " · Previous-load effect " + probability(estimate.memory_probability);
  element("interpretation").textContent = records.some(r => r.value_mm != null)
    ? "Model probabilities can overlap. A high value alone cannot rule out other causes."
    : "These are the starting probabilities. No observations have been made.";
  element("stiffness").textContent = measurement(estimate.stiffness_n_m, "N/m", 2);
  element("interval").textContent = estimate.interval_n_m ?
    estimate.interval_n_m.map(bound => bound.toFixed(2)).join("–") + " N/m" : "—";
  element("probabilities").replaceChildren();
  for (const [key, label] of Object.entries(causes)) {
    const value = estimate.probabilities[key];
    const row = document.createElement("div");
    row.className = "cause";
    const track = document.createElement("div");
    track.className = "bar";
    const fill = document.createElement("i");
    fill.style.width = Math.min(100, 100 * value) + "%";
    track.append(fill);
    const percent = document.createElement("span");
    percent.textContent = probability(value);
    row.append(label, track, percent);
    element("probabilities").append(row);
  }
  element("count").textContent = records.length + (records.length === 1 ? " action" : " actions");
  element("hint").textContent = records.length
    ? "Select an action to inspect it. The ± value is one assumed standard deviation."
    : "Take a step to add the first observation.";
  const body = element("records");
  body.replaceChildren();
  records.forEach((record, i) => {
    const row = body.insertRow();
    const button = document.createElement("button");
    button.setAttribute("aria-controls", "rig path chart inspection");
    const index = document.createElement("span");
    index.textContent = i + 1;
    button.append(index, setting(record.action).label);
    button.addEventListener("click", () => {
      selected = i;
      inspect();
      element("status").textContent = "Inspecting step " + (i + 1) + ". " + element("path").textContent;
    });
    row.insertCell().append(button);
    row.insertCell().textContent = measurement(record.force_n, "N", 1);
    const reading = row.insertCell();
    reading.textContent = measurement(record.value_mm, "mm", 3);
    if (record.sigma_mm != null) {
      const sigma = document.createElement("span");
      sigma.textContent = "± " + measurement(record.sigma_mm, "mm", 3);
      reading.append(sigma);
    }
    row.insertCell().textContent = record.cost_s + " s";
    row.insertCell().textContent = record.end_s + " s";
  });
  inspect();
  element("status").textContent = element("count").textContent + ". " +
    element("diagnosis").textContent + ". " + remaining_s + " seconds left. " +
    (result ? element("match").textContent : element("suggestion").textContent);
}

function inspect() {
  const record = trial.response.records[selected];
  element("inspection").hidden = !record;
  if (record) {
    const method = trial.choices[selected];
    const source = { manual: "Manual choice", opening: "Opening sequence" }[method] ??
      element("policy").querySelector('option[value="' + method + '"]').textContent;
    element("inspection-title").textContent = "Inspect step " + (selected + 1);
    element("provenance").textContent = source + " · " + record.calibration_version;
    element("samples").textContent = record.raw_mm.length
      ? "Readings in mm · " + record.raw_mm.map(value => value.toFixed(4)).join(", ")
      : "Model revision used the existing readings.";
  } else {
    element("provenance").textContent = "";
    element("samples").textContent = "";
  }
  element("records").querySelectorAll("button").forEach((button, i) =>
    button.setAttribute("aria-pressed", String(i === selected)));
  element("record-id").textContent = record ? "Step " + (selected + 1) : "At rest";
  // Nominal geometry only. Optical observations do not identify the angle or base motion alone.
  const force = record?.force_n ?? 0;
  const rise = force * 198 / 40;
  const angle = force * 12.5 / 40;
  const x = 64 + 198 * Math.cos(angle);
  const y = 82 - rise - 198 * Math.sin(angle);
  element("pivot").setAttribute("transform", "translate(0 " + -rise + ")");
  element("arm").setAttribute("transform", "rotate(" + (-angle * 180 / Math.PI) + " 64 82)");
  element("force").style.display = force ? "" : "none";
  element("force-label").textContent = force ? force.toFixed(1) + " N" : "";
  element("base-spring").setAttribute("d", "M64 " + (96 - rise) + "V100l-7 3 14 5-14 5 14 5-7 3v7");
  element("beam").setAttribute("d", "M" + (x + 6) + " " + y + "L310 " + y);
  const action = record?.action;
  element("beam").style.display = optical.has(action) ? "" : "none";
  element("standard").style.display = action === "calibrate" ? "" : "none";
  element("pivot").classList.toggle("signal", action === "reference");
  element("base-spring").classList.toggle("signal", action === "mount");
  element("path").textContent = {
    reference: "The spring gauge reads travel relative to the pivot, isolating it from base motion.",
    mount: "The mount gauge measures the movement of the base under load.",
    calibrate: "A rigid 10 mm standard replaces the moving target to check the optical scale.",
    revise: "No new reading. A quadratic response can now explain curvature in earlier readings.",
  }[action] ?? "The optical sensor sees both the tip’s arc and the motion of its mount.";
  element("rig").setAttribute("aria-label", "Nominal 40 mm lever at " +
    measurement(force, "N", 1) + ". " + element("path").textContent);
  plot();
}

function mark(name, attributes, label) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (label != null) node.textContent = label;
  element("chart").append(node);
}

function plot() {
  if (!trial) return;
  const chart = element("chart");
  const { width, height } = chart.getBoundingClientRect();
  if (!width || !height) return;
  chart.replaceChildren();
  chart.setAttribute("viewBox", [0, 0, width, height].join(" "));
  const difference = element("view").value === "difference";
  const nominal = force => 13.5 * force;
  const observed = trial.response.records.map((r, i) => ({ ...r, i })).filter(r => optical.has(r.action));
  const active = observed.find(r => r.i === selected) ?? observed.at(-1);
  const read = r => r.value_mm - (difference ? nominal(r.force_n) : 0);
  const values = observed.map(read);
  const low = Math.min(0, ...values);
  const high = Math.max(difference ? .05 : nominal(.8), ...values);
  const range = (high - low) / 4;
  const unit = 10 ** Math.floor(Math.log10(range));
  const tick = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find(n => n * unit >= range) * unit;
  const min = Math.floor(low / tick);
  const max = Math.ceil(high / tick);
  const x = f => 12 + (width - 68) * f / .8;
  const y = value => 32 + (height - 84) * (max - value / tick) / (max - min);
  mark("text", { x: 4, y: 14 }, difference ? "Travel minus nominal (mm)" : "Travel (mm)");
  for (let i = min; i <= max; i++) {
    const pos = y(i * tick);
    mark("line", { x1: x(0), x2: x(.8), y1: pos, y2: pos, class: i ? "gridline" : "baseline" });
    mark("text", { x: width - 2, y: pos + 4, "text-anchor": "end" }, Number((tick * i).toFixed(4)));
  }
  for (let i = 0; i <= 4; i++) {
    mark("text", { x: x(i / 5), y: height - 28, "text-anchor": "middle" }, (i / 5).toFixed(1));
  }
  mark("text", { x: x(.4), y: height - 6, "text-anchor": "middle" }, "Force (N)");
  mark("line", { x1: x(0), x2: x(.8), y1: y(0), y2: y(difference ? 0 : nominal(.8)), class: "nominal" });
  for (const r of observed) {
    mark("line", { x1: x(r.force_n), x2: x(r.force_n), y1: y(difference ? 0 : nominal(r.force_n)),
      y2: y(read(r)), class: "deviation" });
  }
  for (const r of observed) {
    mark("circle", { cx: x(r.force_n), cy: y(read(r)), r: 5, class: "point" });
  }
  element("observed").hidden = !active;
  const caption = element("comparison");
  if (active) {
    mark("circle", { cx: x(active.force_n), cy: y(read(active)), r: 8, fill: "none", class: "signal" });
    const reading = document.createElement("strong");
    reading.textContent = (active.i === selected ? "" : "Latest optical · ") +
      "Step " + (active.i + 1) + " · " + measurement(active.value_mm, "mm", 3) +
      " at " + measurement(active.force_n, "N", 1);
    const deviation = active.value_mm - nominal(active.force_n);
    caption.replaceChildren(reading, (deviation > 0 ? "+" : "") +
      measurement(deviation, "mm", 3) + " from nominal");
  } else {
    caption.textContent = "Take an optical reading to compare the response to the nominal spring and mount.";
  }
  chart.setAttribute("aria-label", (difference ? "Difference from nominal" : "Optical travel") +
    " in millimetres by force in newtons. " + observed.length +
    " readings. Nominal travel is 13.5 millimetres per newton. Values are in the trial log.");
}

element("step").addEventListener("click", () => takeStep());
element("apply").addEventListener("click", () => takeStep(true));
element("auto").addEventListener("click", () => {
  if (playing) return pause();
  playing = true;
  takeStep();
});
element("policy").addEventListener("change", event =>
  replay({ ...trial, request: { ...trial.request, policy: event.target.value } }));
element("action").addEventListener("change", () => { describe(); controls(); });
element("view").addEventListener("change", plot);
new ResizeObserver(plot).observe(element("chart"));
element("retry").addEventListener("click", () => replay(failed));
element("finish").addEventListener("click", () => replay({ ...trial, request: { ...trial.request, finish: true } }));
element("reset").addEventListener("click", () => replay(preset(trial.request.seed, trial.request.policy, trial.prefill, trial.request.kind)));
function configure() {
  element("open-status").textContent = "The local Lab verifies the readings before reopening.";
  element("seed").value = crypto.getRandomValues(new Uint32Array(1))[0] >>> 1;
  element("prefill").checked = trial.prefill;
  element("kind").value = trial.request.kind;
  element("setup").showModal();
}
element("new").addEventListener("click", configure);
element("again").addEventListener("click", configure);
element("cancel").addEventListener("click", () => element("setup").close());
element("setup").querySelector("form").addEventListener("submit", event => {
  event.preventDefault();
  element("setup").close();
  replay(preset(element("seed").valueAsNumber, trial.request.policy, element("prefill").checked, element("kind").value));
});
element("download").addEventListener("click", () => {
  const file = { format: "instrumentzero-arena-v2", evidence: "simulation", ...trial };
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(file, null, 2) + "\n"], { type: "application/json" }));
  link.download = "instrumentzero-" + trial.request.kind + "-" + trial.request.seed + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});
async function postJSON(path, payload) {
  const response = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload), signal: AbortSignal.timeout(30000),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The Lab could not finish the request.");
  return data;
}

let openGeneration = 0;
element("setup").addEventListener("close", () => {
  openGeneration++;
  element("open").disabled = false;
});
element("open").addEventListener("click", () => element("file").click());
element("file").addEventListener("change", async event => {
  const [file] = event.target.files;
  event.target.value = "";
  if (!file) return;
  const generation = ++openGeneration;
  element("open").disabled = true;
  element("open-status").textContent = "Verifying readings and choices…";
  try {
    if (file.size > 524288) throw new Error("Choose a Lab JSON file under 512 KiB.");
    const saved = JSON.parse(await file.text());
    const check = await postJSON("/api/arena/verify", saved);
    if (generation !== openGeneration || !element("setup").open) return;
    if (!check.verified || check.source_kind !== "simulation") throw new Error("Trial did not verify.");
    element("setup").close();
    await replay({ request: { kind: "standard", ...saved.request }, prefill: saved.prefill, choices: saved.choices });
  } catch (error) {
    if (generation === openGeneration) element("open-status").textContent = "Cannot reopen. " + error.message;
  } finally {
    if (generation === openGeneration) element("open").disabled = false;
  }
});

element("dismiss").addEventListener("click", () => element("comparison-dialog").close());
element("compare").addEventListener("click", async () => {
  if (pending || !trial?.response.result) return;
  const snapshot = trial;
  const { seed, kind } = snapshot.request;
  const panel = element("results");
  element("comparison-context").textContent = "Simulation · Seed " + seed + " · " + scenarios[kind];
  panel.textContent = "Running each policy…";
  element("comparison-dialog").showModal();
  try {
    const reply = await postJSON("/api/arena/compare", { seed, kind });
    if (snapshot !== trial || !element("comparison-dialog").open) return;
    if (reply.seed !== seed || reply.kind !== kind || reply.source_kind !== "simulation" ||
        reply.truth !== snapshot.response.result.truth) throw new Error("Response mismatch.");
    const fragment = document.createDocumentFragment();
    for (const row of reply.comparisons) {
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      const name = document.createElement("strong");
      name.textContent = Array.from(element("policy").options).find(o => o.value === row.policy).textContent;
      const cost = document.createElement("span");
      cost.textContent = row.spent_s + " s";
      const score = document.createElement("span");
      score.textContent = row.score.toFixed(2) + " / 100";
      const result = document.createElement("small");
      result.textContent = diagnosis(row.submission.diagnosis) + (row.correct ? " · Matched" : " · Missed") +
        " · " + measurement(row.submission.stiffness_n_m, "N/m", 2);
      summary.append(name, cost, score, result);
      const path = document.createElement("p");
      path.textContent = row.actions.map(id => setting(id).label).join(" → ") || "No measurements requested.";
      details.append(summary, path);
      fragment.append(details);
    }
    panel.replaceChildren(fragment);
  } catch (error) {
    if (snapshot === trial) panel.textContent = "Comparison unavailable. " + error.message;
  }
});

document.addEventListener("click", event => {
  if (!element("nav").contains(event.target)) element("nav").open = false;
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && element("nav").open) {
    element("nav").open = false;
    element("nav").querySelector("summary").focus();
  }
});

replay(preset(42, "contrast"));

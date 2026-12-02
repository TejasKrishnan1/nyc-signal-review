const $ = (id) => document.getElementById(id);
const fmt = new Intl.NumberFormat("en-US");
const labels = {matched: "Grouped intersection", ambiguous: "Ambiguous location",
  unmatched: "Unmatched location", archived: "Archived case"};
const panes = {timeline: "Evidence timeline", changes: "Complaint changes", reviews: "Review notes"};
let info, selected = new URLSearchParams(location.search).get("case");
if (selected && !/^[A-Za-z0-9_-]{1,112}$/.test(selected)) selected = null;
let activePane = "timeline", eventKind = "all", eventPage = 1, queuePage = 1;
let activeRequest = 0, queueRequest = 0, debounce, currentCase, queueItems = [];
const drafts = new Map();

function el(tag, content, cls) {
  const node = document.createElement(tag);
  if (content !== undefined && content !== null) node.textContent = content;
  if (cls) node.className = cls;
  return node;
}

function button(content, handler, cls = "button secondary") {
  const control = el("button", content, cls);
  control.type = "button";
  control.addEventListener("click", handler);
  return control;
}

function link(content, url, cls) {
  const node = el("a", content, cls);
  node.href = url;
  if (url.startsWith("https://")) {
    node.target = "_blank";
    node.rel = "noopener noreferrer";
  }
  return node;
}

async function request(url, options = {}) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const body = await response.json();
    throw new Error(body.error || "The request could not be completed.");
  }
  return response.json();
}

function localStamp(value) {
  return value.replace("T", " · ").replace(/:00$/, "");
}

function displayDate(dateText) {
  return new Intl.DateTimeFormat("en-US", {year: "numeric", month: "short", day: "numeric",
    timeZone: "UTC"}).format(new Date(dateText.slice(0, 10) + "T00:00:00Z"));
}

function captured(value) {
  return new Intl.DateTimeFormat("en-US", {dateStyle: "medium", timeStyle: "short",
    timeZone: "America/New_York"}).format(new Date(value)) + " ET";
}

function showAlert(message) {
  $("page-alert").textContent = message;
  $("page-alert").hidden = !message;
}

function pages(data, handler, scope) {
  const nav = el("nav", null, "pagination");
  nav.setAttribute("aria-label", scope + " pages");
  const count = Math.max(1, Math.ceil(data.total / data.page_size));
  if (count < 2) return nav;
  const prev = button("←", () => handler(data.page - 1), "button arrow");
  const next = button("→", () => handler(data.page + 1), "button arrow");
  prev.setAttribute("aria-label", "Previous " + scope + " page");
  next.setAttribute("aria-label", "Next " + scope + " page");
  prev.disabled = data.page <= 1;
  next.disabled = data.page >= count;
  nav.append(prev, el("span", `${fmt.format(data.page)} / ${fmt.format(count)}`), next);
  return nav;
}

function badge(state) {
  return el("span", labels[state], "badge " + state);
}

function markSelected() {
  [...$("queue-list").querySelectorAll(".queue-row")].forEach((node) => {
    const active = node.dataset.id === selected;
    node.classList.toggle("selected", active);
    if (active) node.setAttribute("aria-current", "true");
    else node.removeAttribute("aria-current");
  });
}

async function loadQueue() {
  const version = ++queueRequest;
  const params = new URLSearchParams({scope: $("scope").value, q: $("search").value, page: queuePage});
  $("queue-list").setAttribute("aria-busy", "true");
  try {
    const data = await request(`/api/locations?${params}`);
    if (version !== queueRequest) return;
    queueItems = data.items;
    $("queue-count").textContent = `${fmt.format(data.total)} ${data.total === 1 ? "entry" : "entries"} · latest records first`;
    $("queue-list").replaceChildren();
    for (const item of queueItems) {
      const control = button(null, () => openCase(item.id, true), "queue-row");
      control.dataset.id = item.id;
      control.append(el("strong", item.label), badge(item.state));
      const counts = item.state === "archived" ? "Local review history available" :
        `${fmt.format(item.complaints)} complaints · ${fmt.format(item.collisions)} collisions`;
      control.append(el("span", counts, "queue-counts"));
      if (item.review_state) control.append(el("span", item.review_state, "saved-state"));
      $("queue-list").append(control);
    }
    if (!queueItems.length) $("queue-list").append(el("p", "No entries match this view.", "empty"));
    markSelected();
    $("queue-pages").replaceChildren(pages(data, (page) => {
      queuePage = page;
      loadQueue();
    }, "queue"));
    if (!selected && queueItems.length) openCase(queueItems[0].id);
    if (!selected && !queueItems.length) $("case-panel").replaceChildren(
      el("p", "Choose a review entry to see the public records and analyst notes.", "panel empty"));
  } catch (error) {
    if (version === queueRequest) $("queue-list").replaceChildren(el("p", error.message, "empty"));
  } finally {
    if (version === queueRequest) $("queue-list").removeAttribute("aria-busy");
  }
}

async function openCase(id, focus = false) {
  if (id !== selected) {
    activePane = "timeline";
    eventKind = "all";
    eventPage = 1;
  }
  selected = id;
  markSelected();
  const url = new URL(location.href);
  url.searchParams.set("case", id);
  history.replaceState(null, "", url);
  const version = ++activeRequest;
  currentCase = null;
  $("case-panel").replaceChildren(el("p", "Loading location evidence…", "panel empty"));
  const params = new URLSearchParams({page: eventPage, kind: eventKind});
  try {
    const data = await request(`/api/cases/${id}?${params}`);
    if (version !== activeRequest) return;
    currentCase = data;
    renderCase();
    if (focus) {
      $("case-panel").focus({preventScroll: true});
      if (matchMedia("(max-width: 820px)").matches) $("case-panel").scrollIntoView({block: "start"});
    }
  } catch (error) {
    if (version === activeRequest) $("case-panel").replaceChildren(el("p", error.message, "panel empty"));
  }
}

function chart(data) {
  const section = el("section", null, "panel activity");
  const top = el("div", null, "section-top");
  const title = el("div");
  const timeframe = data.length ? `Latest ${data.length} complete months in this snapshot` :
    "No complete months in this snapshot";
  title.append(el("h3", "Monthly activity"), el("p", timeframe, "subtle"));
  const legend = el("div", null, "legend");
  legend.append(el("span", "Complaints", "complaint"), el("span", "Collisions", "collision"));
  top.append(title, legend);
  section.append(top);
  if (!data.length) return section;
  const canvas = el("canvas", null, "activity-chart");
  canvas.setAttribute("aria-hidden", "true");
  section.append(canvas);
  const details = el("details", null, "chart-data");
  details.append(el("summary", "View monthly counts"), table(["Month", "Complaints", "Collisions"],
    data.map((month) => [month.month, month.complaints, month.collisions])));
  section.append(details);
  const observer = new ResizeObserver(() => {
    const ctx = canvas.getContext("2d");
    const width = canvas.clientWidth;
    if (width < 1) return;
    const height = 144, zoom = window.devicePixelRatio || 1;
    canvas.width = width * zoom;
    canvas.height = height * zoom;
    ctx.scale(zoom, zoom);
    const upper = Math.max(1, ...data.flatMap((point) => [point.complaints, point.collisions]));
    const step = upper < 5 ? 1 : Math.ceil(upper / 4);
    const max = Math.ceil(upper / step) * step;
    const left = 29, bottom = 118, stride = (width - left - 8) / data.length;
    const scale = 102 / max;
    ctx.font = "10px system-ui";
    ctx.lineWidth = 1;
    for (let level = 0; level <= max; level += step) {
      const at = bottom - level * scale;
      ctx.strokeStyle = "#e7e6df";
      ctx.beginPath();
      ctx.moveTo(left, at);
      ctx.lineTo(width - 4, at);
      ctx.stroke();
      ctx.fillStyle = "#59655b";
      ctx.fillText(String(level), 2, at + 3);
    }
    const bar = Math.min(15, stride / 2.7);
    data.forEach((point, index) => {
      const x = left + stride * (index + 0.5);
      ctx.fillStyle = "#25645a";
      ctx.fillRect(x - bar - 1, bottom - point.complaints * scale, bar, point.complaints * scale);
      ctx.fillStyle = "#b65339";
      ctx.fillRect(x + 1, bottom - point.collisions * scale, bar, point.collisions * scale);
      if (width > 540 || index % 2 === 0) {
        const month = new Date(point.month + "-01T00:00:00Z");
        const label = new Intl.DateTimeFormat("en-US", {month: "short", timeZone: "UTC"}).format(month);
        ctx.textAlign = "center";
        ctx.fillStyle = "#59655b";
        ctx.fillText(label, x, 136);
        ctx.textAlign = "start";
      }
    });
  });
  observer.observe(canvas);
  observers.push(observer);
  return section;
}

const observers = [];

function metric(value, label, suffix) {
  const item = el("div", null, "metric");
  item.append(el("span", label), el("strong", value));
  if (suffix) item.append(el("small", suffix));
  return item;
}

function table(headers, rows) {
  const wrap = el("div", null, "table-wrap");
  const element = el("table");
  const heading = element.createTHead().insertRow();
  for (const name of headers) {
    const th = el("th", name);
    th.scope = "col";
    heading.append(th);
  }
  const body = element.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    for (const value of row) {
      const cell = tr.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value;
    }
  }
  wrap.append(element);
  return wrap;
}

function renderCase() {
  for (const observer of observers.splice(0)) observer.disconnect();
  const data = currentCase, item = data.location;
  const panel = $("case-panel");
  const headline = el("section", null, "panel case-head");
  const line = el("div", null, "section-top case-brow");
  const indicator = el("div", null, "status-line");
  indicator.append(badge(item.state));
  if (data.reviews.length) indicator.append(el("span", data.reviews[0].state, "badge local"));
  line.append(indicator, link("Download case summary ↓", `/api/cases/${item.id}/export`, "button secondary"));
  const context = item.reason || "Grouped by street pairs reported in NYC Open Data.";
  headline.append(line, el("h2", item.label), el("p", context, "case-context"),
    el("p", `Manhattan · ${item.id}`, "case-id"));
  const metrics = el("div", null, "panel metrics");
  const change = data.week_change;
  const delta = change?.delta;
  const displayChange = delta === undefined ? "—" : delta > 0 ? `+${delta}` : delta;
  metrics.append(metric(fmt.format(item.complaints), "Signal complaints", "All captured years"),
    metric(fmt.format(item.collisions), "Reported collisions", "All captured years"),
    metric(displayChange, "Weekly complaint change", change ?
      `${change.recent} latest week · ${change.previous} prior week` : "Earlier week unavailable"));
  const section = el("section", null, "panel evidence");
  const controls = el("div", null, "case-nav");
  controls.setAttribute("aria-label", "Case sections");
  for (const [id, label] of Object.entries(panes)) {
    const control = button(label, () => {
      activePane = id;
      renderCase();
      $("pane-" + id).focus();
    }, "pane-button");
    control.id = "pane-" + id;
    control.setAttribute("aria-pressed", String(id === activePane));
    controls.append(control);
  }
  section.append(controls);
  if (activePane === "timeline") section.append(timeline(data));
  if (activePane === "changes") section.append(complaintChanges(data));
  if (activePane === "reviews") section.append(reviewPane(data));
  panel.replaceChildren(headline, metrics, chart(data.activity), section);
}

function timeline(data) {
  const panel = el("div", null, "pane");
  const header = el("div", null, "section-top");
  const intro = el("div");
  intro.append(el("h3", "Reported events"), el("p", "Source event times use the NYC local clock.", "subtle"));
  const select = el("select");
  select.setAttribute("aria-label", "Timeline event type");
  for (const [value, label] of [["all", "All events"], ["complaint", "Complaints"], ["collision", "Collisions"]]) {
    const option = el("option", label);
    option.value = value;
    select.append(option);
  }
  select.value = eventKind;
  select.addEventListener("change", () => {
    eventKind = select.value;
    eventPage = 1;
    openCase(selected);
  });
  header.append(intro, select);
  panel.append(header);
  for (const item of data.timeline.items) {
    const event = el("details", null, "event");
    const header = el("summary");
    const kind = el("span", item.kind === "complaint" ? "311 complaint" : "NYPD collision", "type " + item.kind);
    header.append(kind, el("strong", item.description), el("time", localStamp(item.date)),
      el("span", "+", "disclose"));
    const body = el("div", null, "event-body");
    const attrs = el("dl");
    for (const field of item.fields) attrs.append(el("dt", field.label), el("dd", field.value));
    body.append(link(`View source record ${item.id} ↗`, item.source), el("p", item.severity, "subtle"), attrs);
    event.append(header, body);
    panel.append(event);
  }
  if (!data.timeline.items.length) panel.append(el("p", "No events in this view.", "empty"));
  panel.append(pages(data.timeline, (page) => {
    eventPage = page;
    openCase(selected);
  }, "timeline"));
  return panel;
}

function complaintChanges(data) {
  const panel = el("div", null, "pane");
  const count = data.week_change;
  panel.append(el("h3", "Complaint volume"),
    el("p", count ? `${count.recent} complaints from ${displayDate(count.recent_start)} through the snapshot cutoff (exclusive ${displayDate(data.end_exclusive)}). ${count.previous} complaints in the week starting ${displayDate(count.previous_start)}.` : "The snapshot covers fewer than two complete weeks."),
    el("h3", "Changes between 311 snapshots", "subhead"),
    el("p", "A refresh compares published fields to the prior capture. The time below is when the workbench observed the change. Source closure and resolution dates appear on each complaint."));
  if (data.complaint_changes.length) {
    panel.append(table(["Observed", "311 record", "Field", "Previous", "Latest"],
      data.complaint_changes.map((change) => [captured(change.capture), link(change.source_id, change.source),
        change.field, change.before ?? "Unavailable", change.after ?? "Unavailable"])));
  } else {
    panel.append(el("p", "No differences between captured 311 records are available for this case.", "subtle"));
  }
  return panel;
}

function reviewPane(data) {
  const panel = el("div", null, "pane");
  panel.append(el("h3", "Local analyst review"),
    el("p", "Notes and review decisions are kept on this computer. Public ticket status is shown in the evidence timeline."));
  const form = el("form", null, "review-form");
  const stateLabel = el("label", "Analyst review status", "control-label");
  stateLabel.htmlFor = "review-state";
  const state = el("select");
  state.id = "review-state";
  const noteLabel = el("label", "Review note", "control-label");
  noteLabel.htmlFor = "review-note";
  const note = el("textarea");
  note.id = "review-note";
  note.placeholder = "Record your findings or follow-up.";
  note.required = true;
  note.maxLength = 4000;
  note.rows = 4;
  for (const value of info.states) state.append(el("option", value));
  const id = data.location.id;
  const draft = drafts.get(id);
  state.value = draft?.state || data.reviews[0]?.state || info.states[0];
  note.value = draft?.note || "";
  form.addEventListener("input", () => drafts.set(id, {state: state.value, note: note.value}));
  const save = el("button", "Save review", "button primary");
  save.type = "submit";
  const status = el("p", null, "subtle save-status");
  status.setAttribute("role", "status");
  form.append(stateLabel, state, noteLabel, note, save, status);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    save.disabled = true;
    try {
      const result = await request(`/api/cases/${id}/review`, {method: "POST",
        headers: {"Content-Type": "application/json", "X-Review-Token": info.review_token},
        body: JSON.stringify({state: state.value, note: note.value})});
      drafts.delete(id);
      if (currentCase?.location.id === id) {
        currentCase.reviews = result.reviews;
        renderCase();
        const confirmation = $("case-panel").querySelector(".save-status");
        if (confirmation) confirmation.textContent = "Review saved.";
      }
      if ($("scope").value === "saved") loadQueue();
    } catch (error) {
      status.textContent = error.message;
    } finally {
      save.disabled = false;
    }
  });
  const history = el("div", null, "review-history");
  history.append(el("h3", "Review history", "subhead"));
  for (const item of data.reviews) {
    const entry = el("article", null, "history-item");
    entry.append(el("strong", item.state), el("time", captured(item.created)), el("p", item.note));
    history.append(entry);
  }
  if (!data.reviews.length) history.append(el("p", "No analyst notes have been saved.", "subtle"));
  panel.append(form, history);
  return panel;
}

function dataPanel() {
  const panel = $("data-panel");
  panel.replaceChildren();
  if (!info.snapshot) return;
  const meta = info.snapshot;
  const sources = el("section", null, "panel methods");
  sources.append(el("h2", "Official sources"),
    el("p", `Captured ${captured(meta.captured_at)}. Coverage begins ${displayDate(meta.start)} and ends before ${displayDate(meta.end_exclusive)}. Sources include only rows published with Manhattan as the borough.`),
    table(["Dataset", "Records", "Latest event", "Portal publication"], meta.sources.map((source) => [
      link(source.title + " ↗", source.portal), fmt.format(source.record_count),
      displayDate(source.last_record), captured(source.published_at),
    ])),
    link("Download snapshot provenance ↓", "/api/manifest", "button secondary"));
  const matching = el("section", null, "panel methods");
  const q = meta.quality;
  matching.append(el("h2", "Location quality"),
    el("p", "The workbench groups explicit street pairs after normalizing spelling and order. A crash pair can describe a nearby cross street. Incomplete or conflicting pairs and rows without a pair remain individually reviewable. A grouped pair identifies source-reported evidence. Signal assets require independent verification."),
    table(["Records", "Grouped", "Ambiguous", "Unmatched", "Missing or out-of-range coordinates"],
      [["Complaints", "complaint"], ["Collisions", "collision"]].map(([label, prefix]) => [
        label, ...["matched", "ambiguous", "unmatched", "missing_or_out_of_range_coordinates"]
          .map((metric) => fmt.format(q[`${prefix}_${metric}`] || 0))])),
    el("p", `${fmt.format(q.conflicting_pairs)} coordinate-conflicting street pairs · ${fmt.format(q.collision_missing_severity || 0)} collision records with incomplete person-severity counts.`, "subtle"));
  const baseline = el("section", null, "panel methods");
  baseline.append(el("h2", "Retrospective shortlist comparison"));
  const evaluation = info.evaluation;
  if (evaluation) {
    const labels = {persistence: "Persistence", rolling: "Eight-week collision history",
      complaint_change: "Collision history plus complaint change"};
    baseline.append(el("p", `${evaluation.test_start} to ${evaluation.test_end_exclusive} (exclusive) · ${evaluation.weeks} test weeks · ${evaluation.capacity} locations per week for every rule · ${fmt.format(evaluation.matched_rows)} matched location-weeks.`),
      table(["Shortlist rule", "Collisions captured", "Share of eligible collisions", "Share of all in scope"],
        Object.entries(evaluation.methods).map(([key, result]) => [labels[key],
          fmt.format(result.captured), result.eligible_coverage_pct.toFixed(2) + "%",
          result.all_coverage_pct.toFixed(2) + "%"])),
      el("p", `Study snapshot captured ${captured(evaluation.capture)}. The queue is ordered by observed activity date. The rules were evaluated retrospectively using published records that may have been revised.`, "subtle"));
  }
  baseline.append(el("p", "The original NYC in Motion 500 m grid forecast used August–September 2025 data and remains available as a separate benchmark."),
    link("Original project and methods ↗", "https://github.com/satviks05/datathon-2026"));
  panel.append(sources, matching, baseline);
}

function page(methods) {
  $("workbench").hidden = methods || !info.snapshot;
  $("data-panel").hidden = !methods;
  $("heading").textContent = methods ? "Data & methods" : "Location review";
  $("intro").textContent = methods ? "Source coverage, record quality, and historical evaluation." :
    "Review reported intersections using NYC 311 signal complaints and NYPD collision records.";
  $("evidence-nav").removeAttribute("aria-current");
  $("data-nav").removeAttribute("aria-current");
  $(methods ? "data-nav" : "evidence-nav").setAttribute("aria-current", "page");
  if (methods) dataPanel();
}

async function start() {
  try {
    info = await request("/api/info");
    const meta = info.snapshot;
    if (meta) {
      $("period").replaceChildren(el("span", "Local evidence snapshot"),
        el("strong", `${displayDate(meta.start)} – ${displayDate(new Date(new Date(meta.end_exclusive)
          .getTime() - 86400000).toISOString())}`));
      const indicator = $("freshness");
      indicator.classList.add(info.freshness.state);
      indicator.replaceChildren(el("span"), document.createTextNode(
        info.freshness.state === "recent" ? "Recent evidence window" : "Older evidence window"));
      indicator.title = `Snapshot captured ${captured(meta.captured_at)}`;
      if (info.attempt?.state === "failed") {
        showAlert("The latest refresh failed. The last valid evidence snapshot is displayed.");
      }
    } else {
      $("freshness").textContent = "Snapshot unavailable";
      showAlert("Run python -m workbench.refresh to download official evidence, then reload this page.");
    }
    page(false);
    if (meta) {
      if (selected) openCase(selected);
      loadQueue();
    }
  } catch (error) {
    showAlert(error.message);
  }
}

$("evidence-nav").addEventListener("click", () => { if (info) page(false); });
$("data-nav").addEventListener("click", () => { if (info) page(true); });
$("scope").addEventListener("change", () => {
  queuePage = 1;
  loadQueue();
});
$("search").addEventListener("input", () => {
  clearTimeout(debounce);
  debounce = setTimeout(() => {
    queuePage = 1;
    loadQueue();
  }, 190);
});
start();

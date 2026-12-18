// CallPulse dashboard: an SSE feed says which run changed; we re-fetch that run's full snapshot.
// Re-fetching the whole snapshot (rather than applying deltas) means a missed message or a dropped
// connection can never leave the page out of date: every reconnect just loads the snapshot again.

const $ = (id) => document.getElementById(id);
const REFRESH_DEBOUNCE_MS = 250;
const SLA_GOOD = 80, SLA_WARN = 60;

const state = { runs: [], runId: null, follow: true, snapshotSeq: 0, refreshTimer: null, source: null, retryMs: 1000 };

// ---- Formatting helpers (everything from the server is escaped before going into HTML) ----
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const short = (id) => (id && state.runId && id.startsWith(state.runId + "-") ? id.slice(state.runId.length + 1) : id ?? "—");
const clock = (iso) => (iso ? new Date(iso).toISOString().slice(11, 19) : "—");
function dur(sec) {
  if (sec == null) return "—";
  const s = Math.max(0, Math.round(sec));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
}

// ---- Data loading ----
async function getJSON(url) {
  const res = await fetch(url, { cache: "no-store" });
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  return res.json();
}

// Refresh the run list; when following, jump to the newest run.
async function loadRuns() {
  state.runs = await getJSON("/api/runs");
  if ((state.follow || !state.runId) && state.runs.length) selectRun(state.runs[0].run_id, { fromFollow: true });
  renderRunSelect();
}

// Fetch the selected run's snapshot; a sequence number drops responses that arrive after a newer request.
async function loadSnapshot() {
  if (!state.runId) return renderSnapshot(null);
  const seq = ++state.snapshotSeq;
  try {
    const snap = await getJSON(`/api/runs/${encodeURIComponent(state.runId)}/snapshot`);
    if (seq === state.snapshotSeq) renderSnapshot(snap);
  } catch (err) {
    console.warn("snapshot failed", err);  // the next update or reconnect will retry
  }
}

// Collapse bursts of updates (the simulator sends many per second) into one trailing fetch.
function scheduleSnapshot() {
  clearTimeout(state.refreshTimer);
  state.refreshTimer = setTimeout(loadSnapshot, REFRESH_DEBOUNCE_MS);
}

function selectRun(runId, { fromFollow = false } = {}) {
  if (runId === state.runId) return;
  state.runId = runId;
  if (!fromFollow) setFollow(false);
  history.replaceState(null, "", runId ? `#run=${encodeURIComponent(runId)}` : "#");
  loadSnapshot();
}

function setFollow(on) {
  state.follow = on;
  $("follow").checked = on;
}

// ---- Live updates over SSE, with reconnect and full re-sync ----
function connect() {
  setConn("connecting");
  const es = new EventSource("/api/stream");
  state.source = es;

  // Every (re)connect: we may have missed updates while away, so reload runs and the snapshot.
  es.onopen = () => {
    state.retryMs = 1000;
    setConn("live");
    loadRuns().then(loadSnapshot).catch((err) => console.warn("resync failed", err));
  };

  es.addEventListener("update", (e) => {
    const { run_id } = JSON.parse(e.data);
    if (!state.runs.some((r) => r.run_id === run_id)) loadRuns().catch(() => {});  // a new run appeared
    if (run_id === state.runId) scheduleSnapshot();
  });

  // EventSource retries by itself while readyState is CONNECTING; if it gave up (CLOSED), retry with backoff.
  es.onerror = () => {
    setConn(es.readyState === EventSource.CLOSED ? "down" : "connecting");
    if (es.readyState === EventSource.CLOSED) {
      setTimeout(connect, state.retryMs);
      state.retryMs = Math.min(state.retryMs * 2, 15000);
    }
  };
}

function setConn(kind) {
  const el = $("conn");
  el.className = `conn conn-${kind}`;
  el.textContent = { live: "Live", connecting: "Reconnecting…", down: "Offline, retrying" }[kind];
}

// ---- Rendering ----
function renderRunSelect() {
  const sel = $("run-select");
  const runs = state.runs.some((r) => r.run_id === state.runId) || !state.runId
    ? state.runs : [{ run_id: state.runId }, ...state.runs];  // keep a hash-selected run listed
  sel.innerHTML = runs.length
    ? runs.map((r) => `<option value="${esc(r.run_id)}">${esc(r.run_id)}</option>`).join("")
    : `<option value="">No runs yet</option>`;
  sel.value = state.runId ?? "";
}

function renderSnapshot(snap) {
  const s = snap?.stats;
  $("clock").textContent = clock(snap?.now);
  renderKpis(s);
  renderWaiting(snap?.waiting ?? []);
  renderAgents(snap?.agents ?? [], s?.agents);
  renderRecent(snap?.recent ?? []);
}

function renderKpis(s) {
  const sla = s?.sla_percent ?? 0;
  const offered = (s?.answered ?? 0) + (s?.abandoned ?? 0);
  const slaClass = !offered ? "" : sla >= SLA_GOOD ? "good" : sla >= SLA_WARN ? "warn" : "bad";
  const tiles = [
    ["Total calls", s?.total_calls ?? 0],
    ["Waiting", s?.waiting ?? 0, s?.waiting ? "warn" : ""],
    ["In progress", s?.in_progress ?? 0],
    ["Answered", s?.answered ?? 0],
    ["Abandoned", s?.abandoned ?? 0, s?.abandoned ? "bad" : ""],
    ["Avg wait", `${(s?.avg_wait_seconds ?? 0).toFixed(1)}s`],
    ["SLA (≤20s)", `${sla.toFixed(1)}%`, slaClass],
  ];
  $("kpis").innerHTML = tiles
    .map(([label, value, cls = ""]) => `<div class="kpi ${cls}"><div class="label">${label}</div><div class="value">${esc(value)}</div></div>`)
    .join("");
}

function renderWaiting(rows) {
  $("waiting-count").textContent = rows.length;
  $("waiting").innerHTML = rows.length
    ? rows.map((c) => `<tr>
        <td>${esc(short(c.call_id))}</td><td>${esc(c.caller ?? "—")}</td><td>${esc(c.queue ?? "—")}</td>
        <td class="num ${c.wait_seconds > 20 ? "over-sla" : ""}">${dur(c.wait_seconds)}</td></tr>`).join("")
    : `<tr class="empty"><td colspan="4">No one waiting</td></tr>`;
}

function renderAgents(rows, counts) {
  const c = counts ?? {};
  $("agent-summary").textContent = rows.length
    ? `${c.available ?? 0} available · ${c.on_call ?? 0} on call · ${c.break ?? 0} break · ${c.offline ?? 0} offline` : "";
  const sorted = [...rows].sort((a, b) => String(a.agent_id).localeCompare(String(b.agent_id), undefined, { numeric: true }));
  $("agents").innerHTML = sorted.length
    ? sorted.map((a) => `<li>
        <div class="name"><span class="dot s-${esc(a.status)}"></span>${esc(a.name ?? short(a.agent_id))}</div>
        <div class="meta">${esc(a.status.replace("_", " "))}${a.current_call ? ` · ${esc(short(a.current_call))}` : ""} · since ${clock(a.status_at)}</div>
      </li>`).join("")
    : `<li class="none">No agents have reported a status</li>`;
}

function renderRecent(rows) {
  const label = { completed: "Completed", abandoned: "Abandoned", in_progress: "In progress", ended: "Ended" };
  $("recent").innerHTML = rows.length
    ? rows.map((c) => `<tr>
        <td>${esc(short(c.call_id))}</td><td>${esc(c.caller ?? "—")}</td><td>${esc(c.agent_id ? short(c.agent_id) : "—")}</td>
        <td><span class="badge b-${esc(c.outcome)}">${label[c.outcome] ?? esc(c.outcome)}</span></td>
        <td class="num ${c.wait_seconds > 20 ? "over-sla" : ""}">${dur(c.wait_seconds)}</td>
        <td class="num">${clock(c.last_at)}</td></tr>`).join("")
    : `<tr class="empty"><td colspan="6">No answered or ended calls yet</td></tr>`;
}

// ---- Startup ----
$("run-select").addEventListener("change", (e) => selectRun(e.target.value));
$("follow").addEventListener("change", (e) => {
  setFollow(e.target.checked);
  if (state.follow && state.runs.length) selectRun(state.runs[0].run_id, { fromFollow: true });
});

// A run in the URL (#run=...) pins that run instead of following the newest.
const pinned = new URLSearchParams(location.hash.slice(1)).get("run");
if (pinned) { setFollow(false); state.runId = pinned; }
renderSnapshot(null);
connect();

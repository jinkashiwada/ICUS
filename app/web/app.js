"use strict";

const $ = id => document.getElementById(id);
const video = $("video");
const wallName = number => `Wall ${number}`;
const state = {
  media: null, doc: null, page: "calibration", tool: "", group: wallName(1), groups: [wallName(1)],
  frame: 0, activeLine: null, dirty: false, busy: false,
  pending: null, drag: null, sti: null, pendingStreak: null, lineResults: {},
};
const water = () => state.doc.water;
const options = () => water().options;
const groupOf = mark => mark.horizontal_group || mark.direction_group_id || mark.group || wallName(1);
const edges = () => water().marks.filter(mark => ["edge", "upper"].includes(mark.kind) && ["vertical", "horizontal"].includes(mark.role));
const line = () => state.doc.lines.find(item => item.id === state.activeLine);
const baselineIds = () => {
  const saved = water().result?.calibration_input?.baseline?.ids;
  const pair = state.doc.pointPair?.length ? state.doc.pointPair : saved;
  return [options().baselineA ?? pair?.[0], options().baselineB ?? pair?.[1]];
};
const nextNumber = items => Math.max(0, ...items.map(item => Number(item.number) || 0)) + 1;
const num = (value, digits = 2) => Number.isFinite(value) ? value.toFixed(digits) : "—";
const make = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
};

async function request(path, body) {
  const response = await fetch(path, body === undefined ? undefined : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
  });
  const json = await response.json();
  if (!response.ok) throw Error(json.error || `HTTP ${response.status}`);
  return json;
}
const operation = (path, extra = {}) => request(path, {token: state.media.token, project: state.doc, ...extra});
function message(text, error = false) {
  $("status").classList.toggle("error", error);
  $("status").textContent = text || "";
}

async function busy(action) {
  if (state.busy) return;
  state.busy = true;
  renderUI();
  try {
    await action();
  } catch (error) {
    message(error.message, true);
  } finally {
    state.busy = false;
    renderUI();
  }
}

function showPage(page) {
  state.page = page;
  state.pending = null;
  state.tool = "";
  document.querySelectorAll("[data-page]").forEach(button => button.setAttribute("aria-pressed", button.dataset.page === page));
  document.querySelectorAll(".page").forEach(section => section.hidden = section.id !== page);
  renderUI();
}

function openMedia(media) {
  video.pause();
  state.media = media;
  state.doc = media.project;
  state.doc.water ||= {};
  water().options ||= {};
  water().marks ||= [];
  state.activeLine = state.doc.lines[0]?.id;
  state.groups = [...new Set([wallName(1), ...edges().filter(edge => edge.role === "horizontal").map(groupOf)])];
  state.group = state.groups[0];
  state.frame = 0;
  state.dirty = false;
  state.sti = null;
  state.pendingStreak = null;
  state.pending = null;
  state.tool = "";
  state.lineResults = Object.fromEntries(state.doc.lines.filter(item => item.icusUncertainty).map(item => [item.id, item.icusUncertainty]));
  const still = media.kind === "image";
  video.hidden = still;
  $("still").hidden = !still;
  if (still) {
    video.removeAttribute("src");
    video.load();
    $("still").src = media.url;
  } else {
    video.src = media.url;
  }
  $("raster").hidden = false;
  $("raster").style.aspectRatio = `${media.width} / ${media.height}`;
  $("raster").style.setProperty("--raster-ratio", media.width / media.height);
  $("empty").hidden = true;
  $("playback").hidden = still;
  $("seek").max = media.times.length - 1;
  $("seek").value = 0;
  $("media-name").textContent = media.name;
  $("grid").checked = options().grid === true;
  $("baseline-length").value = options().baselineLengthM ?? water().result?.calibration_input?.baseline?.length ?? "";
  $("center-x").value = options().cx ?? "";
  $("center-y").value = options().cy ?? "";
  $("center-x").placeholder = String((media.width - 1) / 2);
  $("center-y").placeholder = String((media.height - 1) / 2);
  $("pixel-sd").value = options().readingSdPx ?? 1;
  $("base-sd").value = options().baselineSdM ?? 0.02;
  $("tilt-sd").value = options().tiltSdDeg ?? 0.5;
  $("start").value = state.doc.start + 1;
  $("end").value = state.doc.end + 1;
  $("start").max = media.times.length;
  $("end").max = media.times.length;
  $("output-path").textContent = "";
  message("");
  showPage("calibration");
  updateFrame();
}

function setFrame(index) {
  if (!state.media || state.media.kind === "image") return;
  const times = state.media.times;
  state.frame = Math.max(0, Math.min(times.length - 1, index));
  if (video.readyState) {
    const step = times[state.frame + 1] - times[state.frame] || 0;
    video.currentTime = times[state.frame] + 0.25 * step;
  }
  updateFrame();
}

function currentFrame() {
  if (!state.media || video.paused) return;
  const time = video.currentTime;
  const times = state.media.times;
  let low = 0, high = times.length - 1;
  while (low < high) {
    const mid = Math.ceil((low + high) / 2);
    if (times[mid] <= time) low = mid;
    else high = mid - 1;
  }
  state.frame = low;
  updateFrame();
}

function updateFrame() {
  if (!state.media) return;
  $("seek").value = state.frame;
  $("frame").textContent = `${state.frame + 1} · ${num(state.media.times[state.frame], 3)} s`;
  $("play").textContent = video.paused ? "▶" : "❚❚";
  drawOverlay();
}

function invalidateCalibration() {
  if (water().result?.icus) water().result.stale = true;
  state.lineResults = {};
  state.sti = null;
  state.pendingStreak = null;
  for (const item of state.doc.lines) if (item.icusReadings) item.icusReadings = null;
  state.dirty = true;
}

function changedLine(item) {
  if (item?.icusReadings) item.icusReadings = null;
  state.dirty = true;
  state.sti = null;
  state.pendingStreak = null;
  if (!water().result?.icus || water().result.stale) return renderUI();
  return busy(async () => {
    const data = await operation("/api/lines");
    state.lineResults = data.lines;
  });
}

function selectTool(tool) {
  if (state.busy) return;
  state.tool = state.tool === tool ? "" : tool;
  state.pending = null;
  if (state.tool) {
    video.pause();
    setFrame(0);
  }
  const help = {
    vertical: "Drag along a vertical structural edge or click its two endpoints.",
    horizontal: "Drag along a horizontal edge in the selected group or click its two endpoints.",
    baseA: "Click the first waterline point.",
    baseB: "Click the second waterline point.",
    line: "Drag an inspection line on the water surface or click its two endpoints.",
  };
  message(help[state.tool] || "");
  renderUI();
}

function renderEdges() {
  $("groups").replaceChildren(...state.groups.map(group => new Option(group, group)));
  $("groups").value = state.group;
  $("edges").replaceChildren(...edges().map(edge => {
    const row = make("div", null, "row");
    const horizontal = edge.role === "horizontal";
    const label = make("span");
    const dot = make("i", null, "edge-dot");
    dot.style.background = edgeColor(edge);
    label.append(dot, `${horizontal ? "Horizontal" : "Vertical"} ${edge.number}`);
    row.append(label);
    if (horizontal) {
      const group = make("select");
      group.setAttribute("aria-label", `Group of horizontal edge ${edge.number}`);
      group.replaceChildren(...state.groups.map(item => new Option(item, item)));
      group.value = groupOf(edge);
      group.onchange = () => {
        edge.horizontal_group = group.value;
        edge.direction_group_id = group.value;
        edge.group = group.value;
        edge.parallel = true;
        invalidateCalibration();
        renderUI();
      };
      row.append(group);
    }
    const checkbox = make("input");
    checkbox.type = "checkbox";
    checkbox.checked = edge.enabled !== false && (!horizontal || edge.parallel === true);
    checkbox.title = "Use in calibration";
    checkbox.setAttribute("aria-label", `Use structural edge ${edge.number}`);
    checkbox.onchange = () => {
      edge.enabled = checkbox.checked;
      if (checkbox.checked && horizontal) edge.parallel = true;
      invalidateCalibration();
      renderUI();
    };
    const remove = make("button", "Remove");
    remove.setAttribute("aria-label", `Remove structural edge ${edge.number}`);
    remove.onclick = () => {
      water().marks = water().marks.filter(item => item.id !== edge.id);
      invalidateCalibration();
      renderUI();
    };
    row.append(checkbox, remove);
    return row;
  }));
  const ids = baselineIds();
  const shown = ids.map(id => state.doc.points.find(point => point.id === id));
  $("baseline-state").textContent = `First point ${shown[0] ? "set" : "unset"} · Second point ${shown[1] ? "set" : "unset"}`;
}

function renderSolution() {
  const host = $("solution");
  const result = water().result;
  host.replaceChildren();
  if (!result?.icus) return;
  if (result.stale) {
    host.textContent = "Calibration needs to be rerun.";
    return;
  }
  const flags = result.icus.conditions;
  const dl = make("dl", null, "summary-list");
  const groupDecision = p => {
    if (!Number.isFinite(p)) return "p unavailable";
    const value = p > 0 && p < 0.001 ? p.toExponential(2) : num(p, 4);
    return `p = ${value} · ${p >= 0.01 ? "Pass" : "Fail"}`;
  };
  const rows = [
    ["Focal length", `${num(result.focal)} ± ${num(result.focalSdPx)} px`],
    ["Camera height above water", `${num(result.height, 3)} ± ${num(result.heightSdM, 3)} m`],
    ["1. Interior, full-rank fit", flags.interior && flags.full_rank ? "Pass" : "Fail"],
    ["2. No comparable alternate fit", flags.distinct_solution ? "Pass" : "Fail"],
    ["3. Group consistency", groupDecision(flags.group_p)],
  ];
  for (const [key, p] of Object.entries(result.icus.groupP ?? {})) {
    rows.push([result.icus.groupNames?.[key] ?? key, groupDecision(p)]);
  }
  for (const [label, value] of rows) dl.append(make("dt", label), make("dd", value));
  host.append(dl);
}

function renderLines() {
  $("lines").replaceChildren(...state.doc.lines.map(item => {
    const row = make("div", null, "row");
    const button = make("button", `Line ${item.number}`);
    button.setAttribute("aria-pressed", item.id === state.activeLine);
    button.onclick = () => {
      if (state.activeLine !== item.id) {
        state.activeLine = item.id;
        state.sti = null;
        state.pendingStreak = null;
      }
      renderUI();
    };
    const remove = make("button", "Remove");
    remove.setAttribute("aria-label", `Remove inspection line ${item.number}`);
    remove.onclick = () => {
      state.doc.lines = state.doc.lines.filter(other => other.id !== item.id);
      if (state.activeLine === item.id) state.activeLine = state.doc.lines[0]?.id;
      changedLine();
    };
    const result = state.lineResults[item.id];
    let description = result?.decision || "Awaiting calibration";
    if (result?.lengthM) {
      const pass5 = result.accept5 ? "pass" : "fail";
      const pass10 = result.accept10 ? "pass" : "fail";
      description = `${num(result.lengthM, 3)} m · SD ${num(100 * result.relativeSd)}% · 5% ${pass5} · 10% ${pass10}`;
    }
    row.append(button, remove, make("span", description, "line-result"));
    return row;
  }));
  $("lines").classList.toggle("line-list", state.doc.lines.length > 0);
  const result = water().result;
  $("make-sti").disabled = state.busy || !line() || !result?.icus || result.stale || state.media.kind !== "video";
}

function renderReadings() {
  const box = $("readings");
  const item = line();
  const readings = item?.icusReadings || [];
  box.replaceChildren();
  if (readings.length) {
    const velocities = readings.map(reading => reading.velocity).sort((a, b) => a - b);
    const middle = Math.floor(velocities.length / 2);
    const median = velocities.length % 2 ? velocities[middle] : (velocities[middle - 1] + velocities[middle]) / 2;
    box.append(make("p", `Median: ${num(median, 3)} m/s`));
  }
  readings.forEach((reading, index) => {
    const row = make("div", null, "row");
    const remove = make("button", "Remove");
    remove.setAttribute("aria-label", `Remove streak ${index + 1}`);
    remove.onclick = () => {
      item.icusReadings.splice(index, 1);
      item.slopes = item.slopes.filter(slope => slope.id !== reading.id);
      state.dirty = true;
      renderUI();
    };
    row.append(make("span", `Streak ${index + 1} · ${num(reading.velocity, 3)} m/s`), remove);
    box.append(row);
  });
}

function renderUI() {
  const disabled = !state.media || state.busy;
  $("cal-tools").disabled = disabled;
  $("flow-tools").disabled = disabled;
  $("save").disabled = disabled;
  $("open").disabled = state.busy;
  document.querySelectorAll("[data-tool]").forEach(button => button.setAttribute("aria-pressed", state.tool === button.dataset.tool));
  $("sti").hidden = !state.sti || state.page !== "flow";
  $("canvas-area").classList.toggle("reading", !$("sti").hidden);
  if (state.media) {
    renderEdges();
    renderSolution();
    renderLines();
    renderReadings();
    drawOverlay();
    if (!$("sti").hidden) drawSTI();
  }
}

async function save() {
  const data = await operation("/api/workspace/save", {revision: state.media.revision});
  state.media.revision = data.revision;
  state.doc = data.project;
  state.dirty = false;
  $("output-path").textContent = data.folder;
  message("Saved project.json and icus_measurements.csv.");
}

document.querySelectorAll("[data-page]").forEach(button => button.onclick = () => showPage(button.dataset.page));
document.querySelectorAll("[data-tool]").forEach(button => button.onclick = () => selectTool(button.dataset.tool));
$("open").onclick = () => {
  $("open-error").textContent = "";
  $("picker").showModal();
};
$("cancel-open").onclick = () => $("picker").close();
$("path-form").onsubmit = async event => {
  event.preventDefault();
  if (state.busy || (state.dirty && !confirm("Discard the unsaved changes in the current workspace?"))) return;
  const button = event.currentTarget.querySelector("[type=submit]");
  button.disabled = true;
  try {
    const path = $("path").value.trim();
    const projectPath = $("project-path").value.trim() || null;
    openMedia(await request("/api/open-media", {path, projectPath}));
    $("picker").close();
  } catch (error) {
    $("open-error").textContent = error.message;
  } finally {
    button.disabled = false;
  }
};
$("add-group").onclick = () => {
  let number = 2;
  while (state.groups.includes(wallName(number))) number++;
  state.group = wallName(number);
  state.groups.push(state.group);
  renderUI();
};
$("groups").onchange = () => { state.group = $("groups").value; };
$("grid").onchange = () => {
  if (!state.media) return;
  options().grid = $("grid").checked;
  state.dirty = true;
  drawOverlay();
};
$("horizon").onchange = () => drawOverlay();
for (const [id, key] of Object.entries({
  "baseline-length": "baselineLengthM", "center-x": "cx", "center-y": "cy",
  "pixel-sd": "readingSdPx", "base-sd": "baselineSdM", "tilt-sd": "tiltSdDeg",
})) {
  $(id).onchange = () => {
    options()[key] = $(id).value === "" ? null : $(id).valueAsNumber;
    invalidateCalibration();
    renderUI();
  };
}
for (const key of ["start", "end"]) {
  $(key).onchange = () => {
    const value = $(key).valueAsNumber;
    if (!Number.isInteger(value) || value < 1 || value > state.media.times.length) {
      $(key).value = state.doc[key] + 1;
      return message("Enter a frame number within the video.", true);
    }
    state.doc[key] = value - 1;
    invalidateCalibration();
    renderUI();
  };
}
$("calibrate").onclick = () => busy(async () => {
  const value = $("baseline-length").valueAsNumber;
  if (!Number.isFinite(value) || value <= 0) throw Error("Enter a positive baseline length in metres.");
  options().baselineLengthM = value;
  message("Running the single-image adjustment…");
  const checked = await operation("/api/water");
  invalidateCalibration();
  water().result = {...water().result, ...checked.result};
  state.lineResults = checked.lines;
  $("grid").checked = true;
  options().grid = true;
  message("Calibration complete.");
});
$("make-sti").onclick = () => busy(async () => {
  message("Sampling decoded frames on the water plane…");
  state.sti = await operation("/api/sti", {line: line().id});
  state.pendingStreak = null;
  message("Space–time image ready.");
});
$("save").onclick = () => busy(save);
$("play").onclick = () => {
  if (video.paused) {
    state.tool = "";
    state.pending = null;
    video.play().catch(error => message(error.message, true));
    renderUI();
  } else video.pause();
};
$("prev").onclick = () => { video.pause(); setFrame(state.frame - 1); };
$("next").onclick = () => { video.pause(); setFrame(state.frame + 1); };
$("seek").oninput = () => { video.pause(); setFrame(Number($("seek").value)); };
video.onloadedmetadata = () => setFrame(0);
video.ontimeupdate = currentFrame;
video.onplay = updateFrame;
video.onpause = updateFrame;
video.onerror = () => { if (video.getAttribute("src")) message("This browser could not play the video. Try H.264 MP4.", true); };
window.addEventListener("beforeunload", event => {
  if (state.dirty) {
    event.preventDefault();
    event.returnValue = "";
  }
});
window.addEventListener("DOMContentLoaded", async () => {
  try {
    const startup = await request("/api/startup");
    $("citation").replaceChildren(make("span", startup.citation.software), make("span", startup.citation.paper));
    if (startup.media) openMedia(startup.media);
  } catch (error) {
    message(error.message, true);
  }
});

"use strict";

const overlay = $("overlay");
const palette = ["#facc5d", "#d4a4fd", "#91ec9a", "#ff9b9b", "#8db9ff"];
const edgeColor = item => item.role === "vertical" ? "#5ce4f8" : palette[Math.max(0, state.groups.indexOf(groupOf(item))) % palette.length];

// The v2 raster uses zero-based pixel centres. Scale the overlay separately
// so line widths and interaction hit areas remain stable at browser zoom.
function fitCanvas(canvas) {
  const bounds = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const width = Math.round(bounds.width * dpr);
  const height = Math.round(bounds.height * dpr);
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const context = canvas.getContext("2d");
  context.setTransform(dpr, 0, 0, dpr, 0, 0);
  return [context, bounds.width, bounds.height];
}

function segment(context, a, b, color, width = 2) {
  context.strokeStyle = color;
  context.lineWidth = width;
  context.beginPath();
  context.moveTo(...a);
  context.lineTo(...b);
  context.stroke();
}

function dot(context, p, color, radius = 4) {
  context.fillStyle = color;
  context.beginPath();
  context.arc(...p, radius, 0, Math.PI * 2);
  context.fill();
  context.strokeStyle = "#152630";
  context.lineWidth = 1;
  context.stroke();
}

function label(context, point, caption, color) {
  context.font = "600 12px system-ui";
  context.fillStyle = "#13282cd9";
  context.fillRect(point[0] + 5, point[1] - 18, context.measureText(caption).width + 8, 18);
  context.fillStyle = color;
  context.fillText(caption, point[0] + 9, point[1] - 5);
}

function bounds(result, axis, x, y) {
  return result[axis][0] * x + result[axis][1] * y + result[axis][2];
}

function drawGrid(context, scale, result) {
  const matrix = result.Hinv;
  if (!matrix || !$("grid").checked) return;
  const [w, h] = [state.media.width, state.media.height];
  const project = p => {
    const depth = bounds(matrix, 2, ...p);
    return [bounds(matrix, 0, ...p) / depth, bounds(matrix, 1, ...p) / depth];
  };
  const gridLine = (a, b) => {
    const da = bounds(matrix, 2, ...a);
    const db = bounds(matrix, 2, ...b);
    const minDepth = .15;
    if (da < minDepth && db < minDepth) return;
    const intersection = () => a.map((x, i) => x + (b[i] - x) * (minDepth - da) / (db - da));
    const pa = project(da < minDepth ? intersection() : a);
    const pb = project(db < minDepth ? intersection() : b);
    if ([...pa, ...pb].every(Number.isFinite)) segment(context, scale(pa), scale(pb), "#e9ffff86", 1);
  };
  // Crop away the arbitrarily large cells near the horizon while retaining
  // exact one-metre spacing on the visible part of the fitted plane.
  context.save();
  const [sx, sy] = scale([w - 1, h - 1]);
  context.beginPath();
  context.rect(0, 0, sx, sy);
  context.clip();
  for (let i = -50; i <= 50; i++) {
    gridLine([i, -10], [i, 35]);
    if (i >= -10 && i <= 35) gridLine([-50, i], [50, i]);
  }
  context.restore();
}

function drawOverlay() {
  if (!state.media) return;
  const [context, w, h] = fitCanvas(overlay);
  context.clearRect(0, 0, w, h);
  const scale = ([x, y]) => [w * (x + .5) / state.media.width, h * (y + .5) / state.media.height];
  const result = water().result;
  if (result?.icus && !result.stale) {
    drawGrid(context, scale, result);
    if ($("horizon").checked) {
      const [a, b, c] = result.horizon;
      if (Math.abs(b) > 1e-8) {
        const right = state.media.width - 1;
        context.setLineDash([6, 5]);
        segment(context, scale([0, -c / b]), scale([right, -(a * right + c) / b]), "#c5edf7bb", 1.4);
        context.setLineDash([]);
      }
    }
  }
  if (state.page === "calibration") {
    for (const item of edges()) {
      const [a, b] = item.points.map(scale);
      const color = item.enabled === false ? "#a9b7b8" : edgeColor(item);
      segment(context, a, b, color);
      if (state.frame === 0) {
        dot(context, a, color, 3);
        dot(context, b, color, 3);
      }
    }
    const points = baselineIds().map(id => state.doc.points.find(item => item.id === id)?.xy);
    if (points.every(Boolean)) segment(context, ...points.map(scale), "#ff9174");
    points.forEach((p, i) => {
      if (!p) return;
      dot(context, scale(p), "#ff9174");
      label(context, scale(p), i ? "B" : "A", "#ffe0d4");
    });
  } else if (state.page === "flow") {
    for (const item of state.doc.lines) {
      const a = scale(item.a), b = scale(item.b);
      const color = item.id === state.activeLine ? "#ffdf77" : "#99c9ce";
      segment(context, a, b, color, item.id === state.activeLine ? 3 : 2);
      dot(context, a, color);
      dot(context, b, color);
      label(context, a, `L${item.number}`, color);
    }
  }
  if (state.pending) dot(context, scale(state.pending), "#fff");
  if (state.drag && state.tool && state.drag.current) {
    segment(context, scale(state.pending || state.drag.start), scale(state.drag.current), "#fff", 1.5);
  }
  if (state.drag?.edit && state.drag.current) dot(context, scale(state.drag.current), "#fff", 5);
  overlay.style.cursor = state.tool ? "crosshair" : state.frame === 0 ? "default" : "auto";
}

function rasterPosition(event) {
  const rect = overlay.getBoundingClientRect();
  return [
    Math.min(state.media.width - 1, Math.max(0, (event.clientX - rect.left) / rect.width * state.media.width - .5)),
    Math.min(state.media.height - 1, Math.max(0, (event.clientY - rect.top) / rect.height * state.media.height - .5)),
  ];
}

function hitTarget(point) {
  const rect = overlay.getBoundingClientRect();
  const scale = rect.width / state.media.width;
  const close = q => Math.hypot(q[0] - point[0], q[1] - point[1]) * scale < 10;
  if (state.page === "calibration") {
    const base = state.doc.points.filter(item => baselineIds().includes(item.id)).find(item => close(item.xy));
    if (base) return {set: value => { base.xy = value; }, finish: invalidateCalibration};
    for (const edge of edges()) {
      const index = edge.points.findIndex(close);
      if (index !== -1) return {set: value => { edge.points[index] = value; }, finish: invalidateCalibration};
    }
  }
  if (state.page === "flow") {
    for (const item of state.doc.lines) {
      const key = ["a", "b"].find(side => close(item[side]));
      if (!key) continue;
      state.activeLine = item.id;
      return {set: value => { item[key] = value; }, finish: () => changedLine(item)};
    }
  }
  return null;
}

overlay.onpointerdown = event => {
  if (!state.media || state.busy || state.frame !== 0 || !video.paused || event.button !== 0) return;
  const start = rasterPosition(event);
  const edit = state.tool ? null : hitTarget(start);
  if (!edit && !state.tool) return;
  overlay.setPointerCapture(event.pointerId);
  state.drag = {start, edit};
};
overlay.onpointermove = event => {
  if (!state.drag) return;
  state.drag.current = rasterPosition(event);
  drawOverlay();
};
overlay.onpointercancel = () => { state.drag = null; drawOverlay(); };
overlay.onpointerup = event => {
  if (!state.drag) return;
  const {start, edit} = state.drag;
  state.drag = null;
  const end = rasterPosition(event);
  const distance = Math.hypot(start[0] - end[0], start[1] - end[1]);
  if (edit) {
    if (distance >= 1) {
      edit.set(end);
      edit.finish();
    }
  } else if (["baseA", "baseB"].includes(state.tool)) {
    const index = state.tool === "baseB" ? 1 : 0;
    const ids = baselineIds();
    const existing = state.doc.points.find(item => item.id === ids[index]);
    if (existing) existing.xy = end;
    else {
      const id = crypto.randomUUID();
      state.doc.points.push({id, frame: 0, xy: end, number: nextNumber(state.doc.points), geo: null});
      ids[index] = id;
    }
    state.doc.pointPair = ids;
    options().baselineA = ids[0];
    options().baselineB = ids[1];
    state.tool = index === 0 && !ids[1] ? "baseB" : "";
    invalidateCalibration();
    message(state.tool ? "Click the second waterline point." : "");
  } else {
    if (distance < 3 && !state.pending) {
      state.pending = end;
      return drawOverlay();
    }
    const a = state.pending || start;
    state.pending = null;
    if (Math.hypot(a[0] - end[0], a[1] - end[1]) < 2) return drawOverlay();
    const id = crypto.randomUUID();
    if (state.tool === "line") {
      const item = {id, number: nextNumber(state.doc.lines), a, b: end, frame: 0, conversion: "water", slopes: []};
      state.doc.lines.push(item);
      state.activeLine = id;
      changedLine(item);
    } else {
      const vertical = state.tool === "vertical";
      water().marks.push({id, number: nextNumber(water().marks), kind: "edge", role: state.tool, parallel: !vertical,
        enabled: true, frame: 0, points: [a, end], ...(vertical ? {} : {horizontal_group: state.group})});
      invalidateCalibration();
    }
  }
  renderUI();
};

const plot = $("plot");
const texture = document.createElement("canvas");
function drawSTI() {
  const sti = state.sti;
  if (!sti) return;
  const [context, w, h] = fitCanvas(plot);
  if (!w || !h) return;
  const enhanced = $("enhance").checked;
  if (sti.rendered !== enhanced) {
    texture.width = sti.width;
    texture.height = sti.height;
    const source = texture.getContext("2d");
    const bitmap = source.createImageData(sti.width, sti.height);
    const pixels = atob(sti.pixels);
    const contrast = atob(sti.contrast);
    for (let i = 0; i < pixels.length; i++) {
      const p = pixels.charCodeAt(i);
      const shade = enhanced ? contrast.charCodeAt(p) : p;
      const offset = 4 * i;
      bitmap.data[offset] = shade;
      bitmap.data[offset + 1] = shade;
      bitmap.data[offset + 2] = shade;
      bitmap.data[offset + 3] = 255;
    }
    source.putImageData(bitmap, 0, 0);
    sti.rendered = enhanced;
  }
  context.imageSmoothingEnabled = false;
  context.drawImage(texture, 0, 0, w, h);
  const scale = (column, row) => [w * (column + .5) / sti.width, h * (row + .5) / sti.height];
  for (const streak of line()?.icusReadings || []) {
    const a = scale(streak.a.col, streak.a.row), b = scale(streak.b.col, streak.b.row);
    segment(context, a, b, "#ffc55b");
    dot(context, a, "#ffc55b");
    dot(context, b, "#ffc55b");
  }
  if (state.pendingStreak) dot(context, scale(...state.pendingStreak), "#65e9fb");
  $("time-start").textContent = num(sti.times[0], 2);
  $("time-end").textContent = num(sti.times.at(-1), 2);
  $("dist-end").textContent = num(sti.distanceM.at(-1), 2);
  $("sti-message").textContent = state.pendingStreak ? "Click the second point on the same streak." : "Click two endpoints on one streak.";
}

plot.onclick = event => {
  if (!state.sti || state.busy) return;
  const bounds = plot.getBoundingClientRect();
  const current = [
    Math.max(0, Math.min(state.sti.width - 1, (event.clientX - bounds.left) / bounds.width * state.sti.width - .5)),
    Math.max(0, Math.min(state.sti.height - 1, (event.clientY - bounds.top) / bounds.height * state.sti.height - .5)),
  ];
  if (state.pendingStreak === null) {
    state.pendingStreak = current;
    return drawSTI();
  }
  const start = state.pendingStreak;
  state.pendingStreak = null;
  busy(async () => {
    const readings = await operation("/api/velocity", {sti: state.sti.id, readings: [{a: start, b: current}]});
    const item = line();
    const row = {...readings.readings[0], id: crypto.randomUUID()};
    (item.icusReadings ||= []).push(row);
    (item.slopes ||= []).push({id: row.id, a: row.a, b: row.b, samplingBasis: "water_m", velocity: row.velocity});
    state.dirty = true;
    message("Streak velocity calculated.");
  });
};

$("enhance").onchange = drawSTI;
window.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  state.tool = "";
  state.pending = null;
  state.pendingStreak = null;
  renderUI();
});
new ResizeObserver(() => { drawOverlay(); drawSTI(); }).observe($("stage"));

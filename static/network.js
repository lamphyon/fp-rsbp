// Tata letak berlapis sederhana untuk semantic network satu skema beasiswa.
(function () {
  const dataEl = document.getElementById("net-data");
  const svg = document.getElementById("net");
  if (!dataEl || !svg) return;
  const data = JSON.parse(dataEl.textContent);
  const NS = "http://www.w3.org/2000/svg";
  const css = getComputedStyle(document.documentElement);
  const v = (name) => css.getPropertyValue(name).trim();

  const COL_W = 230, NODE_W = 190, NODE_H = 34, GAP = 12, PAD = 16;
  const colTitles = ["Program", "Skema & periode", "Kriteria & tahap", "Atribut & dokumen", "Sumber"];
  const cols = {};
  data.nodes.forEach((n) => (cols[n.col] = cols[n.col] || []).push(n));
  const order = { program: 0, scheme: 1, period: 2, criterion: 3, stage: 4, attribute: 5, document: 6, source: 7 };
  Object.values(cols).forEach((list) => list.sort((a, b) => order[a.kind] - order[b.kind]));
  const maxRows = Math.max(...Object.values(cols).map((l) => l.length));
  const height = PAD * 2 + 24 + maxRows * (NODE_H + GAP);
  const width = PAD * 2 + 5 * COL_W - (COL_W - NODE_W);
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("width", width);
  svg.setAttribute("height", height);

  const pos = {};
  Object.entries(cols).forEach(([c, list]) => {
    const colH = list.length * (NODE_H + GAP) - GAP;
    const top = PAD + 24 + Math.max(0, (height - PAD * 2 - 24 - colH) / 2);
    list.forEach((n, i) => (pos[n.id] = { x: PAD + c * COL_W, y: top + i * (NODE_H + GAP) }));
  });

  const el = (tag, attrs, parent) => {
    const e = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, val]) => e.setAttribute(k, val));
    (parent || svg).appendChild(e);
    return e;
  };

  colTitles.forEach((t, i) => {
    const txt = el("text", { x: PAD + i * COL_W, y: PAD + 8, "font-weight": "600" });
    txt.style.fill = v("--muted");
    txt.textContent = t;
  });

  const statusColor = {
    PASS: ["--pass", "--pass-soft"], AVAILABLE: ["--pass", "--pass-soft"],
    FAIL: ["--fail", "--fail-soft"], MISSING: ["--fail", "--fail-soft"],
    UNKNOWN: ["--unknown", "--unknown-soft"], NOT_APPLICABLE: ["--na", "--na-soft"],
  };
  const kindColor = {
    program: ["--accent", "--accent-soft"], scheme: ["--accent", "--accent-soft"],
    period: ["--accent", "--surface-2"], stage: ["--accent", "--surface-2"],
    criterion: ["--na", "--surface-2"], document: ["--na", "--surface-2"],
    attribute: ["--na", "--na-soft"], source: ["--na", "--surface"],
  };

  const edgeGroup = el("g", {});
  const edgeEls = data.edges.filter((e) => pos[e.from] && pos[e.to]).map((e) => {
    const a = pos[e.from], b = pos[e.to];
    let d;
    if (a.x === b.x) {
      const x = a.x + NODE_W, y1 = a.y + NODE_H / 2, y2 = b.y + NODE_H / 2;
      d = `M${x},${y1} C${x + 40},${y1} ${x + 40},${y2} ${x},${y2}`;
    } else {
      const x1 = a.x + NODE_W, y1 = a.y + NODE_H / 2, x2 = b.x, y2 = b.y + NODE_H / 2;
      const mx = (x1 + x2) / 2;
      d = `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`;
    }
    const path = el("path", { d, class: "edge" }, edgeGroup);
    const title = el("title", {}, path);
    title.textContent = `${e.from} —${e.label}→ ${e.to}`;
    return { e, path };
  });

  const labelGroup = el("g", {});
  data.nodes.forEach((n) => {
    const p = pos[n.id];
    const [stroke, fill] = (n.status && statusColor[n.status]) || kindColor[n.kind];
    const g = el("g", { class: "node", transform: `translate(${p.x},${p.y})`, tabindex: 0 });
    const r = el("rect", { width: NODE_W, height: NODE_H, rx: 7 }, g);
    r.style.fill = v(fill);
    r.style.stroke = v(stroke);
    const label = n.label.length > 30 ? n.label.slice(0, 29) + "…" : n.label;
    const t = el("text", { x: 9, y: 14 }, g);
    t.textContent = label;
    const sub = el("text", { x: 9, y: 27, "font-size": "9.5" }, g);
    sub.style.fill = v("--muted");
    sub.textContent = n.kind + (n.status ? " · " + n.status : "");
    const title = el("title", {}, g);
    title.textContent = `${n.id}\n${n.label}`;

    const highlight = (on) => {
      labelGroup.innerHTML = "";
      edgeEls.forEach(({ e, path }) => {
        const hit = on && (e.from === n.id || e.to === n.id);
        path.classList.toggle("hl", hit);
        if (hit) {
          const a = pos[e.from], b = pos[e.to];
          const lx = (a.x + NODE_W + b.x) / 2, ly = (a.y + b.y) / 2 + NODE_H / 2 - 3;
          const lt = el("text", { x: lx, y: ly, class: "elabel", "text-anchor": "middle" }, labelGroup);
          lt.textContent = e.label;
        }
      });
    };
    g.addEventListener("mouseenter", () => highlight(true));
    g.addEventListener("mouseleave", () => highlight(false));
    g.addEventListener("focus", () => highlight(true));
    g.addEventListener("blur", () => highlight(false));
  });
  svg.appendChild(labelGroup);
})();

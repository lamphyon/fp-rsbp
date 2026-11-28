// Penjelajah graph bergaya Neo4j Browser: query Cypher sederhana, tata letak force-directed,
// geser/zoom, klik untuk properti, klik dua kali untuk membuka tetangga.
(function () {
  const dataEl = document.getElementById("gx-data");
  const svg = document.getElementById("gx-svg");
  if (!dataEl || !svg) return;

  const DATA = JSON.parse(dataEl.textContent);
  const INITIAL = JSON.parse(document.getElementById("gx-initial").textContent);
  const NS = "http://www.w3.org/2000/svg";
  const $ = (id) => document.getElementById(id);
  const byId = new Map(DATA.nodes.map((n) => [n.id, n]));
  const relById = new Map(DATA.relationships.map((r) => [r.id, r]));

  // ------------------------------------------------------------------ gaya
  const LABEL_COLOR = {
    Mahasiswa: "#F79767", PerguruanTinggi: "#C990C0", Atribut: "#57C7E3",
    Program: "#4C8EDA", Skema: "#A5ABB6", Kriteria: "#A5ABB6",
  };
  const STATUS_COLOR = {
    PASS: "#8DCC93", ELIGIBLE: "#8DCC93", FAIL: "#F16667", NOT_ELIGIBLE: "#F16667",
    UNKNOWN: "#FFC454", UNDETERMINED: "#FFC454", NOT_APPLICABLE: "#D9C8AE",
  };
  const RADIUS = { Mahasiswa: 38, Skema: 32, Program: 30, PerguruanTinggi: 26, Atribut: 25, Kriteria: 21 };
  const colorOf = (n) => STATUS_COLOR[n.properties.status] || LABEL_COLOR[n.label] || "#A5ABB6";
  const darker = (hex) => {
    const v = parseInt(hex.slice(1), 16);
    const f = (s) => Math.max(0, Math.round(((v >> s) & 255) * 0.72));
    return `rgb(${f(16)},${f(8)},${f(0)})`;
  };

  // -------------------------------------------------- Cypher (subset MATCH)
  // MATCH (a:Label {k:'v'})-[r:T1|T2]->(b)<-[:T]-(c) RETURN a, r, b   |   RETURN *
  function parseProps(src) {
    const props = {};
    if (!src) return props;
    const body = src.trim().slice(1, -1).trim();
    if (!body) return props;
    body.split(",").forEach((pair) => {
      const m = pair.match(/^\s*(\w+)\s*:\s*(.+?)\s*$/);
      if (!m) throw new Error(`Properti tidak valid: ${pair.trim()}`);
      let v = m[2];
      if (/^(['"]).*\1$/.test(v)) v = v.slice(1, -1);
      else if (v === "true" || v === "false") v = v === "true";
      else if (!isNaN(Number(v))) v = Number(v);
      else throw new Error(`Nilai properti tidak valid: ${v}`);
      props[m[1]] = v;
    });
    return props;
  }

  function parse(text) {
    const q = text.trim().replace(/;$/, "");
    const m = q.match(/^MATCH\s+([\s\S]+?)\s+RETURN\s+([\s\S]+?)(?:\s+LIMIT\s+\d+)?$/i);
    if (!m) throw new Error("Query harus berbentuk: MATCH <pola> RETURN <variabel | *>. WHERE dan klausa lain belum didukung.");
    let rest = m[1].trim();
    const NODE = /^\(\s*(\w+)?\s*((?::\w+)*)\s*(\{[^}]*\})?\s*\)/;
    const REL = /^(<)?-\[\s*(\w+)?\s*(:[\w|]+)?\s*(\{[^}]*\})?\s*\]-(>)?/;
    const BARE = /^(<)?--(>)?/;
    const steps = [];
    let mm = rest.match(NODE);
    if (!mm) throw new Error(`Pola harus diawali node, mis. (n:Skema). Ditemukan: ${rest.slice(0, 20)}`);
    const nodeOf = (x) => ({ v: x[1], labels: x[2] ? x[2].split(":").filter(Boolean) : [], props: parseProps(x[3]) });
    steps.push(nodeOf(mm));
    rest = rest.slice(mm[0].length).trim();
    while (rest) {
      let rel;
      if ((mm = rest.match(REL))) {
        rel = { v: mm[2], types: mm[3] ? mm[3].slice(1).split("|") : [], props: parseProps(mm[4]),
                dir: mm[1] && mm[5] ? null : mm[1] ? "in" : mm[5] ? "out" : "any" };
      } else if ((mm = rest.match(BARE))) {
        rel = { v: null, types: [], props: {}, dir: mm[1] ? "in" : mm[2] ? "out" : "any" };
      } else {
        throw new Error(`Tidak dapat membaca pola di sekitar: ${rest.slice(0, 24)}`);
      }
      if (!rel.dir) throw new Error("Relasi tidak boleh berarah dua (<-[]->).");
      rest = rest.slice(mm[0].length).trim();
      const nm = rest.match(NODE);
      if (!nm) throw new Error(`Setelah relasi harus ada node. Ditemukan: ${rest.slice(0, 20)}`);
      steps.push(rel, nodeOf(nm));
      rest = rest.slice(nm[0].length).trim();
    }
    const ret = m[2].trim();
    const vars = ret === "*" ? null : ret.split(",").map((s) => s.trim());
    const known = new Set(steps.map((s) => s.v).filter(Boolean));
    (vars || []).forEach((v) => {
      if (!known.has(v)) throw new Error(`Variabel '${v}' tidak didefinisikan pada pola MATCH.`);
    });
    return { steps, vars };
  }

  const propsMatch = (obj, want) =>
    Object.entries(want).every(([k, v]) => obj[k] === v);
  const nodeMatches = (n, s) =>
    (!s.labels.length || s.labels.includes(n.label)) &&
    propsMatch({ id: n.id, ...n.properties, label: n.label }, s.props);

  const OUT = new Map(), IN = new Map();
  DATA.relationships.forEach((r) => {
    (OUT.get(r.from) || OUT.set(r.from, []).get(r.from)).push(r);
    (IN.get(r.to) || IN.set(r.to, []).get(r.to)).push(r);
  });

  function run(text) {
    const { steps, vars } = parse(text);
    const nodes = new Set(), rels = new Set();
    let paths = 0;
    const want = (v) => !vars || (v && vars.includes(v));

    function walk(i, current, bind, pathNodes, pathRels) {
      if (paths > 20000) return;
      if (i >= steps.length) {
        paths++;
        pathNodes.forEach(([v, id]) => want(v) && nodes.add(id));
        pathRels.forEach(([v, id]) => want(v) && rels.add(id));
        return;
      }
      const rs = steps[i], ns = steps[i + 1];
      const cands = [];
      if (rs.dir !== "in") (OUT.get(current) || []).forEach((r) => cands.push([r, r.to]));
      if (rs.dir !== "out") (IN.get(current) || []).forEach((r) => cands.push([r, r.from]));
      for (const [r, nextId] of cands) {
        if (rs.types.length && !rs.types.includes(r.type)) continue;
        if (!propsMatch({ type: r.type, ...r.properties }, rs.props)) continue;
        if (pathRels.some(([, id]) => id === r.id)) continue;
        const next = byId.get(nextId);
        if (!nodeMatches(next, ns)) continue;
        if (ns.v && bind[ns.v] && bind[ns.v] !== nextId) continue;
        if (rs.v && bind[rs.v] && bind[rs.v] !== r.id) continue;
        const b2 = { ...bind };
        if (ns.v) b2[ns.v] = nextId;
        if (rs.v) b2[rs.v] = r.id;
        walk(i + 2, nextId, b2, [...pathNodes, [ns.v, nextId]], [...pathRels, [rs.v, r.id]]);
      }
    }
    DATA.nodes.forEach((n) => {
      if (nodeMatches(n, steps[0])) {
        const bind = steps[0].v ? { [steps[0].v]: n.id } : {};
        walk(1, n.id, bind, [[steps[0].v, n.id]], []);
      }
    });
    // "Connect result nodes" seperti Neo4j Browser: relasi antar-node hasil ikut ditampilkan.
    DATA.relationships.forEach((r) => { if (nodes.has(r.from) && nodes.has(r.to)) rels.add(r.id); });
    return { nodes, rels, paths };
  }

  // ------------------------------------------------------------ simulasi
  const pos = new Map(); // id -> {x, y, vx, vy, fixed}
  let shownNodes = new Set(), shownRels = new Set();
  let alpha = 0, raf = null, pendingFit = false;

  function place(id) {
    if (pos.has(id)) return;
    const nb = [...(OUT.get(id) || []).map((r) => r.to), ...(IN.get(id) || []).map((r) => r.from)]
      .find((x) => pos.has(x) && shownNodes.has(x));
    const base = nb ? pos.get(nb) : { x: 0, y: 0 };
    const a = Math.random() * Math.PI * 2, d = nb ? 60 : 40 + Math.random() * 160;
    pos.set(id, { x: base.x + Math.cos(a) * d, y: base.y + Math.sin(a) * d, vx: 0, vy: 0, fixed: false });
  }

  function tick() {
    const ids = [...shownNodes];
    const P = ids.map((id) => pos.get(id));
    // gaya tolak-menolak (many-body)
    for (let i = 0; i < P.length; i++) {
      const a = P[i];
      for (let j = i + 1; j < P.length; j++) {
        const b = P[j];
        const dx = b.x - a.x || 0.1, dy = b.y - a.y || 0.1;
        const d2 = Math.max(dx * dx + dy * dy, 25);
        const m = (900 * alpha) / d2;
        a.vx -= dx * m; a.vy -= dy * m; b.vx += dx * m; b.vy += dy * m;
      }
    }
    // pegas pada relasi
    shownRels.forEach((rid) => {
      const r = relById.get(rid), a = pos.get(r.from), b = pos.get(r.to);
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 0.01;
      const target = RADIUS[byId.get(r.from).label] + RADIUS[byId.get(r.to).label] + 80;
      const k = ((d - target) / d) * 0.25 * alpha;
      a.vx += dx * k * 0.5; a.vy += dy * k * 0.5; b.vx -= dx * k * 0.5; b.vy -= dy * k * 0.5;
    });
    P.forEach((p) => {
      p.vx -= p.x * 0.015 * alpha; p.vy -= p.y * 0.015 * alpha;
      if (p.fixed) { p.vx = p.vy = 0; return; }
      p.vx *= 0.6; p.vy *= 0.6;
      p.x += p.vx; p.y += p.vy;
    });
    // tabrakan: node tidak boleh saling menumpuk
    for (let i = 0; i < P.length; i++) {
      const a = P[i], ra = RADIUS[byId.get(ids[i]).label];
      for (let j = i + 1; j < P.length; j++) {
        const b = P[j], rb = RADIUS[byId.get(ids[j]).label];
        const dx = b.x - a.x || 0.1, dy = b.y - a.y || 0.1, d = Math.sqrt(dx * dx + dy * dy);
        const minD = ra + rb + 16;
        if (d < minD) {
          const s = ((minD - d) / d) * 0.5;
          const wa = a.fixed ? 0 : b.fixed ? 1 : 0.5, wb = 1 - wa;
          a.x -= dx * s * wa * 2; a.y -= dy * s * wa * 2; b.x += dx * s * wb * 2; b.y += dy * s * wb * 2;
        }
      }
    }
    alpha *= 0.975;
    draw();
    if (alpha > 0.005) raf = requestAnimationFrame(tick);
    else { raf = null; if (pendingFit) { pendingFit = false; fit(); } }
  }
  function heat(a = 1) {
    alpha = Math.max(alpha, a);
    if (!raf) raf = requestAnimationFrame(tick);
  }

  // ----------------------------------------------------------- tampilan
  const el = (tag, attrs = {}, parent) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  };
  const defs = el("defs", {}, svg);
  const marker = el("marker", { id: "gx-arrow", viewBox: "0 0 10 10", refX: 9, refY: 5,
    markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" }, defs);
  el("path", { d: "M0,0 L10,5 L0,10 z", class: "gx-arrowhead" }, marker);
  const markerHl = el("marker", { id: "gx-arrow-hl", viewBox: "0 0 10 10", refX: 9, refY: 5,
    markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" }, defs);
  el("path", { d: "M0,0 L10,5 L0,10 z", class: "gx-arrowhead hl" }, markerHl);
  const view = el("g", {}, svg);
  const gRels = el("g", {}, view), gNodes = el("g", {}, view);
  const relEls = new Map(), nodeEls = new Map();
  let selected = null; // {kind: 'node'|'rel', id}
  let tf = { x: 0, y: 0, k: 1 };

  function applyTf() { view.setAttribute("transform", `translate(${tf.x},${tf.y}) scale(${tf.k})`); }

  function wrapCaption(text, r) {
    const max = Math.max(6, Math.floor((r * 2 - 8) / 5.6));
    const words = text.split(/\s+/), lines = [""];
    for (const w of words) {
      const cur = lines[lines.length - 1];
      if ((cur + " " + w).trim().length <= max) lines[lines.length - 1] = (cur + " " + w).trim();
      else if (lines.length < 2) lines.push(w);
      else { lines[1] = (lines[1] + " " + w).slice(0, max - 1) + "…"; break; }
    }
    return lines.map((l) => (l.length > max ? l.slice(0, max - 1) + "…" : l));
  }

  function buildNode(id) {
    const n = byId.get(id), r = RADIUS[n.label], c = colorOf(n);
    const g = el("g", { class: "gx-node", tabindex: 0, "data-id": id }, gNodes);
    el("circle", { r: r + 6, class: "gx-halo" }, g);
    const circ = el("circle", { r }, g);
    circ.style.fill = c; circ.style.stroke = darker(c);
    const lines = wrapCaption(n.caption, r);
    lines.forEach((l, i) => {
      const t = el("text", { y: (i - (lines.length - 1) / 2) * 11 + 3.5, "text-anchor": "middle" }, g);
      t.textContent = l;
    });
    el("title", {}, g).textContent = `${n.label}: ${n.caption}`;
    g.addEventListener("pointerdown", (ev) => startDrag(ev, id));
    g.addEventListener("click", (ev) => { ev.stopPropagation(); select("node", id); });
    g.addEventListener("dblclick", (ev) => { ev.stopPropagation(); expand(id); });
    g.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") select("node", id);
      if (ev.key === " ") { ev.preventDefault(); expand(id); }
    });
    nodeEls.set(id, g);
  }

  function buildRel(rid) {
    const r = relById.get(rid);
    const g = el("g", { class: "gx-rel" + (r.inferred ? " inferred" : "") }, gRels);
    const hit = el("line", { class: "gx-hit" }, g);
    const line = el("line", { class: "gx-line", "marker-end": "url(#gx-arrow)" }, g);
    const label = el("text", { class: "gx-rlabel", "text-anchor": "middle", dy: -4 }, g);
    label.textContent = r.type;
    g.addEventListener("click", (ev) => { ev.stopPropagation(); select("rel", rid); });
    relEls.set(rid, { g, hit, line, label });
  }

  function draw() {
    shownNodes.forEach((id) => {
      const p = pos.get(id);
      nodeEls.get(id).setAttribute("transform", `translate(${p.x},${p.y})`);
    });
    shownRels.forEach((rid) => {
      const r = relById.get(rid), a = pos.get(r.from), b = pos.get(r.to);
      const { hit, line, label } = relEls.get(rid);
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
      const ra = RADIUS[byId.get(r.from).label] + 1, rb = RADIUS[byId.get(r.to).label] + 3;
      const x1 = a.x + (dx / d) * ra, y1 = a.y + (dy / d) * ra;
      const x2 = b.x - (dx / d) * rb, y2 = b.y - (dy / d) * rb;
      for (const ln of [hit, line]) {
        ln.setAttribute("x1", x1); ln.setAttribute("y1", y1);
        ln.setAttribute("x2", x2); ln.setAttribute("y2", y2);
      }
      let ang = (Math.atan2(dy, dx) * 180) / Math.PI;
      if (ang > 90 || ang < -90) ang += 180;
      const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
      label.setAttribute("transform", `translate(${mx},${my}) rotate(${ang})`);
      label.style.display = d - ra - rb > r.type.length * 5.4 + 8 ? "" : "none";
    });
  }

  function render(nodes, rels) {
    // node yang tetap tampil mempertahankan posisinya, seperti Neo4j Browser
    shownNodes = new Set(nodes);
    shownRels = new Set([...rels].filter((rid) => {
      const r = relById.get(rid); return shownNodes.has(r.from) && shownNodes.has(r.to);
    }));
    shownNodes.forEach(place);
    [...nodeEls.keys()].forEach((id) => { if (!shownNodes.has(id)) { nodeEls.get(id).remove(); nodeEls.delete(id); } });
    [...relEls.keys()].forEach((id) => { if (!shownRels.has(id)) { relEls.get(id).g.remove(); relEls.delete(id); } });
    shownRels.forEach((rid) => relEls.has(rid) || buildRel(rid));
    shownNodes.forEach((id) => nodeEls.has(id) || buildNode(id));
    if (selected && !(selected.kind === "node" ? shownNodes : shownRels).has(selected.id)) selected = null;
    refreshSelection();
    status();
    heat(1);
  }

  // ------------------------------------------------------- interaksi
  function toWorld(ev) {
    const b = svg.getBoundingClientRect();
    return { x: (ev.clientX - b.left - tf.x) / tf.k, y: (ev.clientY - b.top - tf.y) / tf.k };
  }
  function startDrag(ev, id) {
    ev.stopPropagation();
    const p = pos.get(id), start = toWorld(ev), ox = p.x, oy = p.y;
    let moved = false;
    const move = (e) => {
      const w = toWorld(e);
      if (Math.abs(w.x - start.x) + Math.abs(w.y - start.y) > 2) moved = true;
      p.x = ox + w.x - start.x; p.y = oy + w.y - start.y; p.fixed = true;
      heat(0.3); draw();
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (!moved) p.fixed = false;
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }
  svg.addEventListener("pointerdown", (ev) => {
    const sx = ev.clientX, sy = ev.clientY, ox = tf.x, oy = tf.y;
    svg.classList.add("panning");
    const move = (e) => { tf.x = ox + e.clientX - sx; tf.y = oy + e.clientY - sy; applyTf(); };
    const up = () => {
      svg.classList.remove("panning");
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  });
  svg.addEventListener("click", () => select(null));
  svg.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const b = svg.getBoundingClientRect();
    zoomAt(ev.deltaY < 0 ? 1.12 : 0.89, ev.clientX - b.left, ev.clientY - b.top);
  }, { passive: false });
  function zoomAt(f, cx, cy) {
    const k = Math.min(3, Math.max(0.2, tf.k * f));
    tf.x = cx - ((cx - tf.x) * k) / tf.k; tf.y = cy - ((cy - tf.y) * k) / tf.k; tf.k = k;
    applyTf();
  }
  function fit() {
    if (!shownNodes.size) return;
    const b = svg.getBoundingClientRect();
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    shownNodes.forEach((id) => {
      const p = pos.get(id), r = RADIUS[byId.get(id).label];
      x0 = Math.min(x0, p.x - r); y0 = Math.min(y0, p.y - r);
      x1 = Math.max(x1, p.x + r); y1 = Math.max(y1, p.y + r);
    });
    const k = Math.min(1.2, (b.width - 40) / (x1 - x0 || 1), (b.height - 40) / (y1 - y0 || 1));
    tf = { k, x: b.width / 2 - ((x0 + x1) / 2) * k, y: b.height / 2 - ((y0 + y1) / 2) * k };
    applyTf();
  }
  document.querySelectorAll("[data-zoom]").forEach((btn) => btn.addEventListener("click", () => {
    const b = svg.getBoundingClientRect(); zoomAt(Number(btn.dataset.zoom), b.width / 2, b.height / 2);
  }));
  document.querySelector("[data-fit]").addEventListener("click", fit);

  function expand(id) {
    const nodes = new Set(shownNodes);
    [...(OUT.get(id) || []).map((r) => r.to), ...(IN.get(id) || []).map((r) => r.from)].forEach((x) => nodes.add(x));
    const rels = DATA.relationships.filter((r) => nodes.has(r.from) && nodes.has(r.to)).map((r) => r.id);
    render(nodes, rels);
  }

  function select(kind, id) {
    selected = kind ? { kind, id } : null;
    refreshSelection();
  }
  function refreshSelection() {
    const nb = new Set();
    if (selected && selected.kind === "node") {
      shownRels.forEach((rid) => {
        const r = relById.get(rid);
        if (r.from === selected.id || r.to === selected.id) nb.add(rid);
      });
    }
    nodeEls.forEach((g, id) => g.classList.toggle("sel", !!selected && selected.kind === "node" && selected.id === id));
    relEls.forEach(({ g, line }, rid) => {
      const on = nb.has(rid) || (selected && selected.kind === "rel" && selected.id === rid);
      g.classList.toggle("hl", !!on);
      line.setAttribute("marker-end", on ? "url(#gx-arrow-hl)" : "url(#gx-arrow)");
    });
    panel();
  }

  // ---------------------------------------------------------------- panel
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pill = (label, color, count, data) =>
    `<button type="button" class="gx-pill" ${data} style="--c:${color}">${esc(label)}${count != null ? ` (${count})` : ""}</button>`;
  const rpill = (type, count) =>
    `<button type="button" class="gx-pill rel" data-rel="${esc(type)}">${esc(type)}${count != null ? ` (${count})` : ""}</button>`;

  function panel() {
    const P = $("gx-panel");
    if (selected && selected.kind === "node") {
      const n = byId.get(selected.id);
      const props = { "<id>": n.id, ...n.properties };
      P.innerHTML = `<h3>Properti node</h3>
        <div>${pill(n.label, colorOf(n), null, `data-label="${esc(n.label)}"`)}</div>
        <table class="gx-props">${Object.entries(props).map(([k, v]) =>
          `<tr><th>${esc(k)}</th><td>${esc(typeof v === "boolean" ? (v ? "true" : "false") : v)}</td></tr>`).join("")}</table>
        <div class="gx-actions">
          <button type="button" data-act="expand">Buka tetangga</button>
          <button type="button" data-act="focus">Query node ini</button>
        </div>`;
      P.querySelector('[data-act="expand"]').onclick = () => expand(n.id);
      P.querySelector('[data-act="focus"]').onclick = () => {
        const key = n.properties.id || n.id;
        go(`MATCH (n:${n.label} {id: '${key}'})-[r]-(m) RETURN n, r, m`);
      };
    } else if (selected && selected.kind === "rel") {
      const r = relById.get(selected.id);
      const props = { "<type>": r.type, dari: byId.get(r.from).caption, ke: byId.get(r.to).caption,
                      ...(r.inferred ? { inferred: true } : {}), ...r.properties };
      P.innerHTML = `<h3>Properti relasi</h3><div>${rpill(r.type)}</div>
        <table class="gx-props">${Object.entries(props).map(([k, v]) =>
          `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join("")}</table>
        ${r.inferred ? '<p class="small muted">Relasi ini tidak tersimpan, tetapi disimpulkan oleh mesin inferensi.</p>' : ""}`;
    } else {
      const lc = {}, rc = {};
      shownNodes.forEach((id) => { const l = byId.get(id).label; lc[l] = (lc[l] || 0) + 1; });
      shownRels.forEach((id) => { const t = relById.get(id).type; rc[t] = (rc[t] || 0) + 1; });
      P.innerHTML = `<h3>Overview</h3>
        <div class="gx-sub">Label node</div>
        <div class="gx-pills">${pill("*", "#A5ABB6", shownNodes.size, 'data-label="*"')}${Object.entries(lc).map(([l, c]) =>
          pill(l, LABEL_COLOR[l], c, `data-label="${esc(l)}"`)).join("")}</div>
        <div class="gx-sub">Tipe relasi</div>
        <div class="gx-pills">${Object.entries(rc).sort((a, b) => b[1] - a[1]).map(([t, c]) => rpill(t, c)).join("")}</div>
        <div class="gx-sub">Warna status (Skema &amp; Kriteria)</div>
        <div class="gx-legend">
          <span><i style="background:${STATUS_COLOR.PASS}"></i>Terpenuhi / memenuhi</span>
          <span><i style="background:${STATUS_COLOR.FAIL}"></i>Tidak terpenuhi</span>
          <span><i style="background:${STATUS_COLOR.UNKNOWN}"></i>Belum diketahui / belum pasti</span>
          <span><i style="background:${STATUS_COLOR.NOT_APPLICABLE}"></i>Tidak berlaku</span>
          <span><i class="dash"></i>Relasi hasil inferensi</span>
        </div>`;
    }
    P.querySelectorAll("[data-label]").forEach((b) => (b.onclick = () => {
      const l = b.dataset.label;
      go(l === "*" ? "MATCH (n) RETURN n" : `MATCH (n:${l}) RETURN n`);
    }));
    P.querySelectorAll("[data-rel]").forEach((b) => (b.onclick = () =>
      go(`MATCH (a)-[r:${b.dataset.rel}]->(b) RETURN a, r, b`)));
  }

  function status() {
    $("gx-status").textContent = `Menampilkan ${shownNodes.size} node, ${shownRels.size} relasi.`;
  }

  // -------------------------------------------------------------- query UI
  const FAVS = [
    ["Kelayakan saya", "MATCH (m:Mahasiswa)-[r:MEMENUHI|BELUM_PASTI|TIDAK_MEMENUHI]->(s:Skema)<-[h:PUNYA_SKEMA]-(p:Program) RETURN m, r, s, p"],
    ["Data kosong yang menahan hasil", "MATCH (m:Mahasiswa)-[r:BELUM_MENGISI]->(a:Atribut)<-[:MEMERIKSA|BERLAKU_JIKA]-(k:Kriteria {status: 'UNKNOWN', wajib: true})<-[:PUNYA_KRITERIA]-(s:Skema) RETURN m, a, k, s"],
    ["Penyebab tidak memenuhi", "MATCH (m:Mahasiswa)-[:PUNYA_NILAI]->(a:Atribut)<-[:MEMERIKSA]-(k:Kriteria {status: 'FAIL'})<-[:PUNYA_KRITERIA]-(s:Skema) RETURN m, a, k, s"],
    ["Yang bergantung pada IPK", "MATCH (a:Atribut {id: 'ipk'})<-[:MEMERIKSA]-(k:Kriteria)<-[:PUNYA_KRITERIA]-(s:Skema) RETURN a, k, s"],
    ["Fakta turunan (forward chaining)", "MATCH (x)-[r:MENURUNKAN]->(a:Atribut) RETURN x, r, a"],
    ["Seluruh graph", "MATCH (n) RETURN n"],
  ];
  const favs = $("gx-favs");
  FAVS.forEach(([name, q]) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "chip"; b.textContent = name; b.title = q;
    b.onclick = () => go(q);
    favs.appendChild(b);
  });

  const KW = /\b(MATCH|RETURN|LIMIT)\b/g;
  function highlight(q) {
    return esc(q)
      .replace(KW, '<b class="kw">$1</b>')
      .replace(/(:)([A-Za-z_]\w*)/g, '$1<span class="lb">$2</span>')
      .replace(/(&#39;[^&]*&#39;)/g, '<span class="str">$1</span>');
  }

  const ta = $("gx-query");
  const grow = () => requestAnimationFrame(() => {
    ta.style.height = "auto";
    ta.style.height = Math.min(ta.scrollHeight, 200) + "px";
  });
  ta.addEventListener("input", grow);
  window.addEventListener("resize", grow);
  ta.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey || !ev.shiftKey)) { ev.preventDefault(); go(ta.value); }
  });
  $("gx-form").addEventListener("submit", (ev) => { ev.preventDefault(); go(ta.value); });

  function go(q) {
    ta.value = q; grow();
    $("gx-shown").innerHTML = highlight(q);
    favs.querySelectorAll(".chip").forEach((b) => b.classList.toggle("active", b.title === q));
    const err = $("gx-error");
    try {
      const res = run(q);
      err.hidden = true;
      if (!res.nodes.size) {
        err.hidden = false; err.className = "gx-error empty";
        err.textContent = "(tidak ada hasil) Pola tidak cocok dengan data untuk profil ini.";
      }
      const first = !shownNodes.size;
      render(res.nodes, res.rels);
      if (first || res.nodes.size) { pendingFit = true; setTimeout(fit, 250); }
      try { history.replaceState(null, "", "?q=" + encodeURIComponent(q)); } catch (e) { /* abaikan */ }
    } catch (e) {
      err.hidden = false; err.className = "gx-error";
      err.textContent = "Error: " + e.message;
    }
  }

  applyTf();
  go(INITIAL || FAVS[0][1]);
})();

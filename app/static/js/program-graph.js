(() => {
  let wired = false;
  let current = null;
  let loading = false;
  let sigma = null;
  const $ = id => document.getElementById(id);
  const refOf = node => node.ref || `${node.kind}:${node.canonical_key}`;

  function short(text, n = 34) {
    text = String(text || '');
    return text.length > n ? `${text.slice(0, n - 1)}…` : text;
  }

  function status(message) {
    const el = $('hunt-graph-status');
    if (el) el.textContent = message;
  }

  // ── Edge styling: pure functions, exported as window.HuntGraphUI so they can be unit-tested in node ──
  // Visual contract (hunt graph v5): dashed amber = inferred (an unproven join), solid = observed,
  // green solid = human-asserted, faint dotted = structural/provenance (navigation only),
  // grey solid = rejected_by_human (hidden unless the review filter asks for it), grey dashed = retired.
  const THEME = {bg: '#0b0e16',
    palette: ['#e23636', '#f4b400', '#3aa0ff', '#2ecc71', '#b86bff', '#ff7ab8', '#20c9c9', '#ff8a3d', '#9aa5b1', '#8bc34a'],
    observed: 'rgba(170,190,230,.85)', inferred: '#f4b400', human: '#2ecc71', structural: 'rgba(170,180,200,.30)',
    invalid: '#7b8497', faint: 'rgba(120,130,150,.12)', labelColor: '#e6eaf2', dim: '#6b7589'};
  const INFERRED_DASH = [7, 5], STRUCTURAL_DASH = [2, 5], INVALID_DASH = [3, 4];
  const OVERLAY_CAP = 2000;  // above this many dashed edges the overlay is skipped (solid fallback): O(edges) per frame

  /**
   * How one edge is drawn: `{kind, hidden, dash, color, width}`.
   *
   * Why: a typed graph is only readable if "guessed" and "seen" look different, so the derivation
   * decides the stroke. `edge` is a server edge dict (`derivation`, `confidence`, `invalid_at`,
   * `details.review_status`; legacy rows may lack the typed fields and fall back to `assertion`/`relation`).
   * `opts.families` maps predicate -> family (from the ontology endpoint; without it only
   * assertion==='structural' counts as navigation-only), `opts.typedOnly` hides navigation edges and
   * `opts.showRejected` keeps rejected edges visible (grey) instead of hidden.
   * Edge cases: a null confidence is treated as 0.5 (inferred) / 0.8 (observed) for the width only; a
   * human-confirmed inferred edge turns solid amber ("confirmed") because the dash means "unproven".
   */
  function edgeStyle(edge, opts = {}) {
    const review = edge.details?.review_status || '';
    const derivation = edge.derivation || edge.assertion || 'observed';
    const family = (opts.families || {})[edge.predicate || edge.relation] || '';
    const weak = derivation === 'structural' || family === 'structural' || family === 'provenance';
    const conf = typeof edge.confidence === 'number' ? edge.confidence : null;
    if (review === 'rejected_by_human') return {kind: 'rejected', hidden: !opts.showRejected, dash: null, color: THEME.invalid, width: 1};
    if (opts.typedOnly && weak) return {kind: 'structural', hidden: true, dash: STRUCTURAL_DASH, color: THEME.structural, width: 0.8};
    if (edge.invalid_at || edge.expired_at) return {kind: 'invalidated', hidden: false, dash: INVALID_DASH, color: THEME.invalid, width: 1};
    if (weak) return {kind: 'structural', hidden: false, dash: STRUCTURAL_DASH, color: THEME.structural, width: 0.8};
    if (derivation === 'human') return {kind: 'human', hidden: false, dash: null, color: THEME.human, width: 1.6};
    if (derivation === 'inferred') {
      const width = 1.2 + 2 * (conf ?? 0.5);
      if (review === 'confirmed_by_human') return {kind: 'confirmed', hidden: false, dash: null, color: THEME.inferred, width};
      return {kind: 'inferred', hidden: false, dash: INFERRED_DASH, color: THEME.inferred, width};
    }
    return {kind: 'observed', hidden: false, dash: null, color: THEME.observed, width: 1.4 + (conf ?? 0.8)};
  }

  /**
   * Sigma (WebGL) attributes for a styled edge. WebGL cannot dash, so a dashed edge is hidden there
   * and painted on the 2D overlay when `overlayOn`; when the overlay is off (too many dashed edges)
   * it is drawn as a plain solid line in the same colour instead. Returns `{hidden, color, size, overlay}`.
   */
  function webglAttrs(style, overlayOn) {
    const overlay = Boolean(style.dash) && overlayOn && !style.hidden;
    return {hidden: style.hidden || overlay, color: style.color, size: style.width, overlay};
  }

  /** Distance in px from point (px,py) to the segment a-b; a zero-length segment degrades to point distance. */
  function distToSegment(px, py, ax, ay, bx, by) {
    const dx = bx - ax, dy = by - ay, len2 = dx * dx + dy * dy;
    const t = len2 ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len2)) : 0;
    return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
  }

  /** Small DOM helper for the new panels: element with optional textContent (never innerHTML) and class. */
  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  let families = null;  // predicate -> family, loaded once from the ontology endpoint
  let predicateSpecs = {};  // predicate -> {required, props}, from the same ontology response (correction form hints)
  let view = null;      // the live sigma scene: graph, hover/selection, highlight set, edge records

  /**
   * Load the predicate -> family map once (`?mode=ontology`). Why: the edge dict carries only the
   * predicate, and "structural/provenance" must look different from facts. On failure an empty map is
   * kept, so styling falls back to `assertion === 'structural'` instead of breaking the graph.
   */
  async function ensureFamilies() {
    if (families) return families;
    families = {};
    try {
      const section = $('program-hunt-graph');
      const response = await fetch(`${section.dataset.graphUrl}?mode=ontology`, {headers: {Accept: 'application/json', 'X-BB-Fragment': 'program-graph'}});
      if (response.ok) {
        const predicates = (await response.json()).predicates;
        predicates.forEach(p => { families[p.name] = p.family; predicateSpecs[p.name] = {required: p.required || [], props: p.props || {}}; });
        // The correction form's relation box suggests only predicates a human can attach to ordinary nodes:
        // fact/epistemic/dataflow/chain/topology, not the structural/provenance bookkeeping ones.
        const list = $('hunt-predicate-list');
        if (list) list.replaceChildren(...predicates.filter(p => !['structural', 'provenance'].includes(p.family))
          .map(p => { const option = new Option(p.name); option.label = `${p.family}: ${p.domain.join('|')} -> ${p.range.join('|')}`; return option; }));
      }
    } catch (error) { /* styling falls back, see above */ }
    return families;
  }

  /**
   * Parse the correction form's property box into the `corrected_props` object the server validates.
   * Accepts a JSON object or `key=value, key=value` (values are strings; the server checks names and
   * required props, so a typo is reported there with the allowed names). Returns `undefined` when empty
   * and throws an Error with a readable message on malformed input, so the caller can show it inline.
   */
  function parseProps(text) {
    const raw = (text || '').trim();
    if (!raw) return undefined;
    if (raw.startsWith('{')) {  // `{...}` parses to an object or throws, so no further shape check is needed
      let parsed;
      try { parsed = JSON.parse(raw); } catch (error) { throw new Error('Relationship properties are not valid JSON.'); }
      return parsed;
    }
    const props = {};
    for (const part of raw.split(/[,;\n]/)) {
      if (!part.trim()) continue;
      const index = part.indexOf('=');
      if (index < 1) throw new Error(`Property “${part.trim()}” needs the form key=value.`);
      props[part.slice(0, index).trim()] = part.slice(index + 1).trim();
    }
    return props;
  }

  /**
   * The toolbar filters as server query params. `include_invalid` (history) always goes along: retired
   * edges are only returned when asked for. derivation / min_confidence / typed_only are sent only when
   * the load starts from a node (`narrow`): from the program overview the walk starts at the root, whose
   * links are all navigation, so a server-side typed filter would return an empty graph; there `render`
   * applies the same filters to the loaded neighbourhood instead.
   */
  function filterParams(params, narrow) {
    if ($('hunt-graph-history')?.checked) params.set('include_invalid', '1');
    if (!narrow) return params;
    const derivation = $('hunt-graph-derivation')?.value, minConf = Number($('hunt-graph-minconf')?.value);
    if (derivation) params.set('derivation', derivation);
    if (minConf > 0) params.set('min_confidence', String(minConf));
    if ($('hunt-graph-typed')?.checked) params.set('typed_only', '1');
    return params;
  }

  /**
   * Viewport geometry of one edge: `{a, b, from, to, ux, uy}` (node centres, the stroke end points pulled
   * back to the node borders so strokes and arrowheads do not cover the discs, and the unit direction).
   * Overlay edges that connect the same two nodes (a "requires" one way and a "satisfies" the other, say)
   * would be drawn on top of each other, so each gets its own lane: a perpendicular offset of 6px steps
   * (`view.lanes`, 0 for a lone edge). Paint and click hit-testing both use this, so they always agree.
   */
  function edgeGeometry(key) {
    const {sigma: s, graph} = view;
    const point = ref => { const at = graph.getNodeAttributes(ref); return s.graphToViewport({x: at.x, y: at.y}); };
    const radius = ref => s.scaleSize(graph.getNodeAttribute(ref, 'size'));
    const a0 = point(graph.source(key)), b0 = point(graph.target(key));
    const d = Math.hypot(b0.x - a0.x, b0.y - a0.y) || 1, ux = (b0.x - a0.x) / d, uy = (b0.y - a0.y) / d;
    const lane = (view.lanes.get(key) || 0) * (graph.source(key) < graph.target(key) ? 1 : -1);  // reversed edges flip their own normal
    const ox = -uy * lane, oy = ux * lane;
    const a = {x: a0.x + ox, y: a0.y + oy}, b = {x: b0.x + ox, y: b0.y + oy};
    const ra = radius(graph.source(key)), rb = radius(graph.target(key));
    return {a, b, from: {x: a.x + ux * ra, y: a.y + uy * ra}, to: {x: b.x - ux * (rb + 1), y: b.y - uy * (rb + 1)}, ux, uy};
  }

  /**
   * Draw the 2D overlay on top of sigma: dashed/dotted edges (the WebGL layer cannot dash), arrowheads
   * on those edges, and predicate labels for the hovered node's edges, the selected edge and every
   * highlighted chain edge. Runs on every sigma `afterRender`.
   * Why not global labels: at 40k nodes they would be unreadable noise; labels are only drawn for edges
   * the user is looking at. Edge cases: edges whose endpoints sit off-screen are still stroked (canvas
   * clips); a hover dims everything except the hovered node's edges, mirroring the WebGL reducers.
   */
  function paintOverlay(overlay) {
    if (!view || !view.sigma) return;
    const {sigma: s, graph} = view, dpr = window.devicePixelRatio || 1, {width, height} = s.getDimensions();
    if (overlay.width !== Math.round(width * dpr) || overlay.height !== Math.round(height * dpr)) {
      overlay.width = Math.round(width * dpr); overlay.height = Math.round(height * dpr);
    }
    const ctx = overlay.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, width, height);
    const alpha = key => view.hover && !graph.hasExtremity(key, view.hover) ? 0 : view.hl && !view.hl.edges.has(key) ? 0.15 : 1;
    const segment = edgeGeometry;
    const arrow = (g, color) => {
      ctx.setLineDash([]); ctx.fillStyle = color; ctx.beginPath();
      ctx.moveTo(g.to.x, g.to.y);
      ctx.lineTo(g.to.x - g.ux * 9 - g.uy * 4, g.to.y - g.uy * 9 + g.ux * 4);
      ctx.lineTo(g.to.x - g.ux * 9 + g.uy * 4, g.to.y - g.uy * 9 - g.ux * 4);
      ctx.closePath(); ctx.fill();
    };
    view.overlayKeys.forEach(key => {
      const {style} = view.edges.get(key), fade = alpha(key);
      if (!fade) return;
      const g = segment(key);
      ctx.globalAlpha = fade; ctx.setLineDash(style.dash); ctx.strokeStyle = style.color; ctx.lineWidth = style.width;
      ctx.beginPath(); ctx.moveTo(g.from.x, g.from.y); ctx.lineTo(g.to.x, g.to.y); ctx.stroke();
      arrow(g, style.color);
    });
    const labelled = new Set();
    if (view.selected) labelled.add(view.selected);
    if (view.hl) view.hl.edges.forEach(key => view.edges.has(key) && labelled.add(key));
    if (view.hover) graph.forEachEdge(view.hover, key => { if (labelled.size < 80 && view.edges.has(key)) labelled.add(key); });
    ctx.globalAlpha = 1; ctx.setLineDash([]); ctx.font = '12px system-ui, sans-serif'; ctx.textBaseline = 'middle'; ctx.textAlign = 'center';
    labelled.forEach(key => {
      const {edge, style} = view.edges.get(key), g = segment(key), text = edge.predicate || edge.relation;
      if (!view.overlayKeys.has(key)) arrow(g, style.color);  // WebGL edges have no arrowheads either
      // The label sits 13px above the line's midpoint so node labels (drawn on the line) stay readable.
      const x = (g.a.x + g.b.x) / 2, y = (g.a.y + g.b.y) / 2 - 13, w = ctx.measureText(text).width + 10;
      ctx.fillStyle = 'rgba(11,14,22,.88)'; ctx.fillRect(x - w / 2, y - 9, w, 18);
      ctx.strokeStyle = style.color; ctx.lineWidth = key === view.selected ? 1.5 : 0.8; ctx.strokeRect(x - w / 2, y - 9, w, 18);
      ctx.fillStyle = style.kind === 'inferred' || style.kind === 'confirmed' ? THEME.inferred : THEME.labelColor; ctx.fillText(text, x, y);
    });
  }

  /**
   * Which edge (key) is under viewport point (x, y), or null. Dashed overlay edges are hidden in WebGL,
   * so sigma's own picking cannot see them; a stage click is therefore tested against every drawn edge
   * by distance (<= 6 px to the segment, using the same lane offsets as the painter). Cost O(edges) per
   * click, bounded by the graph size limit (<= a few hundred edges per neighbourhood).
   */
  function hitEdge(x, y) {
    if (!view) return null;
    let best = null, bestDist = 6;
    view.edges.forEach((_record, key) => {
      const g = edgeGeometry(key), dist = distToSegment(x, y, g.from.x, g.from.y, g.to.x, g.to.y);
      if (dist < bestDist) { best = key; bestDist = dist; }
    });
    return best;
  }

  /** Select an edge in the live scene (labels it on the overlay) and open the edge inspector. */
  function selectEdgeKey(key) {
    if (!view || !view.edges.has(key)) return;
    view.selected = key; view.sigma.refresh();
    showEdge(view.edges.get(key).edge);
  }

  /**
   * Draw `data` (a graph neighbourhood, or a chain view with `data.highlight`) and refresh the filter
   * selects, the learning-form node pickers, the legends and the status line.
   *
   * `data.highlight = {edges:[ids], nodes:[refs], sequence:[refs]}` marks an attack chain: the sequence
   * is laid out left to right, those edges are labelled, everything else is dimmed.
   * The derivation and min-confidence filters are also applied here (see `filterParams`), except in a chain view.
   * Edge cases: edges hidden by style (rejected, typed-only) are not added at all; with more than
   * OVERLAY_CAP dashed edges they fall back to solid lines (reported in the status line and in
   * `data-overlay` on the canvas); without WebGL the canvas shows a notice and nothing else breaks.
   */
  function render(data) {
    current = data;
    const kind = $('hunt-graph-kind')?.value;
    const allNodes = data.nodes || [];
    const nodes = kind && data.kind_filter !== kind ? allNodes.filter(node => node.kind === kind || refOf(node) === data.start) : allNodes;
    const visible = new Set(nodes.map(refOf));
    const review = $('hunt-graph-review')?.value;
    // A chain view always shows its whole path (leak, requirement, outcome), whatever the derivation / confidence filters say.
    const derivation = data.highlight ? '' : $('hunt-graph-derivation')?.value, minConf = data.highlight ? 0 : Number($('hunt-graph-minconf')?.value) || 0;
    const edges = (data.edges || []).filter(edge => visible.has(edge.source_ref) && visible.has(edge.target_ref) &&
      (!review || (edge.details?.review_status || 'unreviewed') === review) &&
      (!derivation || (edge.derivation || edge.assertion) === derivation) &&
      (!minConf || (typeof edge.confidence === 'number' && edge.confidence >= minConf)));
    const nodeByRef = new Map(nodes.map(node => [refOf(node), node]));
    const canvas = $('hunt-graph-canvas');
    if (sigma) { sigma.kill(); sigma = null; }
    view = null;
    canvas.replaceChildren();
    delete canvas.dataset.overlay;
    const Graph = window.graphology?.Graph || window.graphology, Sigma = window.Sigma?.default || window.Sigma;
    let note = '', drawn = edges.length;  // `drawn` = links actually painted (style-hidden ones such as typed-only structural edges are not)
    if (Graph && Sigma) {
      const theme = THEME;
      canvas.style.background = theme.bg;
      const kindList = [...new Set(nodes.map(node => node.kind))].sort();
      const kindColor = kind => theme.palette[kindList.indexOf(kind) % theme.palette.length];
      const hl = data.highlight ? {edges: new Set(data.highlight.edges), nodes: new Set(data.highlight.nodes), sequence: data.highlight.sequence} : null;
      const fixed = new Map();  // chain view: explicit coordinates instead of a force layout
      if (hl) {
        const seq = hl.sequence, side = [...hl.nodes].filter(ref => !seq.includes(ref) && visible.has(ref)), rest = nodes.map(refOf).filter(ref => !hl.nodes.has(ref));
        seq.forEach((ref, i) => fixed.set(ref, {x: i * 10, y: 0}));
        side.forEach((ref, i) => fixed.set(ref, {x: 5 + (i % Math.max(1, seq.length - 1)) * 10, y: -3 - Math.floor(i / Math.max(1, seq.length - 1)) * 2}));
        const cols = Math.max(6, seq.length * 2);
        rest.forEach((ref, i) => fixed.set(ref, {x: (i % cols) * (10 * Math.max(1, seq.length - 1) / cols), y: 4 + Math.floor(i / cols) * 1.5}));
      }
      const graph = new Graph({multi: true});
      nodes.forEach(node => {
        const ref = refOf(node), angle = (kindList.indexOf(node.kind) / kindList.length) * 2 * Math.PI, r = 40 + Math.random() * 60;
        const at = fixed.get(ref) || {x: Math.cos(angle) * r + Math.random() * 20, y: Math.sin(angle) * r + Math.random() * 20};
        graph.addNode(ref, {x: at.x, y: at.y,
          label: short(node.label, 38), size: 3, color: kindColor(node.kind), labelColor: theme.labelColor, kind: node.kind});
      });
      const opts = {families: families || {}, typedOnly: Boolean($('hunt-graph-typed')?.checked), showRejected: review === 'rejected_by_human'};
      const styled = [];
      edges.forEach(edge => {
        if (!graph.hasNode(edge.source_ref) || !graph.hasNode(edge.target_ref)) return;
        const style = edgeStyle(edge, opts);
        if (!style.hidden) styled.push([edge, style]);
      });
      const dashed = styled.filter(([, style]) => style.dash).length, overlayOn = dashed <= OVERLAY_CAP;
      canvas.dataset.overlay = overlayOn ? 'dashed' : 'solid-fallback'; canvas.dataset.dashedEdges = String(dashed);
      if (!overlayOn) note = ` ${dashed} dashed links exceed ${OVERLAY_CAP}; drawn as solid lines.`;
      const records = new Map(), overlayKeys = new Set();
      styled.forEach(([edge, style]) => {
        const key = edge.id || `${edge.source_ref}|${edge.relation}|${edge.target_ref}`;
        if (graph.hasEdge(key)) return;
        const attrs = webglAttrs(style, overlayOn);
        graph.addEdgeWithKey(key, edge.source_ref, edge.target_ref, {hidden: attrs.hidden, color: attrs.color, size: attrs.size});
        records.set(key, {edge, style});
        if (attrs.overlay) overlayKeys.add(key);
      });
      graph.forEachNode(id => graph.setNodeAttribute(id, 'size', Math.min(18, 3 + Math.sqrt(graph.degree(id)) * 1.6)));
      const layouts = window.graphologyLayouts;
      if (!hl && layouts && graph.order > 1) {
        const settings = {...layouts.forceatlas2.inferSettings(graph), barnesHutOptimize: graph.order > 300, gravity: 1.2, scalingRatio: 12, slowDown: 4};
        layouts.forceatlas2.assign(graph, {iterations: graph.order > 3000 ? 60 : 200, settings});
        layouts.noverlap.assign(graph, {maxIterations: 50, settings: {ratio: 1.2, margin: 2}});
      }
      const pairs = new Map();  // unordered node pair -> overlay edge keys, to give parallel edges separate lanes
      overlayKeys.forEach(key => {
        const pair = [graph.source(key), graph.target(key)].sort().join('\u0000');
        pairs.set(pair, [...(pairs.get(pair) || []), key]);
      });
      const lanes = new Map();
      pairs.forEach(keys => keys.forEach((key, i) => lanes.set(key, (i - (keys.length - 1) / 2) * 6)));
      drawn = records.size;
      view = {graph, hover: null, selected: null, hl, edges: records, overlayKeys, lanes, sigma: null};
      sigma = new Sigma(graph, canvas, {
        renderEdgeLabels: false, enableEdgeEvents: graph.size <= 5000,
        styles: {nodes: {size: {attribute: 'size'}, color: {attribute: 'color'}, label: {attribute: 'label'}, labelColor: theme.labelColor}}, labelRenderedSizeThreshold: graph.order <= 200 ? 0 : 12, labelDensity: graph.order <= 200 ? 1 : 0.3,
        nodeReducer: (id, a) => view.hover
          ? (id === view.hover || graph.areNeighbors(id, view.hover) ? {...a, forceLabel: true} : {...a, color: theme.dim, label: ''})
          : hl ? (hl.nodes.has(id) ? {...a, forceLabel: true, zIndex: 1} : {...a, color: theme.dim, label: ''}) : a,
        edgeReducer: (id, a) => view.hover
          ? (graph.hasExtremity(id, view.hover) ? a : {...a, hidden: true})
          : hl && !hl.edges.has(id) ? {...a, color: theme.faint} : a});
      view.sigma = sigma;
      // This sigma build treats node/edge sizes as graph units that grow with the zoom, so on a small
      // graph (a chain, a neighbourhood) discs and lines became huge. Re-express them as pixels.
      const pxPerUnit = sigma.scaleSize(1) || 1;
      graph.forEachNode(id => graph.setNodeAttribute(id, 'size', graph.getNodeAttribute(id, 'size') / pxPerUnit));
      graph.forEachEdge((key, attrs) => graph.setEdgeAttribute(key, 'size', attrs.size / pxPerUnit));
      sigma.refresh();
      const overlay = document.createElement('canvas');
      overlay.className = 'hunt-graph-overlay'; overlay.setAttribute('aria-hidden', 'true');
      canvas.append(overlay);
      sigma.on('afterRender', () => paintOverlay(overlay));
      paintOverlay(overlay);  // sigma's first frame may already have run before the listener existed
      sigma.on('enterNode', ({node}) => { view.hover = node; sigma.refresh(); });
      sigma.on('leaveNode', () => { view.hover = null; sigma.refresh(); });
      sigma.on('clickNode', ({node}) => inspect(nodeByRef.get(node)));
      sigma.on('clickEdge', ({edge}) => selectEdgeKey(edge));
      sigma.on('clickStage', ({event}) => { const key = event ? hitEdge(event.x, event.y) : null; if (key) selectEdgeKey(key); });
      let legend = $('hunt-graph-legend');
      if (!legend) { legend = document.createElement('div'); legend.id = 'hunt-graph-legend'; legend.className = 'hunt-graph-legend'; canvas.before(legend); }
      const familyCount = new Map();
      records.forEach(({edge}) => { const f = (families || {})[edge.predicate || edge.relation]; if (f) familyCount.set(f, (familyCount.get(f) || 0) + 1); });
      legend.replaceChildren(...kindList.map(kind => { const chip = document.createElement('span');
        chip.innerHTML = '<i></i>'; chip.firstChild.style.background = kindColor(kind); chip.append(`${kind}`); return chip; }),
        ...[...familyCount].sort().map(([family, count]) => el('span', `${family} links ${count}`, 'hunt-chip')));
    } else {
      canvas.textContent = 'Graph renderer unavailable (WebGL required).';
    }
    const summary = data.summary || {};
    const kinds = Object.keys(summary.kinds || Object.fromEntries([...new Set(nodes.map(node => node.kind))].map(kind => [kind, 0]))).sort(), select = $('hunt-graph-kind'), old = select.value;
    select.replaceChildren(new Option('All types', ''), ...kinds.map(kind => new Option(kind, kind)));
    select.value = kinds.includes(old) ? old : '';
    ['hunt-learning-source', 'hunt-learning-target'].forEach(id => {
      const control = $(id), selected = control.value;
      control.replaceChildren(new Option('Select a node', ''), ...nodes.map(node => {
        const ref = refOf(node);
        return new Option(`${node.kind}: ${node.label}`, ref);
      }));
      control.value = visible.has(selected) ? selected : '';
    });
    status(data.ambiguous
      ? `${data.match_count} nodes match “${data.requested_ref}”. Refine the search to pick one candidate; no relationship has been selected.`
      : data.highlight
        ? `Attack chain ${data.chain_id || ''}: ${data.highlight.sequence.length} steps highlighted among ${nodes.length} nodes; other nodes are dimmed. Click a link to inspect it.${note}`
        : `${nodes.length} nodes and ${drawn} links shown · ${summary.nodes ?? nodes.length} total nodes, ${summary.edges ?? edges.length} total links · built ${summary.built_at || 'recently'}. Click a node or a link to inspect it.${note}`);
    renderReviewQueue(data);
  }

  /**
   * Preselect one edge in the existing learning form (`relationship:<id>` as the subject, event type
   * relation_review) and focus the rationale box. The verdict itself is still recorded by submitting
   * that form, so reviews keep one code path. `note` is the status text shown next to the form.
   */
  function reviewEdge(edge, note) {
    const form = $('hunt-learning-form');
    $('hunt-learning-subject').value = `relationship:${edge.id}`;
    $('hunt-graph-node-title').textContent = `relationship: ${edge.source_ref} —${edge.relation}→ ${edge.target_ref}`;
    form.elements.event_type.value = 'relation_review';
    form.elements.evidence_ref.value = edge.evidence_ref || '';
    form.elements.rationale.focus();
    $('hunt-learning-status').textContent = note || `Selected ${edge.predicate || edge.relation} link for review.`;
  }

  /**
   * A button that opens a graph ref (`kind:key`) or, for `portal:<kind>:<id>` evidence refs, the node
   * behind it. Refs that are not graph nodes (recon file lines, learning events) become plain text so
   * nothing looks clickable that is not.
   */
  function refControl(ref) {
    ref = String(ref);  // evidence refs come from stored JSON; never assume a string
    const node = ref.startsWith('portal:') ? ref.slice(7) : ref;
    if (!/^[a-z_]+:/.test(node)) return el('span', ref);
    const button = el('button', ref, 'btn btn-secondary'); button.type = 'button';
    button.addEventListener('click', () => load(node));
    return button;
  }

  /**
   * Fill the edge inspector for one edge: the fact sentence, derivation/review chips, confidence and its
   * reason, validity window, extractor/rule, the props table, evidence refs, premises (`because`), a
   * schema-violation banner, and the "Review this hop" button. Every server string goes through
   * textContent. Edge cases: legacy edges without props/fact/confidence show what they have;
   * premises not in the current view are shown as their id (the chain panel lists their facts).
   */
  function showEdge(edge) {
    const panel = $('hunt-graph-edge-details'), body = $('hunt-graph-edge-body'), d = edge.details || {};
    const style = edgeStyle(edge, {families: families || {}, showRejected: true});
    const predicate = edge.predicate || edge.relation;
    $('hunt-graph-edge-title').textContent = edge.fact || `${edge.source_ref} ${predicate} ${edge.target_ref}`;
    body.replaceChildren();
    const chips = el('p');
    chips.append(el('span', edge.derivation || edge.assertion, `hunt-chip hunt-chip-${style.kind}`), ' ', el('span', predicate, 'hunt-chip'));
    if (d.review_status) chips.append(' ', el('span', d.review_status, 'hunt-chip'));
    body.append(chips);
    if (d.schema_violation) {
      const banner = el('p', `Schema violation: ${d.schema_violation}. This link is quarantined and never used in attack chains.`, 'hunt-banner');
      banner.setAttribute('role', 'alert'); body.append(banner);
    }
    const conf = typeof edge.confidence === 'number' ? edge.confidence.toFixed(2) : 'not scored';
    body.append(el('p', `Confidence ${conf} · ${d.confidence_reason || 'no reason recorded'}`));
    body.append(el('p', `Valid from ${edge.valid_at || 'unknown'} · ${edge.invalid_at ? `invalid since ${edge.invalid_at}` : 'still valid'}${edge.expired_at ? ` · retired ${edge.expired_at}` : ''}`));
    const how = [d.extractor && `extractor ${d.extractor}`, d.rule && `rule ${d.rule}`].filter(Boolean).join(' · ');
    if (how) body.append(el('p', how));
    const props = Object.entries(edge.props || {});
    if (props.length) {
      const table = el('table', null, 'hunt-props'), tbody = el('tbody');
      props.forEach(([key, value]) => { const row = el('tr'); row.append(el('th', key), el('td', Array.isArray(value) ? value.join(', ') : value !== null && typeof value === 'object' ? JSON.stringify(value) : String(value))); tbody.append(row); });
      table.append(tbody); body.append(table);
    }
    const refs = [...new Set([...(d.evidence_refs || []), edge.evidence_ref].filter(Boolean))];
    if (refs.length) { const row = el('p', 'Evidence: '); refs.forEach(ref => row.append(refControl(ref), ' ')); body.append(row); }
    if ((d.because || []).length) {
      const known = new Map((current?.edges || []).map(e => [e.id, e]));
      const list = el('ul');
      d.because.forEach(id => {
        const item = el('li'), premise = known.get(id);
        if (premise && view?.edges.has(id)) {
          const button = el('button', `${premise.fact || id} [${premise.derivation || premise.assertion}${typeof premise.confidence === 'number' ? ` ${premise.confidence.toFixed(2)}` : ''}]`, 'btn btn-secondary');
          button.type = 'button'; button.addEventListener('click', () => selectEdgeKey(id)); item.append(button);
        } else item.append(el('span', `premise ${id} (not in this view)`));
        list.append(item);
      });
      body.append(el('p', 'Because:'), list);
    }
    const review = el('button', 'Review this hop', 'btn btn-primary'); review.type = 'button';
    review.addEventListener('click', () => reviewEdge(edge, 'Selected link for review. Replay the cited evidence, then record the verdict below.'));
    body.append(review);
    panel.hidden = false;
  }

  /** Lines of a chain's text fallback: each hop's premises (deduped), the hop, then the outcome step. */
  function chainSteps(chain) {
    const seen = new Set(), steps = [];
    const mark = (derivation, conf) => `[${derivation === 'observed' || derivation === 'human' ? 'obs' : '~inf'} ${Number(conf).toFixed(2)}]`;
    chain.hops.forEach(hop => {
      (hop.premises || []).forEach(p => { if (!seen.has(p.edge_id)) { seen.add(p.edge_id); steps.push(`${p.fact} ${mark(p.derivation, p.confidence)}`); } });
      steps.push(`${hop.fact} ${mark(hop.derivation, hop.confidence)}`);
    });
    if (chain.completes) steps.push(`${chain.completes.fact} ${mark(chain.completes.derivation, chain.completes.confidence)}`);
    return steps;
  }

  /**
   * Fetch `mode=chains` and list the chains as a real <ol> of <button> cards (keyboard reachable),
   * each with outcome, technique, score, hops, a cross-host chip and proven k/n. Chains without an
   * outcome say "no outcome yet" instead of inventing impact. Each card is followed by its steps as
   * plain text (the accessible fallback). The search box is used as `from_ref`; derivation=observed
   * maps to include_inferred=0. Server strings are set with textContent only.
   */
  async function loadChains() {
    const section = $('program-hunt-graph'), panel = $('hunt-graph-chains-panel'), list = $('hunt-graph-chains-list');
    const params = new URLSearchParams({mode: 'chains', limit: '10'});
    const from = $('hunt-graph-search').value.trim();
    if (from) params.set('from_ref', from);
    if ($('hunt-graph-derivation').value === 'observed') params.set('include_inferred', '0');
    panel.hidden = false; $('hunt-graph-chains-summary').textContent = 'Loading attack chains…'; list.replaceChildren();
    try {
      await ensureFamilies();
      const response = await fetch(`${section.dataset.graphUrl}?${params}`, {headers: {Accept: 'application/json', 'X-BB-Fragment': 'program-graph'}, cache: 'no-store'});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `Attack chains unavailable (${response.status})`);
      $('hunt-graph-chains-summary').textContent = data.count
        ? `${data.count} attack chain${data.count === 1 ? '' : 's'}${data.truncated ? ' (more exist; narrow with a start node)' : ''}. Inferred hops are guesses: replay the cited request before reporting.`
        : 'No attack chains yet. Chains need an observed identifier leak followed by an action that requires it.';
      data.chains.forEach(chain => {
        const item = el('li'), card = el('button', null, 'hunt-chain-card'); card.type = 'button'; card.setAttribute('aria-pressed', 'false');
        card.append(el('strong', chain.outcome ? `${chain.outcome.label} · severity ${chain.outcome.severity}` : 'no outcome yet', chain.outcome ? '' : 'hunt-chip'));
        card.append(' ', el('span', chain.technique || 'no technique', 'hunt-chip'), ' ', el('span', `score ${chain.score.toFixed(2)}`, 'hunt-chip'),
          ' ', el('span', `${chain.hops.length} hop${chain.hops.length === 1 ? '' : 's'}`, 'hunt-chip'));
        if (chain.cross_host) card.append(' ', el('span', `cross-host ${chain.hosts.join(' → ')}`, 'hunt-chip hunt-chip-inferred'));
        card.append(' ', el('span', `proven ${chain.proven_hops}/${chain.hops.length}`, 'hunt-chip'));
        card.addEventListener('click', () => {
          list.querySelectorAll('.hunt-chain-card').forEach(c => c.setAttribute('aria-pressed', String(c === card)));
          selectChain(chain);
        });
        const steps = el('ol', null, 'hunt-chain-steps');
        chainSteps(chain).forEach(text => steps.append(el('li', text)));
        item.append(card, steps); list.append(item);
      });
      $('hunt-graph-chains-text').textContent = data.text || '';
    } catch (error) { $('hunt-graph-chains-summary').textContent = error.message; }
  }

  /**
   * Show one attack chain in the graph. The chain endpoint returns only the path, so the chain's start
   * node neighbourhood is fetched too (it contains the premise edges: the leak, the requirement) and
   * the chain's own hops and outcome are merged in, deduped by edge id. The result is drawn with a
   * `highlight` (hop, premise and outcome edges): the endpoints are laid out left to right, those edges
   * are labelled and everything else is dimmed. If the neighbourhood fetch fails the chain alone is drawn.
   */
  async function selectChain(chain) {
    const section = $('program-hunt-graph');
    if (!section || loading || !chain.hops.length) return;
    loading = true; status('Loading attack chain…');
    $('hunt-graph-kind').value = ''; $('hunt-graph-review').value = '';
    const start = chain.hops[0].from;
    let base = {};
    try {
      const params = filterParams(new URLSearchParams({depth: '2', direction: 'both', limit: '300', ref: start}), false);
      const response = await fetch(`${section.dataset.graphUrl}?${params}`, {headers: {Accept: 'application/json', 'X-BB-Fragment': 'program-graph'}, cache: 'no-store'});
      if (response.ok) base = await response.json();
    } catch (error) { /* draw the chain alone */ }
    const nodes = new Map((base.nodes || []).map(n => [refOf(n), n])), edges = new Map((base.edges || []).map(e => [e.id, e]));
    const ensure = (ref, label) => {
      if (nodes.has(ref)) return;
      const [nodeKind, ...rest] = ref.split(':');
      nodes.set(ref, {ref, kind: nodeKind, canonical_key: rest.join(':'), label: label || rest.join(':'), assertion: 'inferred'});
    };
    const synth = (hop, source, target) => ({id: hop.edge_id, source_ref: source, target_ref: target, relation: hop.predicate, predicate: hop.predicate,
      assertion: hop.derivation, derivation: hop.derivation, confidence: hop.confidence, fact: hop.fact, props: hop.props || {},
      details: {review_status: hop.review_status, because: (hop.premises || []).map(p => p.edge_id)}});
    const ids = [], sequence = [chain.hops[0].from];
    chain.hops.forEach(hop => {
      ensure(hop.from); ensure(hop.to); sequence.push(hop.to);
      if (!edges.has(hop.edge_id)) edges.set(hop.edge_id, synth(hop, hop.from, hop.to));
      ids.push(hop.edge_id, ...(hop.premises || []).map(p => p.edge_id));
    });
    if (chain.completes && chain.outcome) {
      const last = chain.hops[chain.hops.length - 1].to;
      ensure(chain.outcome.ref, chain.outcome.label); sequence.push(chain.outcome.ref);
      if (!edges.has(chain.completes.edge_id)) edges.set(chain.completes.edge_id, synth(chain.completes, last, chain.outcome.ref));
      ids.push(chain.completes.edge_id);
    }
    const lit = new Set(ids.filter(id => edges.has(id))), litNodes = new Set(sequence);
    lit.forEach(id => { litNodes.add(edges.get(id).source_ref); litNodes.add(edges.get(id).target_ref); });
    try {
      render({...base, start, nodes: [...nodes.values()], edges: [...edges.values()], chain_id: chain.chain_id,
        highlight: {edges: [...lit], nodes: [...litNodes], sequence}});
    } finally { loading = false; }
  }

  function renderReviewQueue(data) {
    const panel = $('hunt-graph-review-queue');
    panel.hidden = !data.queue;
    if (!data.queue) return;
    const list = $('hunt-graph-queue-list'), summary = $('hunt-graph-queue-summary');
    const unlinked = data.queue === 'unlinked_nodes', contradictory = data.queue === 'contradictory_reviews';
    $('hunt-graph-queue-title').textContent = unlinked ? 'Nodes without evidence relationships' : contradictory ? 'Conflicting review histories' : 'Inferred links awaiting review';
    summary.textContent = unlinked
      ? `Showing ${data.nodes.length} of ${data.total} non-root nodes without non-structural links. Treat these as possible gaps; do not infer a relationship without evidence.`
      : contradictory
        ? `Showing ${data.items.length} of ${data.total} relationships with explicit conflicting reviews. History shows disagreement, not which verdict is correct.`
        : `Showing ${data.items.length} of ${data.total} inferred links awaiting review.`;
    list.replaceChildren();
    if (unlinked) {
      data.nodes.forEach(node => {
        const row = document.createElement('li'), description = document.createElement('p');
        description.textContent = `${node.kind}: ${node.label}`;
        const source = document.createElement('p');
        source.textContent = `Source: ${node.source_ref || 'not recorded'}`;
        const button = document.createElement('button'); button.type = 'button'; button.className = 'btn btn-secondary'; button.textContent = 'Inspect node';
        button.addEventListener('click', () => inspect(node));
        row.append(description, source, button); list.append(row);
      });
    } else if (contradictory) data.items.forEach(item => {
        const row = document.createElement('li'), relationship = item.relationship;
        const description = document.createElement('p');
        description.textContent = relationship
          ? `${relationship.source_ref} —${relationship.relation}→ ${relationship.target_ref}`
          : item.subject_ref;
        const reason = document.createElement('p'); reason.textContent = item.conflict_reasons.join('; ');
        const history = document.createElement('details'), heading = document.createElement('summary');
        heading.textContent = `${item.review_count} explicit reviews · latest: ${item.latest_review.outcome} by ${item.latest_review.actor}`;
        history.append(heading);
        item.reviews.forEach(review => {
          const entry = document.createElement('p');
          entry.textContent = `${review.created_at || ''} · ${review.actor_type}:${review.actor} · ${review.outcome} · evidence: ${review.evidence_ref || 'none'} · ${review.rationale}`;
          history.append(entry);
        });
        const button = document.createElement('button'); button.type = 'button'; button.className = 'btn btn-secondary'; button.textContent = 'Record another review';
        button.addEventListener('click', () => {
          $('hunt-learning-subject').value = item.subject_ref;
          $('hunt-graph-node-title').textContent = description.textContent;
          $('hunt-learning-form').elements.event_type.value = 'relation_review';
          $('hunt-learning-form').elements.evidence_ref.value = item.latest_review.evidence_ref || '';
          $('hunt-learning-status').textContent = 'Inspect the conflicting evidence above before recording another review.';
          $('hunt-learning-form').elements.rationale.focus();
        });
        row.append(description, reason, history, button); list.append(row);
      });
    else data.items.forEach(item => {
        const edge = item.relationship, row = document.createElement('li');
        const description = document.createElement('p');
        description.textContent = edge.fact || `${item.source?.label || edge.source_ref} —${edge.relation}→ ${item.target?.label || edge.target_ref}`;
        const reason = document.createElement('p');
        reason.textContent = `${edge.details?.reason || 'No reason recorded'} · Evidence: ${edge.evidence_ref || 'not recorded'}`;
        const button = document.createElement('button'); button.type = 'button'; button.className = 'btn btn-secondary'; button.textContent = 'Review this link';
        button.addEventListener('click', () => reviewEdge(edge, 'Selected inferred link. Inspect the source and endpoints before recording a review.'));
        row.append(description, reason, button); list.append(row);
      });
    const controls = $('hunt-graph-queue-pagination'); controls.replaceChildren();
    const loadPage = unlinked ? loadUnlinkedQueue : contradictory ? loadContradictionQueue : loadReviewQueue;
    if (data.offset > 0) {
      const previous = document.createElement('button'); previous.type = 'button'; previous.className = 'btn btn-secondary'; previous.textContent = 'Previous 100';
      previous.addEventListener('click', () => loadPage(Math.max(0, data.offset - data.limit))); controls.append(previous);
    }
    if (data.has_more) {
      const next = document.createElement('button'); next.type = 'button'; next.className = 'btn btn-secondary'; next.textContent = 'Next 100';
      next.addEventListener('click', () => loadPage(data.offset + data.limit)); controls.append(next);
    }
  }

  /**
   * Inspect a node: fill the node panel (metadata plus every link in view, each with an "Inspect link"
   * and a "Review link" button), offer "Show path to program" and the source-record preview, point the
   * learning form at the node, and re-centre the graph on it. Edge case: the node panel stays usable
   * for nodes with no links (the lists are simply empty).
   */
  function inspect(node) {
    const panel = $('hunt-graph-details'), ref = refOf(node);
    $('hunt-learning-subject').value = ref;
    $('hunt-graph-node-title').textContent = `${node.kind}: ${node.label}`;
    $('hunt-graph-node-meta').textContent = `Assertion: ${node.assertion} · Sources: ${node.source_ref || 'not recorded'}`;
    const related = (current?.edges || []).filter(edge => edge.source_ref === ref || edge.target_ref === ref);
    const pre = document.createElement('pre');
    pre.textContent = JSON.stringify({metadata: node.metadata || {}, relationships: related.map(edge => ({
      from: edge.source_ref, relation: edge.relation, to: edge.target_ref,
      assertion: edge.assertion, evidence: edge.evidence_ref, details: edge.details
    }))}, null, 2);
    const holder = $('hunt-graph-node-edges'); holder.replaceChildren(pre);
    related.forEach(edge => {
      const row = document.createElement('p'), open = el('button', `Inspect link: ${edge.predicate || edge.relation} · ${edge.derivation || edge.assertion}`, 'btn btn-secondary');
      open.type = 'button';
      open.addEventListener('click', () => { if (view?.edges.has(edge.id)) selectEdgeKey(edge.id); else showEdge(edge); });
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'btn btn-secondary';
      button.textContent = `Review link: ${edge.predicate || edge.relation} · ${edge.derivation || edge.assertion}`;
      button.addEventListener('click', () => reviewEdge(edge));
      row.append(open, ' ', button); holder.append(row);
    });
    const lineage = document.createElement('button');
    lineage.type = 'button'; lineage.className = 'btn btn-secondary'; lineage.textContent = 'Show path to program';
    lineage.addEventListener('click', () => load(ref, 'lineage'));
    holder.append(lineage);
    const sourcePath = node.metadata?.source_path || node.metadata?.source_file;
    if (sourcePath && !/^https?:\/\//i.test(sourcePath)) {
      let offset = 0;
      if (node.kind === 'recon_record') offset = Math.max(0, Number(node.metadata?.record_index || 1) - 1);
      const sourceButton = document.createElement('button');
      sourceButton.type = 'button'; sourceButton.className = 'btn btn-secondary';
      sourceButton.textContent = 'Preview source records';
      sourceButton.addEventListener('click', () => loadSource(sourcePath.replace(/^recon\//, ''), offset, holder));
      holder.append(sourceButton);
    }
    panel.hidden = false;
    load(ref);
  }

  async function loadSource(path, offset, holder) {
    const section = $('program-hunt-graph'), params = new URLSearchParams({path, offset: String(offset), limit: '50'});
    const pre = document.createElement('pre'); pre.textContent = 'Loading source records…'; holder.append(pre);
    try {
      const response = await fetch(`${section.dataset.sourceUrl}?${params}`, {headers: {Accept: 'application/json', 'X-BB-Fragment': 'program-graph'}, cache: 'no-store'});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `Source unavailable (${response.status})`);
      const records = document.createElement('ol');
      data.records.forEach(record => {
        const row = document.createElement('li');
        const location = document.createElement('p');
        location.textContent = `${record.location}${record.persisted ? ' · persisted graph node' : ' · source-only record'}`;
        row.append(location);
        const details = document.createElement('pre'); details.textContent = JSON.stringify(record.data, null, 2); row.append(details);
        if (record.ref) {
          const button = document.createElement('button'); button.type = 'button'; button.className = 'btn btn-secondary'; button.textContent = 'Open record node';
          button.addEventListener('click', () => load(record.ref)); row.append(button);
        }
        (record.links || []).forEach(link => {
          if (!link.available) {
            const note = document.createElement('p');
            note.textContent = `Source reference ${link.ref} is not present in this program graph; no relation was added.`;
            row.append(note);
            return;
          }
          const button = document.createElement('button'); button.type = 'button'; button.className = 'btn btn-secondary';
          button.textContent = `Open source target ${link.ref} · ${link.assertion}`;
          button.addEventListener('click', () => load(link.ref)); row.append(button);
        });
        records.append(row);
      });
      pre.replaceWith(records);
      const controls = document.createElement('div'); controls.className = 'hunt-graph-toolbar';
      if (offset > 0) {
        const previous = document.createElement('button'); previous.type = 'button'; previous.className = 'btn btn-secondary'; previous.textContent = 'Previous 50';
        previous.addEventListener('click', () => loadSource(path, Math.max(0, offset - 50), holder)); controls.append(previous);
      }
      if (data.has_more) {
        const next = document.createElement('button'); next.type = 'button'; next.className = 'btn btn-secondary'; next.textContent = 'Next 50';
        next.addEventListener('click', () => loadSource(path, offset + 50, holder)); controls.append(next);
      }
      records.insertAdjacentText('beforebegin', `${path} · ${data.records.length} records from offset ${offset}\n`);
      if (controls.childElementCount) holder.append(controls);
    } catch (error) { pre.textContent = error.message; }
  }

  async function loadReviewQueue(offset = 0) {
    const section = $('program-hunt-graph'), params = new URLSearchParams({offset: String(offset), limit: '100'});
    $('hunt-graph-kind').value = '';
    loading = true; status('Loading inferred-link review queue…');
    try {
      const response = await fetch(`${section.dataset.reviewQueueUrl}?${params}`, {headers: {Accept: 'application/json', 'X-BB-Fragment': 'program-graph'}, cache: 'no-store'});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `Review queue unavailable (${response.status})`);
      $('hunt-graph-review').value = 'needs_review';
      render(data);
    } catch (error) { status(error.message); }
    finally { loading = false; }
  }

  async function loadUnlinkedQueue(offset = 0) {
    const section = $('program-hunt-graph'), params = new URLSearchParams({offset: String(offset), limit: '100'});
    $('hunt-graph-kind').value = '';
    loading = true; status('Loading nodes without evidence relationships…');
    try {
      const response = await fetch(`${section.dataset.unlinkedNodesUrl}?${params}`, {headers: {Accept: 'application/json', 'X-BB-Fragment': 'program-graph'}, cache: 'no-store'});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `Unlinked-node queue unavailable (${response.status})`);
      $('hunt-graph-review').value = '';
      render(data);
    } catch (error) { status(error.message); }
    finally { loading = false; }
  }

  async function loadContradictionQueue(offset = 0) {
    const section = $('program-hunt-graph'), params = new URLSearchParams({offset: String(offset), limit: '100'});
    $('hunt-graph-kind').value = '';
    loading = true; status('Loading conflicting review histories…');
    try {
      const response = await fetch(`${section.dataset.contradictionsUrl}?${params}`, {headers: {Accept: 'application/json', 'X-BB-Fragment': 'program-graph'}, cache: 'no-store'});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `Conflict queue unavailable (${response.status})`);
      $('hunt-graph-review').value = '';
      render(data);
    } catch (error) { status(error.message); }
    finally { loading = false; }
  }

  /**
   * Load a neighbourhood (or the lineage path to the program root) and draw it. The toolbar filters
   * (derivation, min confidence, typed-only, history) are sent to the server, except for `lineage`:
   * the path to the root runs over navigation links, which "typed only" would remove.
   */
  async function load(ref = '', direction = 'both') {
    const section = $('program-hunt-graph');
    if (!section || loading) return;
    loading = true; status('Loading graph neighborhood…');
    const params = new URLSearchParams({depth: '2', direction, limit: '300'});
    if (ref) params.set('ref', ref);
    if (direction !== 'lineage') filterParams(params, Boolean(ref));
    const kind = $('hunt-graph-kind')?.value;
    if (kind && !ref) params.set('kind', kind);
    try {
      await ensureFamilies();
      const response = await fetch(`${section.dataset.graphUrl}?${params}`, {headers: {Accept: 'application/json', 'X-BB-Fragment': 'program-graph'}, cache: 'no-store'});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `Graph unavailable (${response.status})`);
      render(data);
    } catch (error) {
      status(error.message);
    } finally { loading = false; }
  }

  window.loadHuntGraph = () => load();
  // Pure helpers for tests (node -e) and the browser console; no DOM access at call time.
  window.HuntGraphUI = {edgeStyle, webglAttrs, distToSegment, chainSteps, parseProps, INFERRED_DASH, STRUCTURAL_DASH, OVERLAY_CAP, THEME,
    scene: () => view, geometry: key => edgeGeometry(key)};  // live sigma scene + edge geometry, for browser-level verification
  window.initHuntGraph = () => {
    if (wired || !$('program-hunt-graph')) return;
    wired = true;
    $('hunt-graph-load').addEventListener('click', () => load($('hunt-graph-search').value.trim()));
    $('hunt-graph-search').addEventListener('keydown', event => { if (event.key === 'Enter') load(event.currentTarget.value.trim()); });
    $('hunt-graph-reset').addEventListener('click', () => {
      $('hunt-graph-search').value = ''; $('hunt-graph-kind').value = ''; $('hunt-graph-review').value = ''; $('hunt-graph-derivation').value = '';
      $('hunt-graph-minconf').value = ''; $('hunt-graph-typed').checked = false; $('hunt-graph-history').checked = false; load();
    });
    $('hunt-graph-queue').addEventListener('click', () => loadReviewQueue());
    $('hunt-graph-unlinked').addEventListener('click', () => loadUnlinkedQueue());
    $('hunt-graph-contradictions').addEventListener('click', () => loadContradictionQueue());
    $('hunt-graph-kind').addEventListener('change', () => load($('hunt-graph-search').value.trim()));
    $('hunt-graph-review').addEventListener('change', () => load($('hunt-graph-search').value.trim()));
    ['hunt-graph-derivation', 'hunt-graph-minconf', 'hunt-graph-typed', 'hunt-graph-history'].forEach(id =>
      $(id).addEventListener('change', () => load($('hunt-graph-search').value.trim())));
    $('hunt-graph-chains').addEventListener('click', () => loadChains());
    $('hunt-graph-refresh').addEventListener('click', async () => {
      const button = $('hunt-graph-refresh'); button.disabled = true; status('Rebuilding program graph from current recon and portal records…');
      try {
        const response = await fetch($('program-hunt-graph').dataset.rebuildUrl, {method: 'POST', headers: {Accept: 'application/json', 'X-BB-Fragment': 'program-graph'}});
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || `Rebuild failed (${response.status})`);
        if (current?.queue === 'needs_review') await loadReviewQueue(current.offset);
        else if (current?.queue === 'unlinked_nodes') await loadUnlinkedQueue(current.offset);
        else if (current?.queue === 'contradictory_reviews') await loadContradictionQueue(current.offset);
        else await load();
      } catch (error) { status(error.message); }
      finally { button.disabled = false; }
    });
    $('hunt-learning-form').addEventListener('submit', async event => {
      event.preventDefault();
      const form = event.currentTarget, data = Object.fromEntries(new FormData(form));
      data.subject_ref = $('hunt-learning-subject').value;
      data.subject_label = $('hunt-graph-node-title').textContent;
      if (data.outcome === 'corrected' && (!data.corrected_source_ref || !data.corrected_relation || !data.corrected_target_ref)) {
        $('hunt-learning-status').textContent = 'Choose the corrected source node, relation, and target node.';
        return;
      }
      try {
        const props = parseProps(data.corrected_props);
        if (props && data.outcome === 'corrected') data.corrected_props = props; else delete data.corrected_props;
      } catch (error) { $('hunt-learning-status').textContent = error.message; return; }
      if (data.event_type === 'next_action') {
        data.outcome = 'recommended';
        data.next_action_status ||= 'recommended';
      }
      $('hunt-learning-status').textContent = 'Saving learning event…';
      try {
        const response = await fetch($('program-hunt-graph').dataset.eventsUrl, {
          method: 'POST', headers: {'Content-Type': 'application/json', 'Accept': 'application/json', 'X-BB-Fragment': 'program-graph'},
          body: JSON.stringify(data)
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || `Could not save (${response.status})`);
        form.reset(); $('hunt-learning-subject').value = '';
        form.elements.action.required = false;
        $('hunt-learning-status').textContent = data.event_type === 'next_action'
          ? `Saved next action ${result.event?.details?.action_ref || ''}. Record its outcome against that node after acting.`
          : 'Saved and added to the program learning graph.';
        if (data.event_type === 'relation_review' && current?.queue === 'unlinked_nodes') await loadUnlinkedQueue(current.offset);
        else if (data.event_type === 'relation_review' && current?.queue === 'contradictory_reviews') await loadContradictionQueue(current.offset);
        else if (data.event_type === 'relation_review') await loadReviewQueue();
        else await load();
      } catch (error) { $('hunt-learning-status').textContent = error.message; }
    });
    // Show which properties the chosen predicate needs, so a typed correction (ACCEPTS_PARAM needs param + location) is one try.
    $('hunt-learning-form').elements.corrected_relation.addEventListener('input', event => {
      const spec = predicateSpecs[event.currentTarget.value.trim()] || predicateSpecs[event.currentTarget.value.trim().toUpperCase()];
      $('hunt-learning-props').placeholder = spec && spec.required.length
        ? `required: ${spec.required.join(', ')} (as key=value, key=value)`
        : 'key=value, key=value (or a JSON object); none required for this predicate';
    });
    $('hunt-learning-form').elements.event_type.addEventListener('change', event => {
      const type = event.currentTarget.value, outcome = $('hunt-learning-form').elements.outcome;
      outcome.value = type === 'next_action' ? 'recommended'
        : ['relation_review', 'action_outcome', 'hypothesis_outcome'].includes(type) ? 'inconclusive' : 'used';
      $('hunt-learning-form').elements.action.required = type === 'next_action';
      const actionStatus = $('hunt-learning-form').elements.next_action_status;
      if (type === 'next_action') actionStatus.value ||= 'recommended';
      else actionStatus.value = '';
    });
  };
})();

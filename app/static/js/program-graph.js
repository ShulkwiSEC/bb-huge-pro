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

  const THEME = {bg: '#0b0e16',
    palette: ['#e23636', '#f4b400', '#3aa0ff', '#2ecc71', '#b86bff', '#ff7ab8', '#20c9c9', '#ff8a3d', '#9aa5b1', '#8bc34a'],
    edge: 'rgba(170,190,230,.42)', inferred: 'rgba(244,180,0,.55)', structural: 'rgba(170,180,200,.28)',
    labelColor: '#e6eaf2', dim: '#6b7589'};

  function render(data) {
    current = data;
    const kind = $('hunt-graph-kind')?.value;
    const allNodes = data.nodes || [];
    const nodes = kind && data.kind_filter !== kind ? allNodes.filter(node => node.kind === kind || refOf(node) === data.start) : allNodes;
    const visible = new Set(nodes.map(refOf));
    const review = $('hunt-graph-review')?.value;
    const edges = (data.edges || []).filter(edge => visible.has(edge.source_ref) && visible.has(edge.target_ref) &&
      (!review || (edge.details?.review_status || 'unreviewed') === review));
    const start = data.start;
    const levels = new Map([[start, 0]]);
    for (let pass = 0; pass < 4; pass++) edges.forEach(edge => {
      if (levels.has(edge.source_ref) && !levels.has(edge.target_ref)) levels.set(edge.target_ref, levels.get(edge.source_ref) + 1);
      if (levels.has(edge.target_ref) && !levels.has(edge.source_ref)) levels.set(edge.source_ref, levels.get(edge.target_ref) + 1);
    });
    nodes.forEach(node => { const ref = refOf(node); if (!levels.has(ref)) levels.set(ref, 1); });
    const groups = new Map();
    nodes.forEach(node => {
      const ref = refOf(node), level = levels.get(ref) || 0;
      if (!groups.has(level)) groups.set(level, []);
      groups.get(level).push(node);
    });
    const maxLevel = Math.max(1, ...groups.keys());
    const width = Math.max(1080, 220 + maxLevel * 280), height = Math.max(450, ...[...groups.values()].map(items => items.length * 82 + 40));
    const positions = new Map();
    groups.forEach((items, level) => items.forEach((node, i) => {
      positions.set(refOf(node), {x: 105 + level * 270, y: 48 + i * (height - 90) / Math.max(1, items.length - 1)});
    }));
    const canvas = $('hunt-graph-canvas');
    if (sigma) { sigma.kill(); sigma = null; }
    canvas.replaceChildren();
    const Graph = window.graphology?.Graph || window.graphology, Sigma = window.Sigma?.default || window.Sigma;
    const byRef = new Map(nodes.map(node => [refOf(node), node]));
    if (Graph && Sigma) {
      const theme = THEME;
      canvas.style.background = theme.bg;
      const kindList = [...new Set(nodes.map(node => node.kind))].sort();
      const kindColor = kind => theme.palette[kindList.indexOf(kind) % theme.palette.length];
      const graph = new Graph({multi: true});
      nodes.forEach((node, i) => {
        const ref = refOf(node), angle = (kindList.indexOf(node.kind) / kindList.length) * 2 * Math.PI, r = 40 + Math.random() * 60;
        graph.addNode(ref, {x: Math.cos(angle) * r + Math.random() * 20, y: Math.sin(angle) * r + Math.random() * 20,
          label: short(node.label, 38), size: 3, color: kindColor(node.kind), labelColor: theme.labelColor, kind: node.kind});
      });
      edges.forEach(edge => {
        if (!graph.hasNode(edge.source_ref) || !graph.hasNode(edge.target_ref)) return;
        const inferred = edge.assertion === 'inferred', structural = edge.assertion === 'structural';
        graph.addEdge(edge.source_ref, edge.target_ref, {size: inferred ? 1.2 : 0.8,
          color: inferred ? theme.inferred : structural ? theme.structural : theme.edge});
      });
      graph.forEachNode(id => graph.setNodeAttribute(id, 'size', Math.min(18, 3 + Math.sqrt(graph.degree(id)) * 1.6)));
      const layouts = window.graphologyLayouts;
      if (layouts && graph.order > 1) {
        const settings = {...layouts.forceatlas2.inferSettings(graph), barnesHutOptimize: graph.order > 300, gravity: 1.2, scalingRatio: 12, slowDown: 4};
        layouts.forceatlas2.assign(graph, {iterations: graph.order > 3000 ? 60 : 200, settings});
        layouts.noverlap.assign(graph, {maxIterations: 50, settings: {ratio: 1.2, margin: 2}});
      }
      let hover = null;
      sigma = new Sigma(graph, canvas, {
        renderEdgeLabels: false, styles: {nodes: {size: {attribute: 'size'}, color: {attribute: 'color'}, label: {attribute: 'label'}, labelColor: theme.labelColor}}, labelRenderedSizeThreshold: 12, labelDensity: 0.3,
        nodeReducer: (id, a) => !hover || id === hover || graph.areNeighbors(id, hover) ? {...a, forceLabel: hover === id || (hover && graph.areNeighbors(id, hover))}
          : {...a, color: theme.dim, label: ''},
        edgeReducer: (id, a) => !hover || graph.hasExtremity(id, hover) ? a : {...a, hidden: true}});
      sigma.on('enterNode', ({node}) => { hover = node; sigma.refresh(); });
      sigma.on('leaveNode', () => { hover = null; sigma.refresh(); });
      sigma.on('clickNode', ({node}) => inspect(byRef.get(node)));
      let legend = $('hunt-graph-legend');
      if (!legend) { legend = document.createElement('div'); legend.id = 'hunt-graph-legend'; legend.className = 'hunt-graph-legend'; canvas.before(legend); }
      legend.replaceChildren(...kindList.map(kind => { const chip = document.createElement('span');
        chip.innerHTML = '<i></i>'; chip.firstChild.style.background = kindColor(kind); chip.append(`${kind}`); return chip; }));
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
      : `${nodes.length} nodes and ${edges.length} links shown · ${summary.nodes ?? nodes.length} total nodes, ${summary.edges ?? edges.length} total links · built ${summary.built_at || 'recently'}. Click a node to inspect and expand.`);
    renderReviewQueue(data);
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
        description.textContent = `${item.source?.label || edge.source_ref} —${edge.relation}→ ${item.target?.label || edge.target_ref}`;
        const reason = document.createElement('p');
        reason.textContent = `${edge.details?.reason || 'No reason recorded'} · Evidence: ${edge.evidence_ref || 'not recorded'}`;
        const button = document.createElement('button'); button.type = 'button'; button.className = 'btn btn-secondary'; button.textContent = 'Review this link';
        button.addEventListener('click', () => {
          $('hunt-learning-subject').value = `relationship:${edge.id}`;
          $('hunt-graph-node-title').textContent = `relationship: ${edge.source_ref} —${edge.relation}→ ${edge.target_ref}`;
          $('hunt-learning-form').elements.event_type.value = 'relation_review';
          $('hunt-learning-form').elements.evidence_ref.value = edge.evidence_ref || '';
          $('hunt-learning-form').elements.rationale.focus();
          $('hunt-learning-status').textContent = 'Selected inferred link. Inspect the source and endpoints before recording a review.';
        });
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
      const row = document.createElement('p'), button = document.createElement('button');
      button.type = 'button'; button.className = 'btn btn-secondary';
      button.textContent = `Review link: ${edge.relation} · ${edge.assertion}`;
      button.addEventListener('click', () => {
        $('hunt-learning-subject').value = `relationship:${edge.id}`;
        $('hunt-learning-form').elements.event_type.value = 'relation_review';
        $('hunt-learning-form').elements.rationale.focus();
        $('hunt-learning-status').textContent = `Selected ${edge.relation} link for review.`;
      });
      row.append(button); holder.append(row);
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

  async function load(ref = '', direction = 'both') {
    const section = $('program-hunt-graph');
    if (!section || loading) return;
    loading = true; status('Loading graph neighborhood…');
    const params = new URLSearchParams({depth: '2', direction, limit: '300'});
    if (ref) params.set('ref', ref);
    const kind = $('hunt-graph-kind')?.value;
    if (kind && !ref) params.set('kind', kind);
    try {
      const response = await fetch(`${section.dataset.graphUrl}?${params}`, {headers: {Accept: 'application/json', 'X-BB-Fragment': 'program-graph'}, cache: 'no-store'});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `Graph unavailable (${response.status})`);
      render(data);
    } catch (error) {
      status(error.message);
    } finally { loading = false; }
  }

  window.loadHuntGraph = () => load();
  window.initHuntGraph = () => {
    if (wired || !$('program-hunt-graph')) return;
    wired = true;
    $('hunt-graph-load').addEventListener('click', () => load($('hunt-graph-search').value.trim()));
    $('hunt-graph-search').addEventListener('keydown', event => { if (event.key === 'Enter') load(event.currentTarget.value.trim()); });
    $('hunt-graph-reset').addEventListener('click', () => { $('hunt-graph-search').value = ''; $('hunt-graph-kind').value = ''; $('hunt-graph-review').value = ''; load(); });
    $('hunt-graph-queue').addEventListener('click', () => loadReviewQueue());
    $('hunt-graph-unlinked').addEventListener('click', () => loadUnlinkedQueue());
    $('hunt-graph-contradictions').addEventListener('click', () => loadContradictionQueue());
    $('hunt-graph-kind').addEventListener('change', () => load($('hunt-graph-search').value.trim()));
    $('hunt-graph-review').addEventListener('change', () => load($('hunt-graph-search').value.trim()));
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

(() => {
  const canvas = document.getElementById('gr-graph');
  const { nodes, edges } = JSON.parse(document.getElementById('gr-data').textContent);
  const ctx = canvas.getContext('2d');
  const select = document.getElementById('gr-entity');
  const detail = document.getElementById('gr-entity-detail');
  const title = document.getElementById('gr-entity-title');
  const relationships = document.getElementById('gr-entity-relationships');
  const theme = getComputedStyle(canvas);
  const colors = ['#8b7efa', '#42c6a5', '#e3a957', '#6fa8f8', '#e184a9'];
  const types = [...new Set(nodes.map(node => node.type))];
  const byId = new Map(nodes.map(node => [node.id, node]));
  const positions = new Map();
  nodes.forEach((node, index) => {
    const angle = index / nodes.length * Math.PI * 2;
    const radius = nodes.length === 1 ? 0 : 1 - (index % 3) * 0.19;
    positions.set(node.id, [
      canvas.width / 2 + Math.cos(angle) * 228 * radius,
      canvas.height / 2 + Math.sin(angle) * 134 * radius,
    ]);
  });

  function drawEdge(edge) {
    const [x1, y1] = positions.get(edge.source);
    const [x2, y2] = positions.get(edge.target);
    ctx.beginPath();
    if (edge.source === edge.target) {
      ctx.arc(x1 + 9, y1 - 9, 10, 0, Math.PI * 2);
    } else {
      const angle = Math.atan2(y2 - y1, x2 - x1);
      const x = x2 - 8 * Math.cos(angle);
      const y = y2 - 8 * Math.sin(angle);
      ctx.moveTo(x1, y1);
      ctx.lineTo(x, y);
      ctx.moveTo(x - 7 * Math.cos(angle - 0.5), y - 7 * Math.sin(angle - 0.5));
      ctx.lineTo(x, y);
      ctx.lineTo(x - 7 * Math.cos(angle + 0.5), y - 7 * Math.sin(angle + 0.5));
    }
    ctx.stroke();
  }

  function draw(selected, activeEdges) {
    if (!ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    const linked = new Set(activeEdges.flatMap(edge => [edge.source, edge.target]));
    if (selected) linked.add(selected.id);
    const active = new Set(activeEdges);
    ctx.strokeStyle = theme.getPropertyValue('--muted').trim();
    for (const edge of edges) {
      ctx.globalAlpha = selected ? (active.has(edge) ? 1 : 0.13) : 0.55;
      drawEdge(edge);
    }
    ctx.font = '12px sans-serif';
    ctx.textAlign = 'center';
    for (const node of nodes) {
      const [x, y] = positions.get(node.id);
      ctx.globalAlpha = selected && !linked.has(node.id) ? 0.22 : 1;
      ctx.fillStyle = colors[types.indexOf(node.type) % colors.length];
      ctx.beginPath();
      ctx.arc(x, y, node === selected ? 8 : 5, 0, 2 * Math.PI);
      ctx.fill();
      if (selected ? linked.has(node.id) : nodes.length <= 24) {
        ctx.fillStyle = theme.getPropertyValue('--text').trim();
        ctx.fillText(node.label, x, y + 19, 125);
      }
    }
    ctx.globalAlpha = 1;
  }

  function inspect() {
    const selected = select.value ? nodes[Number(select.value) - 1] : undefined;
    const active = selected ? edges.filter(edge => edge.source === selected.id || edge.target === selected.id) : [];
    draw(selected, active);
    detail.hidden = !selected;
    relationships.replaceChildren();
    if (!selected) return;
    title.textContent = `${selected.label} · ${selected.type}`;
    for (const edge of active) {
      const item = document.createElement('li');
      item.textContent = `${byId.get(edge.source).label} → ${edge.type} → ${byId.get(edge.target).label}`;
      relationships.append(item);
    }
    if (!active.length) title.textContent += ' · No relationships';
  }

  select.addEventListener('change', inspect);
  canvas.addEventListener('click', event => {
    const rect = canvas.getBoundingClientRect();
    const x = (event.clientX - rect.left) * canvas.width / rect.width;
    const y = (event.clientY - rect.top) * canvas.height / rect.height;
    let closest = 13;
    let index = -1;
    nodes.forEach((node, i) => {
      const [nodeX, nodeY] = positions.get(node.id);
      const distance = Math.hypot(nodeX - x, nodeY - y);
      if (distance < closest) {
        closest = distance;
        index = i;
      }
    });
    select.value = index < 0 ? '' : String(index + 1);
    inspect();
  });
  document.getElementById('gr-inspector').hidden = false;
  inspect();
})();

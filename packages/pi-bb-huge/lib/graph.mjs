import path from 'node:path';
import {within,atomicWrite,json} from './util.mjs';
export function mermaid(graph) {
  const safe=s=>String(s).replace(/["<>\r\n]/g,' ').replace(/&/g,' and ').slice(0,160);
  return ['flowchart LR',...graph.nodes.map(n=>`  n${n.id}["${safe(n.kind+': '+n.label)}"]`),...graph.edges.map(e=>`  n${e.src} -->|"${safe(e.relation)}"| n${e.dst}`)].join('\n')+'\n';
}
export function graphHtml(graph) {
  const payload=JSON.stringify(graph).replace(/</g,'\\u003c').replace(/\u2028/g,'\\u2028').replace(/\u2029/g,'\\u2029');
  return `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Pi BB Huge - local evidence graph</title>
<style>body{font:15px system-ui;margin:28px;background:#111827;color:#e5e7eb}input,select,button{padding:10px;margin:5px;border-radius:5px}svg{border:1px solid #374151;width:100%;height:65vh}aside{white-space:pre-wrap;padding:16px;border:1px solid #374151}text{fill:#e5e7eb;font-size:11px}circle{cursor:pointer}h1{font-size:24px}</style>
<h1>Pi BB Huge / local evidence graph</h1><p id="meta"></p><input id="q" placeholder="Filter labels"><select id="layer"><option value="all">Both graphs</option><option>asset</option><option>exploration</option></select><button id="reset">Reset selection</button><svg viewBox="0 0 1200 700"></svg><aside id="detail">Click a node. Facts and hypotheses remain separate; graph edges do not prove exploitability.</aside>
<script id="data" type="application/json">${payload}</script><script>
const g=JSON.parse(document.getElementById('data').textContent), svg=document.querySelector('svg'), ns='http://www.w3.org/2000/svg';
const $=id=>document.getElementById(id), node=(tag,attrs)=>{const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);return e;};
$('meta').textContent=g.program+' / '+g.totalNodes+' total nodes / '+g.edges.length+' displayed edges'+(g.truncated?' / TRUNCATED export':'');
function draw(){svg.replaceChildren();const q=$('q').value.toLowerCase(),layer=$('layer').value;const rows=g.nodes.filter(n=>(layer==='all'||n.layer===layer)&&JSON.stringify(n).toLowerCase().includes(q));const pos=new Map();rows.forEach((n,i)=>{const a=2*Math.PI*i/Math.max(rows.length,1);pos.set(n.id,[600+Math.cos(a)*480,350+Math.sin(a)*280]);});for(const e of g.edges){if(!pos.has(e.src)||!pos.has(e.dst))continue;const a=pos.get(e.src),b=pos.get(e.dst);const l=node('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:'#64748b','stroke-opacity':'.5'});const t=node('title',{});t.textContent=e.relation;l.append(t);svg.append(l);}for(const n of rows){const [x,y]=pos.get(n.id);const c=node('circle',{cx:x,cy:y,r:9,fill:n.layer==='asset'?'#38bdf8':'#fbbf24'});c.onclick=()=>{$('detail').textContent=JSON.stringify({node:n,edges:g.edges.filter(e=>e.src===n.id||e.dst===n.id)},null,2);};svg.append(c);const t=node('text',{x:x+12,y:y+4});t.textContent=n.label.slice(0,38);svg.append(t);}}
$('q').oninput=draw;$('layer').onchange=draw;$('reset').onclick=()=>{$('q').value='';$('layer').value='all';draw();};draw();
</script></html>`;
}
export function exportGraph(store) {
  const graph=store.graph();const base=within(store.root,'.pi/bb/exports',{mustExist:false});
  const outputs={json:path.join(base,'graph.json'),mermaid:path.join(base,'graph.mmd'),html:path.join(base,'graph.html')};
  atomicWrite(outputs.json,json(graph));atomicWrite(outputs.mermaid,mermaid(graph));atomicWrite(outputs.html,graphHtml(graph));
  return Object.fromEntries(Object.entries(outputs).map(([k,v])=>[k,path.relative(store.root,v)]));
}
export function exportReport(store,id) {
  const f=store.finding(id),ids=JSON.parse(f.evidence);store.requireEvidence(ids);
  const value=['# '+f.title,'','Status: '+f.status,'Program: '+store.program,'Asset: '+f.asset,'','## Mechanism',f.mechanism,'','## Security boundary',f.boundary,'','## Review',f.reason||'Independent review not recorded.','', '## Evidence',...ids.map(e=>'- '+e),'','## Reproduction and impact','Document the observed steps, controls, expected/actual behavior, account ownership and impact using the evidence above. This exporter does not invent a proof of concept.','', '## Disclosure','Draft only. No automatic submission. A verified status means operator attestation, not an automated guarantee.',''].join('\n');
  const file=within(store.root,path.join('.pi/bb/reports',id+'.md'),{mustExist:false});atomicWrite(file,value);return{file:path.relative(store.root,file),status:f.status};
}

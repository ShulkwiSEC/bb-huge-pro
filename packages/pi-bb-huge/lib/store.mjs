import fs from 'node:fs';
import path from 'node:path';
import {DatabaseSync} from 'node:sqlite';
import {sha,now,text,integer,choice,stable,privateDir,within,atomicWrite,json,fail} from './util.mjs';
import {redact,redactDocument} from './redact.mjs';
export const PHASES=['00-recon','01-access','02-sweep','03-closeout','04a-scope','04b-browser-walk','05a-scope','05b-critical','06-triage','07-validate','08-verify','08a-independent-review','09-triage-gate','10-duplicate-check'];
const OPTIONAL=new Set(['01-access','04a-scope','04b-browser-walk','08a-independent-review']);
export class Store {
  constructor(root,program) {
    this.root=fs.realpathSync(root);this.program=text(program,'program',120);this.depth=0;
    this.dir=privateDir(this.root,'.pi/bb');privateDir(this.root,'.pi/bb/evidence');
    const dbPath=within(this.root,path.join(this.dir,'state.sqlite'),{mustExist:false});
    this.db=new DatabaseSync(dbPath);fs.chmodSync(dbPath,0o600);
    this.db.exec(`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000; PRAGMA foreign_keys=ON;
      CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS nodes(id TEXT PRIMARY KEY,program TEXT NOT NULL,layer TEXT NOT NULL,kind TEXT NOT NULL,key TEXT NOT NULL,label TEXT NOT NULL,body TEXT NOT NULL,source TEXT NOT NULL,confidence TEXT NOT NULL,updated TEXT NOT NULL,UNIQUE(program,layer,kind,key));
      CREATE VIRTUAL TABLE IF NOT EXISTS node_search USING fts5(id UNINDEXED, program UNINDEXED, body);
      CREATE TABLE IF NOT EXISTS edges(id TEXT PRIMARY KEY,program TEXT NOT NULL,src TEXT NOT NULL REFERENCES nodes(id),dst TEXT NOT NULL REFERENCES nodes(id),relation TEXT NOT NULL,evidence TEXT NOT NULL,updated TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS evidence(id TEXT NOT NULL,program TEXT NOT NULL,original_sha TEXT NOT NULL,stored_sha TEXT NOT NULL,source TEXT NOT NULL,origin TEXT NOT NULL,description TEXT NOT NULL,bytes INTEGER NOT NULL,created TEXT NOT NULL,PRIMARY KEY(id,program));
      CREATE TABLE IF NOT EXISTS routes(id TEXT PRIMARY KEY,program TEXT NOT NULL,mechanism TEXT NOT NULL,status TEXT NOT NULL,reason TEXT NOT NULL,evidence TEXT NOT NULL,revision INTEGER NOT NULL,updated TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS findings(id TEXT PRIMARY KEY,program TEXT NOT NULL,fingerprint TEXT NOT NULL,title TEXT NOT NULL,asset TEXT NOT NULL,mechanism TEXT NOT NULL,boundary TEXT NOT NULL,author TEXT NOT NULL,status TEXT NOT NULL,reviewer TEXT,reason TEXT,evidence TEXT NOT NULL,updated TEXT NOT NULL,UNIQUE(program,fingerprint));
      CREATE TABLE IF NOT EXISTS phases(program TEXT NOT NULL,phase TEXT NOT NULL,status TEXT NOT NULL,evidence TEXT,reason TEXT,updated TEXT NOT NULL,PRIMARY KEY(program,phase));
      CREATE TABLE IF NOT EXISTS leases(program TEXT NOT NULL,resource TEXT NOT NULL,owner TEXT NOT NULL,expires INTEGER NOT NULL,PRIMARY KEY(program,resource));
      CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,program TEXT NOT NULL,kind TEXT NOT NULL,body TEXT NOT NULL,created TEXT NOT NULL,prev TEXT NOT NULL,hash TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS idx_events_program ON events(program,seq);
      CREATE INDEX IF NOT EXISTS idx_nodes_program ON nodes(program,layer);
      CREATE TABLE IF NOT EXISTS checkpoints(id TEXT PRIMARY KEY,program TEXT NOT NULL,session TEXT NOT NULL,body TEXT NOT NULL,created TEXT NOT NULL);
    `);
    const version=this.db.prepare('SELECT value FROM meta WHERE key=?').get('schemaVersion');
    if(version && version.value!=='1') {this.db.close();throw new Error('Unknown database schema; migration required');}
    this.db.prepare('INSERT OR IGNORE INTO meta VALUES (?,?)').run('schemaVersion','1');
  }
  close(){if(this.db){this.db.close();this.db=null;}}
  tx(fn){
    if(this.depth) return fn();
    this.db.exec('BEGIN IMMEDIATE');this.depth++;
    try{const out=fn();this.db.exec('COMMIT');return out;}
    catch(e){this.db.exec('ROLLBACK');throw e;}
    finally{this.depth--;}
  }
  event(kind,data) {return this.tx(()=>{
    const body=stable(redact(data)),created=now();
    const prev=this.db.prepare('SELECT hash FROM events WHERE program=? ORDER BY seq DESC LIMIT 1').get(this.program)?.hash??'0'.repeat(64);
    const hash=sha(stable({program:this.program,kind,body,created,prev}));
    this.db.prepare('INSERT INTO events(program,kind,body,created,prev,hash) VALUES(?,?,?,?,?,?)').run(this.program,kind,body,created,prev,hash);
    return hash;
  });}
  auditCheck(){
    let prev='0'.repeat(64),count=0;
    for(const e of this.db.prepare('SELECT * FROM events WHERE program=? ORDER BY seq').all(this.program)) {
      if(e.prev!==prev || e.hash!==sha(stable({program:e.program,kind:e.kind,body:e.body,created:e.created,prev:e.prev}))) return {ok:false,at:e.seq,count};
      prev=e.hash;count++;
    }
    return {ok:true,count,head:prev,note:'Hash chain detects edits only relative to this local history. Not externally notarized.'};
  }
  putNode({layer='asset',kind,key,label,body='',source,confidence='observed'}) {
    choice(layer,['asset','exploration'],'layer');text(kind,'kind',80);text(key,'key',2048);text(label,'label',300);text(source,'source',2048);
    choice(confidence,['observed','derived','uncertain'],'confidence');if(typeof body!=='string'||body.length>32768) fail('body exceeds 32768 characters');
    key=redact(key);kind=redact(kind);
    const id=sha(stable([this.program,layer,kind,key])).slice(0,24),safe=redact({label,body,source});
    return this.tx(()=>{
      this.db.prepare(`INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET label=excluded.label,body=excluded.body,source=excluded.source,confidence=excluded.confidence,updated=excluded.updated`).run(id,this.program,layer,kind,key,safe.label,safe.body,safe.source,confidence,now());
      this.db.prepare('DELETE FROM node_search WHERE id=? AND program=?').run(id,this.program);
      this.db.prepare('INSERT INTO node_search(id,program,body) VALUES(?,?,?)').run(id,this.program,[safe.label,safe.body,kind,key].join('\n'));
      this.event('node.upsert',{id,layer,kind,confidence});return this.node(id);
    });
  }
  node(id){const n=this.db.prepare('SELECT * FROM nodes WHERE id=? AND program=?').get(id,this.program);if(!n) fail('Node not found in this program');return n;}
  link({src,dst,relation,evidence=[]}) {
    this.node(src);this.node(dst);text(relation,'relation',80);this.requireEvidence(evidence,false);
    const id=sha(stable([this.program,src,dst,relation])).slice(0,24);
    return this.tx(()=>{this.db.prepare('INSERT INTO edges VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET evidence=excluded.evidence,updated=excluded.updated').run(id,this.program,src,dst,relation,json(evidence),now());this.event('edge.upsert',{id,src,dst,relation});return{id,src,dst,relation};});
  }
  search(query,limit=6){
    integer(limit,'limit',1,100);text(query,'query',2000);
    const words=query.match(/[\p{L}\p{N}_-]+/gu)?.slice(0,20)??[];
    if(!words.length)return[];
    const q=words.map(w=>'"'+w.replace(/"/g,'""')+'"').join(' OR ');
    return this.db.prepare(`SELECT n.*,bm25(node_search) AS rank FROM node_search JOIN nodes n ON node_search.id=n.id WHERE node_search MATCH ? AND node_search.program=? ORDER BY rank LIMIT ?`).all(q,this.program,limit);
  }
  graph(limit=500){integer(limit,'limit',1,2000);const nodes=this.db.prepare('SELECT * FROM nodes WHERE program=? ORDER BY updated DESC LIMIT ?').all(this.program,limit);const ids=new Set(nodes.map(n=>n.id));const all=this.db.prepare('SELECT * FROM edges WHERE program=?').all(this.program);const edges=all.filter(e=>ids.has(e.src)&&ids.has(e.dst));const total=this.db.prepare('SELECT COUNT(*) AS n FROM nodes WHERE program=?').get(this.program).n;return{program:this.program,nodes,edges,totalNodes:total,truncated:total>nodes.length};}
  neighbors(id,limit=40){this.node(id);integer(limit,'limit',1,100);return this.db.prepare(`SELECT e.*,n.label,n.kind,n.layer FROM edges e JOIN nodes n ON n.id=CASE WHEN e.src=? THEN e.dst ELSE e.src END WHERE e.program=? AND (e.src=? OR e.dst=?) LIMIT ?`).all(id,this.program,id,id,limit);}
  capture(file,description='Imported evidence',origin='file-import') {
    const input=within(this.root,file),rel=path.relative(this.root,input);
    if(/(^|[\/\\])(?:\.env(?:\..*)?|auth\.json|bb\.json|bb\.mcp\.json|state\.sqlite(?:-wal|-shm)?)$/i.test(rel)) fail('Refusing to import configuration, credential or state files');
    const stat=fs.statSync(input);if(!stat.isFile()||stat.size>5242880)fail('Evidence must be a text file <=5 MiB');
    const raw=fs.readFileSync(input);if(raw.includes(0)) fail('Binary evidence not supported; retain separately and reference its digest');
    return this.captureText(raw.toString('utf8'),description,origin,rel,sha(raw));
  }
  captureText(raw,description,origin='tool-output',source='generated',originalSha=sha(raw)) {
    text(description,'description',1000);text(origin,'origin',120);
    if(typeof raw!=='string'||Buffer.byteLength(raw)>5242880)fail('Evidence exceeds 5 MiB');
    const safe=redactDocument(raw),storedSha=sha(safe),id=storedSha;
    const dest=within(this.root,path.join(this.dir,'evidence',id+'.txt'),{mustExist:false});
    if(!fs.existsSync(dest)) {try{atomicWrite(dest,safe,{overwrite:false});}catch(e){if(e.code!=='EEXIST')throw e;}}
    if(sha(fs.readFileSync(dest))!==storedSha)fail('Existing evidence digest mismatch');
    return this.tx(()=>{
      this.db.prepare('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?,?,?,?,?)').run(id,this.program,originalSha,storedSha,redact(source),origin,redact(description),Buffer.byteLength(safe),now());
      this.event('evidence.capture',{id,originalSha,storedSha,origin,source:relSafe(source)});
      return this.evidenceInfo(id);
    });
  }
  evidenceInfo(id){text(id,'evidenceId',64);const e=this.db.prepare('SELECT * FROM evidence WHERE id=? AND program=?').get(id,this.program);if(!e)fail('Evidence not found in this program');return e;}
  readEvidence(id,offset=0,length=8000){const info=this.evidenceInfo(id);integer(offset,'offset',0,5242880);integer(length,'length',1,32000);const p=within(this.root,path.join(this.dir,'evidence',info.stored_sha+'.txt'));const raw=fs.readFileSync(p,'utf8');if(sha(raw)!==info.stored_sha)fail('Evidence integrity check failed');return{info,text:raw.slice(offset,offset+length),offset,nextOffset:offset+length<raw.length?offset+length:null,totalChars:raw.length};}
  requireEvidence(ids,required=true){if(!Array.isArray(ids)||(required&&!ids.length)||ids.length>50)fail('Evidence IDs must be an array with '+(required?'1':'0')+'..50 entries');for(const id of ids)this.readEvidence(id,0,1);}
  route({id,mechanism,status='open',reason='',evidence=[]}) {
    text(id,'route id',100);text(mechanism,'mechanism',2000);choice(status,['open','running','blocked','exhausted','supported'],'status');
    if(['blocked','exhausted','supported'].includes(status)){text(reason,'reason',2000);this.requireEvidence(evidence);}
    else this.requireEvidence(evidence,false);
    const existingId=this.db.prepare('SELECT id FROM routes WHERE id=? AND program=?').get(id,this.program);
    const key=existingId?.id??sha(stable([this.program,id])).slice(0,24);
    return this.tx(()=>{
      const old=this.db.prepare('SELECT * FROM routes WHERE id=?').get(key);
      if(old&&['exhausted','blocked'].includes(old.status)&&['open','running'].includes(status)) {
        if(mechanism.trim().toLowerCase()===old.mechanism.trim().toLowerCase())fail('Reopening requires a materially new mechanism');
        text(reason,'new evidence reason',2000);this.requireEvidence(evidence);
        if(evidence.every(x=>JSON.parse(old.evidence).includes(x)))fail('Reopening requires new evidence');
      }
      this.db.prepare('INSERT INTO routes VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET mechanism=excluded.mechanism,status=excluded.status,reason=excluded.reason,evidence=excluded.evidence,revision=excluded.revision,updated=excluded.updated').run(key,this.program,redact(mechanism),status,redact(reason),json(evidence),(old?.revision??0)+1,now());
      this.event('route.transition',{key,status,mechanism,reason,evidence});return this.db.prepare('SELECT * FROM routes WHERE id=?').get(key);
    });
  }
  routes(){return this.db.prepare('SELECT * FROM routes WHERE program=? ORDER BY updated DESC').all(this.program);}
  candidate({title,asset,mechanism,boundary,author,evidence}) {
    for(const [k,v] of Object.entries({title,asset,mechanism,boundary,author}))text(v,k,k==='title'?300:2000);
    this.requireEvidence(evidence);const fingerprint=sha(stable([this.program,asset.trim().toLowerCase(),mechanism.trim().toLowerCase(),boundary.trim().toLowerCase()]));
    const id=fingerprint.slice(0,24);return this.tx(()=>{
      const old=this.db.prepare('SELECT * FROM findings WHERE id=? AND program=?').get(id,this.program);if(old)return{...old,duplicate:true};
      this.db.prepare('INSERT INTO findings VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)').run(id,this.program,fingerprint,redact(title),redact(asset),redact(mechanism),redact(boundary),author,'candidate',null,null,json(evidence),now());
      this.event('finding.candidate',{id,evidence,author});return this.finding(id);
    });
  }
  finding(id){const f=this.db.prepare('SELECT * FROM findings WHERE id=? AND program=?').get(id,this.program);if(!f)fail('Finding not found in this program');return f;}
  findings(){return this.db.prepare('SELECT * FROM findings WHERE program=? ORDER BY updated DESC').all(this.program);}
  reviewFinding(id,{reviewer,reason,evidence,status='reviewed'}){
    choice(status,['reviewed','rejected'],'status');text(reviewer,'reviewer',120);text(reason,'reason',4000);this.requireEvidence(evidence);
    return this.tx(()=>{const old=this.finding(id);if(reviewer===old.author)fail('Reviewer must differ from candidate author');if(old.status==='verified')fail('Verified finding cannot be overwritten by an agent review');
      const merged=[...new Set([...JSON.parse(old.evidence),...evidence])];this.db.prepare('UPDATE findings SET status=?,reviewer=?,reason=?,evidence=?,updated=? WHERE id=? AND program=?').run(status,reviewer,redact(reason),json(merged),now(),id,this.program);this.event('finding.review',{id,status,reviewer,evidence});return this.finding(id);});
  }
  attestFinding(id,{operator,reason}) {
    text(operator,'operator',120);text(reason,'operator reason',4000);
    return this.tx(()=>{const f=this.finding(id);if(f.status!=='reviewed')fail('Independent review required before operator attestation');this.requireEvidence(JSON.parse(f.evidence));this.db.prepare('UPDATE findings SET status=?,reason=?,updated=? WHERE id=? AND program=?').run('verified',redact(reason),now(),id,this.program);this.event('finding.operator-attestation',{id,operator,reason,meaning:'Operator attestation, not automatic proof of exploitability'});return this.finding(id);});
  }
  workflow(){const rows=this.db.prepare('SELECT * FROM phases WHERE program=?').all(this.program);return PHASES.map(phase=>({phase,optional:OPTIONAL.has(phase),...(rows.find(r=>r.phase===phase)??{status:'pending'})}));}
  advance(phase,{evidence,skipReason=null}) {
    choice(phase,PHASES,'phase');const flow=this.workflow(),index=PHASES.indexOf(phase);
    if(flow.slice(0,index).some(x=>!['done','skipped'].includes(x.status)))fail('Complete or explicitly skip prior phases first');
    if(skipReason){if(!OPTIONAL.has(phase))fail('This phase is not optional');text(skipReason,'skipReason',2000);}
    else this.requireEvidence([evidence]);
    return this.tx(()=>{this.db.prepare('INSERT INTO phases VALUES(?,?,?,?,?,?) ON CONFLICT(program,phase) DO UPDATE SET status=excluded.status,evidence=excluded.evidence,reason=excluded.reason,updated=excluded.updated').run(this.program,phase,skipReason?'skipped':'done',evidence??null,skipReason?redact(skipReason):null,now());this.event('phase.close',{phase,evidence,skipReason});return this.workflow();});
  }
  acquire(resource,owner,ttlMs=120000,clock=Date.now()) {
    text(resource,'resource',100);text(owner,'owner',200);integer(ttlMs,'ttlMs',1000,900000);
    return this.tx(()=>{const old=this.db.prepare('SELECT * FROM leases WHERE program=? AND resource=?').get(this.program,resource);if(old&&old.expires>clock&&old.owner!==owner)fail(`Resource is leased by ${old.owner}`);this.db.prepare('INSERT INTO leases VALUES(?,?,?,?) ON CONFLICT(program,resource) DO UPDATE SET owner=excluded.owner,expires=excluded.expires').run(this.program,resource,owner,clock+ttlMs);return{resource,owner,expires:clock+ttlMs};});
  }
  hasLease(resource,owner,clock=Date.now()){const l=this.db.prepare('SELECT * FROM leases WHERE program=? AND resource=?').get(this.program,resource);return Boolean(l&&l.owner===owner&&l.expires>clock);}
  release(resource,owner){return this.db.prepare('DELETE FROM leases WHERE program=? AND resource=? AND owner=?').run(this.program,resource,owner).changes>0;}
  releaseOwner(owner){this.db.prepare('DELETE FROM leases WHERE program=? AND owner=?').run(this.program,owner);}
  checkpoint(session) {const body=json({program:this.program,session,created:now(),routes:this.routes(),findings:this.findings(),workflow:this.workflow(),audit:this.auditCheck()});const id=sha(body).slice(0,24);this.db.prepare('INSERT OR IGNORE INTO checkpoints VALUES(?,?,?,?,?)').run(id,this.program,session,body,now());this.event('checkpoint',{id,session});return{id,body};}
  status(){const count=table=>this.db.prepare(`SELECT COUNT(*) AS n FROM ${table} WHERE program=?`).get(this.program).n;return{program:this.program,nodes:count('nodes'),edges:count('edges'),evidence:count('evidence'),findings:count('findings'),routes:count('routes'),workflow:this.workflow(),audit:this.auditCheck()};}
}
function relSafe(source){return redact(String(source));}

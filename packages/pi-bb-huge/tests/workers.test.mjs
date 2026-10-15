import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {WorkerPool,childArgs,parseWorkerOutput} from '../lib/workers.mjs';
import {PACKAGE_ROOT} from '../lib/config.mjs';
import {workspace} from './helpers.mjs';
const fixture=path.join(PACKAGE_ROOT,'tests/fixtures/worker.mjs');
function pool(mode,extra={}){return new WorkerPool({maxConcurrent:3,maxTurns:3,timeoutMs:3000,maxOutputBytes:8192,...extra},{command:process.execPath,argBuilder:()=>[fixture,mode]});}
const input=root=>({role:'verifier',prompt:'Review fixture',model:'fixture/model',root});
test('worker command restricts tools and does not inherit MCP/extensions',()=>{const a=childArgs({...input('/tmp')});for(const f of ['--no-mcp','--no-extensions','--no-session','--no-approve','--offline','--no-context-files'])assert(a.includes(f));assert.equal(a[a.indexOf('--tools')+1],'read,grep,find,ls');assert.throws(()=>childArgs({...input('/tmp'),role:'arbitrary'}));});
test('worker result parses finalized assistant usage, not stream deltas',()=>{const p=parseWorkerOutput(JSON.stringify({type:'message_end',message:{role:'assistant',content:[{type:'text',text:'OK'}],usage:{input:4,output:2,totalTokens:6}}}));assert.equal(p.final,'OK');assert.equal(p.usage.totalTokens,6);});
test('worker real fixture subprocess completes, redacts and writes artifact',async t=>{const{root}=workspace(t),p=pool('success');const out=await p.run(input(root));assert.equal(out.status,'completed');assert.equal(out.usage.totalTokens,18);assert(!out.final.includes('hidden'));assert(fs.existsSync(path.join(root,out.artifact)));assert.equal(p.active.size,0);});
test('worker concurrency cap rejects fourth process',async t=>{const{root}=workspace(t),p=pool('slow');const running=[p.run(input(root)),p.run(input(root)),p.run(input(root))];await assert.rejects(p.run(input(root)),/limit/);assert.equal((await Promise.all(running)).filter(x=>x.status==='completed').length,3);});
test('worker timeout terminates and clears pool',async t=>{const{root}=workspace(t),p=pool('hang',{timeoutMs:100});const out=await p.run(input(root));assert.equal(out.status,'timeout');assert.equal(p.active.size,0);});
test('worker cancellation aborts subprocess',async t=>{const{root}=workspace(t),p=pool('hang'),controller=new AbortController();const running=p.run({...input(root),signal:controller.signal});setTimeout(()=>controller.abort(),50);assert.equal((await running).status,'cancelled');});
test('worker output limit prevents unbounded stdout',async t=>{const{root}=workspace(t),p=pool('flood');assert.equal((await p.run(input(root))).status,'output_limit');});
test('worker empty or failed output is never a successful review',async t=>{const{root}=workspace(t);for(const mode of ['empty','error'])assert.equal((await pool(mode).run(input(root))).status,'failed');});
test('worker shutdown cancels existing and disallows new processes',async t=>{const{root}=workspace(t),p=pool('hang');const running=p.run(input(root));p.shutdown();assert.equal((await running).status,'cancelled');await assert.rejects(p.run(input(root)),/closed/);});

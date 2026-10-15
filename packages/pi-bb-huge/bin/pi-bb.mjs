#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {initialize,integrate} from '../lib/install.mjs';
import {loadConfig,PACKAGE_ROOT} from '../lib/config.mjs';
import {Store} from '../lib/store.mjs';
import {doctor} from '../lib/doctor.mjs';
import {exportGraph} from '../lib/graph.mjs';
import {atomicWrite,json,readJson,within} from '../lib/util.mjs';
const args=process.argv.slice(2),command=args.shift()||'help';
function option(name,fallback){const i=args.indexOf('--'+name);return i>=0?args[i+1]:fallback;}
const root=path.resolve(option('root',process.cwd()));let store;
try{
 let output;
 if(command==='init')output=initialize(root);
 else if(command==='integrate')output=integrate(root);
 else if(command==='doctor'){output=doctor(root);if(!output.ready)process.exitCode=1;}
 else if(command==='enable'){
  const name=args[0],map={playwright:'playwright',chrome:'chromeDevtools',caido:'caido',scopeweaver:'scopeweaver'};
  if(!map[name])throw new Error('Choose playwright, chrome, caido or scopeweaver');
  const c=loadConfig(root);c.integrations[map[name]]=true;atomicWrite(within(root,'.pi/bb.json'),json(c));output={enabled:name,next:'Set prerequisites, then run /reload and /mcp in Pi'};
 }
 else if(command==='addons'){
  const profile=args[0]??'balanced',catalog=readJson(path.join(PACKAGE_ROOT,'config/addons.json'));
  const selected=catalog.profiles[profile];if(!selected)throw new Error('Unknown addon profile');
  output={profile,packages:selected,applied:false,note:'Pinned third-party packages, not vendored or security-audited. Review their source before applying.'};
  if(args.includes('--apply')){for(const spec of selected){const r=spawnSync('pi',['install','--local',spec],{cwd:root,stdio:'inherit'});if(r.status!==0)throw new Error('Pi install failed: '+spec);}output.applied=true;}
 }
 else if(command==='help')output={usage:'node bin/pi-bb.mjs <init|integrate|doctor|status|graph|checkpoint|capture|verify|enable|addons> --root <repository>',examples:['capture evidence/response.har --description "Owned-account response"','verify FINDING_ID --operator Mauricio --reason "Independently reproduced and checked program rules"','addons balanced --apply']};
 else{
  const c=loadConfig(root);store=new Store(root,c.program.id);
  if(command==='status')output=store.status();
  else if(command==='graph')output=exportGraph(store);
  else if(command==='checkpoint')output=store.checkpoint('operator-cli');
  else if(command==='capture')output=store.capture(args[0],option('description','Operator evidence import'));
  else if(command==='verify')output=store.attestFinding(args[0],{operator:option('operator'),reason:option('reason')});
  else throw new Error('Unknown command: '+command);
 }
 console.log(json(output));
}catch(error){console.error('pi-bb: '+error.message);process.exitCode=1;}finally{store?.close();}

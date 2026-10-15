import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {readJson,within,text,integer,choice,sha} from './util.mjs';
export const PACKAGE_ROOT=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
export function defaults(root) {
  return {schemaVersion:1,program:{id:'local-'+sha(fs.realpathSync(root)).slice(0,12),name:'Unconfigured program',approved:false,authorizationRef:'',include:[],exclude:[],validUntil:null},
    workers:{maxConcurrent:3,maxTurns:12,timeoutMs:180000,maxOutputBytes:1048576,model:null},
    memory:{recallLimit:6,contextChars:8000},supervisor:{repeatLimit:3},
    integrations:{playwright:false,chromeDevtools:false,caido:false,scopeweaver:false},
    browser:{proxyUrl:null},guard:{confirmUnknownTools:true,confirmShell:true}};
}
export function loadConfig(root) {
  const file=within(root,'.pi/bb.json',{mustExist:false});
  if(!fs.existsSync(file)) throw new Error('Workspace not initialized. Run: node <package>/bin/pi-bb.mjs init --root .');
  const c=readJson(file);
  if(c.schemaVersion!==1) throw new Error('Unsupported bb.json schemaVersion');
  text(c.program?.id,'program.id',120);text(c.program?.name,'program.name',200);
  if(!Array.isArray(c.program.include)||!Array.isArray(c.program.exclude)||typeof c.program.approved!=='boolean') throw new Error('Invalid program scope');
  integer(c.workers?.maxConcurrent,'maxConcurrent',1,3);integer(c.workers.maxTurns,'maxTurns',1,100);
  integer(c.workers.timeoutMs,'timeoutMs',1000,900000);integer(c.workers.maxOutputBytes,'maxOutputBytes',4096,5242880);
  integer(c.memory?.recallLimit,'recallLimit',1,20);integer(c.memory.contextChars,'contextChars',1024,32000);
  integer(c.supervisor?.repeatLimit,'repeatLimit',2,20);
  for(const name of ['playwright','chromeDevtools','caido','scopeweaver']) if(typeof c.integrations?.[name]!=='boolean') throw new Error('Invalid integration toggle: '+name);
  return c;
}

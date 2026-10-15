import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {loadConfig} from './config.mjs';
import {mcpRegistrations} from './mcp.mjs';
export function executable(command){const canRun=file=>{try{fs.accessSync(file,fs.constants.X_OK);return fs.statSync(file).isFile();}catch{return false;}};if(command.includes(path.sep))return canRun(command);return(process.env.PATH??'').split(path.delimiter).some(dir=>canRun(path.join(dir,command)));}
export function doctor(root){
  const checks=[];const [major,minor]=process.versions.node.split('.').map(Number);
  checks.push({name:'node',ok:major>22||(major===22&&minor>=19),value:process.versions.node,required:'>=22.19.0 for Pi'});
  const pi=spawnSync('pi',['--version'],{encoding:'utf8',timeout:10000});checks.push({name:'pi',ok:pi.status===0,value:pi.status===0?pi.stdout.trim():'not installed or not executable'});
  let c;try{c=loadConfig(root);checks.push({name:'config',ok:true});}catch(e){checks.push({name:'config',ok:false,error:e.message});return{checks,ready:false};}
  checks.push({name:'authorization',ok:c.program.approved&&Boolean(c.program.authorizationRef?.trim())&&c.program.include.length>0&&(!c.program.validUntil||Date.parse(c.program.validUntil)>=Date.now()),value:c.program.approved?'configured':'offline review only'});
  try{const servers=mcpRegistrations(c,root);for(const[name,s]of Object.entries(servers)){checks.push({name,enabled:s.enabled,ok:!s.enabled||executable(s.command),executable:s.command,liveVerified:false});}}catch(e){checks.push({name:'mcp-config',ok:false,error:e.message});}
  return{checks,ready:checks.every(c=>c.ok),note:'Static diagnostics only. In a Pi session run /mcp to verify the registered servers. The standalone pi mcp list command does not load extension-registered servers.'};
}

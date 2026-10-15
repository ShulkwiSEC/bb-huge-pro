import path from 'node:path';
import {redact} from './redact.mjs';
import {within} from './util.mjs';
import {PACKAGE_ROOT} from './config.mjs';
import {checkScope,extractUrls} from './scope.mjs';
const READ_TOOLS=new Set(['read','grep','find','ls']);
const SAFE_MCP=new Set(['browser_snapshot','browser_console_messages','browser_network_requests','list_pages','take_snapshot','list_network_requests','get_network_request','list_console_messages','get_console_message','list_requests','get_request','get_response','search_requests','list_findings','get_finding','list_scopes','get_scope','list_projects','get_project','get_sitemap','list_workflows','list_filters','get_instance_info','scopeweaver_health','scopeweaver_list_tasks','scopeweaver_get_task','scopeweaver_get_coverage','scopeweaver_list_findings','scopeweaver_get_finding']);
const SECRET_PATH=/(^|[\/\\])(?:\.env(?:\..*)?|auth\.json|bb\.mcp\.json|id_rsa|id_ed25519|credentials(?:\.json)?|state\.sqlite(?:-wal|-shm)?)$/i;
export function localPathDecision(root,tool,input,{worker=false}={}) {
  const candidate=input.path??'.';
  let resolved;
  try{resolved=within(root,candidate,{mustExist:tool!=='write'});}catch(error){
    if(tool==='read'&&!worker){try{resolved=within(PACKAGE_ROOT,candidate);}catch{return{block:true,reason:error.message};}}
    else return{block:true,reason:error.message};
  }
  if(SECRET_PATH.test(resolved))return{block:true,reason:'Credential/configuration or raw database path; use structured bb tools'};
  if(['write','edit'].includes(tool)) {
    const rel=path.relative(root,resolved).split(path.sep);
    if(rel[0]==='.pi'||rel[0]==='.git')return{block:true,reason:'Control-plane files cannot be modified by model tools'};
    if(worker)return{block:true,reason:'Worker is read-only'};
  }
}
export async function guardCall({event,ctx,config,store,owner}) {
  const name=event.toolName,input=event.input??{};
  if(name.startsWith('bb_')||name==='tool_search')return;
  if(READ_TOOLS.has(name)||['write','edit'].includes(name))return localPathDecision(store.root,name,input);
  const m=name.match(/^mcp__(bb_[A-Za-z0-9_]+)__(.+)$/);
  if(m) {
    const [,server,tool]=m;
    if(server==='bb_memory')return;
    if(server==='bb_scopeweaver'&&['scopeweaver_create_task','scopeweaver_control_task'].includes(tool))return{block:true,reason:'ScopeWeaver connector is inspection-only; schedule backend tasks outside this package'};
    if(server==='bb_playwright'||server==='bb_chrome') {
      if(!store.hasLease('browser:'+server,owner))return{block:true,reason:'Acquire a browser lease first with bb_browser(action="acquire", server="'+server+'")'};
      store.acquire('browser:'+server,owner);
    }
    const urls=[...new Set(extractUrls(input))];
    for(const url of urls){const decision=checkScope(config.program,url);if(!decision.allowed)return{block:true,reason:'Scope: '+decision.reason};}
    if(SAFE_MCP.has(tool))return;
    if(!config.program.approved||!config.program.authorizationRef)return{block:true,reason:'Configure authorized program scope before browser actions or replay'};
    // Inputs may identify a tab/request instead of a URL. Never infer their scope from tool hints.
    return confirm(ctx,`Approve ${server}/${tool}?`,`Confirm the actual tab/request is in scope.\n${preview(input)}`);
  }
  if(name==='bash'||name==='powershell')return confirm(ctx,'Approve local shell command?',preview(input));
  return confirm(ctx,'Approve external tool '+name+'?',preview(input));
}
function preview(input){return JSON.stringify(redact(input)).slice(0,1800);}
async function confirm(ctx,title,body){
  if(!ctx?.hasUI||typeof ctx.ui?.confirm!=='function')return{block:true,reason:'Operator approval required; unavailable in headless mode'};
  const approved=await ctx.ui.confirm(title,body);
  return approved?undefined:{block:true,reason:'Operator declined'};
}

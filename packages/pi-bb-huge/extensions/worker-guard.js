import {localPathDecision} from '../lib/guard.mjs';
import {redact,redactText} from '../lib/redact.mjs';
/** Minimal child-only guard. This is not an OS sandbox. */
export default function workerGuard(pi) {
  const root=process.env.BB_WORKER_ROOT;if(!root)throw new Error('BB_WORKER_ROOT required');
  const limit=Number(process.env.BB_WORKER_MAX_TURNS||12);let turns=0;
  pi.on('turn_start',(_event,ctx)=>{turns++;if(turns>limit){ctx.abort();ctx.shutdown();}});
  pi.on('tool_call',(event)=>{
    if(!['read','grep','find','ls'].includes(event.toolName))return{block:true,reason:'Child review workers have only local read/search tools'};
    return localPathDecision(root,event.toolName,event.input??{},{worker:true});
  });
  pi.on('tool_result',event=>({content:event.content.map(c=>c.type==='text'?{...c,text:redactText(c.text)}:c),details:redact(event.details),...(event.structuredContent!==undefined?{structuredContent:redact(event.structuredContent)}:{})}));
}

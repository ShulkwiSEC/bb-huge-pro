// Plain JSON Schema is accepted by the public Pi registerTool contract.
const str=(description,maxLength=16000)=>({type:'string',description,maxLength});
const num=(description,min=0,max=100)=>({type:'integer',description,minimum:min,maximum:max});
const en=(values)=>({type:'string',enum:values});
const ids={type:'array',items:str('Evidence SHA-256',64),maxItems:50};
const obj=(properties,required=[])=>({type:'object',properties,required,additionalProperties:false});
export const schemas={
 status:obj({}),scope:obj({url:str('Explicit target URL',8192)},['url']),
 memory:obj({action:en(['search','put','link','neighbors']),query:str('Search text'),limit:num('Results',1,100),id:str('Node id',100),layer:en(['asset','exploration']),kind:str('Node kind',80),key:str('Canonical asset or hypothesis key',2048),label:str('Short label',300),body:str('Evidence-derived content',32768),source:str('Evidence reference or provenance',2048),confidence:en(['observed','derived','uncertain']),src:str('Source node id',100),dst:str('Destination node id',100),relation:str('Relationship',80),evidence:ids},['action']),
 evidence:obj({action:en(['capture','read']),file:str('Project-relative text evidence path',2048),description:str('Evidence description',1000),id:str('Evidence SHA-256',64),offset:num('Character offset',0,5242880),length:num('Characters returned',1,32000)},['action']),
 routes:obj({action:en(['list','update']),id:str('Stable logical route id',100),mechanism:str('Mechanism, not a rephrasing',2000),status:en(['open','running','blocked','exhausted','supported']),reason:str('Reason and new observation',2000),evidence:ids},['action']),
 findings:obj({action:en(['list','candidate','review','report']),id:str('Finding id',100),title:str('Finding title',300),asset:str('In-scope asset',2000),mechanism:str('Root-cause mechanism',2000),boundary:str('Security boundary',2000),evidence:ids,reviewer:str('Independent worker/run identity',120),reason:str('Evidence-based review',4000),status:en(['reviewed','rejected'])},['action']),
 workflow:obj({action:en(['show','close']),phase:str('Phase identifier',100),evidence:str('Handoff evidence SHA-256',64),skipReason:str('Reason for skipping an optional stage',2000)},['action']),
 browser:obj({action:en(['acquire','release']),server:en(['bb_playwright','bb_chrome'])},['action','server']),
 delegate:obj({role:en(['planner','surface-analyst','browser-analyst','api-auth-reviewer','verifier','reporter','memory-curator']),task:str('Bounded local evidence review assignment',16000)},['role','task']),
 graph:obj({action:en(['view','export']),limit:num('Maximum nodes',1,2000)},['action'])
};

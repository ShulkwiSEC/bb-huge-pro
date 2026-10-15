import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {initialize} from '../lib/install.mjs';
import {Store} from '../lib/store.mjs';
export function workspace(t,program='test-program') {
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'pi-bb-test-'));initialize(root);
 const file=path.join(root,'.pi/bb.json'),config=JSON.parse(fs.readFileSync(file));
 Object.assign(config.program,{id:program,name:'Test',approved:true,authorizationRef:'local test fixture',include:['example.com','*.example.com'],exclude:['blocked.example.com']});
 fs.writeFileSync(file,JSON.stringify(config));const store=new Store(root,program);
 t.after(()=>{store.close();fs.rmSync(root,{recursive:true,force:true});});return {root,store,config};
}
export const evidence=store=>store.captureText('HTTP/1.1 200 OK\n\nFixture response','Test observation','fixture');
export const candidate=(store,e)=>store.candidate({title:'Candidate',asset:'https://example.com/a',mechanism:'cross-account resource observation',boundary:'account A/account B',author:'author-A',evidence:[e.id]});

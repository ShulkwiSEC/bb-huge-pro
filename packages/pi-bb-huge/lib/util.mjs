import fs from 'node:fs';
import path from 'node:path';
import {createHash, randomUUID} from 'node:crypto';
export const now = () => new Date().toISOString();
export const sha = value => createHash('sha256').update(value).digest('hex');
export function fail(message) { throw new Error(message); }
export function text(value, name, max=16384) {
  if (typeof value !== 'string' || !value.trim() || value.length > max) fail(`${name}: expected non-empty string, maximum ${max} characters`);
  return value.trim();
}
export function integer(value, name, min, max) {
  if (!Number.isInteger(value) || value<min || value>max) fail(`${name}: expected integer ${min}..${max}`);
  return value;
}
export function choice(value, values, name) {
  if (!values.includes(value)) fail(`${name}: expected one of ${values.join(', ')}`);
  return value;
}
export function stable(value) {
  if (Array.isArray(value)) return '['+value.map(stable).join(',')+']';
  if (value && typeof value==='object') return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+stable(value[k])).join(',')+'}';
  return JSON.stringify(value) ?? 'null';
}
export function readJson(file) { return JSON.parse(fs.readFileSync(file,'utf8')); }
export function atomicWrite(file, data, {overwrite=true}={}) {
  fs.mkdirSync(path.dirname(file),{recursive:true,mode:0o700});
  if (fs.existsSync(file) && fs.lstatSync(file).isSymbolicLink()) fail('Refusing symlink destination');
  const temp=file+'.tmp-'+randomUUID();
  try {
    fs.writeFileSync(temp,data,{flag:'wx',mode:0o600});
    if (!overwrite) { fs.linkSync(temp,file); fs.unlinkSync(temp); }
    else fs.renameSync(temp,file);
  } finally { if(fs.existsSync(temp)) fs.unlinkSync(temp); }
}
export function within(root, candidate, {mustExist=true}={}) {
  const realRoot=fs.realpathSync(root);
  const requested=path.resolve(realRoot,candidate);
  let resolved;
  if(mustExist) resolved=fs.realpathSync(requested);
  else {
    let parent=requested;
    const tail=[];
    while(!fs.existsSync(parent)) { const up=path.dirname(parent); if(up===parent) fail('No existing parent'); tail.unshift(path.basename(parent));parent=up; }
    resolved=path.join(fs.realpathSync(parent),...tail);
  }
  const rel=path.relative(realRoot,resolved);
  if(rel==='..'||rel.startsWith('..'+path.sep)||path.isAbsolute(rel)) fail('Path leaves the project root');
  return resolved;
}
export function privateDir(root, relative) {
  const dest=within(root,relative,{mustExist:false});
  fs.mkdirSync(dest,{recursive:true,mode:0o700});
  return within(root,dest);
}
export const json = value => JSON.stringify(value,null,2)+'\n';

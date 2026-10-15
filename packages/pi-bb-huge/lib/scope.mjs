import {domainToASCII} from 'node:url';
import {text,fail} from './util.mjs';
export function normalizeHost(value) {
  let host=text(value,'host',253).toLowerCase().replace(/\.$/,'');
  if(host.startsWith('[')&&host.endsWith(']')) return host;
  const ascii=domainToASCII(host);
  if(!ascii || /[\s/:@\\]/.test(ascii)) fail('Invalid scope host');
  return ascii;
}
export function hostMatches(host, rule) {
  if(rule.startsWith('*.')) {
    const base=normalizeHost(rule.slice(2));
    if(base.split('.').length<2) fail('Wildcard scope is too broad');
    return host.endsWith('.'+base) && host!==base;
  }
  return host===normalizeHost(rule);
}
function match(url, rawRule) {
  const rule=typeof rawRule==='string'?{host:rawRule}:rawRule;
  if(!rule||typeof rule.host!=='string') fail('Invalid scope rule');
  if(!hostMatches(url.hostname.replace(/\.$/,''),rule.host)) return false;
  const scheme=url.protocol.slice(0,-1),port=Number(url.port || (scheme==='https'?443:80));
  if(!(rule.schemes??['https']).includes(scheme)) return false;
  if(rule.ports && !rule.ports.includes(port)) return false;
  if(rule.pathPrefix) {
    if(!rule.pathPrefix.startsWith('/')) fail('pathPrefix must start with /');
    const p=decodeURIComponent(url.pathname), prefix=rule.pathPrefix.replace(/\/$/,'')||'/';
    if(prefix!=='/' && p!==prefix && !p.startsWith(prefix+'/')) return false;
  }
  return true;
}
export function checkScope(program,input,clock=Date.now()) {
  try {
    if(!program?.approved || !program.authorizationRef?.trim()) return {allowed:false,reason:'No operator-approved authorization reference'};
    if(program.validUntil && (!Number.isFinite(Date.parse(program.validUntil)) || Date.parse(program.validUntil)<clock)) return {allowed:false,reason:'Authorization expired or invalid'};
    text(input,'url',8192);
    if(/[\\\s]/.test(input)) return {allowed:false,reason:'Whitespace or backslash in URL'};
    const u=new URL(input);
    if(!['http:','https:'].includes(u.protocol)||u.username||u.password) return {allowed:false,reason:'HTTP(S) without embedded credentials required'};
    if(/%(?:2f|5c|2e|25)/i.test(u.pathname)) return {allowed:false,reason:'Ambiguous encoded path; manual scope review required'};
    decodeURIComponent(u.pathname);
    if((program.exclude??[]).some(r=>match(u,r))) return {allowed:false,reason:'Explicitly excluded',host:u.hostname};
    if(!(program.include??[]).some(r=>match(u,r))) return {allowed:false,reason:'No allow rule matched',host:u.hostname};
    return {allowed:true,reason:'Explicit allow rule matched',host:u.hostname,origin:u.origin};
  }catch(error){return {allowed:false,reason:error.message};}
}
export function extractUrls(value,depth=0) {
  if(depth>20) return [];
  if(typeof value==='string') return value.match(/https?:\/\/[^\s<>"'`]+/gi)??[];
  if(Array.isArray(value)) return value.flatMap(v=>extractUrls(v,depth+1));
  if(value&&typeof value==='object') return Object.values(value).flatMap(v=>extractUrls(v,depth+1));
  return [];
}

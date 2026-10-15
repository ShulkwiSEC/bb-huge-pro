const SECRET_KEY= /^(authorization|proxy-authorization|cookie|set-cookie|password|passwd|secret|client_secret|access[_-]?token|refresh[_-]?token|id[_-]?token|token|api[_-]?key|x-api-key|x-auth-token|session(?:id|_id)?)$/i;
export function redactText(input) {
  return String(input)
    .replace(/\b(Bearer|Basic)\s+[A-Za-z0-9+\/_=.~-]+/gi,'$1 [REDACTED]')
    .replace(/^((?:authorization|proxy-authorization|cookie|set-cookie|x-api-key|x-auth-token)\s*:\s*).*$/gim,'$1[REDACTED]')
    .replace(/([?&](?:token|access_token|refresh_token|id_token|api_key|key|password|secret|sessionid)=)[^&#\s"']*/gi,'$1[REDACTED]')
    .replace(/((?:"|')?(?:password|passwd|client_secret|access_token|refresh_token|api_key|secret)(?:"|')?\s*[:=]\s*)(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;}]+)/gi,'$1"[REDACTED]"')
    .replace(/\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b/g,'[REDACTED_JWT]');
}
export function redact(value, depth=0) {
  if(depth>50) return '[MAX_DEPTH]';
  if(typeof value==='string') return redactText(value);
  if(Array.isArray(value)) return value.map(v=>redact(v,depth+1));
  if(value && typeof value==='object') {
    const output={};
    const namedSecret=typeof value.name==='string' && SECRET_KEY.test(value.name);
    for(const [key,item] of Object.entries(value)) {
      if(['__proto__','constructor','prototype'].includes(key)) continue;
      output[key]=SECRET_KEY.test(key)||(namedSecret&&key==='value')?'[REDACTED]':redact(item,depth+1);
    }
    return output;
  }
  return value;
}
export function redactDocument(raw) {
  try {return JSON.stringify(redact(JSON.parse(raw)),null,2)+'\n';}
  catch {return redactText(raw);}
}

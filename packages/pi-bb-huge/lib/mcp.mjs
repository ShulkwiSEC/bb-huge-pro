import fs from 'node:fs';
import path from 'node:path';
import {PACKAGE_ROOT} from './config.mjs';
import {within,readJson} from './util.mjs';
export const REQUIRED_SERVERS=['bb_playwright','bb_chrome','bb_caido','bb_scopeweaver'];
export function mcpRegistrations(config,root,env=process.env) {
  const common={exposure:'deferred',timeout:60};
  const adapter=env.SCOPEWEAVER_HOME ? path.join(env.SCOPEWEAVER_HOME,'adapters/agent/src/mcp.js') : null;
  if(config.integrations.scopeweaver && (!adapter||!fs.existsSync(adapter))) throw new Error('Set SCOPEWEAVER_HOME to the existing ScopeWeaver checkout; its MCP adapter must be installed');
  const proxy=config.browser?.proxyUrl;
  if(proxy) {const u=new URL(proxy);if(!['http:','https:','socks5:'].includes(u.protocol)||u.username||u.password)throw new Error('Use an HTTP(S)/SOCKS5 proxy URL without embedded credentials');}
  const servers={
    bb_memory:{...common,enabled:true,command:process.execPath,args:[path.join(PACKAGE_ROOT,'mcp/memory-server.mjs'),'--root',root],description:'Local program-scoped evidence, memory and graph lookup; no network and no arbitrary SQL'},
    bb_playwright:{...common,enabled:config.integrations.playwright,command:'npx',args:['-y','@playwright/mcp@0.0.83','--headless','--isolated',...(proxy?['--proxy-server',proxy]:[])],description:'Official Microsoft Playwright MCP. Browser interaction on researcher-controlled accounts; lease required'},
    bb_chrome:{...common,enabled:config.integrations.chromeDevtools,command:'npx',args:['-y','chrome-devtools-mcp@1.11.0','--headless','--isolated','--no-usage-statistics','--no-performance-crux','--no-file-navigations',...(proxy?['--proxyServer',proxy]:[])],env:{CHROME_DEVTOOLS_MCP_NO_UPDATE_CHECKS:'1'},description:'Official Chrome DevTools MCP. Network and console inspection in a separate isolated Chrome profile; lease required'},
    bb_caido:{...common,enabled:config.integrations.caido,command:env.CAIDO_MCP_BIN||'caido-mcp-server',args:['serve'],env:{CAIDO_URL:env.CAIDO_URL||'http://127.0.0.1:8080',...(env.CAIDO_ACCESS_TOKEN?{CAIDO_ACCESS_TOKEN:env.CAIDO_ACCESS_TOKEN}:{})},description:'Caido community MCP recommended in Caido documentation. Read captured traffic; replay requires approval'},
    bb_scopeweaver:{...common,enabled:config.integrations.scopeweaver,command:process.execPath,args:[adapter||'/configure/SCOPEWEAVER_HOME/adapters/agent/src/mcp.js'],env:{SCOPEWEAVER_URL:env.SCOPEWEAVER_URL||'http://127.0.0.1:8787',SCOPEWEAVER_ALLOW_WRITES:'false',...(env.SCOPEWEAVER_TOKEN?{SCOPEWEAVER_TOKEN:env.SCOPEWEAVER_TOKEN}:{}),...(env.SCOPEWEAVER_PASSWORD?{SCOPEWEAVER_PASSWORD:env.SCOPEWEAVER_PASSWORD}:{})},description:'Existing ScopeWeaver stdio adapter: health, tasks, coverage and findings. Backend task scheduling disabled'}
  };
  const overridePath=within(root,'.pi/bb.mcp.json',{mustExist:false});
  if(fs.existsSync(overridePath)) {
    const overrides=readJson(overridePath).mcpServers;
    if(!overrides||typeof overrides!=='object')throw new Error('bb.mcp.json must contain mcpServers');
    for(const [name,entry] of Object.entries(overrides)) {
      if(!REQUIRED_SERVERS.includes(name))throw new Error('Only the four external bb_* servers may be overridden here');
      servers[name]={...servers[name],...entry,env:{...servers[name].env,...entry.env}};
    }
  }
  // Never turn the inspection adapter into an autonomous task launcher.
  servers.bb_scopeweaver.env.SCOPEWEAVER_ALLOW_WRITES='false';
  return servers;
}

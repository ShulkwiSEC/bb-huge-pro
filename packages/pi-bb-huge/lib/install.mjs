import fs from 'node:fs';
import path from 'node:path';
import {PACKAGE_ROOT,defaults} from './config.mjs';
import {within,privateDir,atomicWrite,readJson,json,sha} from './util.mjs';
export function initialize(root,packageRoot=PACKAGE_ROOT) {
  root=fs.realpathSync(root);packageRoot=fs.realpathSync(packageRoot);
  const piDir=privateDir(root,'.pi');const stateDir=privateDir(root,'.pi/bb');
  const configFile=within(root,path.join(piDir,'bb.json'),{mustExist:false});
  if(!fs.existsSync(configFile))atomicWrite(configFile,json(defaults(root)),{overwrite:false});
  const settingsFile=within(root,path.join(piDir,'settings.json'),{mustExist:false});
  const original=fs.existsSync(settingsFile)?fs.readFileSync(settingsFile,'utf8'):null;
  const settings=original?JSON.parse(original):{};
  if(settings.packages!==undefined&&!Array.isArray(settings.packages))throw new Error('Existing settings.packages must be an array; no changes made to settings');
  let source=path.relative(piDir,packageRoot).split(path.sep).join('/');if(!source.startsWith('.'))source='./'+source;
  const packages=settings.packages??[];
  const present=packages.some(p=>{const x=typeof p==='string'?p:p.source;return x===source;});
  if(!present){settings.packages=[...packages,source];if(original){const backup=path.join(stateDir,'install-backups','settings-'+sha(original).slice(0,16)+'.json');if(!fs.existsSync(backup))atomicWrite(backup,original,{overwrite:false});}atomicWrite(settingsFile,json(settings));}
  const ignoreFile=within(root,'.gitignore',{mustExist:false});let ignore=fs.existsSync(ignoreFile)?fs.readFileSync(ignoreFile,'utf8'):'';
  const patterns=['/.pi/bb/','/.pi/bb.json','/.pi/bb.mcp.json'];const add=patterns.filter(p=>!ignore.split(/\r?\n/).includes(p));
  if(add.length)atomicWrite(ignoreFile,ignore+(ignore.endsWith('\n')?'':'\n')+'\n# Local Pi BB state and credentials\n'+add.join('\n')+'\n');
  return{root,packageRoot,source,config:path.relative(root,configFile),settings:path.relative(root,settingsFile),preservedExistingSettings:true};
}
export function integrate(root,packageRoot=PACKAGE_ROOT) {
  root=fs.realpathSync(root);const target=within(root,'packages/pi-bb-huge',{mustExist:false});
  if(path.resolve(packageRoot)===target)return initialize(root,target);
  if(fs.existsSync(target))throw new Error('packages/pi-bb-huge already exists. Refusing to overwrite; use init to register the existing package.');
  if(target.startsWith(path.resolve(packageRoot)+path.sep))throw new Error('Cannot recursively copy this package into itself');
  fs.cpSync(packageRoot,target,{recursive:true,errorOnExist:true,force:false,filter:p=>!path.relative(packageRoot,p).split(path.sep).some(part=>['node_modules','.git','.pi','__pycache__'].includes(part))&&!p.endsWith('.tgz')});
  return initialize(root,target);
}

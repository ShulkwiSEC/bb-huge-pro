#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {PACKAGE_ROOT} from '../lib/config.mjs';
const root=PACKAGE_ROOT,pkg=JSON.parse(fs.readFileSync(path.join(root,'package.json')));
function walk(dir){return fs.readdirSync(dir,{withFileTypes:true}).flatMap(e=>{const p=path.join(dir,e.name);return e.isDirectory()?(['node_modules','.git','.pi','__pycache__'].includes(e.name)?[]:walk(p)):[p];});}
let checked=0;
for(const file of walk(root)){if(/\.(mjs|js)$/.test(file)){const r=spawnSync(process.execPath,['--check',file],{encoding:'utf8'});assert.equal(r.status,0,r.stderr);checked++;}}
for(const group of ['extensions','skills','prompts'])for(const p of pkg.pi[group])assert(fs.existsSync(path.resolve(root,p)),p);
const skills=fs.readdirSync(path.join(root,'skills'));
assert.equal(skills.length,8);
for(const name of skills){const body=fs.readFileSync(path.join(root,'skills',name,'SKILL.md'),'utf8');assert(body.startsWith('---\n'));assert(body.includes('name: '+name));assert(body.includes('description: '));assert(!body.includes('[TODO'));assert(fs.existsSync(path.join(root,'skills',name,'agents/openai.yaml')));}
assert.equal(fs.readdirSync(path.join(root,'agents')).filter(x=>x.endsWith('.md')).length,7);
assert.equal(fs.readdirSync(path.join(root,'prompts')).filter(x=>x.endsWith('.md')).length,14);
console.log(JSON.stringify({syntaxChecked:checked,skills:8,roles:7,prompts:14,manifest:'valid'},null,2));

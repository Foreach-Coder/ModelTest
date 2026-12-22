import test from 'node:test';
import assert from 'node:assert/strict';
import {runDubiasAutomatic} from '../../modules/dubias/static/dubias-core.mjs';
test('three challenges, same-id retry, partial scoring and release', async()=>{
 const calls=[], attempts={}; let active=0,max=0;
 const request=async(path,body,method)=>{
 calls.push({path,body,method});
 if(path.endsWith('/contexts')) return {context_id:'ctx',challenges:[1,2,3].map(id=>({id:String(id),expected_count:100}))};
 if(path.endsWith('/probe')) {active++;max=Math.max(active,max);await new Promise(r=>setTimeout(r,5));active--; attempts[body.challenge_id]=(attempts[body.challenge_id]||0)+1;if(body.challenge_id==='2') throw Error('fail');return {accepted:true,text:'1'};}
 if(path.endsWith('/analyze')) return {analysis:{decision:'partial'}};
 };
 const result=await runDubiasAutomatic({configuration:{concurrency:3,retries:1},transport:'codex',request,delay:async ms=>assert.equal(ms,1000)});
 assert.equal(result.analysis.decision,'partial');assert.equal(max,3);assert.deepEqual(attempts,{'1':1,'2':2,'3':1});assert.equal(calls.at(-1).method,'DELETE');
});
import {renderDubiasResult, renderDubiasFailure} from '../../modules/dubias/static/dubias-core.mjs';
test('results escape text, zero differs from missing and not_model hides attribution',()=>{
 const html=renderDubiasResult({analysis:{decision:'partial',prediction:'<script>',probability:1,results:[{model:'<img>',probability:0},{model:'b',probability:null}]}});
 assert.ok(html.includes('&lt;img&gt;'));assert.ok(html.includes('0.0%'));assert.ok(html.includes('—'));assert.ok(!html.includes('100.0%'));assert.ok(!html.includes('<script>'));
 const rejected=renderDubiasResult({analysis:{decision:'not_model',prediction:'secret',results:[{model:'secret'}]}});
 assert.ok(!rejected.includes('<td>secret</td>'));
});
test('API never retries; no valid sample never scores; always releases',async()=>{
 const calls=[];
 await assert.rejects(runDubiasAutomatic({configuration:{concurrency:1},request:async(path,body,method)=>{calls.push(path);if(path.endsWith('/contexts'))return {context_id:'c',challenges:[{id:'1'},{id:'2'},{id:'3'}]};if(path.endsWith('/probe'))throw Error('failed');},transport:'api'}),/没有获得/);
 assert.equal(calls.filter(x=>x.endsWith('/probe')).length,3);assert.equal(calls.filter(x=>x.endsWith('/analyze')).length,0);assert.ok(calls.at(-1).endsWith('/contexts/c'));
});
test('page departure prevents further challenges and retries',async()=>{
 let alive=true,count=0;
 await assert.rejects(runDubiasAutomatic({configuration:{concurrency:1,retries:3},transport:'codex',isActive:()=>alive,request:async(path)=>{if(path.endsWith('/contexts'))return {context_id:'c',challenges:[{id:'1'},{id:'2'},{id:'3'}]};if(path.endsWith('/probe')){count++;alive=false;throw Error('failed');}}}),/页面已离开/);
 assert.equal(count,1);
});
test('expired context waits for active calls and prevents pending retries',async()=>{
 let pending=0,releasePending=-1,probes=0;
 await assert.rejects(runDubiasAutomatic({configuration:{concurrency:3,retries:1},transport:'codex',delay:async()=>{},request:async(path,body,method)=>{
 if(path.endsWith('/contexts'))return {context_id:'c',challenges:[1,2,3].map(id=>({id:String(id)}))};
 if(method==='DELETE'){releasePending=pending;return;}
 if(path.endsWith('/probe')){probes++;pending++;await new Promise(r=>setTimeout(r,body.challenge_id==='1'?1:20));pending--;const error=Error('expired');error.status=410;throw error;}
 }}),/expired/);
 assert.equal(releasePending,0);assert.equal(probes,3);
});
test('one expired context stops retries in other workers',async()=>{
 let probes=0;
 await assert.rejects(runDubiasAutomatic({configuration:{concurrency:3,retries:2},transport:'codex',delay:async()=>{},request:async(path,body)=>{
 if(path.endsWith('/contexts'))return {context_id:'c',challenges:[1,2,3].map(id=>({id:String(id)}))};
 if(path.endsWith('/probe')){probes++;await new Promise(r=>setTimeout(r,body.challenge_id==='1'?1:15));const e=Error('failed');if(body.challenge_id==='1')e.status=410;throw e;}
 }}));assert.equal(probes,3);
});

import {readFile} from 'node:fs/promises';
import vm from 'node:vm';

async function failedPreferencesPage(requestOverride, catalog=[]) {
 const nodes=new Map();
 const element=()=>({value:'',textContent:'',hidden:false,disabled:false,dataset:{},children:[],handlers:{},setAttribute(){},replaceChildren(...items){this.children=items;this.value=items[0]?.value || '';},append(...items){this.children.push(...items);},prepend(...items){this.children.unshift(...items);},addEventListener(name,handler){this.handlers[name]=handler;},querySelectorAll(){return [];},querySelector(){return element();}});
 const get=id=>{if(!nodes.has(id))nodes.set(id,element());return nodes.get(id);};
 const modeButton=element();modeButton.dataset.mode='api';
 const root={querySelector:selector=>get(selector.slice(1)),querySelectorAll:selector=>selector==='[data-mode]'?[modeButton]:[]};
 const calls=[],events={};let reloads=0;
 const context={document:{querySelector:()=>root,createElement:element},window:{addEventListener(name,handler){events[name]=handler;},location:{reload(){reloads++;}}},requestJSON:async(url,options)=>{calls.push({url,options});if(requestOverride)return requestOverride(url,options);if(options.method==='GET')throw Error('配置文件损坏');return {};},loadConnections:async()=>[],connectionModels:async()=>({models:catalog}),inspectConnection:async()=>({}),runDubiasAutomatic,renderDubiasResult,renderDubiasFailure,Option:function(text,value){return {text,value};},console};
 const source=(await readFile(new URL('../../modules/dubias/static/dubias.js',import.meta.url),'utf8')).replace(/^import .*;\r?\n/gm,'');
 const localSource=(await readFile(new URL('../../common/portal/static/js/local-runtime.mjs',import.meta.url),'utf8')).replace(/^export /gm,'');
 vm.runInNewContext(localSource+'\n'+source,context);
 await new Promise(resolve=>setImmediate(resolve));
 return {get,modeButton,calls,events,reloads:()=>reloads};
}

test('failed preferences GET prevents writes from start, mode switch and source save',async()=>{
 const page=await failedPreferencesPage();
 await page.get('start').onclick();
 await page.modeButton.onclick();
 page.get('source').value='https://example.test/bank';
 await page.get('save-source').onclick();
 assert.equal(page.calls.filter(call=>call.options.method==='PUT').length,0);
 assert.match(page.get('error').textContent,/配置/);
 assert.match(page.get('bank-error').textContent,/配置/);
});

test('zero valid samples keep a short summary and all per-challenge diagnostics',async()=>{
 let failure;
 try{await runDubiasAutomatic({configuration:{concurrency:3,retries:3},transport:'codex',delay:async()=>{},request:async(path)=>{
  if(path.endsWith('/contexts'))return {context_id:'c',challenges:[1,2,3].map(id=>({id:String(id)}))};
  if(path.endsWith('/probe'))throw Error('<upstream>'+ 'x'.repeat(900));
 }});}catch(error){failure=error;}
 assert.equal(failure.message,'没有获得有效回答。');
 assert.equal(failure.errors.length,12);
 const {renderDubiasFailure}=await import('../../modules/dubias/static/dubias-core.mjs');
 const html=renderDubiasFailure(failure);
 assert.match(html,/<details><summary>错误详情<\/summary>/);
 assert.ok(!html.includes('<details open'));
 assert.equal((html.match(/&lt;upstream&gt;/g)||[]).length,12);
 assert.ok(!html.slice(0,html.indexOf('<details>')).includes('upstream'));
});


test('page renders all-failed diagnostics in a closed details element',async()=>{
 const page=await failedPreferencesPage(async(url,options)=>{
  if(url.endsWith('/preferences'))return {schema_version:1,selected_mode:'api',modes:{},source:''};
  if(url.endsWith('/contexts'))return {context_id:'ctx',challenges:[1,2,3].map(id=>({id:String(id)}))};
  if(url.endsWith('/probe'))throw Error('<private diagnostic>');
 });
 await page.get('start').onclick();
 assert.equal(page.get('error').textContent,'');
 assert.equal(page.get('result').hidden,false);
 const html=page.get('result').innerHTML;
 assert.match(html,/没有获得有效回答。/);
 assert.match(html,/<details><summary>错误详情/);
 assert.ok(!html.includes('<details open'));
 assert.equal((html.match(/&lt;private diagnostic&gt;/g)||[]).length,3);
});

test('bank loading and updating show progress then restore prior list summary on failure',async()=>{
 let rejectRequest;
 const page=await failedPreferencesPage(async(url)=>{
  if(url.endsWith('/preferences'))throw Error('配置文件损坏');
  return new Promise((resolve,reject)=>{rejectRequest=reject;});
 });
 for(const [id,label] of [['refresh-bank','加载中…'],['update-bank','更新中…']]){
  page.get('bank-info').textContent='84 个模型';
  const pending=page.get(id).onclick();
  assert.equal(page.get('bank-info').textContent,label);
  rejectRequest(Error('network failure'));
  await pending;
  assert.equal(page.get('bank-info').textContent,'84 个模型');
  assert.equal(page.get('bank-details').open,false);
 }
});


test('persisted pageshow reloads the page without reviving the old instance',async()=>{
 const respond=async(url)=>{
  if(url.endsWith('/preferences'))return {schema_version:1,selected_mode:'api',modes:{},source:''};
  if(url.endsWith('/contexts'))return {context_id:'ctx',challenges:[{id:'1',expected_count:100}]};
  if(url.endsWith('/probe'))return {accepted:true,text:'1,2,3'};
  if(url.endsWith('/analyze'))return {analysis:{decision:'partial',used_outputs:1,results:[]}};
 };
 const old=await failedPreferencesPage(respond);
 old.events.pageshow?.({persisted:false});assert.equal(old.reloads(),0);
 old.events.pagehide();
 assert.equal(typeof old.events.pageshow,'function');
 old.events.pageshow({persisted:true});assert.equal(old.reloads(),1);
 await old.get('start').onclick();
 assert.equal(old.calls.filter(c=>c.url.endsWith('/probe')).length,0);
 const fresh=await failedPreferencesPage(respond);
 assert.equal(fresh.get('result').hidden,true);
 await fresh.get('start').onclick();
 assert.equal(fresh.calls.filter(c=>c.url.endsWith('/probe')).length,1);
 assert.equal(fresh.get('result').hidden,false);
 const analyze=fresh.calls.find(c=>c.url.endsWith('/analyze'));
 assert.deepEqual(JSON.parse(analyze.options.body).outputs,[{challenge_id:'1'}]);
});

test('bank update shows offline fallback feedback alongside the actual version',async()=>{
 const page=await failedPreferencesPage(async(url)=>{
  if(url.endsWith('/preferences'))throw Error('配置不可用');
  return {models:[{id:'m',name:'Model',family:'f',family_name:'Family'}],model_count:1,
   bank_built_at:'2026-12-22',update_source:'offline',update_message:'已使用内置离线包'};
 });
 await page.get('update-bank').onclick();
 assert.match(page.get('bank-info').textContent,/已使用内置离线包/);
 assert.match(page.get('bank-info').textContent,/2026-12-22/);
 assert.equal(page.get('bank-rows').children.length,1);
});


test('API catalog keeps first model selectable including a one-item catalog',async()=>{
 for(const catalog of [[{id:'first',label:'First'}],[{id:'first',label:'First'},{id:'second',label:'Second'}]]) {
  const page=await failedPreferencesPage(async()=>({schema_version:1,selected_mode:'api',modes:{},source:''}),catalog);
  page.get('model').value='custom';
  await page.get('models').onclick();
  const list=page.get('model-list');
  assert.equal(list.hidden,false);
  assert.equal(list.value,'');
  assert.equal(list.children[0].value,'');
  assert.equal(list.children[1].value,'first');
  assert.equal(page.get('model').value,'custom');
  list.value='first';list.handlers.change();
  assert.equal(page.get('model').value,'first');
 }
});

test('DSH Dubias page submits and remembers the selected model',async()=>{
 const page=await failedPreferencesPage(async(url,options)=>{
  if(url.endsWith('/preferences')) return {schema_version:1,selected_mode:'dsh',modes:{},source:''};
  if(url==='/common/runtime/dsh/status') return {available:true,path:'dsh.cmd',model:{provider:'gateway',model:'desktop'}};
  if(url==='/common/runtime/dsh/models') return {models:[{id:'first'},{id:'desktop',is_default:true}]};
  if(url.endsWith('/contexts')) throw Error('fixture stop after prepare');
  return {};
 });
 assert.equal(page.get('model-field').hidden,false);
 assert.equal(page.get('model').value,'desktop');
 page.get('model-list').value='first';
 page.get('model-list').handlers.change();
 await page.get('models').onclick();
 assert.equal(page.get('model').value,'first');
 assert.equal(page.calls.filter(call=>call.url==='/common/runtime/dsh/models').length,2);
 await page.get('start').onclick();
 const prepared=JSON.parse(page.calls.find(call=>call.url.endsWith('/contexts')).options.body);
 assert.equal(prepared.mode,'dsh');
 assert.equal(prepared.model,'first');
 const saved=JSON.parse(page.calls.find(call=>call.url.endsWith('/preferences') && call.options.method==='PUT').options.body);
 assert.equal(saved.modes.dsh.model,'first');
});

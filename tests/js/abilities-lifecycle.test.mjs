import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
import * as core from '../../modules/abilities/static/abilities-core.mjs';

const source = (await readFile(new URL('../../modules/abilities/static/abilities.js', import.meta.url), 'utf8'))
  .replace(/^import .*;\r?\n/gm, '');

const localSource=(await readFile(new URL('../../common/portal/static/js/local-runtime.mjs',import.meta.url),'utf8')).replace(/^export /gm,'');

class Element {
  constructor() {
    this.value = '';
    this.hidden = false;
    this.disabled = false;
    this.children = [];
    this.childNodes = this.children;
    this.handlers = new Map();
    this.parts = new Map();
  }
  addEventListener(name, handler) { this.handlers.set(name, handler); }
  setAttribute() {}
  prepend(...items) { this.children.unshift(...items); }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) {
    this.children = [...items];
    this.childNodes = this.children;
  }
  querySelector(name) {
    if (!this.parts.has(name)) this.parts.set(name, new Element());
    return this.parts.get(name);
  }
  dispatch(name, event = {}) { return this.handlers.get(name)?.(event); }
}

async function createPage({initialMode="api",runtimeRequest=null,wait=true,hook=null}={}) {
  const requests=[];
  const root = new Element();
  const window = new Element();
  let reloads = 0;
  let calls = 0;
  window.location = {reload() { reloads++; }};
  const buttons = ['api', 'codex', 'dsh'].map(mode => Object.assign(new Element(), {dataset: {mode}}));
  root.querySelectorAll = () => buttons;
  root.querySelector('#abilities-results').hidden = true;
  const connection = {id: 'test', name: 'Test', type: 'api', config: {protocol: 'chat_completions'}, defaults: {model: 'test-model'}};
  const question = {question_id: 'abilities-v1', prompt: 'fixed question'};
  const requestJSON = async (url, options = {}) => {
    requests.push({url,options});
    if(hook) { const result=hook(url,options); if(result!==undefined) return result; }
    if(url.startsWith('/common/runtime/')) return runtimeRequest ? runtimeRequest(url,options) : url.endsWith('models') ? {models:[{id:'first'},{id:'second'}]} : {available:true,path:'auto.exe'};
    if (url.endsWith('/preferences')) return {schema_version: 1, selected_factory:'candy', factory_options:{}, selected_mode: initialMode, modes: {api: {connection_id: 'test', rounds: 1, timeout: 600}}};
    if(url.endsWith('/factories')) return {factories:[{id:'candy',name:'糖果',parameters:[]},{id:'other',name:'其他',parameters:[]}]};
    if (url.endsWith('/questions')) return question;
    if (url.endsWith('/contexts')) return {context_id: 'batch', question, summary: {mode: 'api', model: 'test-model', connection_name: 'Test'}};
    if (url.endsWith('/probe')) {
      calls++;
      return {status: 'correct', answer: '<final-answer>21</final-answer>', final_answer: 21};
    }
    if (options.method === 'DELETE') return null;
    throw new Error(`Unexpected URL ${url}`);
  };
  const initialized=vm.runInNewContext(localSource+"\n"+source, {
    ...core, window, requestJSON,
    document: {querySelector: () => root, createElement: () => new Element()},
    Option: class extends Element { constructor(label, value) { super(); this.textContent = label; this.value = value; } },
    loadConnections: async () => [connection],
    connectionModels: async () => ({models: []}),
    inspectConnection: async () => ({available: true}),
    fetch: async (url,options) => {requests.push({url,options}); return {};},
  });
  if(wait) await initialized;
  return {
    initialized,requests,buttons,
    el: name => root.querySelector(`#abilities-${name}`),
    window,
    reloads: () => reloads,
    calls: () => calls,
    start: () => root.querySelector('#abilities-form').dispatch('submit', {preventDefault() {}}),
  };
}

test('BFCache restoration reloads the abilities document and a fresh page can start a new batch', async () => {
  const oldPage = await createPage();
  await oldPage.start();
  assert.equal(oldPage.calls(), 1);
  assert.equal(oldPage.el('results').hidden, false);
  oldPage.window.dispatch('pageshow', {persisted: false});
  assert.equal(oldPage.reloads(), 0);
  oldPage.window.dispatch('pagehide', {persisted: true});
  oldPage.window.dispatch('pageshow', {persisted: true});
  assert.equal(oldPage.reloads(), 1);
  assert.equal(oldPage.calls(), 1);

  // Navigation creates a fresh document and evaluates its module again.
  const freshPage = await createPage();
  assert.equal(freshPage.el('results').hidden, true);
  assert.equal(freshPage.el('start').disabled, false);
  await freshPage.start();
  assert.equal(freshPage.calls(), 1);
  assert.equal(freshPage.el('start').disabled, false);
  assert.equal(freshPage.el('results').hidden, false);
});


test('CLI page auto detects, keeps full catalog, and saves empty automatic override',async()=>{
 const page=await createPage({initialMode:'codex'});
 assert.equal(page.el('connection-field').hidden,true);
 assert.equal(page.el('connection').required,false);
 assert.equal(page.el('model').value,'first');
 assert.deepEqual(page.el('effort').children.map(item=>item.value),['low','medium','high','xhigh']);
 page.el('model').value='custom';
 await page.el('refresh-models').dispatch('click');
 assert.equal(page.el('models').children.length,3);
 assert.equal(page.el('model').value,'custom');
 await page.start();
 const prepared=page.requests.find(x=>x.url.endsWith('/contexts'));
 assert.equal(JSON.parse(prepared.options.body).path,'');
 assert.equal('connection_id' in JSON.parse(prepared.options.body),false);
});

test('DSH ability page displays, refreshes and submits the chosen model',async()=>{
 const page=await createPage({initialMode:'dsh',runtimeRequest:async(url)=>url.endsWith('models')?
   {models:[{id:'first'},{id:'desktop',is_default:true}]}:{available:true,path:'dsh.cmd',model:{provider:'gateway',model:'desktop'}}});
 assert.equal(page.el('model-field').hidden,false);
 assert.equal(page.el('model').value,'desktop');
 assert.equal(page.el('desktop').textContent,'提供方：gateway');
 page.el('models').value='first';
 page.el('models').dispatch('change');
 await page.el('refresh-models').dispatch('click');
 assert.equal(page.el('model').value,'first');
 assert.equal(page.requests.filter(x=>x.url==='/common/runtime/dsh/models').length,2);
 await page.start();
 const prepared=JSON.parse(page.requests.find(x=>x.url.endsWith('/contexts')).options.body);
 assert.equal(prepared.model,'first');
 assert.equal(prepared.mode,'dsh');
 assert.equal('reasoning_effort' in prepared,false);
 const saved=JSON.parse(page.requests.find(x=>x.url.endsWith('/preferences') && x.options.method==='PUT').options.body);
 assert.equal(saved.modes.dsh.model,'first');
});

test('slow CLI initialization cannot overwrite later API connection selection',async()=>{
 let release;
 const page=await createPage({initialMode:'codex',wait:false,runtimeRequest:()=>new Promise(resolve=>release=resolve)});
 await new Promise(resolve=>setImmediate(resolve));
 await page.buttons[0].dispatch('click');
 assert.equal(page.el('connection').value,'test');
 release({available:false}); await page.initialized;
 assert.equal(page.el('connection').value,'test');
});

test('starting repeated batches uses current preview and saves strict preferences',async()=>{
 const page=await createPage(); await page.start(); await page.start();
 assert.equal(page.requests.filter(x=>x.url.endsWith('/questions')).length,1);
 assert.equal(page.calls(),2);
 const saved=JSON.parse(page.requests.find(x=>x.options.method==='PUT').options.body);
 assert.deepEqual(Object.keys(saved).sort(),['factory_options','modes','schema_version','selected_factory','selected_mode']);
});
test('newer question wins and stale preview is released',async()=>{
 let resolve;
 const race=await createPage({hook:url=>{
  if(url.endsWith('/questions')) {
   if(!resolve) return new Promise(done=>resolve=done);
   return {question_id:'new',prompt:'new prompt'};
  }
 },wait:false});
 await new Promise(done=>setImmediate(done));
 race.el('factory').value='other'; await race.el('factory').dispatch('change');
 resolve({question_id:'old',prompt:'old prompt'}); await race.initialized;
 assert.equal(race.el('question').textContent,'new prompt');
 assert.ok(race.requests.some(x=>x.url.endsWith('/questions/old')&&x.options.method==='DELETE'));
 race.el('model').value='keep-model'; race.el('factory').value='candy'; await race.el('factory').dispatch('change');
 assert.equal(race.el('model').value,'keep-model');
});
test('question failure invalidates preview and disables start',async()=>{
 let fail=false;
 const page=await createPage({hook:url=>url.endsWith('/questions')&&fail?Promise.reject(new Error('unavailable')):undefined});
 fail=true; await page.el('refresh-question').dispatch('click');
 assert.equal(page.el('start').disabled,true);
 await page.start(); assert.equal(page.calls(),0);
});
test('leaving while preferences save prevents context and probes',async()=>{
 let resolve;
 const page=await createPage({hook:(url,options)=>options.method==='PUT'?new Promise(done=>resolve=done):undefined});
 const run=page.start(); page.window.dispatch('pagehide'); resolve({}); await run;
 assert.equal(page.requests.filter(x=>x.url.endsWith('/contexts')).length,0);
 assert.equal(page.calls(),0);
});
test('structured answers are visible JSON and preserve zero',async()=>{
 const page=await createPage({hook:url=>url.endsWith('/probe')?{status:'correct',final_answer:{value:0}}:undefined});
 await page.start(); assert.equal(page.el('rows').children[0].children[2].textContent,'{"value":0}');
});

test('running locks settings and stop finishes only active round',async()=>{
 let resolve;
 const page=await createPage({hook:url=>url.endsWith('/probe')?new Promise(done=>resolve=done):undefined});
 page.el('rounds').value='3'; const run=page.start();
 await new Promise(done=>setImmediate(done));
 assert.equal(page.el('settings').disabled,true);
 assert.equal(page.el('question-settings').disabled,true);
 assert.ok(page.buttons.every(button=>button.disabled));
 const before=page.requests.length;
 await page.el('refresh-question').dispatch('click'); assert.equal(page.requests.length,before);
 page.el('stop').dispatch('click'); resolve({status:'correct'}); await run;
 assert.equal(page.requests.filter(x=>x.url.endsWith('/probe')).length,1);
 assert.equal(page.el('question-settings').disabled,false);
});
test('departure during a probe releases preview/context and never starts another round',async()=>{
 let resolve;
 const page=await createPage({hook:url=>url.endsWith('/probe')?new Promise(done=>resolve=done):undefined});
 page.el('rounds').value='3'; const run=page.start(); await new Promise(done=>setImmediate(done));
 page.window.dispatch('pagehide'); resolve({status:'correct'}); await run;
 assert.equal(page.requests.filter(x=>x.url.endsWith('/probe')).length,1);
 assert.ok(page.requests.some(x=>x.url.endsWith('/questions/abilities-v1')&&x.options.method==='DELETE'));
 assert.ok(page.requests.some(x=>x.url.endsWith('/contexts/batch')&&x.options.method==='DELETE'));
});
test('descriptor parameters show conditionally and random seed stays blank while metadata preserves it',async()=>{
 const page=await createPage({hook:(url,options)=>{
  if(url.endsWith('/factories')) return {factories:[{id:'candy',name:'Any factory',parameters:[
   {name:'source',label:'出题方式',type:'select',default:'fixed',options:[{value:'fixed',label:'固定'},{value:'generated',label:'生成'}]},
   {name:'seed',label:'种子',type:'integer',default:null,min:0,max:99,visible_when:{source:'generated'}}
  ]}]};
  if(url.endsWith('/questions')) return {question_id:'seeded',factory_id:'candy',version:'1',prompt:'seeded question',parameters:{source:'generated',seed:42}};
 }});
 const [source,seed]=page.el('parameters').children;
 assert.equal(seed.hidden,true);
 source.children[1].value='generated'; await source.children[1].dispatch('change');
 assert.equal(seed.hidden,false); assert.equal(seed.children[1].value,'');
 assert.match(page.el('question-meta').textContent,/种子：42/);
 await page.start();
 const saved=JSON.parse(page.requests.find(x=>x.options.method==='PUT').options.body);
 assert.equal(saved.factory_options.candy.seed,null);
 seed.children[1].value='7'; await seed.children[1].dispatch('change');
 assert.equal(JSON.parse(page.requests.filter(x=>x.url.endsWith('/questions')).at(-1).options.body).params.seed,7);
});

test('question controls cannot issue requests before preferences are restored',async()=>{
 let resolve;
 const page=await createPage({wait:false,hook:url=>url.endsWith('/preferences')?new Promise(done=>resolve=done):undefined});
 await page.el('refresh-question').dispatch('click');
 assert.equal(page.requests.filter(x=>x.url.endsWith('/questions')).length,0);
 resolve({schema_version:1,selected_factory:'candy',factory_options:{},selected_mode:'api',modes:{}});
 await page.initialized;
 assert.equal(page.requests.filter(x=>x.url.endsWith('/questions')).length,1);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
import * as core from '../../modules/candy/static/candy-core.mjs';

const source = (await readFile(new URL('../../modules/candy/static/candy.js', import.meta.url), 'utf8'))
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

async function createPage({initialMode="api",runtimeRequest=null,wait=true}={}) {
  const requests=[];
  const root = new Element();
  const window = new Element();
  let reloads = 0;
  let calls = 0;
  window.location = {reload() { reloads++; }};
  const buttons = ['api', 'codex', 'dsh'].map(mode => Object.assign(new Element(), {dataset: {mode}}));
  root.querySelectorAll = () => buttons;
  root.querySelector('#candy-results').hidden = true;
  const connection = {id: 'test', name: 'Test', type: 'api', config: {protocol: 'chat_completions'}, defaults: {model: 'test-model'}};
  const question = {question_id: 'candy-v1', prompt: 'fixed question'};
  const requestJSON = async (url, options = {}) => {
    requests.push({url,options});
    if(url.startsWith('/common/runtime/')) return runtimeRequest ? runtimeRequest(url,options) : url.endsWith('models') ? {models:[{id:'first'},{id:'second'}]} : {available:true,path:'auto.exe'};
    if (url.endsWith('/preferences')) return {schema_version: 1, selected_mode: initialMode, modes: {api: {connection_id: 'test', rounds: 1, timeout: 600}}};
    if (url.endsWith('/question')) return question;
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
    fetch: async () => ({}),
  });
  if(wait) await initialized;
  return {
    initialized,requests,buttons,
    el: name => root.querySelector(`#candy-${name}`),
    window,
    reloads: () => reloads,
    calls: () => calls,
    start: () => root.querySelector('#candy-form').dispatch('submit', {preventDefault() {}}),
  };
}

test('BFCache restoration reloads the candy document and a fresh page can start a new batch', async () => {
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

test('slow CLI initialization cannot overwrite later API connection selection',async()=>{
 let release;
 const page=await createPage({initialMode:'codex',wait:false,runtimeRequest:()=>new Promise(resolve=>release=resolve)});
 await new Promise(resolve=>setImmediate(resolve));
 await page.buttons[0].dispatch('click');
 assert.equal(page.el('connection').value,'test');
 release({available:false}); await page.initialized;
 assert.equal(page.el('connection').value,'test');
});

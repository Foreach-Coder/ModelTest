import test from 'node:test';
import assert from 'node:assert/strict';
const moduleUrl = new URL('../../common/portal/static/js/local-runtime.mjs', import.meta.url);
test('local controller detects without connection and preserves automatic override', async () => {
 const {LocalRuntime}=await import(moduleUrl);
 const calls=[]; const states=[];
 const local=new LocalRuntime(async (url, options)=>{calls.push([url,JSON.parse(options.body)]); return url.endsWith('models') ? {models:[{id:'first'},{id:'preferred',is_default:true}]} : {available:true,path:'C:/auto.exe'};}, state=>states.push(state));
 await local.select('codex','');
 assert.equal(local.path,''); assert.equal(local.state.status.path,'C:/auto.exe');
 assert.equal(local.state.model,'preferred'); assert.equal(local.state.models.length,2);
 await local.check('C:/manual.exe'); assert.equal(local.path,'C:/manual.exe');
 await local.check(''); assert.equal(local.path,'');
 assert.ok(calls.every(([url])=>url.startsWith('/common/runtime/')));
});
test('mode and path changes discard old status and model responses',async()=>{
 const {LocalRuntime}=await import(moduleUrl); let release;
 const local=new LocalRuntime((url, options)=>JSON.parse(options.body).path==='old' ? new Promise(resolve=>release=resolve) : Promise.resolve(url.endsWith('models')?{models:[{id:'new'}]}:{available:true,path:'new'}),()=>{});
 const old=local.select('codex','old'); await local.select('dsh','new'); release({available:true,path:'old'}); await old;
 assert.equal(local.state.status.path,'new'); assert.equal(local.state.kind,'dsh'); assert.deepEqual(local.state.models,[{id:'new'}]);
});
test('a late catalog cannot replace the newer path catalog or explicit model',async()=>{
 const {LocalRuntime}=await import(moduleUrl); let release;
 const local=new LocalRuntime((url,options)=>{
   const {path}=JSON.parse(options.body);
   if(url.endsWith('status')) return Promise.resolve({available:true,path});
   if(path==='old') return new Promise(resolve=>release=resolve);
   return Promise.resolve({models:[{id:'new'},{id:'other'}]});
 },()=>{});
 const old=local.select('codex','old','custom');
 await new Promise(resolve=>setImmediate(resolve));
 await local.check('new');
 release({models:[{id:'stale'}]}); await old;
 assert.equal(local.state.models[0].id,'new');
 assert.equal(local.state.model,'custom');
 assert.equal(local.path,'new');
});

test('DSH lists and refreshes models while preserving the explicit selection', async()=>{
 const {LocalRuntime}=await import(moduleUrl); const calls=[];
 const local=new LocalRuntime(async(url)=>{
   calls.push(url);
   return url.endsWith('/models') ? {models:[{id:'first'},{id:'desktop',is_default:true}]} : {available:true,model:{provider:'gateway',model:'desktop'}};
 },()=>{});
 await local.select('dsh');
 assert.equal(local.state.model,'desktop');
 assert.equal(local.state.models.length,2);
 await local.refresh('first');
 assert.equal(local.state.model,'first');
 assert.deepEqual(calls,['/common/runtime/dsh/status','/common/runtime/dsh/models','/common/runtime/dsh/status','/common/runtime/dsh/models']);
});

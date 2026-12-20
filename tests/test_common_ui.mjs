import test from 'node:test';
import assert from 'node:assert/strict';
import {requestJSON} from '../common/portal/static/js/common.js';
test('request errors preserve HTTP status for module lifecycle decisions', async () => {
  globalThis.fetch = async () => ({status:409,ok:false,json:async()=>({error:'running',code:'busy'})});
  await assert.rejects(requestJSON('/test'), error => error.status===409 && error.details.code==='busy');
});
test('invalid JSON errors also preserve status', async () => {
  globalThis.fetch = async () => ({status:410,ok:false,json:async()=>{throw new Error('html');}});
  await assert.rejects(requestJSON('/test'), error => error.status===410);
});

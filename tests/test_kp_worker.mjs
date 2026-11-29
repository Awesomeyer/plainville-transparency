import assert from 'node:assert/strict';
import {webcrypto} from 'node:crypto';
import {createWorker} from '../hosting/kp-worker.mjs';
globalThis.crypto ??= webcrypto;
const bundle = {format:'kp-reader-1', files:{'/index.html':'original', '/static/site.css':'css',
  '/static/kp-hosted.js':'js', '/static/meetings.json':'[{"id":1}]',
  '/search/index.html':'search', '/corrections/index.html':'corrections',
  '/meetings/1/index.html':'meeting'}};
let stored = null; let writes = 0; let fail = false;
const bucket = {async get() { return stored && {async json() {return JSON.parse(stored);}}; },
  async put(key, value) { if(fail) throw new Error('storage unavailable'); stored=value; writes++; }};
const worker = createWorker(bundle);
const env = {KP_UPLOAD_TOKEN:'test-secret', BUCKET:bucket};
const call = (path, options={}) => worker.fetch(new Request('https://test.site'+path,options),env);
const upload = value => call('/__coverage/upload', {method:'PUT',
  headers:{Authorization:'Bearer test-secret','Content-Type':'application/json'},
  body:JSON.stringify(value)});
assert.equal((await call('/__coverage/status')).status,401);
assert.equal(await (await call('/')).text(),'original');
const changed = structuredClone(bundle); changed.files['/index.html']='updated';
const response = await upload(changed); assert.equal(response.status,200);
const receipt = await response.json(); assert.match(receipt.hash,/^[a-f0-9]{64}$/);
assert.equal(await (await call('/')).text(),'updated');
assert.equal((await (await upload(changed)).json()).unchanged,true);
assert.equal(writes,1);
const invalid = structuredClone(changed); delete invalid.files['/meetings/1/index.html'];
assert.equal((await upload(invalid)).status,400);
assert.equal(await (await call('/')).text(),'updated');
fail=true; const another=structuredClone(bundle); another.files['/index.html']='failed';
await assert.rejects(upload(another));
assert.equal(await (await call('/')).text(),'updated');
assert.equal((await call('/unknown')).status,404);
assert.equal((await call('/',{method:'POST'})).status,405);
const unsafe=structuredClone(bundle); unsafe.files['/.env']='secret';
assert.equal((await upload(unsafe)).status,400);
console.log('PASS: private writer auth, atomic replacement, idempotence, rejected/failed update preservation, readback and route safety');

// Execute the shipped dialog handlers with deterministic HTTP responses.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.resolve(__dirname, '../../../providers/multiACE-1.94/web/frontend/app.js'), 'utf8');
const start = source.indexOf('    async function writeSlotOverride(');
const end = source.indexOf('    let _lastActive', start);
assert(start >= 0 && end > start);

async function run(code, method, failure) {
  const calls = [];
  const picker = {ace: 1, slot: 2, color: '#330011', material: 'PLA'};
  const env = {
    API: '/api', picker, state: {mode: 'multi'}, dispIdx: n => n + 1,
    _confirmCmd: () => true, spoolIdForSlot: () => '', _spoolWriteBackFromPicker: async () => {},
    _pickerIdentityChanged: () => true, _pickerMatchesRfid: () => method === 'DELETE',
    fetch: async (url, req) => {
      assert.equal(req.method, method);
      calls.push('write');
      if (failure === 'network') throw new Error('offline');
      return {ok: !failure, status: failure ? 500 : 200,
              json: async () => failure ? {detail: 'disk full'} : {ok: true}};
    },
    closePicker: () => calls.push('close'), enqueue: () => calls.push('refresh'),
    loadSlot: () => calls.push('load'), reloadState: () => calls.push('state'),
  };
  await vm.runInNewContext(source.slice(start, end) + '\n' + code, env);
  if (failure) {
    assert.deepEqual(calls, ['write']);
    assert.equal(picker.error, failure === 'network' ? 'offline' : 'disk full');
  } else {
    assert.deepEqual(calls, ['write', 'close', 'refresh', 'load', 'state']);
  }
}
(async () => {
  for (const method of ['POST', 'DELETE']) {
    for (const error of [null, 'http', 'network']) await run('savePicker(true)', method, error);
  }
  await run('clearPickerOverride()', 'DELETE', 'http');
})().catch(error => { console.error(error); process.exitCode = 1; });

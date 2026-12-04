import assert from 'node:assert/strict';
import test from 'node:test';
import {canonical, createActualControlFixture, INTENT, json} from './control-fixture.mjs';
test('actual retirement requires the same actor as the independently registered durable intent before mutation',()=>{
 const r=createActualControlFixture(),before=structuredClone(r.rows);
 const reply=r.control('retire',{scope:r.knownScope,intent_digest:INTENT},{actor:'wp-user:8'});
 assert.equal(reply.code,'ACTUAL_CONTROL_HELD');assert.deepEqual(r.rows,before);
 assert.equal(r.remote.revision,1);assert.equal(r.mail.length,0);
 assert.equal(r.properties[r.context.actualNoCopyKey_(r.knownScope.request_id)],undefined);
});
test('separate actual algebra supplies no unauthorised retirement entry or null-intent path',()=>{
 const r=createActualControlFixture();assert.equal(typeof r.context.actualNoCopyRetire,'undefined');
 assert.throws(()=>r.context.actualNoCopyRetireLocked_(r.knownScope,null),/RETIREMENT_AUTHORITY_UNVERIFIED/);
 assert.equal(r.rows[1][6],'QUEUED');assert.equal(r.calls.length,0);
 assert.equal(typeof r.context.closedNoCopyRetire,'function','original guarded local capability remains intact');
});

test('a retained floor for different receiver bytes holds before mailbox or retirement work', () => {
  const priorSource = 'b'.repeat(64);
  const receiver = createActualControlFixture({
    mutateResponse(response) {
      if (response.operation === 'runtime.current') response.result.source_hash = priorSource;
    },
  });
  assert.notEqual(receiver.sourceHash, priorSource);
  const carried = canonical({...receiver.floor(), source_hash: priorSource});
  receiver.properties[receiver.context.ACTUAL_NO_COPY_FLOOR] = json(carried);
  receiver.metadata.splice(0, receiver.metadata.length, Object.keys(carried), Object.values(carried));

  const rows = structuredClone(receiver.rows);
  const properties = {...receiver.properties};
  const metadata = structuredClone(receiver.metadata);
  const inspection = receiver.control();
  const retirement = receiver.control('retire', {scope: receiver.knownScope, intent_digest: INTENT});

  assert.equal(inspection.code, 'ACTUAL_CONTROL_HELD');
  assert.equal(retirement.code, 'ACTUAL_CONTROL_HELD');
  assert.deepEqual(receiver.calls.map(call => call.operation), ['runtime.current', 'runtime.current']);
  assert.equal(receiver.remote.revision, 1);
  assert.deepEqual(receiver.rows, rows);
  assert.deepEqual(receiver.properties, properties);
  assert.deepEqual(receiver.metadata, metadata);
  assert.equal(receiver.mail.length, 0);
});

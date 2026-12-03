import assert from 'node:assert/strict';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {buildCurrent, sha} from '../build-private.mjs';
import {buildCurrentProbe} from '../current-probe.mjs';

const source = fileURLToPath(new URL('../../../../', import.meta.url));

test('CURRENT probe candidate changes only the synthetic test script and its manifest', () => {
    const baseline = buildCurrent(source);
    const candidate = buildCurrentProbe(source);
    assert.equal(baseline.files.size, 25);
    assert.equal(candidate.files.size, baseline.files.size);
    assert.deepEqual([...candidate.files.keys()], [...baseline.files.keys()]);
    const changed = [...baseline.files].filter(([path, bytes]) => !candidate.files.get(path).equals(bytes));
    assert.deepEqual(changed.map(([path]) => path).sort(), ['G39_BUILD.json', 'tests/native-history.php']);
    assert.deepEqual(candidate.manifest.expected_checks, baseline.manifest.expected_checks);
    assert.equal(candidate.manifest.expected_checks.length, 43);
    for (const field of ['production_authorized', 'provider_accepted', 'native_executed']) {
        assert.equal(candidate.manifest[field], false);
    }
    const fixture = candidate.files.get('tests/native-history.php');
    assert.deepEqual(candidate.manifest.files['tests/native-history.php'], {sha256: sha(fixture), bytes: fixture.length});
    const body = fixture.toString('utf8');
    assert.match(body, /get_row\('SELECT CONNECTION_ID\(\) AS connection_id, @@session.in_transaction AS in_transaction, /);
    assert.match(body, /last_error!==''\|\|!is_array\(\$session\)/);
    assert.match(body, /G39_SYNTHETIC_RECONNECT_NOT_REFUSED/);
    assert.match(body, /g39_exact_two_original_current_rounds_for_all256_partitions/);
    assert.deepEqual(buildCurrent(source).files, baseline.files);
});

test('CURRENT probe candidate requires the one reviewed source root', () => {
    assert.throws(() => buildCurrentProbe(source, {selectManifest: 'other'}), /G39_CURRENT_PROBE_EXACT_SOURCE_ROOT_REQUIRED/);
});

/** Prepare the reviewed single-read CURRENT probe for the synthetic lab. */
import {buildCurrent, sha} from './build-private.mjs';

const testPath = 'tests/native-history.php';
const buildPath = 'G39_BUILD.json';
const originalPin = {sha256: '6996c33beb1a03b56464f8e3c385b1951405aa669f4660cebd26e7884ec081aa', bytes: 30751};
const candidatePin = {sha256: 'c9b69040259dab0d48d0b68ae3d5109a9146ddf0f49517c9f98bb14cfbbfa3a5', bytes: 31056};
const manifestPin = 'c4c6204302b8ad5cdaddc7a56abf770a1a42c20f60fa82562acb1451d7f3c1b7';
const before = `    if(!$this->db->custodyIsActive()||$id===null||
       (string)$this->db->get_var('SELECT CONNECTION_ID()')!==$id||
       (string)$this->db->get_var('SELECT @@session.in_transaction')!=='1'||
       (string)$this->db->get_var('SELECT @@session.tx_isolation')!=='REPEATABLE-READ'||
       (string)$this->db->get_var('SELECT @@session.tx_read_only')!=='1')throw new RuntimeException('G39_SYNTHETIC_PARENT_READONLY_TRANSACTION_REQUIRED');
`;
const after = `    if(!$this->db->custodyIsActive()||$id===null)throw new RuntimeException('G39_SYNTHETIC_PARENT_READONLY_TRANSACTION_REQUIRED');
    $this->db->last_error='';
    $session=$this->db->get_row('SELECT CONNECTION_ID() AS connection_id, @@session.in_transaction AS in_transaction, '
       .'@@session.tx_isolation AS tx_isolation, @@session.tx_read_only AS tx_read_only', ARRAY_A);
    if($this->db->last_error!==''||!is_array($session)||
       (string)($session['connection_id']??'')!==$id||
       (string)($session['in_transaction']??'')!=='1'||
       ($session['tx_isolation']??null)!=='REPEATABLE-READ'||
       (string)($session['tx_read_only']??'')!=='1')throw new RuntimeException('G39_SYNTHETIC_PARENT_READONLY_TRANSACTION_REQUIRED');
`;

export function buildCurrentProbe(sourceRoot) {
    if (arguments.length !== 1) throw new Error('G39_CURRENT_PROBE_EXACT_SOURCE_ROOT_REQUIRED');
    const original = buildCurrent(sourceRoot);
    const previous = original.files.get(testPath);
    const source = previous.toString('utf8');
    if (previous.length !== originalPin.bytes || sha(previous) !== originalPin.sha256
        || source.split(before).length !== 2) throw new Error('G39_CURRENT_PROBE_PREIMAGE_CHANGED');
    const text = source.replace(before, after);
    const candidate = Buffer.from(text);
    if (candidate.length !== candidatePin.bytes || sha(candidate) !== candidatePin.sha256
        || text.split(after).length !== 2 || !Buffer.from(text.replace(after, before)).equals(previous)) {
        throw new Error('G39_CURRENT_PROBE_INVERSE_CHANGED');
    }
    const manifest = {...original.manifest, files: {...original.manifest.files, [testPath]: {...candidatePin}}};
    const build = Buffer.from(JSON.stringify(manifest, null, 2) + '\n');
    if (sha(build) !== manifestPin) throw new Error('G39_CURRENT_PROBE_MANIFEST_CHANGED');
    const files = new Map(original.files);
    files.set(testPath, candidate);
    files.set(buildPath, build);
    return {files, manifest};
}

import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {mkdirSync, mkdtempSync, readFileSync, rmdirSync, unlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {test} from 'node:test';
import {
  buildIndiaReceiptIntakeCandidate, INDIA_RECEIPT_INTAKE_ARCHIVE_SHA256, INDIA_RECEIPT_INTAKE_INPUTS,
} from './build-india-receipt-intake-candidate.mjs';

const archive = process.env.BSRE_INDIA_RECEIPT_INTAKE_TEST_ARCHIVE;
const php = process.env.BSRE_INDIA_RECEIPT_INTAKE_TEST_PHP || 'php';
const python = process.env.BSRE_INDIA_RECEIPT_INTAKE_TEST_PYTHON || 'python3';
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const outputs = {
  plugin: 'a9bfdb5bdc6f5ba9eb325f8f96a08f5b85b6f0ec139f771d9cef9820bb31bd3c',
  consent: '315c82d4cd1ff6f30de9ea61c264f7c9f4b7c6abf9f87ad2f73c6954e9a5117c',
  store: 'fafb9a3e52035bc070edd367a1b8df629724b71029084de872fb2dd33a697c49',
};

test('rejects unpinned India intake inputs without private files', () => {
  const stockFixture = readFileSync(new URL('../../staging-lab/fixtures/bsre-enquiries/bsre-enquiries.php', import.meta.url));
  assert.throws(() => buildIndiaReceiptIntakeCandidate({plugin: stockFixture, consent: '', store: ''}),
    /INDIA_RECEIPT_INTAKE_PREIMAGE_MISMATCH bsre-enquiries\.php/);
});

const fixture = String.raw`
namespace {
    class WP_REST_Request {
        public function __construct(private string $raw, private array $headers) {}
        public function get_body(): string { return $this->raw; }
        public function get_header($key): ?string { return $this->headers[$key] ?? null; }
    }
    class WP_REST_Response {
        public function __construct(public int $status, public array $body) {}
    }
}
namespace BSRE\IndiaReceiptRecovery {
    $case = json_decode($argv[2], true, 8, JSON_THROW_ON_ERROR);
    if (($case['hooks'] ?? '') !== 'no_proof') {
        function capture_scope(\WP_REST_Request $request, string $id, string $session): string {
            $GLOBALS['verified'][] = [$id, strlen($session)];
            if ($request->get_header('proof') === 'throws') throw new \RuntimeException('Synthetic verifier fault');
            return $request->get_header('proof') === 'valid' ? 'en-IN' : 'unverified';
        }
    }
    if (($case['hooks'] ?? '') !== 'no_mark') {
        function record_scope(string $id, string $fingerprint, int $created_at, int $connection_id): void {
            $db = $GLOBALS['wpdb'];
            $db->events[] = 'mark';
            if (!$db->in_transaction || $db->pendingRows[$id]['fingerprint'] !== $fingerprint
                || $db->pendingRows[$id]['created_at'] !== $created_at) throw new \LogicException('Unbound synthetic marker');
            if (($GLOBALS['case']['fault'] ?? '') === 'reconnect') {
                ++$db->connection;
                $db->in_transaction = false;
                throw new \RuntimeException('Synthetic reconnect rejects marker');
            }
            if ($connection_id !== $db->connection) throw new \LogicException('Wrong synthetic connection');
            $db->pendingMarkers[$id] = [$fingerprint, $created_at];
            if (in_array($GLOBALS['case']['fault'] ?? '', ['marker', 'rollback'], true)) {
                throw new \RuntimeException('Synthetic marker write failure');
            }
        }
    }
}
namespace BSRE\Enquiries {
    define('ABSPATH', $argv[1]);
    define('ARRAY_A', 1);
    define('BSRE_LEAD_HMAC_SECRET', str_repeat('a', 32));
    define('BSRE_LEAD_RECEIVER_URL', 'https://fixture.invalid/');
    if (array_key_exists('flag', $case)) define('BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED', $case['flag']);
    const COOKIE = '__Host-bsre_session';
    function add_action($hook, $callback) {}
    function wp_salt($scheme) { return str_repeat('s', 32); }
    function home_url($path) { return 'https://blackswanrealestate.ae' . $path; }
    function ready() { return true; }
    function same_origin_request($request) { return $request->get_header('origin') === home_url(''); }
    function client_address() { return '127.0.0.1'; }
    function limited($identifier, $seconds, $maximum) { return false; }
    function live_paths() { return ['off-plan' => '/enquire/off-plan/', 'resale' => '/enquire/resale/']; }
    function measurement_eligible($raw = '') { return true; }
    function get_option($name) { return $name === 'bsre_consent_schema_version' ? '2' : false; }
    function wp_json_encode($body, $flags) { return json_encode($body, $flags); }
    function response($status, $body) { return new \WP_REST_Response($status, $body); }
    function reply($status, $code, $retryable = false) { return response($status, ['code' => $code, 'retryable' => $retryable]); }
    function is_wp_error($value) { return true; }
    function send_envelope($url, $raw) {
        $wire = json_decode($raw, true, 10, JSON_THROW_ON_ERROR);
        $db = $GLOBALS['wpdb'];
        $attempt = $GLOBALS['sentRaw'];
        if ($wire !== envelope($attempt, BSRE_LEAD_HMAC_SECRET, (int) $wire['timestamp'])) {
            throw new \LogicException('Unchanged v1 body and signature required');
        }
        if ($db->in_transaction && ($GLOBALS['case']['fault'] ?? '') !== 'rollback') {
            throw new \LogicException('Unexpected open capture transaction');
        }
        $db->events[] = 'relay';
        return null;
    }

    final class NativeDatabaseFixture {
        public string $prefix = 'fixture_';
        public string $last_error = '';
        public bool $in_transaction = false;
        public int $connection = 77;
        public array $rows = [], $pendingRows = [], $markers = [], $pendingMarkers = [], $events = [];
        public function prepare($sql, ...$args) { return json_encode([$sql, $args], JSON_THROW_ON_ERROR); }
        public function get_var($sql) {
            if ($sql !== 'SELECT CONNECTION_ID()' || $this->in_transaction) throw new \LogicException($sql);
            $this->events[] = 'identity';
            return ($GLOBALS['case']['fault'] ?? '') === 'no_connection' ? null : (string) $this->connection;
        }
        public function query($sql) {
            switch ($sql) {
                case 'START TRANSACTION':
                    $this->events[] = 'start';
                    $this->in_transaction = true;
                    $this->pendingRows = $this->rows;
                    $this->pendingMarkers = $this->markers;
                    return 0;
                case 'COMMIT':
                    $this->events[] = 'commit';
                    $this->in_transaction = false;
                    $fault = $GLOBALS['case']['fault'] ?? '';
                    if ($this->connection === 77 && in_array($fault, ['commit_reconnect', 'commit_kept', 'commit_read_error'], true)) {
                        // WordPress reconnects and repeats COMMIT after the old connection rolls back.
                        ++$this->connection;
                        if ($fault === 'commit_kept') {
                            $this->rows = $this->pendingRows;
                            $this->markers = $this->pendingMarkers;
                        }
                        $this->pendingRows = $this->pendingMarkers = [];
                        return 0;
                    }
                    $this->rows = $this->pendingRows;
                    $this->markers = $this->pendingMarkers;
                    return 0;
                case 'ROLLBACK':
                    $this->events[] = 'rollback';
                    if (($GLOBALS['case']['fault'] ?? '') === 'rollback') return false;
                    $this->in_transaction = false;
                    $this->pendingRows = $this->pendingMarkers = [];
                    return 0;
            }
            [$query, $values] = json_decode($sql, true, 10, JSON_THROW_ON_ERROR);
            if (str_starts_with($query, 'UPDATE fixture_bsre_consent_captures SET delivery_pending=1')) {
                if (isset($this->rows[$values[0]])) $this->rows[$values[0]]['delivery_pending'] = 1;
                return 1;
            }
            if (!$this->in_transaction || !str_starts_with($query, 'INSERT IGNORE INTO fixture_bsre_consent_captures ')
                || count($values) !== 18 || str_contains($query, 'receipt_scope')) throw new \LogicException($query);
            $this->events[] = 'insert';
            if (isset($this->pendingRows[$values[0]])) return 0;
            $this->pendingRows[$values[0]] = ['request_id' => $values[0], 'fingerprint' => $values[1], 'created_at' => $values[11],
                'subject_key' => $values[2], 'original_revision' => $values[3], 'known' => $values[10], 'analytics' => $values[6],
                'ad_measurement' => $values[7], 'decision_version' => $values[4], 'click_capture_state' => $values[13], 'delivery_pending' => 0];
            return 1;
        }
        public function get_row($sql, $mode) {
            [$query, $values] = json_decode($sql, true, 10, JSON_THROW_ON_ERROR);
            if (str_starts_with($query, 'SELECT * FROM fixture_bsre_consent_state WHERE subject_key=')) {
                return ['subject_key' => $values[0], 'revision' => 8, 'receipt' => str_repeat('b', 32), 'analytics' => 1,
                    'ad_measurement' => 1, 'notice_version' => CONSENT_NOTICE_VERSION, 'uncertain' => 0, 'expires_at' => time() + 600];
            }
            if (!$this->in_transaction && $query === 'SELECT * FROM fixture_bsre_consent_captures WHERE request_id=%s') {
                $this->events[] = 'readback';
                if (($GLOBALS['case']['fault'] ?? '') === 'commit_read_error') $this->last_error = 'Synthetic read error';
                return $this->rows[$values[0]] ?? null;
            }
            if (!$this->in_transaction || !str_starts_with($query, 'SELECT * FROM fixture_bsre_consent_captures WHERE request_id=')) {
                throw new \LogicException($query);
            }
            $this->events[] = 'lock';
            return $this->pendingRows[$values[0]] ?? null;
        }
    }
    $root = $argv[1];
    $wpdb = new NativeDatabaseFixture();
    $verified = [];
    foreach (['includes/protocol.php', 'includes/consent.php', 'receive.php'] as $member) require $root . '/' . $member;
    if (!is_callable('BSRE\Enquiries\india_receipt_capture_scope')) throw new \LogicException('Missing intake capability');
    $id = '11111111-2222-4333-8444-555555555555';
    $session = str_repeat('0', 64);
    $_COOKIE[COOKIE] = $session;
    $role = $case['role'] ?? 'off_plan';
    $landing = $case['landing'] ?? ($role === 'resale' ? '/enquire/resale/' : '/enquire/off-plan/');
    $payload = ['request_id' => $id, 'role' => $role, 'landing_page' => home_url($landing),
        'name' => 'TEST Synthetic', 'phone' => '+10000000000', 'email' => '', 'country' => 'India', 'area' => 'Synthetic',
        'budget' => 'Synthetic', 'timeline' => 'Within 1 month', 'funding' => '', 'property_type' => 'Apartment',
        'contact_consent' => true, 'marketing_consent' => false, 'website' => '', 'started_at' => 9];
    $statuses = [];
    foreach ($case['attempts'] as $attempt) {
        $raw = json_encode($payload, JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR);
        if ($attempt['alter'] ?? false) $raw = str_replace('"Synthetic"', '"Changed"', $raw);
        $sentRaw = $raw;
        $headers = ['x-bsre-csrf' => csrf_token($session, time() - 4, wp_salt('auth')), 'origin' => home_url(''),
            'content-type' => 'application/json', 'x-bsre-consent-retry' => $attempt['retry'] ?? null,
            'proof' => $attempt['proof'] ?? null];
        if ($case['choice'] ?? false) {
            $_COOKIE[CONSENT_COOKIE] = consent_cookie_token(str_repeat('c', 32), time() + 300, wp_salt('auth'));
            $headers['x-bsre-consent-decision'] = str_repeat('b', 32);
        }
        $statuses[] = receive(new \WP_REST_Request($raw, $headers))->status;
    }
    $row = $wpdb->rows[$id] ?? null;
    echo json_encode(['statuses' => $statuses, 'events' => $wpdb->events, 'verified' => count($verified),
        'markers' => count($wpdb->markers), 'rows' => count($wpdb->rows), 'known' => $row['known'] ?? null,
        'analytics' => $row['analytics'] ?? null, 'pending' => $row['delivery_pending'] ?? null,
        'same_marker' => ($wpdb->markers[$id] ?? null) === [$row['fingerprint'] ?? '', $row['created_at'] ?? 0]], JSON_THROW_ON_ERROR);
}
`;

function invoke(command, args, options = {}) {
  const result = spawnSync(command, args, {encoding: 'utf8', timeout: 10000, ...options});
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr || result.stdout);
  return result.stdout;
}

test('exact stock members preserve generic v1 intake and stage only fresh India scope', {
  skip: archive ? false : 'Set BSRE_INDIA_RECEIPT_INTAKE_TEST_ARCHIVE to the pinned private stock zip.',
}, async t => {
  assert.equal(hash(readFileSync(archive)), INDIA_RECEIPT_INTAKE_ARCHIVE_SHA256);
  const readArchive = [
    'import base64,json,sys,zipfile',
    'with zipfile.ZipFile(sys.argv[1]) as z:',
    ' print(json.dumps({k:base64.b64encode(z.read("bsre-enquiries/"+p)).decode() for k,p in json.loads(sys.argv[2]).items()}))',
  ].join('\n');
  const names = {...Object.fromEntries(Object.entries(INDIA_RECEIPT_INTAKE_INPUTS).map(([key, value]) => [key, value.name])), protocol: 'includes/protocol.php'};
  const encoded = JSON.parse(invoke(python, ['-B', '-c', readArchive, archive, JSON.stringify(names)]));
  const inputs = Object.fromEntries(Object.entries(encoded).map(([key, value]) => [key, Buffer.from(value, 'base64')]));
  const mounted = buildIndiaReceiptIntakeCandidate(inputs);
  assert.deepEqual(Object.fromEntries(Object.entries(mounted).map(([key, value]) => [key, hash(value)])), outputs);
  for (const [key, pin] of Object.entries(INDIA_RECEIPT_INTAKE_INPUTS)) {
    assert.throws(() => buildIndiaReceiptIntakeCandidate({...inputs, [key]: Buffer.concat([inputs[key], Buffer.from('\n')])}),
      error => error.message === `INDIA_RECEIPT_INTAKE_PREIMAGE_MISMATCH ${pin.name}`);
  }

  const root = mkdtempSync(join(tmpdir(), 'bsre-india-intake-mount-'));
  const files = [];
  function store(name, data) { writeFileSync(join(root, name), data); files.push(name); }
  const proof = {proof: 'valid'};
  const plain = ['start', 'insert', 'lock', 'commit', 'relay'];
  const eligible = ['identity', 'start', 'insert', 'lock', 'mark', 'commit', 'identity', 'relay'];
  const cases = [
    ['valid scope plus existing consent evidence', {choice: true}, [proof], eligible, 1, 1, 1, [503], 1],
    ['generic lead without proof', {}, [{}], plain, 1, 0, 1],
    ['verifier failure preserves ordinary intake', {}, [{proof: 'throws'}], plain, 1, 0, 1],
    ['legacy disabled flag', {flag: false}, [proof], plain, 0, 0, 1],
    ['legacy string flag', {flag: 'true'}, [proof], plain, 0, 0, 1],
    ['legacy absent flag', {flag: null}, [proof], plain, 0, 0, 1],
    ['missing proof hook', {hooks: 'no_proof'}, [proof], plain, 0, 0, 1],
    ['missing marker hook', {hooks: 'no_mark'}, [proof], plain, 1, 0, 1],
    ['valid resale lead cannot claim India scope', {role: 'resale'}, [proof], plain, 0, 0, 1],
    ['India alias cannot replace the canonical v1 landing field', {landing: '/off-plan-dubai-en-in/'}, [proof], [], 0, 0, 0, [400]],
    ['explicit retry cannot create scope', {}, [{...proof, retry: '1'}], plain, 0, 0, 1],
    ['fresh proof on an existing unmarked row cannot add scope', {}, [{}, proof],
      [...plain, 'identity', ...plain.slice(0, -1), 'identity', 'relay'], 2, 0, 1, [503, 503]],
    ['valid existing scope survives exact-body retry', {}, [proof, {retry: '1'}], [...eligible, ...plain], 1, 1, 1, [503, 503]],
    ['proof cannot revise a marked row with a different v1 body', {}, [proof, {...proof, alter: true}],
      [...eligible, 'identity', 'start', 'insert', 'lock', 'rollback'], 2, 1, 1, [503, 409]],
    ['optional mark failure rolls back before plain capture and single relay', {fault: 'marker'}, [proof],
      [...eligible.slice(0, 5), 'rollback', ...plain], 1, 0, 1],
    ['reconnected mark throws and leaves an unmarked capture after safe rollback', {fault: 'reconnect'}, [proof],
      [...eligible.slice(0, 5), 'rollback', ...plain], 1, 0, 1],
    ['replayed COMMIT after reconnect restages the same receipt before relay', {fault: 'commit_reconnect', choice: true}, [proof],
      [...eligible.slice(0, -1), 'readback', ...eligible], 1, 1, 1, [503], 1],
    ['lost COMMIT acknowledgement keeps the existing marked receipt', {fault: 'commit_kept', choice: true}, [proof],
      [...eligible.slice(0, -1), 'readback', 'relay'], 1, 1, 1, [503], 1],
    ['unverifiable COMMIT stops staging and preserves the normal relay', {fault: 'commit_read_error', choice: true}, [proof],
      [...eligible.slice(0, -1), 'readback', 'relay'], 1, 0, 0],
    ['unconfirmed rollback forbids a second staging transaction', {fault: 'rollback'}, [proof],
      [...eligible.slice(0, 5), 'rollback', 'relay'], 1, 0, 0],
    ['unknown connection identity preserves ordinary intake', {fault: 'no_connection'}, [proof], ['identity', ...plain], 1, 0, 1],
  ];
  try {
    mkdirSync(join(root, 'includes'));
    for (const [key, name] of Object.entries(names)) {
      store(name, key === 'protocol' ? inputs.protocol : mounted[key]);
      assert.match(invoke(php, ['-n', '-l', join(root, name)]), /No syntax errors detected/);
    }
    const start = mounted.plugin.indexOf('function india_receipt_capture_scope(');
    const end = mounted.plugin.indexOf('/** Google Apps Script returns a redirect', start);
    assert.ok(start > 0 && end > start);
    store('receive.php', '<?php\nnamespace BSRE\\Enquiries;\n' + mounted.plugin.slice(start, end));
    store('fixture.php', '<?php\n' + fixture);
    for (const [name, config, attempts, events, verified, markers, rows, statuses = [503], known = 0] of cases) {
      await t.test(name, () => {
        const options = {flag: true, ...config, attempts};
        if (options.flag === null) delete options.flag;
        const result = JSON.parse(invoke(php, ['-n', join(root, 'fixture.php'), root, JSON.stringify(options)]));
        assert.deepEqual(result, {events, statuses, verified, markers, rows, known: rows ? known : null,
          analytics: rows ? known : null, pending: rows ? 1 : null, same_marker: markers === 1});
      });
    }
  } finally {
    for (const file of files.reverse()) unlinkSync(join(root, file));
    rmdirSync(join(root, 'includes'));
    rmdirSync(root);
  }
});

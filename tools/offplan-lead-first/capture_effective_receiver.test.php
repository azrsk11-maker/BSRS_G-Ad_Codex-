<?php
/** Test the digest collector on the reviewed WordPress plugin and a synthetic database. */

use function BSRE\OffplanInventory\capture_cli;

const ORIGIN = 'https://blackswanrealestate.ae';
const GLOBAL_RECEIVER = 'https://script.google.com/macros/s/SYNTHETIC_GLOBAL_NOT_DEPLOYED/exec';
const LOCAL_RECEIVER = 'https://script.google.com/macros/s/SYNTHETIC_LOCAL_NOT_DEPLOYED/exec';
const FIXTURE_SECRET = 'SYNTHETIC_SIGNING_SECRET_SHOULD_NOT_APPEAR';
const PLUGINS = __DIR__ . '/../staging-lab/fixtures';
const PLUGIN = PLUGINS . '/bsre-enquiries';
const TEST_CASES = [
    'global' => '',
    'namespace-wins' => '',
    'missing' => 'Receiver URL setting is unavailable.',
    'namespace-only' => 'Receiver URL setting is unavailable.',
    'wrong-host' => 'Receiver URL setting has an unexpected shape.',
    'non-string' => 'Receiver URL setting has an unexpected shape.',
    'wrong-namespace-shape' => 'Receiver URL setting has an unexpected shape.',
    'effective-home' => 'Wrong site for receiver binding readback.',
    'effective-siteurl' => 'Wrong site for receiver binding readback.',
    'stored-home' => 'Wrong site for receiver binding readback.',
    'stored-siteurl' => 'Wrong site for receiver binding readback.',
    'duplicate-option' => 'Wrong site for receiver binding readback.',
    'unloaded' => 'Expected the reviewed receiver code to be loaded.',
    'wrong-plugin-path' => 'Expected reviewed receiver code in the plugin directory.',
    'changed-entry-bytes' => 'Expected reviewed receiver code in the plugin directory.',
    'nontransactional' => 'Expected transactional WordPress tables.',
    'connection-changed' => 'Database snapshot ended during readback.',
];

function verify_test(bool $condition, string $failure): void {
    if (!$condition) {
        throw new LogicException($failure);
    }
}

// Register callbacks without running activation, admin, cron or REST hooks.
function add_action(...$arguments): void {}
function add_filter(...$arguments): void {}
function register_activation_hook(...$arguments): void {}
function is_ssl(): bool { return false; }
function is_multisite(): bool { return false; }
function wp_using_ext_object_cache(): bool { return false; }
function home_url(): string {
    return $GLOBALS['receiver_case'] === 'effective-home' ? 'https://other.invalid' : ORIGIN;
}
function site_url(): string {
    return $GLOBALS['receiver_case'] === 'effective-siteurl' ? 'https://other.invalid' : ORIGIN;
}
function wp_remote_post(...$arguments): never {
    throw new LogicException('A receiver request was attempted.');
}
function wp_remote_get(...$arguments): never {
    throw new LogicException('A receiver request was attempted.');
}
function wp_mail(...$arguments): never {
    throw new LogicException('A mail attempt was made.');
}

final class ReceiverSnapshotDatabase {
    public string $posts = 'fixture_posts';
    public string $postmeta = 'fixture_postmeta';
    public string $options = 'fixture_options';
    public string $last_error = '';
    public bool $transaction = false;
    public array $actions = [];

    public function __construct(private string $scenario) {}

    public function prepare(string $query, ...$arguments): string {
        return vsprintf($query, $arguments);
    }

    public function query(string $query): int {
        $this->actions[] = $query;
        if ($query === 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') {
            return 0;
        }
        if ($query === 'START TRANSACTION READ ONLY, WITH CONSISTENT SNAPSHOT') {
            $this->transaction = true;
            return 0;
        }
        if ($query === 'ROLLBACK') {
            $this->transaction = false;
            return 0;
        }
        throw new LogicException('Unexpected SQL command in the read-only collector.');
    }

    public function get_var(string $query): string {
        if ($query === 'SELECT @@in_transaction') {
            return $this->transaction ? '1' : '0';
        }
        if ($query === 'SELECT CONNECTION_ID()') {
            return $this->transaction && $this->scenario === 'connection-changed' ? '62' : '61';
        }
        throw new LogicException('Unexpected scalar SQL read.');
    }

    public function get_results(string $query, string $format): array {
        verify_test($this->transaction && $format === ARRAY_A, 'Read outside the guarded snapshot.');
        if (str_contains($query, 'information_schema.TABLES')) {
            $engine = $this->scenario === 'nontransactional' ? 'MyISAM' : 'InnoDB';
            return [['ENGINE' => $engine], ['ENGINE' => 'InnoDB'], ['ENGINE' => 'InnoDB']];
        }
        verify_test(preg_replace('/\s+/', ' ', trim($query)) ===
            "SELECT option_name, option_value FROM fixture_options WHERE option_name IN ('home','siteurl')",
            'The collector read settings outside the two site identity options.');
        return [
            ['option_name' => 'home', 'option_value' => $this->scenario === 'stored-home' ? 'https://other.invalid' : ORIGIN],
            ['option_name' => $this->scenario === 'duplicate-option' ? 'home' : 'siteurl',
                'option_value' => $this->scenario === 'stored-siteurl' ? 'https://other.invalid' : ORIGIN],
        ];
    }
}

function exercise_receiver(string $case, string $plugins = PLUGINS): void {
    $GLOBALS['receiver_case'] = $case;
    define('ABSPATH', __DIR__ . '/');
    define('ARRAY_A', 'ARRAY_A');
    define('WP_PLUGIN_DIR', $case === 'wrong-plugin-path' ? __DIR__ : $plugins);
    define('BSRE_LEAD_HMAC_SECRET', FIXTURE_SECRET);
    if ($case !== 'missing' && $case !== 'namespace-only') {
        define('BSRE_LEAD_RECEIVER_URL', match ($case) {
            'wrong-host' => 'https://unowned.invalid/macros/s/SYNTHETIC_NOT_DEPLOYED/exec',
            'non-string' => 1,
            default => GLOBAL_RECEIVER,
        });
    }
    if (in_array($case, ['namespace-wins', 'namespace-only', 'wrong-namespace-shape'], true)) {
        define('BSRE\Enquiries\BSRE_LEAD_RECEIVER_URL',
            $case === 'wrong-namespace-shape' ? LOCAL_RECEIVER . '?extra=1' : LOCAL_RECEIVER);
    }
    verify_test(hash_file('sha256', PLUGIN . '/bsre-enquiries.php') ===
        '9a0bd37545bd0da326d592bae7ac78eff0a8b79085bd4b1542d65289d627855b',
        'Checked-in 0.2.12 entrypoint differs from the pinned hosted artifact.');
    verify_test(hash_file('sha256', PLUGIN . '/includes/protocol.php') ===
        '347fb027ff4f5288fcd0844e67ad7f6b6aa971ba3460952d90bbec2d23737e54',
        'Checked-in 0.2.12 protocol differs from the pinned hosted artifact.');
    if ($case !== 'unloaded') {
        require PLUGIN . '/bsre-enquiries.php';
    }
    require __DIR__ . '/capture_native_draft_inventory.php';
    $database = new ReceiverSnapshotDatabase($case);
    $wanted_error = TEST_CASES[$case];
    $before = time();
    ob_start();
    try {
        $result = capture_cli($database, ['receiver-binding']);
        verify_test($wanted_error === '', 'A held case emitted a receipt.');
        $observed = $result['observed_at_utc'] ?? '';
        $instant = DateTimeImmutable::createFromFormat('!Y-m-d\TH:i:s\Z', $observed, new DateTimeZone('UTC'));
        verify_test($instant instanceof DateTimeImmutable && $instant->format('Y-m-d\TH:i:s\Z') === $observed
            && $instant->getTimestamp() >= $before && $instant->getTimestamp() <= time(), 'Receipt time is invalid.');
        verify_test(count($result) === 5 && $result == [
            'schema' => 'bsre.offplan.wordpress-effective-receiver-capture.v1',
            'site_origin' => ORIGIN,
            'setting' => 'BSRE_LEAD_RECEIVER_URL',
            'receiver_url_sha256' => hash('sha256', $case === 'namespace-wins' ? LOCAL_RECEIVER : GLOBAL_RECEIVER),
            'observed_at_utc' => $observed,
        ], 'Receipt fields or digest differ from the exact contract.');
    } catch (RuntimeException $error) {
        verify_test($wanted_error !== '' && $error->getMessage() === $wanted_error, 'Unexpected collector error.');
    } finally {
        $stdout = ob_get_clean();
    }
    verify_test($stdout === '', 'The collector wrote output outside the result.');
    verify_test($database->actions === [
        'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ', 'START TRANSACTION READ ONLY, WITH CONSISTENT SNAPSHOT', 'ROLLBACK',
    ] && !$database->transaction, 'The collector changed SQL scope or failed to close the snapshot.');
}

function exercise_changed_receiver_file(): void {
    $root = sys_get_temp_dir() . '/bsre-receiver-' . bin2hex(random_bytes(12));
    $plugin = $root . '/bsre-enquiries';
    $entry = $plugin . '/bsre-enquiries.php';
    verify_test(mkdir($root, 0700), 'Could not create the isolated wrong-source directory.');
    try {
        $source = file_get_contents(PLUGIN . '/bsre-enquiries.php');
        verify_test(is_string($source) && mkdir($plugin, 0700) &&
            file_put_contents($entry, $source . "\n") === strlen($source) + 1, 'Could not create the changed fixture.');
        exercise_receiver('changed-entry-bytes', $root);
    } finally {
        if (is_file($entry)) unlink($entry);
        if (is_dir($plugin)) rmdir($plugin);
        rmdir($root);
    }
}

if (count($argv) === 3 && $argv[1] === '--case') {
    verify_test(array_key_exists($argv[2], TEST_CASES), 'Unknown fixture case.');
    if ($argv[2] === 'changed-entry-bytes') {
        exercise_changed_receiver_file();
    } else {
        exercise_receiver($argv[2]);
    }
    echo "PASS\n";
    exit(0);
}

foreach (array_keys(TEST_CASES) as $case) {
    // Isolate the immutable PHP constants per case and disable child PHP transports.
    $process = proc_open([
        PHP_BINARY, '-n', '-d', 'allow_url_fopen=0', '-d', 'allow_url_include=0', '-d',
        'disable_functions=curl_exec,curl_multi_exec,fsockopen,pfsockopen,stream_socket_client,socket_create,socket_connect,'
            . 'ftp_connect,mail,exec,shell_exec,system,passthru,proc_open,popen',
        __FILE__, '--case', $case,
    ], [1 => ['pipe', 'w'], 2 => ['pipe', 'w']], $pipes);
    verify_test(is_resource($process), 'Could not start an isolated PHP fixture.');
    $out = stream_get_contents($pipes[1]);
    $err = stream_get_contents($pipes[2]);
    fclose($pipes[1]);
    fclose($pipes[2]);
    verify_test(proc_close($process) === 0 && trim($out) === 'PASS' && $err === '', 'Receiver fixture failed: ' . $case);
}
echo json_encode(['effective_receiver_checks_passed' => count(TEST_CASES)], JSON_THROW_ON_ERROR), PHP_EOL;

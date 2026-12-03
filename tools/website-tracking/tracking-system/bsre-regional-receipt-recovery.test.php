<?php
declare(strict_types=1);

namespace BSRE\Enquiries {
    function fixture_mounts(bool $regional): void {
        function owned_parent_uae_receipt_recovery(array $binding): array { return []; }
        if ($regional) {
            function owned_parent_regional_receipt_recovery(array $binding, array $google): array { return []; }
        }
    }
    function offplan_country_rest_suffix(string $path, string $operation): string {
        return '/offplan-country/' . trim($path, '/') . '/' . $operation;
    }
}

namespace {
    const UAE_LOADER = 'bsre-uae-receipt-recovery.php';
    const REGIONAL_LOADER = 'bsre-regional-receipt-recovery.php';
    const REGIONAL_SIDECAR = 'regional-receipt-recovery-wordpress.php';
    const SHARED_DIR = 'bsre-uae-receipt-recovery';
    const SHARED_MEMBERS = ['receipt-recovery-wordpress.php', 'receipt-recovery.php', 'receipt-status.php', REGIONAL_SIDECAR];
    const REGIONAL_PATHS = ['/off-plan-dubai-fr-fr/' => 'fr-FR', '/off-plan-dubai-zh-hant-tw/' => 'zh-Hant-TW'];
    const PAID_PATHS = ['/off-plan-dubai-de-de/' => 'de-DE', '/off-plan-dubai-en-de/' => 'en-DE',
        '/off-plan-dubai-en-fr/' => 'en-FR', '/off-plan-dubai-en-tw/' => 'en-TW'];

    function add_action(string $hook, callable|string $callback, int $priority = 10): void {
        $GLOBALS['hooks'][$hook][] = [$callback, $priority];
    }
    function has_action(string $hook, string $callback): int|false {
        foreach ($GLOBALS['hooks'][$hook] ?? [] as [$registered, $priority]) {
            if ($registered === $callback) return $priority;
        }
        return false;
    }
    function home_url(string $path): string { return $GLOBALS['home']; }
    function register_rest_route(string $namespace, string $path, array $details): void {
        $key = "$namespace$path";
        if (isset($GLOBALS['routes'][$key]) || $details['methods'] !== 'POST') throw new RuntimeException('Incorrect route registration');
        $GLOBALS['routes'][$key] = true;
    }

    function exercise(string $directory, array $case): void
    {
        define('ABSPATH', $directory);
        define('BSRE\Enquiries\PLUGIN_VERSION', $case['version'] ?? '0.2.35');
        define('BSRE\Enquiries\OFFPLAN_COUNTRY_PATHS', REGIONAL_PATHS + PAID_PATHS + ['/off-plan-dubai-ar-ae/' => 'ar-AE']);
        if (array_key_exists('regional', $case)) define('BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED', $case['regional']);
        if (array_key_exists('uae', $case)) define('BSRE_UAE_RECEIPT_RECOVERY_REVIEW_ENABLED', $case['uae']);
        if (array_key_exists('paid', $case)) define('BSRE_PAID_LOCALE_RECEIPT_RECOVERY_REVIEW_ENABLED', $case['paid']);
        BSRE\Enquiries\fixture_mounts($case['mount'] ?? true);
        $GLOBALS['home'] = $case['home'] ?? 'https://blackswanrealestate.ae/';
        $GLOBALS['hooks'] = [];
        $GLOBALS['routes'] = ['bsre/v1/lead' => true];

        // Same order as these MU filenames, so both load the same PHP sidecar path.
        require "$directory/" . REGIONAL_LOADER;
        require "$directory/" . UAE_LOADER;
        foreach ($GLOBALS['hooks']['plugins_loaded'] ?? [] as [$callback]) {
            $callback();
            $callback();
        }
        foreach ($GLOBALS['hooks']['rest_api_init'] ?? [] as [$callback]) $callback();
        $expected = ['bsre/v1/lead'];
        foreach (['proof', 'status'] as $operation) {
            if ($case['expected_uae'] ?? false) $expected[] = "bsre/v1/receipt-recovery/$operation";
            if ($case['expected_regional'] ?? false) {
                foreach (array_keys(REGIONAL_PATHS) as $path) {
                    $expected[] = 'bsre/v1' . BSRE\Enquiries\offplan_country_rest_suffix($path, "receipt-recovery/$operation");
                }
            }
            if ($case['expected_paid'] ?? false) {
                foreach (array_keys(PAID_PATHS) as $path) {
                    $expected[] = 'bsre/v1' . BSRE\Enquiries\offplan_country_rest_suffix($path, "receipt-recovery/$operation");
                }
            }
        }
        $actual = array_keys($GLOBALS['routes']);
        sort($expected);
        sort($actual);
        if ($actual !== $expected || defined('BSRE_RECEIPT_STATUS_ENABLED')) throw new RuntimeException('Incorrect combined scope or upstream authority');
    }

    if (($argv[1] ?? '') === '--fixture') {
        exercise($argv[2], json_decode(stream_get_contents(STDIN), true, 16, JSON_THROW_ON_ERROR));
        return;
    }

    $cases = [
        [],
        ['regional' => true, 'expected_regional' => true],
        ['uae' => true, 'expected_uae' => true],
        ['regional' => true, 'uae' => true, 'expected_regional' => true, 'expected_uae' => true],
        ['paid' => true],
        ['regional' => true, 'paid' => 'true', 'expected_regional' => true],
        ['regional' => true, 'paid' => true, 'expected_regional' => true, 'expected_paid' => true],
        ['regional' => true, 'uae' => true, 'paid' => true,
            'expected_regional' => true, 'expected_uae' => true, 'expected_paid' => true],
        ['regional' => true, 'uae' => true, 'mount' => false, 'expected_uae' => true],
        ['regional' => 'true', 'uae' => true, 'expected_uae' => true],
        ['regional' => true, 'uae' => true, 'home' => 'https://different.invalid/'],
        ['regional' => true, 'uae' => true, 'version' => '0.2.12'],
        ['regional' => true, 'uae' => true, 'missing' => REGIONAL_SIDECAR, 'expected_uae' => true],
    ];
    foreach ($cases as $case) {
        $directory = sys_get_temp_dir() . '/bsre-regional-loader-' . bin2hex(random_bytes(8));
        if (!mkdir($directory)) throw new RuntimeException('Cannot create loader fixture');
        $shared = "$directory/" . SHARED_DIR;
        $files = [];
        try {
            if (!mkdir($shared)) throw new RuntimeException('Cannot create shared sidecar fixture');
            $targets = [UAE_LOADER => $directory, REGIONAL_LOADER => $directory]
                + array_fill_keys(SHARED_MEMBERS, $shared);
            foreach ($targets as $member => $target) {
                if ($member === ($case['missing'] ?? null)) continue;
                $path = "$target/$member";
                if (!copy(__DIR__ . "/$member", $path)) throw new RuntimeException("Cannot copy $member");
                $files[] = $path;
            }
            $process = proc_open([PHP_BINARY, '-n', __FILE__, '--fixture', $directory],
                [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['redirect', 1]], $pipes);
            if (!is_resource($process)) throw new RuntimeException('Cannot start fixture');
            fwrite($pipes[0], json_encode($case, JSON_THROW_ON_ERROR));
            fclose($pipes[0]);
            $output = stream_get_contents($pipes[1]);
            fclose($pipes[1]);
            if (proc_close($process) !== 0 || $output !== '') throw new RuntimeException($output);
        } finally {
            foreach ($files as $file) unlink($file);
            if (is_dir($shared)) rmdir($shared);
            rmdir($directory);
        }
    }
    echo json_encode(['regional_receipt_mu_loader' => 'PASS', 'cases' => count($cases)], JSON_THROW_ON_ERROR) . PHP_EOL;
}

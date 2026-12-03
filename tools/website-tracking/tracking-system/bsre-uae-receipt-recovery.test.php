<?php
declare(strict_types=1);

namespace BSRE\Enquiries {
    function define_fixture_mount(): void
    {
        function owned_parent_uae_receipt_recovery(array $binding): array { return []; }
    }
}

namespace {
    const LOADER = 'bsre-uae-receipt-recovery.php';
    const SIDECAR_DIR = 'bsre-uae-receipt-recovery';
    const SIDECAR_MEMBERS = ['receipt-recovery-wordpress.php', 'receipt-recovery.php', 'receipt-status.php'];
    const ROUTES_CALLBACK = 'BSRE\ReceiptRecovery\register_routes';

    function same(mixed $expected, mixed $actual, string $check): void
    {
        if ($expected !== $actual) throw new RuntimeException($check);
    }

    function add_action(string $hook, callable|string $callback, int $priority = 10): void
    {
        $GLOBALS['fixture_hooks'][$hook][] = [$callback, $priority];
    }

    function has_action(string $hook, string $callback): int|false
    {
        foreach ($GLOBALS['fixture_hooks'][$hook] ?? [] as [$registered, $priority]) {
            if ($registered === $callback) return $priority;
        }
        return false;
    }

    function home_url(string $path): string
    {
        same('/', $path, 'Loader requested a non-root home URL');
        $GLOBALS['fixture_home_reads']++;
        return $GLOBALS['fixture_home'];
    }

    function register_rest_route(string $namespace, string $path, array $definition): void
    {
        $route = $namespace . $path;
        if (isset($GLOBALS['fixture_routes'][$route])) throw new RuntimeException('Duplicate REST route: ' . $route);
        $GLOBALS['fixture_routes'][$route] = $definition;
    }

    function fixture_case(array $config, string $directory): void
    {
        $GLOBALS['fixture_home'] = $config['home'] ?? 'https://blackswanrealestate.ae/';
        $GLOBALS['fixture_home_reads'] = 0;
        $GLOBALS['fixture_hooks'] = [];
        $baseline = ['bsre/v1/lead' => ['methods' => 'POST']];
        $GLOBALS['fixture_routes'] = $baseline;
        if ($config['wp'] ?? true) define('ABSPATH', $directory . DIRECTORY_SEPARATOR);
        if (array_key_exists('flag', $config)) define('BSRE_UAE_RECEIPT_RECOVERY_REVIEW_ENABLED', $config['flag']);
        $version = $config['version'] ?? '0.2.35';
        if ($version !== '') define('BSRE\Enquiries\PLUGIN_VERSION', $version);
        if ($config['mount'] ?? true) BSRE\Enquiries\define_fixture_mount();
        if ($config['existing_hook'] ?? false) add_action('rest_api_init', ROUTES_CALLBACK, 0);

        require $directory . DIRECTORY_SEPARATOR . LOADER;
        $expectBootstrap = ($config['wp'] ?? true) && ($config['flag'] ?? false) === true;
        $active = $config['active'] ?? false;
        $bootstrap = $GLOBALS['fixture_hooks']['plugins_loaded'] ?? [];
        same((int) $expectBootstrap, count($bootstrap), 'Incorrect plugins_loaded gating');
        same($baseline, $GLOBALS['fixture_routes'], 'Loader registered REST routes before the REST event');
        same(0, $GLOBALS['fixture_home_reads'], 'Loader read the home URL before plugins_loaded');
        foreach ($bootstrap as [$callback, $priority]) {
            same(20, $priority, 'MU loader must run after normal plugin loading');
            $callback();
            $callback();
        }
        if (!$expectBootstrap) same(0, $GLOBALS['fixture_home_reads'], 'Default-off loader inspected the host');
        same($active, function_exists(ROUTES_CALLBACK), 'Incorrect sidecar load state');
        same($baseline, $GLOBALS['fixture_routes'], 'Bootstrap registered REST routes before the REST event');

        $rest = $GLOBALS['fixture_hooks']['rest_api_init'] ?? [];
        same((int) $active, count($rest), 'Incorrect or duplicate recovery REST hook');
        foreach ($rest as [$callback, $priority]) {
            same(ROUTES_CALLBACK, $callback, 'Unexpected REST callback');
            same(($config['existing_hook'] ?? false) ? 0 : 10, $priority, 'Existing REST hook priority changed');
            $callback();
        }
        $expectedRoutes = $active ? [...array_keys($baseline), 'bsre/v1/receipt-recovery/proof',
            'bsre/v1/receipt-recovery/status'] : array_keys($baseline);
        same($expectedRoutes, array_keys($GLOBALS['fixture_routes']), 'Incorrect public REST registration scope');
        same($baseline['bsre/v1/lead'], $GLOBALS['fixture_routes']['bsre/v1/lead'], 'Original lead route changed');
        foreach (array_slice($expectedRoutes, 1) as $route) {
            $definition = $GLOBALS['fixture_routes'][$route];
            same('POST', $definition['methods'], 'Recovery route allows an unexpected method');
            same(true, is_callable($definition['callback']), 'Missing recovery handler');
        }
        same(false, defined('BSRE_RECEIPT_STATUS_ENABLED'), 'Loader changed upstream status authority');
    }

    function run_case(array $config): void
    {
        $directory = sys_get_temp_dir() . DIRECTORY_SEPARATOR . 'bsre-uae-receipt-loader-' . bin2hex(random_bytes(8));
        if (!mkdir($directory)) throw new RuntimeException('Cannot create loader fixture');
        $sidecar = $directory . DIRECTORY_SEPARATOR . SIDECAR_DIR;
        $files = [];
        try {
            if (!mkdir($sidecar)) throw new RuntimeException('Cannot create sidecar fixture');
            $targets = [LOADER => $directory, ...array_fill_keys(SIDECAR_MEMBERS, $sidecar)];
            foreach ($targets as $member => $destination) {
                if ($member === ($config['missing'] ?? null)) continue;
                $target = $destination . DIRECTORY_SEPARATOR . $member;
                if (!copy(__DIR__ . DIRECTORY_SEPARATOR . $member, $target)) throw new RuntimeException('Cannot copy ' . $member);
                $files[] = $target;
            }
            $worker = proc_open(
                [PHP_BINARY, '-n', __FILE__, '--fixture', $directory],
                [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['redirect', 1]],
                $pipes
            );
            if (!is_resource($worker)) throw new RuntimeException('Cannot start isolated PHP fixture');
            fwrite($pipes[0], json_encode($config, JSON_THROW_ON_ERROR));
            fclose($pipes[0]);
            $output = stream_get_contents($pipes[1]);
            fclose($pipes[1]);
            same(0, proc_close($worker), 'PHP fixture failed: ' . $output);
            same('', $output, 'PHP fixture emitted unexpected output');
        } finally {
            foreach ($files as $file) unlink($file);
            if (is_dir($sidecar)) rmdir($sidecar);
            rmdir($directory);
        }
    }

    if (($argv[1] ?? '') === '--fixture') {
        fixture_case(json_decode(stream_get_contents(STDIN), true, 512, JSON_THROW_ON_ERROR), $argv[2]);
        return;
    }

    $cases = [
        'default-off canonical host' => [],
        'explicit false' => ['flag' => false],
        'truthy string' => ['flag' => 'true'],
        'truthy integer' => ['flag' => 1],
        'no WordPress' => ['flag' => true, 'wp' => false],
        'absent home URL' => ['flag' => true, 'home' => ''],
        'foreign host' => ['flag' => true, 'home' => 'https://alternate.invalid/'],
        'noncanonical www host' => ['flag' => true, 'home' => 'https://www.blackswanrealestate.ae/'],
        'noncanonical scheme' => ['flag' => true, 'home' => 'http://blackswanrealestate.ae/'],
        'missing version' => ['flag' => true, 'version' => ''],
        'wrong version' => ['flag' => true, 'version' => '0.2.12'],
        'missing mount' => ['flag' => true, 'mount' => false],
        'canonical active mount' => ['flag' => true, 'active' => true],
        'existing priority-zero REST hook' => ['flag' => true, 'active' => true, 'existing_hook' => true],
    ];
    foreach (SIDECAR_MEMBERS as $member) $cases['missing ' . $member] = ['flag' => true, 'missing' => $member];
    foreach ($cases as $name => $config) {
        try {
            run_case($config);
        } catch (Throwable $error) {
            throw new RuntimeException($name . ': ' . $error->getMessage(), 0, $error);
        }
    }
    echo json_encode(['uae_receipt_recovery_mu_loader' => 'PASS', 'cases' => count($cases)], JSON_THROW_ON_ERROR) . PHP_EOL;
}

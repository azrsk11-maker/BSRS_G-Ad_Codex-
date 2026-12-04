<?php
declare(strict_types=1);

use BSRE\ArchiveAdmissionReadback as Readback;

final class ReviewRestRegistry {
    public array $routes = [];
    public function get_routes(): array { return $this->routes; }
}

$hooks = [];
$registry = new ReviewRestRegistry();
function add_action($name, $callback, ...$options): void {
    global $hooks;
    if ($name === 'rest_api_init') $hooks[] = $callback;
}
function add_filter(...$options): void {}
function register_activation_hook(...$options): void {}
function is_ssl(): bool { return false; }
function rest_get_server(): ReviewRestRegistry { global $registry; return $registry; }
function register_rest_route($namespace, $route, $handler): void {
    $handler['methods'] = [$handler['methods'] => true];
    rest_get_server()->routes['/' . $namespace . $route][] = $handler;
}
function get_option($key, $default = false) { return $key === 'bsre_consent_schema_version' ? '2' : $default; }

function check(bool $result, string $label): void {
    if (!$result) throw new RuntimeException('Check failed: ' . $label);
}
function rejects(callable $readback, string $guard): void {
    try { $readback(); } catch (RuntimeException $error) {
        check($error->getMessage() === $guard, $guard . ': ' . $error->getMessage());
        return;
    }
    throw new RuntimeException('Expected guard: ' . $guard);
}

// The caller supplies an extracted disposable copy, never the installed site.
if (count($argv) !== 4 || !in_array($argv[3], ['enabled', 'disabled'], true)) exit(2);
$root = realpath($argv[1]);
check($root !== false && basename(dirname($root)) === 'bsre-archive-readback-fixture', 'disposable mount root');
$manifest = file_get_contents($argv[2]);
$enabled = $argv[3] === 'enabled';
define('ABSPATH', dirname($root) . DIRECTORY_SEPARATOR);
define('BSRE_RETENTION_ADMISSION_ENABLED', $enabled);
define('BSRE_RETENTION_ADMISSION_GENERATION', str_repeat('a', 64));
define('BSRE_RETENTION_ADMISSION_ACTIVATED_AT', 1700000000);
define('BSRE_LEAD_RECEIVER_URL', 'https://receiver.example.invalid/enquiries');
$wpdb = (object) ['prefix' => 'synthetic_readback_'];
require __DIR__ . '/archive-admission-readback.php';
require $root . '/bsre-enquiries.php';
foreach ($hooks as $hook) $hook();
$observe = static fn () => Readback\readback($root, $manifest);
$result = $observe();
check($result['verified_members'] === 65, 'exact mounted members');
check($result['verified_routes'] === ($enabled ? 44 : 35), 'exact route count');
check($result['wp']['mode'] === ($enabled ? 'ENFORCED' : 'DISABLED'), 'observed current mode');
check($result['wp']['routes_installed'] === $enabled && $result['wp']['store_installed'] === true, 'compatible readback flags');
check($result['wp']['audience'] === ($enabled ? hash('sha256', BSRE_LEAD_RECEIVER_URL) : ''), 'configured receiver audience');

$original = $registry->routes;
$lead = '/bsre/v1/lead';
$registry->routes[$lead][] = $original[$lead][0];
rejects($observe, 'REST_HANDLER_COUNT_CHANGED');
$registry->routes = $original;
$registry->routes['/bsre/v1/purpose-lead'] = $original[$lead];
rejects($observe, 'REST_ROUTE_ROSTER_CHANGED');
$registry->routes = $original;
$registry->routes[$lead][0]['methods']['GET'] = true;
rejects($observe, 'REST_HANDLER_OPTIONS_CHANGED');
$registry->routes = $original;
$registry->routes[$lead][0]['callback'] = 'BSRE\\Enquiries\\context';
rejects($observe, 'REST_CALLBACK_CHANGED');
$registry->routes = $original;
$german = '/bsre/v1/offplan-country/off-plan-dubai-de-de/lead';
$french = '/bsre/v1/offplan-country/off-plan-dubai-fr-fr/lead';
$registry->routes[$german][0]['callback'] = $registry->routes[$french][0]['callback'];
rejects($observe, 'REST_CALLBACK_SCOPE_CHANGED');
$registry->routes = $original;
rejects(static fn () => Readback\readback($root, $manifest . "\n"), 'REVIEW_MANIFEST_CHANGED');
$db = $wpdb;
$wpdb = null;
try { rejects($observe, 'Consent storage unavailable.'); }
finally { $wpdb = $db; }
$asset = $root . '/assets/lead.js';
$originalAsset = file_get_contents($asset);
check(is_string($originalAsset), 'disposable member readable');
try {
    check(file_put_contents($asset, $originalAsset . "\n") === strlen($originalAsset) + 1, 'disposable member altered');
    rejects($observe, 'PLUGIN_MEMBER_CHANGED');
} finally {
    file_put_contents($asset, $originalAsset);
}
echo json_encode(['mode' => $result['wp']['mode'], 'members' => $result['verified_members'],
    'routes' => $result['verified_routes'], 'rejection_cases' => 8], JSON_THROW_ON_ERROR), "\n";

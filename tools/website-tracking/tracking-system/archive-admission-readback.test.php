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
if (!in_array(count($argv), [4, 5], true)) exit(2);
$profile = $argv[4] ?? 'admission';
$modes = match ($profile) {
    'admission', 'parent-csp' => ['enabled', 'disabled'],
    'receipt-recovery', 'joined-retry' => ['recovery-enabled', 'enabled', 'disabled-recovery-requested'],
    default => [],
};
$mode = $argv[3];
if (!in_array($mode, $modes, true)) exit(2);
$root = realpath($argv[1]);
check($root !== false && basename(dirname($root)) === 'bsre-archive-readback-fixture', 'disposable mount root');
$manifest = file_get_contents($argv[2]);
$enabled = in_array($mode, ['enabled', 'recovery-enabled'], true);
$recoveryProfile = in_array($profile, ['receipt-recovery', 'joined-retry'], true);
$recoveryRequested = in_array($mode, ['recovery-enabled', 'disabled-recovery-requested'], true);
$recoveryEnabled = $enabled && $recoveryRequested;
define('ABSPATH', dirname($root) . DIRECTORY_SEPARATOR);
define('BSRE_RETENTION_ADMISSION_ENABLED', $enabled);
if ($recoveryRequested) define('BSRE_ARCHIVE_ADMISSION_RECEIPT_RECOVERY_ENABLED', true);
define('BSRE_RETENTION_ADMISSION_GENERATION', str_repeat('a', 64));
define('BSRE_RETENTION_ADMISSION_ACTIVATED_AT', 1700000000);
define('BSRE_LEAD_RECEIVER_URL', 'https://receiver.example.invalid/enquiries');
$wpdb = (object) ['prefix' => 'synthetic_readback_'];
require __DIR__ . '/archive-admission-readback.php';
require $root . '/bsre-enquiries.php';
foreach ($hooks as $hook) $hook();
$observe = count($argv) === 4 ? static fn () => Readback\readback($root, $manifest)
    : static fn () => Readback\readback($root, $manifest, $profile);
$result = $observe();
check($result['verified_members'] === ($recoveryProfile ? 66 : 65), 'exact mounted members');
check($result['verified_routes'] === ($recoveryEnabled ? 45 : ($enabled ? 44 : 35)), 'exact route count');
check($result['wp']['mode'] === ($enabled ? 'ENFORCED' : 'DISABLED'), 'observed current mode');
check($result['wp']['routes_installed'] === $enabled && $result['wp']['store_installed'] === true, 'compatible readback flags');
check($result['wp']['audience'] === ($enabled ? hash('sha256', BSRE_LEAD_RECEIVER_URL) : ''), 'configured receiver audience');
check(array_key_exists('receipt_recovery_route_installed', $result) === $recoveryProfile, 'recovery flag profile scope');
if ($recoveryProfile) {
    check($result['receipt_recovery_route_installed'] === $recoveryEnabled, 'trusted recovery mode readback');
}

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
rejects(static fn () => Readback\readback($root, $manifest . "\n", $profile), 'REVIEW_MANIFEST_CHANGED');
$db = $wpdb;
$wpdb = null;
try { rejects($observe, 'Consent storage unavailable.'); }
finally { $wpdb = $db; }
$membersToAlter = ['assets/lead.js'];
if ($profile === 'joined-retry') $membersToAlter = [...$membersToAlter, 'bsre-enquiries.php', 'includes/consent.php'];
foreach ($membersToAlter as $member) {
    $file = $root . '/' . $member;
    $originalBytes = file_get_contents($file);
    check(is_string($originalBytes), 'disposable member readable');
    try {
        check(file_put_contents($file, $originalBytes . "\n") === strlen($originalBytes) + 1, 'disposable member altered');
        rejects($observe, 'PLUGIN_MEMBER_CHANGED');
    } finally {
        file_put_contents($file, $originalBytes);
    }
}
$rejectionCases = 7 + count($membersToAlter);
if ($profile !== 'admission') {
    rejects(static fn () => Readback\readback($root, $manifest), 'REVIEW_MANIFEST_CHANGED');
    $differentProfile = $profile === 'receipt-recovery' ? 'joined-retry' : 'receipt-recovery';
    rejects(static fn () => Readback\readback($root, $manifest, $differentProfile), 'REVIEW_MANIFEST_CHANGED');
    rejects(static fn () => Readback\readback($root, $manifest, 'unknown'), 'REVIEW_PROFILE_UNVERIFIED');
    $rejectionCases += 3;
}
if ($recoveryProfile) {
    $status = '/bsre/v1/offplan-country/off-plan-dubai-de-de/receipt-recovery/status';
    check(isset($original[$status]) === $recoveryEnabled, 'exact German recovery route registration');
    if ($recoveryEnabled) {
        unset($registry->routes[$status]);
        rejects($observe, 'REST_ROUTE_ROSTER_CHANGED');
        $registry->routes = $original;
        $registry->routes[$status][0]['callback'] = 'BSRE\\Enquiries\\context';
        rejects($observe, 'REST_CALLBACK_CHANGED');
        $registry->routes = $original;
        $otherStatus = '/bsre/v1/offplan-country/off-plan-dubai-fr-fr/receipt-recovery/status';
        $registry->routes[$otherStatus] = $original[$status];
        rejects($observe, 'REST_ROUTE_ROSTER_CHANGED');
        $rejectionCases += 3;
    } else {
        $registry->routes[$status] = $original[$lead];
        rejects($observe, 'REST_ROUTE_ROSTER_CHANGED');
        $rejectionCases++;
    }
    $registry->routes = $original;
}
$output = ['mode' => $result['wp']['mode'], 'members' => $result['verified_members'],
    'routes' => $result['verified_routes'], 'rejection_cases' => $rejectionCases];
if ($recoveryProfile) $output['receipt_recovery_route_installed'] = $result['receipt_recovery_route_installed'];
echo json_encode($output, JSON_THROW_ON_ERROR), "\n";

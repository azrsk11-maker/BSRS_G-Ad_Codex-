<?php
declare(strict_types=1);

namespace BSRE\ArchiveAdmissionReadback;

use BSRE\Enquiries as Enquiries;
use BSRE\RetentionAdmission as Admission;

const REVIEW_MANIFEST_SHA256 = 'e478619cf6f38a4ca6603cfaec890ace36f48cf2b0071c173d18f6969e569d2f';
const PARENT_CSP_MANIFEST_SHA256 = 'df7399edb6c1261480d6fd150c8e2568d521f97b09a39b87853cee64306daf48';
const RECEIPT_RECOVERY_MANIFEST_SHA256 = 'd35fa9aa62b4698cdb3f8c19ddd47445937be9ec578457e3c59740576756f4d0';
const JOINED_RETRY_MANIFEST_SHA256 = 'e99b2af29796b4834ad2e805bde1cf1952af965acd8b18c28d7aa341dc2fc8f9';

function require_match(bool $matched, string $condition): void {
    if (!$matched) throw new \RuntimeException($condition);
}

/** Inspect the exact mounted source and local REST registry. This is not a REST endpoint. */
function readback(string $pluginDirectory, string $manifest, string $profile = 'admission'): array {
    require_match(defined('ABSPATH'), 'WORDPRESS_NOT_BOOTSTRAPPED');
    [$manifestPin, $admissionLine, $recoveryProfile] = match ($profile) {
        'admission' => [REVIEW_MANIFEST_SHA256, 210, false],
        'parent-csp' => [PARENT_CSP_MANIFEST_SHA256, 210, false],
        'receipt-recovery' => [RECEIPT_RECOVERY_MANIFEST_SHA256, 210, true],
        'joined-retry' => [JOINED_RETRY_MANIFEST_SHA256, 211, true],
        default => throw new \RuntimeException('REVIEW_PROFILE_UNVERIFIED'),
    };
    require_match(hash_equals($manifestPin, hash('sha256', $manifest)), 'REVIEW_MANIFEST_CHANGED');
    $review = json_decode($manifest, true, 16, JSON_THROW_ON_ERROR);
    $expected = $review['forward_members'];
    $root = realpath($pluginDirectory);
    require_match($root !== false && is_dir($root) && !is_link($pluginDirectory), 'PLUGIN_ROOT_UNVERIFIED');
    $files = [];
    $iterator = new \RecursiveIteratorIterator(
        new \RecursiveDirectoryIterator($root, \FilesystemIterator::SKIP_DOTS),
        \RecursiveIteratorIterator::SELF_FIRST
    );
    foreach ($iterator as $entry) {
        require_match(!$entry->isLink() && ($entry->isFile() || $entry->isDir()), 'UNSUPPORTED_PLUGIN_MEMBER');
        $path = $entry->getPathname();
        require_match(realpath($path) === $path, 'PLUGIN_MEMBER_PATH_CHANGED');
        if ($entry->isDir()) continue;
        $member = str_replace(DIRECTORY_SEPARATOR, '/', substr($path, strlen($root) + 1));
        require_match(isset($expected[$member]) && hash_file('sha256', $path) === $expected[$member], 'PLUGIN_MEMBER_CHANGED');
        $files[$member] = $path;
    }
    require_match(count($files) === count($expected), 'PLUGIN_MEMBER_MISSING');

    $config = new \ReflectionFunction('BSRE\\RetentionAdmission\\configuration');
    require_match($config->getFileName() === $files['includes/retention-admission-crypto.php'], 'ADMISSION_RUNTIME_CHANGED');
    $descriptor = Admission\configuration();
    $enabled = $descriptor['mode'] === 'ENFORCED';
    $recoveryEnabled = $recoveryProfile && $enabled && defined('BSRE_ARCHIVE_ADMISSION_RECEIPT_RECOVERY_ENABLED')
        && BSRE_ARCHIVE_ADMISSION_RECEIPT_RECOVERY_ENABLED === true;
    $handlers = rest_get_server()->get_routes();

    $routes = [
        '/context' => ['POST', 'context', 'bsre-enquiries.php'],
        '/lead' => ['POST', 'receive', 'bsre-enquiries.php'],
        '/consent/context' => ['POST', 'consent_context', 'includes/consent.php'],
        '/consent/update' => ['POST', 'consent_update', 'includes/consent.php'],
        '/measurement/runtime' => ['GET', 'measurement_runtime', 'includes/measurement-runtime.php'],
        '/measurement/status' => ['POST', 'measurement_status', 'includes/measurement-runtime.php'],
        Enquiries\OFFPLAN_GERMAN_WITHDRAWAL => ['POST', 'offplan_german_withdrawal_receive', 'includes/offplan-german-withdrawal.php'],
    ];
    if ($enabled) $routes['/admission'] = ['POST', $admissionLine, 'bsre-enquiries.php', $admissionLine, []];
    foreach (Enquiries\OFFPLAN_COUNTRY_PATHS as $path => $locale) {
        $route = '/offplan-country/' . trim($path, '/');
        $capture = ['path' => $path];
        $transport = 'includes/offplan-country-transport.php';
        $routes[$route . '/context'] = ['POST', 97, $transport, 97, $capture];
        $routes[$route . '/lead'] = ['POST', 103, $transport, 103, $capture];
        if ($enabled) $routes[$route . '/admission'] = ['POST', 100, $transport, 101, $capture];
        if (!isset(Enquiries\OFFPLAN_COUNTRY_AD_POLICIES[$path])) continue;
        $advertising = 'includes/offplan-country-advertising.php';
        $routes[$route . '/ad-choice'] = ['POST', 204, $advertising, 204, $capture];
        $routes[$route . '/ad-runtime'] = ['GET', 205, $advertising, 205, $capture];
        $routes[$route . '/ad-status'] = ['POST', 206, $advertising, 206, $capture];
    }
    if ($recoveryEnabled) {
        $routes['/offplan-country/off-plan-dubai-de-de/receipt-recovery/status'] = [
            'POST', 'archive_receipt_recovery_status', 'includes/retention-admission-archive.php',
        ];
    }
    $prefix = '/bsre/v1';
    $observed = array_keys(array_filter($handlers, static fn ($route) => str_starts_with($route, $prefix . '/'), ARRAY_FILTER_USE_KEY));
    $registered = array_map(static fn ($route) => $prefix . $route, array_keys($routes));
    sort($observed);
    sort($registered);
    require_match($observed === $registered, 'REST_ROUTE_ROSTER_CHANGED');
    foreach ($routes as $suffix => $contract) {
        [$method, $expected, $member] = $contract;
        $variants = array_values(array_filter($handlers[$prefix . $suffix], 'is_int', ARRAY_FILTER_USE_KEY));
        require_match(count($variants) === 1 && is_array($variants[0]), 'REST_HANDLER_COUNT_CHANGED');
        $handler = $variants[0];
        require_match(($handler['methods'] ?? null) === [$method => true]
            && ($handler['permission_callback'] ?? null) === '__return_true', 'REST_HANDLER_OPTIONS_CHANGED');
        $callback = $handler['callback'] ?? null;
        if (is_string($expected)) {
            require_match($callback === 'BSRE\\Enquiries\\' . $expected, 'REST_CALLBACK_CHANGED');
            $function = new \ReflectionFunction($callback);
        } else {
            require_match($callback instanceof \Closure, 'REST_CALLBACK_CHANGED');
            $function = new \ReflectionFunction($callback);
            require_match($function->isStatic() && $function->getStartLine() === $expected && $function->getEndLine() === $contract[3]
                && $function->getStaticVariables() === $contract[4], 'REST_CALLBACK_SCOPE_CHANGED');
        }
        require_match($function->getFileName() === $files[$member], 'REST_CALLBACK_FILE_CHANGED');
    }

    $store = Enquiries\consent_repository();
    require_match(get_class($store) === Enquiries\WpConsentRepository::class, 'CAPTURE_STORE_CHANGED');
    $storeFile = (new \ReflectionClass($store))->getFileName();
    require_match($storeFile === $files['includes/consent-store.php'], 'CAPTURE_STORE_FILE_CHANGED');

    $result = [
        'wp' => $descriptor + ['routes_installed' => $enabled, 'store_installed' => true],
        'reviewed_archive_sha256' => $review['forward_sha256'],
        'review_manifest_sha256' => $manifestPin,
        'verified_members' => count($files),
        'verified_routes' => count($routes),
    ];
    if ($recoveryProfile) $result['receipt_recovery_route_installed'] = $recoveryEnabled;
    return $result;
}

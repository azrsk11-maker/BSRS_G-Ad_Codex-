<?php
declare(strict_types=1);

namespace BSRE\RegionalReceiptRecoveryMount;

if (!defined('ABSPATH') || !defined('BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED')
    || BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED !== true) {
    return;
}

add_action('plugins_loaded', static function (): void {
    $version = 'BSRE\Enquiries\PLUGIN_VERSION';
    if (home_url('/') !== 'https://blackswanrealestate.ae/'
        || !defined($version) || constant($version) !== '0.2.35'
        || !is_callable('BSRE\Enquiries\owned_parent_regional_receipt_recovery')) {
        return;
    }

    // Both loaders share the same files and PHP namespaces.
    $sidecar = __DIR__ . '/bsre-uae-receipt-recovery/';
    foreach (['receipt-recovery-wordpress.php', 'receipt-recovery.php', 'receipt-status.php',
              'regional-receipt-recovery-wordpress.php'] as $member) {
        if (!is_file($sidecar . $member) || !is_readable($sidecar . $member)) return;
    }
    require_once $sidecar . 'regional-receipt-recovery-wordpress.php';

    $routes = 'BSRE\RegionalReceiptRecovery\register_mounted_routes';
    if (has_action('rest_api_init', $routes) === false) add_action('rest_api_init', $routes);
}, 20);

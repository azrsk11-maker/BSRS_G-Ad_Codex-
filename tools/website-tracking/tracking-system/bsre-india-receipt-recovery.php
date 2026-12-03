<?php
declare(strict_types=1);

namespace BSRE\IndiaReceiptRecoveryMount;

if (!defined('ABSPATH') || !defined('BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED')
    || BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED !== true) {
    return;
}

add_action('plugins_loaded', static function (): void {
    $version = 'BSRE\Enquiries\PLUGIN_VERSION';
    if (home_url('/') !== 'https://blackswanrealestate.ae/'
        || !defined($version) || constant($version) !== '0.2.35'
        || !is_callable('BSRE\Enquiries\owned_parent_india_receipt_recovery')
        || !is_callable('BSRE\Enquiries\india_receipt_capture_scope')) {
        return;
    }
    $sidecar = __DIR__ . '/bsre-uae-receipt-recovery/';
    foreach (['receipt-recovery-wordpress.php', 'receipt-recovery.php', 'receipt-status.php',
              'india-receipt-recovery-wordpress.php'] as $member) {
        if (!is_file($sidecar . $member) || !is_readable($sidecar . $member)) return;
    }
    require_once $sidecar . 'india-receipt-recovery-wordpress.php';
    $routes = 'BSRE\IndiaReceiptRecovery\register_routes';
    if (has_action('rest_api_init', $routes) === false) add_action('rest_api_init', $routes);
}, 20);

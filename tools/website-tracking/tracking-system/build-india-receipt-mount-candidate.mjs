import {createHash} from 'node:crypto';

export const INDIA_RECEIPT_PARENT_SHA256 = '2c598ff891a416afa93d4db41926731e4d29dd3bd94b9c40d37eb9734805f8d4';
export const INDIA_RECEIPT_PRESENTATION_SHA256 = '4d427a9e81df16bc55f0c8cc1152bee49c9e22ee6260e51e17b59002c0505822';

function checkedSource(bytes, pin, member) {
  if (createHash('sha256').update(bytes).digest('hex') !== pin) {
    throw new Error('INDIA_RECEIPT_MOUNT_PREIMAGE_MISMATCH ' + member);
  }
  return Buffer.from(bytes).toString('utf8');
}

function replaceOnce(source, before, after) {
  if (source.split(before).length !== 2) throw new Error('INDIA_RECEIPT_MOUNT_ANCHOR_MISMATCH');
  return source.replace(before, after);
}

const capability = String.raw`/** Mount proof and status together only on the already verified India English page. */
function owned_parent_india_receipt_recovery(array $binding, array $lead): array {
    $scope = $binding['scope'];
    $callback = 'BSRE\IndiaReceiptRecovery\register_routes';
    if (!defined('BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED') || BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED !== true
        || $binding['mode'] !== 'live' || ($binding['id'] ?? null) !== INDIA_OFFPLAN_PAGE_ID
        || $scope['kind'] !== 'service' || $scope['slug'] !== 'off-plan'
        || $scope['path'] !== INDIA_OFFPLAN_PAGE_PATH || ($scope['india_preview_only'] ?? null) !== false
        || isset($scope['country_alias']) || owned_parent_url($binding['canonical'] ?? '', INDIA_OFFPLAN_PAGE_PATH) === ''
        || owned_parent_url($lead['contextEndpoint'] ?? '', '/wp-json/bsre/v1/context') === ''
        || owned_parent_url($lead['leadEndpoint'] ?? '', '/wp-json/bsre/v1/lead') === ''
        || !is_callable($callback) || has_action('rest_api_init', $callback) === false
        || !is_callable('BSRE\IndiaReceiptRecovery\page_proof')
        || !is_callable('BSRE\Enquiries\india_receipt_capture_scope')) return [];
    $asset = 'en-IN/lead-india-receipt-recovery.js';
    $asset_file = dirname(__DIR__) . '/assets/' . $asset;
    if (owned_parent_asset($asset) === '' || !is_file($asset_file) || !is_readable($asset_file)
        || offplan_india_source() === null) return [];
    $endpoints = [];
    foreach (['proof', 'status'] as $operation) {
        $suffix = 'bsre/v1/india/receipt-recovery/' . $operation;
        $endpoint = owned_parent_url(rest_url($suffix), '/wp-json/' . $suffix);
        if ($endpoint === '') return [];
        $endpoints[] = $endpoint;
    }
    $proof = \BSRE\IndiaReceiptRecovery\page_proof(time());
    if (!is_string($proof) || !preg_match('/\A[1-9][0-9]{0,10}\.[a-f0-9]{64}\z/', $proof)) return [];
    return ['endpoints' => $endpoints, 'page_proof' => $proof];
}

`;

/** Compose only the exact two paid-locale review PHP members. */
export function buildIndiaReceiptMountCandidate({parent, presentation}) {
  let parentOutput = checkedSource(parent, INDIA_RECEIPT_PARENT_SHA256, 'parent-isolation.php');
  let presentationOutput = checkedSource(presentation, INDIA_RECEIPT_PRESENTATION_SHA256, 'presentation.php');
  const finalAsset = "'en-TW/lead-regional-receipt-recovery.js'";
  parentOutput = replaceOnce(parentOutput, finalAsset + '], true)',
    finalAsset + ",'en-IN/lead-india-receipt-recovery.js'], true)");
  const capabilityAnchor = "/** This document's public capabilities; no option, cookie or server flag is changed. */";
  parentOutput = replaceOnce(parentOutput, capabilityAnchor, capability + capabilityAnchor);
  const regionalFlag = "    if ($regional_recovery) $lead['regionalReceiptRecovery'] = true;";
  parentOutput = replaceOnce(parentOutput, regionalFlag, regionalFlag + String.raw`
    $india_recovery = $interactive ? owned_parent_india_receipt_recovery($binding, $lead) : [];
    if ($india_recovery) {
        $lead['indiaReceiptRecovery'] = true;
        $lead['indiaReceiptPageProof'] = $india_recovery['page_proof'];
    }`);
  parentOutput = replaceOnce(parentOutput, 'array_merge($receipt_recovery, $regional_recovery)',
    "array_merge($receipt_recovery, $regional_recovery, $india_recovery['endpoints'] ?? [])");

  const scriptAnchor = "    if ($india_alias && $full_assets) {\n        $names[2] = 'en-IN/lead.js';";
  presentationOutput = replaceOnce(presentationOutput, scriptAnchor, String.raw`    $india_recovery = $india_alias && !$country_alias && $full_assets && $offplan_locale === 'en'
        && ($lead_config['indiaReceiptRecovery'] ?? false) === true
        && is_string($lead_config['indiaReceiptPageProof'] ?? null);
    if (!$india_recovery) unset($lead_config['indiaReceiptRecovery'], $lead_config['indiaReceiptPageProof']);
    if ($india_alias && $full_assets) {
        $names[2] = $india_recovery ? 'en-IN/lead-india-receipt-recovery.js' : 'en-IN/lead.js';`);
  return {parent: parentOutput, presentation: presentationOutput};
}

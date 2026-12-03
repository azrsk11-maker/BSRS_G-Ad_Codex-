import {createHash} from 'node:crypto';

export const UAE_RECEIPT_PARENT_SHA256 = 'f2980805e16babaa4df2250e26768e03128e1fc23c7af78b96993b73db6a876e';
export const UAE_RECEIPT_PRESENTATION_SHA256 = 'a32c0bdbe77b475f5267c148456b0789e328ea85541ddfc4e7c4fff677cc785a';

function checkedSource(bytes, pin, member) {
  if (createHash('sha256').update(bytes).digest('hex') !== pin) throw new Error(`UAE_RECEIPT_MOUNT_PREIMAGE_MISMATCH ${member}`);
  return Buffer.from(bytes).toString('utf8');
}

function replaceOnce(source, before, after) {
  if (source.split(before).length !== 2) throw new Error('UAE_RECEIPT_MOUNT_ANCHOR_MISMATCH');
  return source.replace(before, after);
}

const recoveryCapabilities = String.raw`/** Optional browser mount. The review sidecar registers its own routes. */
function owned_parent_uae_receipt_recovery(array $binding): array {
    $scope = $binding['scope'];
    $callback = 'BSRE\ReceiptRecovery\register_routes';
    if (!defined('BSRE_UAE_RECEIPT_RECOVERY_REVIEW_ENABLED') || BSRE_UAE_RECEIPT_RECOVERY_REVIEW_ENABLED !== true
        || $binding['mode'] !== 'live' || $scope['kind'] !== 'service' || $scope['slug'] !== 'off-plan'
        || $scope['path'] !== '/enquire/off-plan/' || isset($scope['country_alias'])
        || offplan_presentation_locale($binding, $_SERVER['REQUEST_URI'] ?? '') !== 'en'
        || !is_callable($callback) || has_action('rest_api_init', $callback) === false
        || owned_parent_asset('lead-receipt-recovery.js') === ''
        || !is_file(dirname(__DIR__) . '/assets/lead-receipt-recovery.js')
        || !is_readable(dirname(__DIR__) . '/assets/lead-receipt-recovery.js')) return [];
    $endpoints = [];
    foreach (['proof', 'status'] as $operation) {
        $suffix = 'bsre/v1/receipt-recovery/' . $operation;
        $endpoint = owned_parent_url(rest_url($suffix), '/wp-json/' . $suffix);
        if ($endpoint === '') return [];
        $endpoints[] = $endpoint;
    }
    return $endpoints;
}

`;

/** Derive only the two exact 0.2.35-r2 review members. No files or hooks are installed. */
export function buildUaeReceiptMountCandidate({parent, presentation}) {
  let parentOutput = checkedSource(parent, UAE_RECEIPT_PARENT_SHA256, 'parent-isolation.php');
  let presentationOutput = checkedSource(presentation, UAE_RECEIPT_PRESENTATION_SHA256, 'presentation.php');

  parentOutput = replaceOnce(parentOutput, "'wordpress.js','lead.js','google-measurement.js'", "'wordpress.js','lead.js','lead-receipt-recovery.js','google-measurement.js'");
  const capabilityAnchor = "/** This document's public capabilities; no option, cookie or server flag is changed. */";
  parentOutput = replaceOnce(parentOutput, capabilityAnchor, recoveryCapabilities + capabilityAnchor);
  parentOutput = replaceOnce(parentOutput, "    return ['binding' => $binding, 'lead' => $lead, 'google' => $google,",
    `    $receipt_recovery = $interactive ? owned_parent_uae_receipt_recovery($binding) : [];
    if ($receipt_recovery) $lead['uaeReceiptRecovery'] = true;
    return ['binding' => $binding, 'lead' => $lead, 'google' => $google, 'receipt_recovery' => $receipt_recovery,`);
  parentOutput = replaceOnce(parentOutput, '    $connect = [];', "    $connect = $document['receipt_recovery'] ?? [];");

  presentationOutput = replaceOnce(presentationOutput, '    $urls = [];', `    if ($full_assets && !$india_alias && !$country_alias && $offplan_locale === 'en'
        && ($lead_config['uaeReceiptRecovery'] ?? false) === true) $names[2] = 'lead-receipt-recovery.js';
    unset($lead_config['uaeReceiptRecovery']);
    $urls = [];`);

  return {parent: parentOutput, presentation: presentationOutput};
}

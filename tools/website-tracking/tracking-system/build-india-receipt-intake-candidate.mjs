import {createHash} from 'node:crypto';

export const INDIA_RECEIPT_INTAKE_ARCHIVE_SHA256 = '8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea';
export const INDIA_RECEIPT_INTAKE_INPUTS = Object.freeze({
  plugin: Object.freeze({name: 'bsre-enquiries.php', sha256: '0692722c8039f233284bea74c5ea76bf86c4ea2ea4eb1eb08bcc24f209f96b1f'}),
  consent: Object.freeze({name: 'includes/consent.php', sha256: 'dd882c372f76241d3d6dda7f9346e197f4f621e3421aff41c89881db426903af'}),
  store: Object.freeze({name: 'includes/consent-store.php', sha256: '12d7da50d2811a637ef24f9d8b1da620550fb8f0f7d6afa4e883c97a0bcc340f'}),
});

function readSource(bytes, {name, sha256}) {
  if (createHash('sha256').update(bytes).digest('hex') !== sha256) throw new Error('INDIA_RECEIPT_INTAKE_PREIMAGE_MISMATCH ' + name);
  return Buffer.from(bytes).toString('utf8');
}

function replaceOnce(source, before, after) {
  if (source.split(before).length !== 2) throw new Error('INDIA_RECEIPT_INTAKE_ANCHOR_MISMATCH');
  return source.replace(before, after);
}

const scopeCapability = String.raw`function india_receipt_capture_scope(\WP_REST_Request $request, string $id, string $session): string {
    if (!defined('BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED') || BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED !== true
        || !function_exists('BSRE\IndiaReceiptRecovery\capture_scope')) return '';
    return \BSRE\IndiaReceiptRecovery\capture_scope($request, $id, $session);
}

`;

const scopeResolver = String.raw`    $retry = consent_request_is_retry($request);
    $scope = null;
    if (!$retry && defined('BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED') && BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED === true) {
        $scope = static fn (string $id): string => india_receipt_capture_scope($request, $id, $session);
    }
    $capture = consent_stage_submission($raw, $retry, null, $request->get_header('x-bsre-consent-decision'), null, $scope);`;

const validateScope = String.raw`        if (!$retry && $denied_capture_key === null && $scope !== null
            && ($payload->role ?? null) === 'off_plan' && ($payload->landing_page ?? null) === home_url('/enquire/off-plan/')) {
            // The separate proof may grant receipt recovery. It cannot grant consent or change the signed body.
            try {
                if ($scope($capture['request_id']) === 'en-IN') $capture['_india_receipt_scope'] = true;
            } catch (\Throwable $e) {
                // Optional recovery is unavailable. Preserve the original intake and consent capture.
            }
        }
        $row = $store->stage($capture);`;

const markFreshCapture = String.raw`            // Only a fresh unique insert may authorize India receipt recovery.
            if ($inserted === 1 && $connection_id > 0) {
                try {
                    \BSRE\IndiaReceiptRecovery\record_scope($row['request_id'], $row['fingerprint'], (int) $row['created_at'], $connection_id);
                }
                catch (\Throwable $error) { throw new IndiaReceiptScopeWriteFailed('Optional India receipt scope unavailable.', 0, $error); }
            }
            return $row;`;

/** Derive only the three capture-flow members from the held stock 0.2.35-r2 archive. */
export function buildIndiaReceiptIntakeCandidate({plugin, consent, store}) {
  let pluginOutput = readSource(plugin, INDIA_RECEIPT_INTAKE_INPUTS.plugin);
  let consentOutput = readSource(consent, INDIA_RECEIPT_INTAKE_INPUTS.consent);
  let storeOutput = readSource(store, INDIA_RECEIPT_INTAKE_INPUTS.store);

  const receive = String.raw`function receive(\WP_REST_Request $request): \WP_REST_Response {`;
  pluginOutput = replaceOnce(pluginOutput, receive, scopeCapability + receive);
  const originalIntake = "    $capture = consent_stage_submission($raw, consent_request_is_retry($request), null, $request->get_header('x-bsre-consent-decision'));";
  pluginOutput = replaceOnce(pluginOutput, originalIntake, scopeResolver);
  consentOutput = replaceOnce(consentOutput, '?string $denied_capture_key = null): array {',
    '?string $denied_capture_key = null, ?callable $scope = null): array {');
  consentOutput = replaceOnce(consentOutput, '        $row = $store->stage([', '        $capture = [');
  const originalStageEnd = "'uncertain' => $retry ? 1 : 0] + $clicks);";
  consentOutput = replaceOnce(consentOutput, originalStageEnd,
    "'uncertain' => $retry ? 1 : 0] + $clicks;\n" + validateScope);

  const conflict = String.raw`final class ConsentRevisionConflict extends \DomainException {}`;
  storeOutput = replaceOnce(storeOutput, conflict, conflict + '\n' + String.raw`final class IndiaReceiptScopeWriteFailed extends \RuntimeException {}
final class IndiaReceiptCommitUnconfirmed extends \RuntimeException {}`);
  storeOutput = replaceOnce(storeOutput, 'private function transaction(callable $work) {',
    'private function transaction(callable $work, int $connection_id = 0) {');
  storeOutput = replaceOnce(storeOutput, "try { $result = $work(); $this->query('COMMIT'); return $result; }",
    "try { $result = $work(); $this->query('COMMIT'); }");
  const rollback = String.raw`        catch (\Throwable $e) { $this->db->query('ROLLBACK'); throw $e; }`;
  storeOutput = replaceOnce(storeOutput, rollback, String.raw`        catch (\Throwable $e) {
            $rolled_back = $this->db->query('ROLLBACK');
            if ($e instanceof IndiaReceiptScopeWriteFailed && $rolled_back === false) {
                throw new \RuntimeException('Consent capture rollback unconfirmed.', 0, $e);
            }
            throw $e;
        }
        if ($connection_id > 0 && $this->connectionId() !== $connection_id) {
            throw new IndiaReceiptCommitUnconfirmed('India receipt capture commit unconfirmed.');
        }
        return $result;`);
  const originalWriter = '    private function writeCapture(array $capture, bool $lock_choice): array {';
  storeOutput = replaceOnce(storeOutput, originalWriter, String.raw`    private function connectionId(): int {
        return filter_var($this->db->get_var('SELECT CONNECTION_ID()'), FILTER_VALIDATE_INT,
            ['options' => ['min_range' => 1]]) ?: 0;
    }
` + originalWriter + String.raw`
        $connection_id = 0;
        if (!$lock_choice && ($capture['_india_receipt_scope'] ?? false) === true
            && function_exists('BSRE\IndiaReceiptRecovery\record_scope')) {
            try {
                $connection_id = $this->connectionId();
            } catch (\Throwable $error) {
                // A missing connection identity cannot authorize optional recovery.
            }
        }
        try { return $this->writeCaptureTransaction($capture, $lock_choice, $connection_id); }
        catch (IndiaReceiptCommitUnconfirmed $error) {
            // WordPress can replay COMMIT on a new connection after the original transaction is lost.
            $row = $this->row($this->db->prepare("SELECT * FROM {$this->captures} WHERE request_id=%s", $capture['request_id']));
            if ($row !== null) {
                if (!hash_equals($row['fingerprint'], $capture['fingerprint'])) throw new \DomainException('REQUEST_ID_CONFLICT');
                return $row;
            }
            $new_connection = $this->connectionId();
            if ($new_connection === 0 || $new_connection === $connection_id) throw $error;
            // Confirmed absent. Retry the same capture once, keeping the unique-ID and fresh-marker checks.
            return $this->writeCaptureTransaction($capture, $lock_choice, $new_connection);
        }
        catch (IndiaReceiptScopeWriteFailed $error) {
            // A failed optional write may have aborted the InnoDB transaction. Retry only after confirmed rollback.
            return $this->writeCaptureTransaction($capture, $lock_choice, 0);
        }
    }
    private function writeCaptureTransaction(array $capture, bool $lock_choice, int $connection_id): array {`);
  const insertCapture = '            $this->query($this->db->prepare("INSERT IGNORE INTO {$this->captures} ';
  storeOutput = replaceOnce(storeOutput, insertCapture, insertCapture.replace('$this->query', '$inserted = $this->query'));
  const matchCapture = "            if (!hash_equals($row['fingerprint'], $capture['fingerprint'])) throw new \\DomainException('REQUEST_ID_CONFLICT');";
  storeOutput = replaceOnce(storeOutput, matchCapture + '\n            return $row;', matchCapture + '\n' + markFreshCapture);
  const transactionStart = '        return $this->transaction(function () use ($capture, $lock_choice) {';
  storeOutput = replaceOnce(storeOutput, transactionStart, '        return $this->transaction(function () use ($capture, $lock_choice, $connection_id) {');
  storeOutput = replaceOnce(storeOutput, markFreshCapture + '\n        });', markFreshCapture + '\n        }, $connection_id);');

  return {plugin: pluginOutput, consent: consentOutput, store: storeOutput};
}

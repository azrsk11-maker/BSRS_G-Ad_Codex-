<?php
declare(strict_types=1);

use BSRE\RetentionAdmission as Admission;

require __DIR__ . '/../../../staging-lab/fixtures/bsre-enquiries/includes/protocol.php';
require __DIR__ . '/../../tracking-system/retention-admission.php';

$input = json_decode(stream_get_contents(STDIN), true, 16, JSON_THROW_ON_ERROR);
$secret = 'synthetic-secret-never-production-0000';
define('BSRE_RETENTION_ADMISSION_ENABLED', true);
define('BSRE_RETENTION_ADMISSION_GENERATION', str_repeat('a', 64));
define('BSRE_RETENTION_ADMISSION_ACTIVATED_AT', $input['activated_at']);
define('BSRE_LEAD_RECEIVER_URL', 'https://receiver.example.invalid/enquiries');
$gate = Admission\configuration();

$wires = [];
foreach ($input['cases'] as $case) {
    Admission\Runtime::$proof = Admission\sign_new_request(
        $case['proof_request_id'], str_repeat('s', 64), $secret, $gate, $case['issued_at']
    );
    $wires[] = Admission\envelope($case['body'], $secret, $case['wire_at'] * 1000);
}

echo json_encode(['descriptor' => $gate, 'wires' => $wires], JSON_THROW_ON_ERROR), "\n";

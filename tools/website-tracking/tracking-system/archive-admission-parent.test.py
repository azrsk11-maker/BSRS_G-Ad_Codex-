"""Public regression fixture for the private archive's parent CSP transform."""
import json
import os
from pathlib import Path
from runpy import run_path
from subprocess import run
import unittest


EDIT_PARENT = run_path(str(Path(__file__).with_name("prepare-archive-admission-review.py")))["parent_isolation"]
FIXTURE = r"""<?php
function archive_admission_enabled(): bool { return $GLOBALS['enabled']; }
function offplan_country_rest_suffix(string $path, string $operation): string {
    return '/offplan-country' . $path . $operation;
}
function rest_url(string $suffix): string {
    $origin = $GLOBALS['wrong_origin'] && str_ends_with($suffix, '/admission')
        ? 'https://wrong-origin.invalid' : 'https://fixture.invalid';
    return $origin . '/wp-json/' . $suffix;
}
function owned_parent_url(string $url, string $expected_path): string {
    return $url === 'https://fixture.invalid' . $expected_path ? $url : '';
}
function document(array $scope, bool $interactive): array {
    $lead = [];
    if ($interactive) {
            $country = isset($scope['country_alias']);
            $route = $country ? offplan_country_rest_suffix($scope['path'], 'lead') : '/lead';
            $lead = ['contextEndpoint' => 'context-fixture', 'leadEndpoint' => $route];
            $interactive = $lead['contextEndpoint'] !== '' && $lead['leadEndpoint'] !== '';
    }
    if (!$interactive) $lead = [];
    $document = ['lead' => $lead];
    $connect = [];
    foreach (['contextEndpoint', 'leadEndpoint'] as $key) {
        $url = $document['lead'][$key] ?? '';
        if ($url !== '') $connect[] = $url;
    }
    return ['interactive' => $interactive, 'connect' => $connect];
}
$native = ['path' => '/enquire/off-plan/'];
$country = ['path' => '/off-plan-dubai-de-de/', 'country_alias' => 'de-DE'];
$enabled = true;
$wrong_origin = false;
$results = [document($native, true), document($country, true), document($country, false)];
$enabled = false;
$results[] = document($country, true);
$enabled = true;
$wrong_origin = true;
$results[] = document($country, true);
echo json_encode($results, JSON_THROW_ON_ERROR);
"""


class ParentPolicyTest(unittest.TestCase):
    def test_exact_admission_endpoint_is_added_only_to_the_interactive_enabled_scope(self):
        process = run([os.environ.get("BSRE_ADMISSION_TEST_PHP", "php"), "-n"],
                      input=EDIT_PARENT(FIXTURE), text=True, capture_output=True, timeout=8, check=True)
        native, country, held, disabled, mismatch = json.loads(process.stdout)
        self.assertEqual(native["connect"], ["context-fixture", "/lead", "https://fixture.invalid/wp-json/bsre/v1/admission"])
        self.assertEqual(country["connect"], ["context-fixture", "/offplan-country/off-plan-dubai-de-de/lead",
                                               "https://fixture.invalid/wp-json/bsre/v1/offplan-country/off-plan-dubai-de-de/admission"])
        self.assertTrue(native["interactive"] and country["interactive"] and disabled["interactive"])
        self.assertEqual(disabled["connect"], ["context-fixture", "/offplan-country/off-plan-dubai-de-de/lead"])
        for blocked in (held, mismatch):
            self.assertEqual(blocked, {"interactive": False, "connect": []})


if __name__ == "__main__":
    unittest.main()

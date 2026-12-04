"""Verify the offline request and evidence replay with synthetic inputs."""

from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import build_paused_rsa_validation as preview
import test_native_paused_children as fixtures
import test_check_paused_rsa_inventory as inventory_fixtures


class ValidateOnlyRsaTest(TestCase):
    def setUp(self):
        fixture = fixtures.PausedChildPreflightTest()
        fixture.setUp()
        self.scope, drafts = fixture.fixture('ads')
        self.review = fixture.rsa_review(self.scope, drafts)
        self.captures = {'DE': fixture.capture('ads', self.scope)}

    def build(self, scope=None, review=None, captures=None, not_before=fixtures.WINDOW_START,
              now=fixtures.NOW, **evidence):
        return preview.build(self.scope if scope is None else scope, self.review if review is None else review,
                             self.captures if captures is None else captures, scope_sha256='a' * 64,
                             review_sha256='b' * 64, capture_pins={'DE': 'c' * 64}, not_before=not_before,
                             now=now, **evidence)

    def inventory_fixture(self):
        case = inventory_fixtures.PausedRsaInventoryTest()
        case.setUp()
        return case

    def validation_capture(self, request, response):
        return {'schema': preview.SCHEMA, 'source': preview.SOURCE, 'account_id': self.scope['account_id'],
                'changes_made': False, 'started_at_utc': '2026-11-30 07:06:00 UTC',
                'completed_at_utc': '2026-11-30 07:07:00 UTC', 'request': deepcopy(request),
                'http_status': 200, 'response': response}

    def test_retains_exact_order_pinned_fields_and_paused_creates(self):
        self.review['ads'][0]['headlines'][2]['pinned_field'] = 'HEADLINE_1'
        self.review['ads'][1]['descriptions'][0]['pinned_field'] = 'DESCRIPTION_1'
        result = self.build()
        self.assertFalse(result['provider_contacted'])
        self.assertFalse(result['apply_authorized'])
        self.assertFalse(result['provider_preview_verified'])
        self.assertFalse(result['hosted_destinations_verified'])
        body = result['body']
        self.assertEqual(set(body), {'validateOnly', 'partialFailure', 'operations'})
        self.assertIs(body['validateOnly'], True)
        self.assertIs(body['partialFailure'], False)
        self.assertEqual(len(body['operations']), 2)
        customer = self.scope['account_id'].replace('-', '')
        for group, review, operation in zip(self.scope['groups'], self.review['ads'], body['operations']):
            self.assertEqual(set(operation), {'create'})
            created = operation['create']
            self.assertEqual(created['status'], 'PAUSED')
            self.assertEqual(created['adGroup'], f"customers/{customer}/adGroups/{group['ad_group_id']}")
            self.assertEqual(created['ad']['finalUrls'], [review['final_url']])
            for kind in ('headlines', 'descriptions'):
                observed = created['ad']['responsiveSearchAd'][kind]
                self.assertEqual([asset['text'] for asset in observed], [asset['text'] for asset in review[kind]])
                self.assertEqual([asset.get('pinnedField') for asset in observed], [asset['pinned_field'] for asset in review[kind]])

    def test_missing_group_and_native_readback_fail_closed(self):
        no_id = deepcopy(self.scope)
        no_id['groups'][0]['ad_group_id'] = None
        with self.assertRaisesRegex(ValueError, 'saved numeric group ID'):
            self.build(scope=no_id)
        with self.assertRaisesRegex(ValueError, 'readback'):
            self.build(captures={})
        enabled = deepcopy(self.captures)
        enabled['DE']['ad_groups'][0]['explicit_status'] = 'Enabled'
        with self.assertRaisesRegex(ValueError, 'group is missing or differs from the selected stage'):
            self.build(captures=enabled)
        with self.assertRaisesRegex(ValueError, 'outside the current verification window'):
            self.build(not_before='2026-11-30 07:04:00 UTC')

    def test_wrong_destination_repeated_group_or_apply_intent_holds(self):
        for case in ('destination', 'duplicate', 'authority'):
            with self.subTest(case=case):
                wrong = deepcopy(self.review)
                if case == 'destination':
                    wrong['ads'][0]['final_url'] = wrong['ads'][1]['final_url']
                elif case == 'duplicate':
                    wrong['ads'][1] = deepcopy(wrong['ads'][0])
                else:
                    wrong['apply_authorized'] = True
                with self.assertRaises(ValueError):
                    self.build(review=wrong)

    def test_refuses_invalid_pin_and_unfillable_positions(self):
        self.review['ads'][0]['headlines'][0]['pinned_field'] = 'DESCRIPTION_1'
        with self.assertRaisesRegex(ValueError, 'Invalid reviewed RSA asset position'):
            self.build()
        for asset in self.review['ads'][0]['headlines']:
            asset['pinned_field'] = 'HEADLINE_1'
        with self.assertRaisesRegex(ValueError, 'positions without eligible assets'):
            self.build()

    def test_baseline_preserves_request_and_exact_validation_matches_without_releasing_ad(self):
        legacy = self.build()
        self.assertNotIn('request', legacy)
        self.assertNotIn('before_sha256', legacy)
        case = self.inventory_fixture()
        options = {'before': case.before, 'before_sha256': 'd' * 64, 'now': inventory_fixtures.NOW}
        baseline = self.build(**options)
        self.assertEqual(baseline['status'], 'HELD_LOCAL_VALIDATE_ONLY')
        self.assertEqual(baseline['preexisting_ad_count'], 0)
        self.assertEqual(baseline['before_sha256'], options['before_sha256'])
        self.assertEqual(baseline['latest_before_utc'], case.before['completed_at_utc'])
        self.assertEqual(baseline['capture_schema'], preview.SCHEMA)
        self.assertEqual(baseline['capture_source'], preview.SOURCE)
        self.assertFalse(baseline['provider_validation_capture_matched'])
        for field in ('method', 'path', 'body'):
            self.assertEqual(baseline[field], legacy[field])
        expected = {'method': legacy['method'], 'url': 'https://googleads.googleapis.com/' + legacy['path'],
                    'body': legacy['body']}
        self.assertEqual(baseline['request'], expected)
        for response in ({}, {'results': []}):
            with self.subTest(response=response):
                matched = self.build(**options, validation=self.validation_capture(expected, response),
                                     validation_sha256='e' * 64)
                self.assertEqual(matched['status'], 'MATCHED_VALIDATE_ONLY_RESPONSE')
                self.assertTrue(matched['provider_validation_capture_matched'])
                self.assertEqual(matched['validation_capture_sha256'], 'e' * 64)
                self.assertEqual(matched['validation_completed_utc'], '2026-11-30 07:07:00 UTC')
                self.assertEqual(matched['provider_requests_executed'], 0)
                for flag in ('provider_contacted', 'provider_preview_verified', 'provider_provenance_verified_here',
                             'hosted_destinations_verified', 'apply_authorized', 'activation_authorized'):
                    self.assertIs(matched[flag], False)

    def test_baseline_rejects_wrong_query_incomplete_pages_and_existing_removed_ad(self):
        case = self.inventory_fixture()
        incomplete = deepcopy(case.before)
        incomplete['pages'][0]['response'].update(nextPageToken='missing-page', totalResultsCount='0', results=[])
        narrowed = deepcopy(case.before)
        narrowed['pages'][0]['request']['body']['query'] += " AND ad_group_ad.ad.type = 'RESPONSIVE_SEARCH_AD'"
        with_ad = deepcopy(case.before)
        removed = deepcopy(case.after['pages'][0]['response']['results'][0])
        removed['adGroupAd']['status'] = 'REMOVED'
        with_ad['pages'][0]['response'].update(totalResultsCount='1', results=[removed])
        for before, message in ((incomplete, 'pagination is incomplete'), (narrowed, 'request differs'),
                                (with_ad, 'pre-existing ad rows in any status')):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.build(before=before, before_sha256='d' * 64, now=inventory_fixtures.NOW)
        with self.assertRaisesRegex(ValueError, 'before capture and its SHA-256 together'):
            self.build(before=case.before, now=inventory_fixtures.NOW)
        with self.assertRaisesRegex(ValueError, 'before capture and its SHA-256 together'):
            self.build(before_sha256='d' * 64)

    def test_validation_requires_baseline_and_rejects_wrong_request_chronology_or_results(self):
        case = self.inventory_fixture()
        options = {'before': case.before, 'before_sha256': 'd' * 64, 'now': inventory_fixtures.NOW}
        request = self.build(**options)['request']
        capture = self.validation_capture(request, {})
        with self.assertRaisesRegex(ValueError, 'Validation requires a complete original before capture'):
            self.build(validation=capture, validation_sha256='e' * 64)
        with self.assertRaisesRegex(ValueError, 'validation capture and its SHA-256 together'):
            self.build(**options, validation=capture)
        wrong_request = deepcopy(capture)
        wrong_request['request']['body']['validateOnly'] = 1
        wrong_order = deepcopy(capture)
        rsa = wrong_order['request']['body']['operations'][0]['create']['ad']['responsiveSearchAd']
        rsa['headlines'].reverse()
        for rejected in (wrong_request, wrong_order,
                         capture | {'source': 'AUTHENTICATED_GOOGLE_ADS_PAUSED_GROUP_VALIDATE_ONLY'},
                         capture | {'started_at_utc': case.before['completed_at_utc']},
                         capture | {'http_status': 200.0},
                         capture | {'response': {'results': [{'resourceName': 'synthetic-mutation-result'}]}},
                         capture | {'response': {'partialFailureError': {}}}):
            with self.subTest(capture=rejected), self.assertRaises(ValueError):
                self.build(**options, validation=rejected, validation_sha256='e' * 64)

    def test_cli_binds_original_capture_bytes(self):
        case = self.inventory_fixture()
        before = self.build(before=case.before, before_sha256='d' * 64, now=inventory_fixtures.NOW)
        records = {'scope': self.scope, 'review': self.review, 'DE': self.captures['DE'], 'before': case.before,
                   'validation': self.validation_capture(before['request'], {})}
        with TemporaryDirectory() as directory, patch.object(preview, 'datetime') as clock:
            clock.now.return_value = inventory_fixtures.NOW
            inputs = {}
            for name, record in records.items():
                path = Path(directory, name + '.json')
                raw = json.dumps(record).encode('utf-8')
                path.write_bytes(raw)
                inputs[name] = [str(path), sha256(raw).hexdigest()]
            args = ['rsa', '--scope', *inputs['scope'], '--rsa-review', *inputs['review'],
                    '--children', 'DE', *inputs['DE'], '--not-before', fixtures.WINDOW_START]
            with patch('sys.argv', args), redirect_stdout(StringIO()) as output:
                self.assertEqual(preview.main(), 0)
            result, legacy = json.loads(output.getvalue()), self.build()
            self.assertEqual(result.keys(), legacy.keys())
            for field in ('status', 'method', 'path', 'body'):
                self.assertEqual(result[field], legacy[field])
            args += ['--before', *inputs['before'], '--validation', *inputs['validation']]
            with patch('sys.argv', args), redirect_stdout(StringIO()) as output:
                self.assertEqual(preview.main(), 0)
            self.assertEqual(json.loads(output.getvalue())['status'], 'MATCHED_VALIDATE_ONLY_RESPONSE')
            for name in ('before', 'validation'):
                path = Path(inputs[name][0])
                original = path.read_bytes()
                path.write_bytes(original + b'\n')
                with self.subTest(name=name), patch('sys.argv', args), redirect_stdout(StringIO()) as output:
                    self.assertEqual(preview.main(), 1)
                    refused = json.loads(output.getvalue())
                    self.assertEqual(refused['status'], 'HOLD')
                    self.assertIn('SHA-256 mismatch', refused['reason'])
                    self.assertIsNone(refused['body'])
                path.write_bytes(original)

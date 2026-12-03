"""Verify the strictly offline request using synthetic group IDs and copy."""

from copy import deepcopy
from unittest import TestCase

import build_paused_rsa_validation as preview
import test_native_paused_children as fixtures


class ValidateOnlyRsaTest(TestCase):
    def setUp(self):
        fixture = fixtures.PausedChildPreflightTest()
        fixture.setUp()
        self.scope, drafts = fixture.fixture('ads')
        self.review = fixture.rsa_review(self.scope, drafts)
        self.captures = {'DE': fixture.capture('ads', self.scope)}

    def build(self, scope=None, review=None, captures=None, not_before=fixtures.WINDOW_START):
        return preview.build(self.scope if scope is None else scope, self.review if review is None else review,
                             self.captures if captures is None else captures, scope_sha256='a' * 64,
                             review_sha256='b' * 64, capture_pins={'DE': 'c' * 64}, not_before=not_before,
                             now=fixtures.NOW)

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

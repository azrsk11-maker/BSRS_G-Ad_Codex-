"""Prepare an offline v26 RSA validation request and replay original evidence."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path

from ads_validate_only import validate_response
from check_ads_settings_readback import pinned_capture, require
from check_native_paused_children import check_native_readbacks, paused_scope, reviewed_ads_by_group
from check_offplan_ad_destinations import capture_time, valid_digest
from check_paused_rsa_inventory import read_pinned, verify as verify_baseline


SCHEMA = 'bsre.offplan.paused-rsa-validation-capture.v1'
SOURCE = 'AUTHENTICATED_GOOGLE_ADS_PAUSED_RSA_VALIDATE_ONLY'


def render_assets(assets, positions):
    pins = {asset['pinned_field'] for asset in assets if asset['pinned_field'] is not None}
    unpinned = sum(asset['pinned_field'] is None for asset in assets)
    require(unpinned >= len(set(positions) - pins), 'The reviewed RSA pins leave positions without eligible assets')
    result = []
    for asset in assets:
        row = {'text': asset['text']}
        if asset['pinned_field'] is not None:
            row['pinnedField'] = asset['pinned_field']
        result.append(row)
    return result


def build(scope, review, captures, *, scope_sha256, review_sha256, capture_pins, not_before,
          before=None, before_sha256=None, validation=None, validation_sha256=None, now=None):
    require(valid_digest(scope_sha256) and valid_digest(review_sha256), 'Expected pins for the exact scope and RSA review')
    require(before is not None or before_sha256 is None, 'Expected the original before capture and its SHA-256 together')
    require((validation is None) == (validation_sha256 is None)
            and (validation is None or valid_digest(validation_sha256)),
            'Expected the original validation capture and its SHA-256 together')
    require(validation is None or before is not None, 'Validation requires a complete original before capture')
    account, parents, _, protected, groups = paused_scope(scope, 'ads')
    now = now or datetime.now(timezone.utc)
    baseline = None
    if before is None:
        check_native_readbacks('ads', groups.values(), captures, capture_pins, not_before, now,
                               account, parents, protected)
    else:
        baseline = verify_baseline(
            scope, review, captures, scope_sha256=scope_sha256, review_sha256=review_sha256,
            child_pins=capture_pins, not_before=not_before, now=now, before=before, before_sha256=before_sha256,
        )
        require(baseline['status'] == 'MATCHED_EMPTY_PAUSED_RSA_BASELINE',
                'Expected a verified all-status empty RSA baseline')
    chosen = reviewed_ads_by_group(groups, review, account)
    customer_id = account.replace('-', '')
    operations = []
    for group_id in groups:
        ad, _, _, _ = chosen[group_id]
        operations.append({'create': {
            'adGroup': f'customers/{customer_id}/adGroups/{group_id}',
            'status': 'PAUSED',
            'ad': {
                'finalUrls': [ad['final_url']],
                'responsiveSearchAd': {
                    'headlines': render_assets(ad['headlines'], ('HEADLINE_1', 'HEADLINE_2', 'HEADLINE_3')),
                    'descriptions': render_assets(ad['descriptions'], ('DESCRIPTION_1', 'DESCRIPTION_2')),
                },
            },
        }})
    result = {
        'status': 'HELD_LOCAL_VALIDATE_ONLY',
        'account_id': account,
        'method': 'POST',
        'path': f'v26/customers/{customer_id}/adGroupAds:mutate',
        'source_pins': {'group_scope': scope_sha256.lower(), 'rsa_review': review_sha256.lower(),
                        'native_group_captures': {market: pin.lower() for market, pin in capture_pins.items()}},
        'body': {'validateOnly': True, 'partialFailure': False, 'operations': operations},
        'provider_contacted': False,
        'provider_preview_verified': False,
        'hosted_destinations_verified': False,
        'apply_authorized': False,
    }
    if baseline is None:
        return result
    request = {'method': result['method'], 'url': 'https://googleads.googleapis.com/' + result['path'],
               'body': result['body']}
    result = {**baseline, **result, 'request': request, 'capture_schema': SCHEMA, 'capture_source': SOURCE,
              'provider_provenance_verified_here': False, 'provider_validation_capture_matched': False}
    if validation is None:
        return result
    completed = validate_response(validation, account, request, capture_time(baseline['latest_before_utc']), now,
                                  schema=SCHEMA, source=SOURCE)
    return {**result, 'status': 'MATCHED_VALIDATE_ONLY_RESPONSE', 'provider_validation_capture_matched': True,
            'validation_capture_sha256': validation_sha256.lower(), 'validation_completed_utc': completed}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--scope', nargs=2, metavar=('FILE', 'SHA256'), required=True)
    parser.add_argument('--rsa-review', nargs=2, metavar=('FILE', 'SHA256'), required=True)
    parser.add_argument('--children', action='append', nargs=3, metavar=('MARKET', 'FILE', 'SHA256'), required=True)
    parser.add_argument('--not-before', metavar='YYYY-MM-DD HH:MM:SS UTC', required=True)
    parser.add_argument('--before', nargs=2, metavar=('FILE', 'SHA256'))
    parser.add_argument('--validation', nargs=2, metavar=('FILE', 'SHA256'))
    args = parser.parse_args()
    try:
        scope_path, scope_pin = args.scope
        review_path, review_pin = args.rsa_review
        captures, pins = {}, {}
        for market, path, pin in args.children:
            require(market not in captures and valid_digest(pin), 'Duplicate market or invalid native capture pin')
            captures[market] = pinned_capture(Path(path), pin)
            pins[market] = pin
        before, before_pin = read_pinned(args.before) if args.before is not None else (None, None)
        validation, validation_pin = read_pinned(args.validation) if args.validation is not None else (None, None)
        result = build(pinned_capture(Path(scope_path), scope_pin), pinned_capture(Path(review_path), review_pin), captures,
                       scope_sha256=scope_pin, review_sha256=review_pin, capture_pins=pins, not_before=args.not_before,
                       before=before, before_sha256=before_pin, validation=validation, validation_sha256=validation_pin)
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as error:
        result = {'status': 'HOLD', 'reason': str(error), 'body': None, 'provider_contacted': False, 'apply_authorized': False}
    print(json.dumps(result, indent=2))
    return 0 if result['body'] is not None else 1


if __name__ == '__main__':
    raise SystemExit(main())

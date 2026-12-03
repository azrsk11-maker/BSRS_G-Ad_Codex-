"""Prepare an offline v26 validate-only request with the exact reviewed RSA pins."""

from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path

from check_ads_settings_readback import pinned_capture, require
from check_native_paused_children import check_native_readbacks, paused_scope, reviewed_ads_by_group
from check_offplan_ad_destinations import valid_digest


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


def build(scope, review, captures, *, scope_sha256, review_sha256, capture_pins, not_before, now=None):
    require(valid_digest(scope_sha256) and valid_digest(review_sha256), 'Expected pins for the exact scope and RSA review')
    account, parents, _, protected, groups = paused_scope(scope, 'ads')
    now = now or datetime.now(timezone.utc)
    check_native_readbacks('ads', groups.values(), captures, capture_pins, not_before, now, account, parents, protected)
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
    return {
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


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--scope', nargs=2, metavar=('FILE', 'SHA256'), required=True)
    parser.add_argument('--rsa-review', nargs=2, metavar=('FILE', 'SHA256'), required=True)
    parser.add_argument('--children', action='append', nargs=3, metavar=('MARKET', 'FILE', 'SHA256'), required=True)
    parser.add_argument('--not-before', metavar='YYYY-MM-DD HH:MM:SS UTC', required=True)
    args = parser.parse_args()
    try:
        scope_path, scope_pin = args.scope
        review_path, review_pin = args.rsa_review
        captures, pins = {}, {}
        for market, path, pin in args.children:
            require(market not in captures and valid_digest(pin), 'Duplicate market or invalid native capture pin')
            captures[market] = pinned_capture(Path(path), pin)
            pins[market] = pin
        result = build(pinned_capture(Path(scope_path), scope_pin), pinned_capture(Path(review_path), review_pin), captures,
                       scope_sha256=scope_pin, review_sha256=review_pin, capture_pins=pins, not_before=args.not_before)
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as error:
        result = {'status': 'HOLD', 'reason': str(error), 'body': None, 'provider_contacted': False, 'apply_authorized': False}
    print(json.dumps(result, indent=2))
    return 0 if result['body'] is not None else 1


if __name__ == '__main__':
    raise SystemExit(main())

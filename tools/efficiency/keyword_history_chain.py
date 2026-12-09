"""Run pinned admission modules over freshly verified, detached prior data.

No history, verdict or fixture is loaded from disk. Each module executes its
original setup, extension and complete test suite. Changed sources fall back
to independent workers; failed or skipped predecessors cannot supply a base.
"""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
from types import ModuleType
import unittest

CANONICAL_FOLDER = Path(__file__).resolve().parents[1] / 'keyword-system'
CLASSES = {'test_apprenticeship_admission': 'ApprenticeshipAdmissionTests',
 'test_ofqual_occupational_admission': 'OfqualOccupationalAdmissionTests',
 'test_ofqual_veterinary_admission': 'OfqualVeterinaryAdmissionTests',
 'test_bank_credential_admission': 'BankCredentialAdmissionTests',
 'test_bank_support_admission': 'BankSupportAdmissionTests',
 'test_ofqual_animal_care_admission': 'AnimalCareAdmissionTests',
 'test_bank_channel_login_admission': 'BankChannelLoginAdmissionTests',
 'test_front_office_document_admission': 'FrontOfficeDocumentAdmissionTests',
 'test_septic_grease_admission': 'SepticGreaseAdmissionTests',
 'test_trade_services_admission': 'TradeServicesAdmissionTests',
 'test_pest_commercial_services_admission': 'PestCommercialServicesAdmissionTests',
 'test_pool_sprinkler_admission': 'PoolSprinklerAdmissionTests'}
CHAIN = tuple(CLASSES)
SOURCE_PINS = {'test_apprenticeship_admission': 'e92fc0afef782ff55a5fd9da87af83c8cd22f77ed35210085287b1e9bc4e0f1b',
 'apprenticeship_admission': 'a99a91d7121296dec9dca439d64ff226a264770a8b5f0859cb99df31be2f7ebe',
 'test_ofqual_occupational_admission': '72631013f3e0ecbad1521ec7693158aafa540e7f688d46939e79d4488d3d508d',
 'ofqual_occupational_admission': '4e3840b019fb94e7fa441af318f4dc48c13302901618783e2eaca735181f173c',
 'test_ofqual_veterinary_admission': 'a61ccbfe601a977a67f33dc92ef319337f5aeea2a506465737d45b9c28adc122',
 'ofqual_veterinary_admission': 'ef26d534f47e9c278a40ba613efbbae424e0d965a70bbd61c87482399e13c7e4',
 'test_bank_credential_admission': '1e1addf06589f1de76e4c2c37fa400f7180873e509704f4f5f29c75298af21a3',
 'bank_credential_admission': '60d9dd2c8be19a7bca7049175ff2fbcf84ee39a5ca7d2c482b022f6c7a31f576',
 'test_bank_support_admission': '3ab0e4dfa443d153b8bf4c948fec256b5b53d83915307fbbdd93531e22fc6fff',
 'bank_support_admission': '7751b56078497921dae4e812c1299e30a699b7acd661f200ef034216d703565f',
 'test_ofqual_animal_care_admission': '2348b5d880d0e22d6059af6b12c49eb11909dc53ce08ef8a35842c18b05171da',
 'ofqual_animal_care_admission': '41e08b991106a6ca3a7b89b9223f8187549c835ba347cb38ce368d36568e6208',
 'test_bank_channel_login_admission': '90093edaf151961dcd19cbcfe33abd457945ee3f8f243dda873b2ec2933b74f6',
 'bank_channel_login_admission': '713f71f452eacbba3a07d515b932cfd914eea97d3953aaa610d0cc9071c31fbd',
 'test_front_office_document_admission': '7e8f5cc2cfaf3ece17ff785b3acf2e6a7f6c3f9847ac6b28bdda6ae2b6e8959c',
 'front_office_document_admission': '9331de366ef52d2246ac30c413386bd45fe4a02697c0f3933864f99d1c3d035f',
 'test_septic_grease_admission': '53977d0f6bfca4ec4319c84bf670e525dd499738b036610add1dda1814c394c5',
 'septic_grease_admission': '1d303a9f75e68c86c57c360632a5b64f0981574c11fe875bf7e5893a8f6a35a3',
 'test_trade_services_admission': '10839f4d06959ebd247a31c0f328a2c4a3d45862f3f76a2fade4d7161a2b9ebf',
 'trade_services_admission': 'a6226777575f828237efbb31330fbf5cba57487a892d4f0221e86592f1581f3b',
 'test_pest_commercial_services_admission': '718e1a197d13f25fce59f415c6585b2853ef553574203fba609729f22331f558',
 'pest_commercial_services_admission': '53bae39595b5d15be8d61630be29b3519ec9c78b52ba80d4a6f4a1b755f76c48',
 'test_pool_sprinkler_admission': '00a337a4d14c12c63ff5a0b63b09d81556a895c74de70e3295453c6159f5a524',
 'pool_sprinkler_admission': 'a5a77e8cce2027b58398c96d3bbf6bdda091138922ea7f53197fa735c0ce3ad4',
 'current_negative_library': '77122074aae8dbd050e4e00d4f659870aff107449461ade9e5edfa7fdfc94795',
 'append_only_admission': '077053f8098ed75776fc06a533655910caac77df50fd5017700be7ab3ed0904f'}

SAVED_CASES = {'test_apprenticeship_admission': 'test_apprenticeship_admission.ApprenticeshipAdmissionTests.test_saved_outputs_bind_actual_full_audit_counts_and_no_exports',
 'test_ofqual_occupational_admission': 'test_ofqual_occupational_admission.OfqualOccupationalAdmissionTests.test_saved_outputs_bind_all_counts_without_approvals_or_target_transfers',
 'test_ofqual_veterinary_admission': 'test_ofqual_veterinary_admission.OfqualVeterinaryAdmissionTests.test_saved_outputs_bind_all_counts_without_approvals_or_target_transfers',
 'test_bank_credential_admission': 'test_bank_credential_admission.BankCredentialAdmissionTests.test_saved_generic_audit_does_not_promote_approvals_or_transfer_targets',
 'test_bank_support_admission': 'test_bank_support_admission.BankSupportAdmissionTests.test_saved_outputs_do_not_grant_approval_or_transfer_targets',
 'test_ofqual_animal_care_admission': 'test_ofqual_animal_care_admission.AnimalCareAdmissionTests.test_saved_audit_and_allocation_remain_non_deployable',
 'test_bank_channel_login_admission': 'test_bank_channel_login_admission.BankChannelLoginAdmissionTests.test_saved_outputs_do_not_grant_approval_or_transfer_targets'}

def saved_case_verified(name, result):
    return (result['passed'] is True and result['receipt'].get('skipped') == 0
            and result['receipt'].get('expected_failures') == 0
            and SAVED_CASES.get(name) is not None
            and SAVED_CASES[name] in result['expected'])


def sources_match(folder):
    try:
        if Path(folder).resolve(strict=True) != CANONICAL_FOLDER:
            return False
        for name, pin in SOURCE_PINS.items():
            path = CANONICAL_FOLDER / (name + '.py')
            if path.resolve(strict=True) != path or sha256(path.read_bytes()).hexdigest() != pin:
                return False
        return True
    except (OSError, RuntimeError):
        return False


def groups(workers):
    # Two independent contiguous chains balance the measured history work.
    # Each group reconstructs its own first base through the original setup.
    return tuple(CHAIN[i:i + 8] for i in range(0, len(CHAIN), 8)) if workers > 1 else (CHAIN,)


def loaded_class(name):
    module = sys.modules.get(name)
    if not isinstance(module, ModuleType) or Path(module.__file__).resolve(strict=True) != CANONICAL_FOLDER / (name + '.py'):
        raise ValueError('Unexpected loaded test module')
    cls = getattr(module, CLASSES[name])
    stage = sys.modules.get(name.removeprefix('test_'))
    for dependency in (stage, module.stage, module.current):
        if not isinstance(dependency, ModuleType) or dependency.__name__ not in SOURCE_PINS or Path(dependency.__file__).resolve(strict=True) != CANONICAL_FOLDER / (dependency.__name__ + '.py'):
            raise ValueError('Unexpected loaded history dependency')
    if (module.e is not stage or module.stage.__name__ != 'append_only_admission'
            or module.current.__name__ != 'current_negative_library'
            or not isinstance(cls, type) or not issubclass(cls, unittest.TestCase)
            or cls.__module__ != name or cls.__qualname__ != CLASSES[name]
            or getattr(cls, 'FRESH_BASE', False) is not None
            or getattr(cls, 'FRESH_INPUTS', None) is not None):
        raise ValueError('Changed fresh fixture API')
    return module, cls


@contextmanager
def reuse_previous(folder, previous, name, verified, saved_verified, expected):
    target = None
    if verified is True:
        try:
            if not sources_match(folder) or CHAIN.index(name) != CHAIN.index(previous) + 1:
                raise ValueError('Changed chain')
            prior, source = loaded_class(previous)
            current, target = loaded_class(name)
            identities = [name + '.' + CLASSES[name] + '.' + method for method in unittest.TestLoader().getTestCaseNames(target)]
            if identities != list(expected) or type(vars(source).get('inputs')) is not dict:
                raise ValueError('Changed test identities or prior input')
            # The seven pinned positive saved-output tests already execute the
            # complete verifier on these exact inputs. Other stages execute it
            # here. No historical or serialized verdict can supply this flag.
            source_ids = [previous + '.' + CLASSES[previous] + '.' + method
                          for method in unittest.TestLoader().getTestCaseNames(source)]
            if not (saved_verified is True and SAVED_CASES.get(previous) in source_ids):
                prior.e.check_saved(source.inputs, prior.e.first.ROOT, source.when)
            base = deepcopy(source.inputs)
            if current.stage.digest(base) != current.e.BASE_SHA256:
                raise ValueError('Fresh prior body differs from next stage base')
        except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
            target = None
    if target is None:
        yield False
        return
    target.FRESH_BASE = base
    try:
        yield True
    finally:
        target.FRESH_BASE = None


def release_fixture(name):
    # Every test and receipt is finished before release. Retain no growing chain
    # of large class fixtures in this contained process.
    _module, cls = loaded_class(name)
    for field in ('base', 'inputs', 'material'):
        if field in vars(cls):
            delattr(cls, field)

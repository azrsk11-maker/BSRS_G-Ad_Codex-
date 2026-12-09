"""Synthetic tests of fresh chain handoff; no historical reconstruction."""
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

import keyword_history_chain as chain
import keyword_modules as runner


class KeywordHistoryChainTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        names = ('test_first_admission', 'test_second_admission')
        self.names = names
        modules = {}
        pins = {}
        for name in (*names, 'first_admission', 'second_admission', 'append_only_admission', 'current_negative_library'):
            module = ModuleType(name)
            path = self.folder / (name + '.py')
            path.write_bytes(('# Synthetic ' + name + '\n').encode('ascii'))
            module.__file__ = str(path)
            modules[name] = module
            pins[name] = sha256(path.read_bytes()).hexdigest()
        self.modules = modules
        self.enterContext(patch.dict(sys.modules, modules))
        self.enterContext(patch.multiple(chain, CANONICAL_FOLDER=self.folder,
            CLASSES=dict.fromkeys(names, 'Cases'), CHAIN=names, SOURCE_PINS=pins))
        for name in names:
            def test_one(self): pass
            cls = type('Cases', (unittest.TestCase,), {'__module__': name,
                'FRESH_BASE': None, 'FRESH_INPUTS': None, 'test_one': test_one})
            module = modules[name]
            module.Cases = cls
            module.e = modules[name.removeprefix('test_')]
            module.stage = modules['append_only_admission']
            module.current = modules['current_negative_library']
            module.e.first = type('First', (), {'ROOT': self.folder})()
            module.e.check_saved = Mock()
            module.e.BASE_SHA256 = 'fresh-digest'
        self.prior = modules[names[0]].Cases
        self.target = modules[names[1]].Cases
        self.prior.inputs = {'records': [{'synthetic': 'original'}]}
        self.prior.base = {}
        self.prior.material = {}
        self.prior.when = 'synthetic-date'
        modules['append_only_admission'].digest = Mock(return_value='fresh-digest')
        self.ids = [names[1] + '.Cases.test_one']

    def context(self, verified=True, ids=None):
        return chain.reuse_previous(self.folder, *self.names, verified, False, self.ids if ids is None else ids)

    def test_handoff_rechecks_saved_outputs_detaches_and_restores_after_error(self):
        with self.assertRaisesRegex(RuntimeError, 'synthetic'):
            with self.context() as reused:
                self.assertTrue(reused)
                self.target.FRESH_BASE['records'][0]['synthetic'] = 'changed'
                self.assertEqual(self.prior.inputs['records'][0]['synthetic'], 'original')
                self.assertIsNone(self.target.FRESH_INPUTS)
                raise RuntimeError('synthetic')
        self.assertIsNone(self.target.FRESH_BASE)
        self.modules['first_admission'].check_saved.assert_called_once_with(self.prior.inputs, self.folder, self.prior.when)

    def test_only_exact_positive_case_with_fresh_complete_proof_avoids_duplicate_check(self):
        identity = self.names[0] + '.Cases.test_one'
        result = {'passed': True, 'expected': [identity], 'receipt': {'skipped': 0, 'expected_failures': 0}}
        with patch.object(chain, 'SAVED_CASES', {self.names[0]: identity}):
            self.assertTrue(chain.saved_case_verified(self.names[0], result))
            with chain.reuse_previous(self.folder, *self.names, True, True, self.ids) as reused:
                self.assertTrue(reused)
            self.modules['first_admission'].check_saved.assert_not_called()
            for changed in ({**result, 'passed': False}, {**result, 'expected': []},
                            {**result, 'receipt': {'skipped': 1, 'expected_failures': 0}},
                            {**result, 'receipt': {'skipped': 0, 'expected_failures': 1}}):
                self.assertFalse(chain.saved_case_verified(self.names[0], changed))
        with chain.reuse_previous(self.folder, *self.names, True, True, self.ids) as reused:
            self.assertTrue(reused)
        self.modules['first_admission'].check_saved.assert_called_once()

    def test_failed_predecessor_does_not_supply_a_base(self):
        for verified in (False, None, 1):
            with self.context(verified) as reused:
                self.assertFalse(reused)
        self.modules['first_admission'].check_saved.assert_not_called()

    def test_changed_saved_output_or_base_digest_falls_back(self):
        self.modules['first_admission'].check_saved.side_effect = ValueError('synthetic changed saved output')
        with self.context() as reused: self.assertFalse(reused)
        self.modules['first_admission'].check_saved.side_effect = None
        self.modules['append_only_admission'].digest.return_value = 'changed'
        with self.context() as reused: self.assertFalse(reused)

    def test_changed_test_identities_or_preset_fixture_fall_back(self):
        for ids in ([], self.ids + self.ids, ['unknown']):
            with self.context(ids=ids) as reused: self.assertFalse(reused)
        self.target.FRESH_INPUTS = {}
        with self.context() as reused: self.assertFalse(reused)

    def test_changed_source_or_loaded_dependency_falls_back(self):
        self.modules[self.names[1]].e = self.modules['first_admission']
        with self.context() as reused: self.assertFalse(reused)
        self.modules[self.names[1]].e = self.modules['second_admission']
        (self.folder / 'first_admission.py').write_bytes(b'# changed synthetic source')
        with self.context() as reused: self.assertFalse(reused)

    def test_noncanonical_folder_and_reversed_chain_fall_back(self):
        self.assertFalse(chain.sources_match(self.folder / 'missing'))
        with chain.reuse_previous(self.folder, self.names[1], self.names[0], True, False, self.ids) as reused:
            self.assertFalse(reused)

    def test_release_drops_finished_fixture_only(self):
        chain.release_fixture(self.names[0])
        for field in ('base', 'inputs', 'material'):
            self.assertNotIn(field, vars(self.prior))
        self.assertIsNone(self.prior.FRESH_BASE)
        self.assertTrue(callable(self.prior.test_one))

    def test_terminal_collection_keeps_individual_outcomes_and_rejects_unverified_reuse(self):
        import json
        from copy import deepcopy
        expected = dict.fromkeys(self.names, ['synthetic'])
        (self.folder / 'finished.json').write_text(json.dumps(dict.fromkeys(self.names, 0)), encoding='utf-8')
        valid = {'passed': True, 'receipt': {'elapsed_seconds': 0.5, 'skipped': 0, 'expected_failures': 0}}
        for field in (None, 'skipped', 'expected_failures', 'passed', 'first_reuse'):
            rows = [deepcopy(valid), deepcopy(valid)]
            rows[1]['receipt']['history_reused'] = True
            if field in ('skipped', 'expected_failures'): rows[0]['receipt'][field] = 1
            elif field == 'passed': rows[0]['passed'] = False
            elif field == 'first_reuse': rows[0]['receipt']['history_reused'] = True
            with patch.object(runner, 'collect', side_effect=rows):
                result = runner.collect_job(self.folder, self.names, expected, 0, 2.0)
            self.assertEqual(result[self.names[1]]['passed'], field is None)
            self.assertEqual(result[self.names[1]]['elapsed_seconds'], 0.5)

    def test_groups_partition_every_module_without_changing_order(self):
        names = tuple('synthetic_' + str(i) for i in range(12))
        with patch.object(chain, 'CHAIN', names):
            self.assertEqual(chain.groups(1), (names,))
            for workers in (2, 3, 4):
                groups = chain.groups(workers)
                self.assertEqual(tuple(x for group in groups for x in group), names)
                self.assertEqual(tuple(map(len, groups)), (8, 4))

    def test_scheduler_retains_every_module_for_all_worker_counts(self):
        expected = {name: [] for name in (*self.names, 'test_unrelated')}
        for workers in (1, 2, 3, 4):
            jobs = list(runner.scheduled_jobs(self.folder, expected, workers))
            self.assertEqual(jobs, [self.names, ('test_unrelated',)])
            self.assertCountEqual([name for job in jobs for name in job], expected)
        with patch.object(chain, 'sources_match', return_value=False):
            jobs = list(runner.scheduled_jobs(self.folder, expected, 2))
            self.assertTrue(all(len(job) == 1 for job in jobs))


if __name__ == '__main__':
    unittest.main()

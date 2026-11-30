"""離線時間與資源測試；數值／證據皆為合成資料，不代表真實表演或授權。"""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('timing_test_module', ROOT/'scripts/check_timing.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
validator_spec = importlib.util.spec_from_file_location('timing_contract_test', ROOT/'scripts/validate_shot.py')
validator = importlib.util.module_from_spec(validator_spec)
validator_spec.loader.exec_module(validator)


def action(aid, start, end, bounds=None, after=(), resources=(), kind='estimate', beat_id=None):
    result = {'id': aid, 'start': start, 'end': end,
              'duration_range_seconds': bounds if bounds is not None else [end-start, end-start],
              'after': list(after), 'exclusive_resources': list(resources),
              'evidence': {'kind': kind, 'source': 'SYNTHETIC TEST ONLY', 'note': 'SYNTHETIC: not measured performance'}}
    if beat_id is not None:
        result['beat_id'] = beat_id
    return result


def plan(*actions):
    return {'basis': 'SYNTHETIC local timing test; no actual performance was measured', 'actions': list(actions)}


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.d = plan(action('reach', 0, 2, [1, 2], resources=['actor.left_hand']),
                      action('close', 2, 4, [1, 2], after=['reach'], resources=['actor.left_hand']))

    def report(self, target=4, beats=None):
        return m.check_timing(self.d, target, beats)

    def has(self, fragment, field='errors', **kwargs):
        report = self.report(**kwargs)
        self.assertTrue(any(fragment in message for message in report[field]), report)

    def test_conservative_estimate_is_distinguished_from_observation(self):
        report = self.report()
        self.assertEqual(report['status'], 'fits_estimate')
        self.assertEqual(report['critical_path_seconds'], {'lower': 2, 'upper': 4})
        self.assertEqual(report['errors'], [])
        self.assertTrue(any('估計值' in note for note in report['notes']))

    def test_observed_and_rehearsed_are_supported_only_on_record(self):
        for item, kind in zip(self.d['actions'], ('observed', 'rehearsal')):
            item['evidence']['kind'] = kind
        report = self.report()
        self.assertEqual(report['status'], 'supported_on_record')
        self.assertTrue(any('未播放或認證來源' in note for note in report['notes']))

    def test_dependency_critical_path_uses_max_for_parallel_branches(self):
        self.d = plan(action('A', 0, 3), action('B', 0, 4), action('C', 4, 6, after=['A', 'B']))
        report = self.report(target=6)
        self.assertEqual(report['critical_path_seconds'], {'lower': 6, 'upper': 6})
        self.assertEqual(report['status'], 'fits_estimate')

    def test_resource_order_adds_serial_time_without_an_after_edge(self):
        self.d['actions'][1]['after'] = []
        self.assertEqual(self.report()['critical_path_seconds'], {'lower': 2, 'upper': 4})

    def test_shared_hand_overlap_is_rejected(self):
        self.d['actions'][1].update(start=1, end=3, after=[])
        self.has('獨占資源 actor.left_hand')

    def test_different_resources_can_run_in_parallel(self):
        self.d['actions'][1].update(start=0, end=2, after=[], exclusive_resources=['actor.right_hand'])
        self.assertEqual(self.report()['status'], 'fits_estimate')
        self.assertEqual(self.report()['critical_path_seconds']['upper'], 2)

    def test_resource_endpoint_can_be_handed_off(self):
        self.assertEqual(self.report()['errors'], [])

    def test_dependency_cannot_finish_later_in_same_window(self):
        self.d['actions'][1].update(start=1, end=3, exclusive_resources=[])
        self.has('前置動作 reach 尚未結束')

    def test_cycle_is_reported_even_when_schedule_also_conflicts(self):
        self.d['actions'][0]['after'] = ['close']
        self.has('有循環')

    def test_unknown_predecessor_is_rejected(self):
        self.d['actions'][1]['after'] = ['missing']
        self.has('不存在')

    def test_window_below_known_minimum_is_overrun(self):
        self.d['actions'][0]['end'] = 0.000001
        report = self.report()
        self.assertEqual(report['status'], 'overrun')
        self.has('短於已列最低需求')

    def test_lower_critical_path_exceeding_target_is_overrun(self):
        for item in self.d['actions']:
            item.update(duration_range_seconds=[3, 4], start=None, end=None)
        report = self.report()
        self.assertEqual(report['status'], 'overrun')
        self.assertEqual(report['critical_path_seconds'], {'lower': 6, 'upper': 8})
        self.has('已知下界 6s')

    def test_upper_fits_shot_but_spills_window_is_uncertain(self):
        self.d['actions'][0]['duration_range_seconds'] = [1, 2.5]
        report = self.report(target=8)
        self.assertEqual(report['status'], 'uncertain')
        self.assertEqual(report['errors'], [])
        self.has('超出分配窗口', field='unresolved', target=8)

    def test_unknown_duration_does_not_become_zero_second_completion(self):
        self.d['actions'][0]['duration_range_seconds'] = [None, None]
        report = self.report()
        self.assertEqual(report['status'], 'uncertain')
        self.assertIsNone(report['critical_path_seconds']['lower'])
        self.assertIsNone(report['critical_path_seconds']['upper'])
        self.has('時間範圍未知', field='unresolved')

    def test_missing_range_is_unresolved(self):
        del self.d['actions'][0]['duration_range_seconds']
        self.has('時間範圍未知', field='unresolved')

    def test_missing_basis_or_source_is_not_supported(self):
        self.d['basis'] = ''
        self.d['actions'][0]['evidence']['source'] = ''
        self.has('timing.basis', field='unresolved')
        self.has('缺少 source', field='unresolved')

    def test_unknown_windows_are_unresolved(self):
        self.d['actions'][0]['start'] = None
        self.has('尚未排定完整', field='unresolved')

    def test_schedule_cannot_exceed_target(self):
        self.d['actions'][1]['end'] = 5
        self.assertEqual(self.report()['status'], 'overrun')

    def test_partial_windows_still_reject_known_deadline_overrun(self):
        for start, end, bounds in ((None, 5, [1, 2]), (5, None, [1, 2]), (3, None, [2, 2])):
            with self.subTest(start=start, end=end, bounds=bounds):
                self.d = plan(action('A', 0, 2, bounds))
                self.d['actions'][0].update(start=start, end=end)
                report = self.report()
                self.assertEqual(report['status'], 'overrun', report)
                self.assertTrue(report['errors'])

    def test_malformed_and_nonfinite_ranges_are_rejected(self):
        for bounds in ([2, 1], [-1, 2], [True, 2], [1, float('nan')], [1, float('inf')], [1], '1-2'):
            with self.subTest(bounds=bounds):
                self.d['actions'][0]['duration_range_seconds'] = bounds
                self.assertTrue(self.report()['errors'])

    def test_duplicate_action_and_resource_ids_are_rejected(self):
        self.d['actions'][1]['id'] = 'reach'
        self.has('ID 缺失或重複')
        self.d['actions'][1]['id'] = 'close'
        self.d['actions'][0]['exclusive_resources'] = ['hand', 'hand']
        self.has('不可重複')

    def test_missing_actions_stay_unresolved(self):
        self.d['actions'] = []
        self.assertEqual(self.report()['status'], 'uncertain')

    def test_unresolved_plan_is_note_but_submit_is_error(self):
        self.d['basis'] = ''
        self.assertEqual(m.validate_timing(self.d, 4, 'plan')[0], [])
        self.assertTrue(m.validate_timing(self.d, 4, 'submit')[0])

    def test_full_contract_actions_are_bound_to_beats(self):
        beats = [{'id': 'B01', 'start': 0, 'end': 2}, {'id': 'B02', 'start': 2, 'end': 4}]
        for item, beat in zip(self.d['actions'], beats):
            item['beat_id'] = beat['id']
        self.assertEqual(self.report(beats=beats)['status'], 'fits_estimate')
        beats[0]['end'] = 1
        self.has('排程超出所屬節拍', beats=beats)

    def test_partial_window_known_endpoint_must_stay_in_its_beat(self):
        self.d = plan(action('A', 0, 2, beat_id='B01'))
        self.d['actions'][0].update(start=None, end=3)
        self.has('排程超出所屬節拍', beats=[{'id': 'B01', 'start': 0, 'end': 2}])

    def test_uncovered_beat_and_missing_beat_link_are_unresolved(self):
        self.has('缺少所屬 beat_id', field='unresolved', beats=[{'id': 'B01', 'start': 0, 'end': 4}])
        self.has('尚未覆蓋此節拍', field='unresolved', beats=[{'id': 'B01', 'start': 0, 'end': 4}])

    def test_unknown_beat_id_is_rejected(self):
        self.d['actions'][0]['beat_id'] = 'B99'
        self.has('不存在', beats=[{'id': 'B01', 'start': 0, 'end': 4}])

    def test_explicit_hold_covers_a_waiting_beat(self):
        self.d = plan(action('hold', 0, 4, beat_id='B01'))
        self.assertEqual(self.report(beats=[{'id': 'B01', 'start': 0, 'end': 4}])['status'], 'fits_estimate')

    def test_no_universal_action_duration_threshold(self):
        self.d = plan(action('brief_event', 0, 0.000001, [0.000001, 0.000001]))
        self.assertEqual(self.report()['status'], 'fits_estimate')

    def test_old_historical_plan_without_timing_still_passes(self):
        data = json.loads((ROOT/'tests/fixtures/taxi-v12-contract.json').read_text(encoding='utf-8'))
        self.assertEqual(validator.validate(data)[0], [])
        self.assertTrue(any('缺少 timing' in error for error in validator.validate(data, 'submit')[0]))

    def test_timing_is_bound_by_fingerprint(self):
        data = json.loads((ROOT/'tests/fixtures/taxi-v14-contract.json').read_text(encoding='utf-8'))
        before = validator.fingerprint(data)
        data['timing'] = copy.deepcopy(self.d)
        self.assertNotEqual(before, validator.fingerprint(data))
        before = validator.fingerprint(data)
        data['timing']['actions'][0]['evidence']['note'] += ' changed'
        self.assertNotEqual(before, validator.fingerprint(data))

    def test_standalone_cli_reports_json_without_writing_artifacts(self):
        with tempfile.TemporaryDirectory(prefix='aicinema-timing-test-') as directory:
            path = Path(directory)/'timing.json'
            path.write_text(json.dumps(self.d), encoding='utf-8')
            result = subprocess.run([sys.executable, str(ROOT/'scripts/check_timing.py'), str(path), '--duration', '4', '--stage', 'submit'],
                                    capture_output=True, text=True, timeout=10,
                                    env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['status'], 'fits_estimate')
            self.assertEqual([p.name for p in Path(directory).iterdir()], ['timing.json'])

    def test_full_contract_cli_cannot_use_null_beats_as_standalone_sentinel(self):
        with tempfile.TemporaryDirectory(prefix='aicinema-timing-test-') as directory:
            path = Path(directory)/'contract.json'
            path.write_text(json.dumps({'duration_seconds': 4, 'beats': None, 'timing': self.d}), encoding='utf-8')
            result = subprocess.run([sys.executable, str(ROOT/'scripts/check_timing.py'), str(path), '--stage', 'submit'],
                                    capture_output=True, text=True, timeout=10,
                                    env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
            self.assertEqual(result.returncode, 2)
            self.assertIn('不可略過節拍綁定', result.stderr)


if __name__ == '__main__':
    unittest.main()

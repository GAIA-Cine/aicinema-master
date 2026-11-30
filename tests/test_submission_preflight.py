"""Offline request/provenance regressions. All media bytes and approvals are synthetic."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from preflight_test_support import prepare_preflight

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('submission_validator', ROOT/'scripts/validate_shot.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class SubmissionPreflightTests(unittest.TestCase):
    def setUp(self):
        self.d = json.loads((ROOT/'tests/fixtures/taxi-v14-contract.json').read_text(encoding='utf-8'))
        self.d['example_only'] = False
        for index, ref in enumerate(self.d['references']): ref['asset_id'] = f'synthetic-current-{index}'
        for gate in self.d['review'].values(): gate.update(status='pass', evidence='SYNTHETIC TEST ONLY')
        for risk in self.d['risks']: risk.update(status='resolved', evidence='SYNTHETIC TEST ONLY')
        for prop in self.d['behavior']['introduced_props']: prop['status'] = 'approved_design'
        self.d['destination']['account'] = 'SYNTHETIC TEST ACCOUNT'
        self.d['approval'].update(status='approved', quote_ref='synthetic-quote', quoted_credits=0,
                                 billing='free', approval_evidence='SYNTHETIC ONLY; not authorization')
        self.directory = prepare_preflight(self, self.d)
        self.parking = self.d['hard_locks'][-1]
        self.baseline = {'hard_locks': copy.deepcopy(self.d['hard_locks']), 'unresolved': [self.parking],
            'required_support_contacts': [{'entity': 'taxi', 'contact_keys': copy.deepcopy(self.d['spatial']['supports'][0]['contact_keys'])}]}
        self.d['preflight']['mode'] = 'repair'
        self.d['preflight']['coverage'][-1]['remediation'] = 'SYNTHETIC: inspect corrected support input'
        self.baseline_path = self.directory/'baseline.json'
        self.seal_baseline()
        self.outbound = copy.deepcopy(m.request_envelope(self.d))
        self.rehash()

    def seal_baseline(self):
        content = (json.dumps(self.baseline, ensure_ascii=False, indent=2)+'\n').encode('utf-8')
        self.baseline_path.write_bytes(content)
        self.baseline_hash = hashlib.sha256(content).hexdigest()
        self.d['preflight']['baseline_sha256'] = self.baseline_hash

    def rehash(self): self.d['approval']['approved_fingerprint'] = m.fingerprint(self.d)

    def errors(self):
        return m.validate(self.d, 'submit', self.outbound, self.baseline, self.baseline_hash)[0]

    def has(self, fragment):
        errors = self.errors()
        self.assertTrue(any(fragment in error for error in errors), errors)

    def cli(self, include_request=True, include_baseline=True, receipt=True):
        self.contract_path = self.directory/'contract.json'
        self.request_path = self.directory/'outbound.json'
        self.receipt_path = self.directory/'receipt.json'
        self.contract_path.write_text(json.dumps(self.d, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        self.request_path.write_text(json.dumps(self.outbound, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        command = [sys.executable, str(ROOT/'scripts/validate_shot.py'), str(self.contract_path), '--stage', 'submit']
        if include_request: command.extend(['--request', str(self.request_path)])
        if include_baseline: command.extend(['--baseline', str(self.baseline_path)])
        if receipt: command.extend(['--receipt', str(self.receipt_path)])
        return subprocess.run(command, text=True, capture_output=True, timeout=15,
                              env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})

    def extracted_frame(self):
        source = self.d['references'][-1]
        path = self.directory/'synthetic-extracted-frame.bin'
        content = b'SYNTHETIC DERIVED FRAME; no video was decoded'
        path.write_bytes(content)
        evidence = {'alias': source['alias'], 'asset_id': source['asset_id'], 'artifact_path': str(path),
            'artifact_sha256': hashlib.sha256(content).hexdigest(), 'parent_media_sha256': source['sha256'],
            'locator': 'synthetic t=0 contact region', 'observation': 'SYNTHETIC ONLY; no pixels interpreted'}
        self.d['preflight']['coverage'][-1]['evidence'] = [evidence]
        return source, evidence, path

    def test_complete_current_evidence_and_all_four_contacts_pass(self):
        self.assertEqual(self.errors(), [])

    def test_missing_request_cannot_make_submit_receipt(self):
        result = self.cli(include_request=False)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('缺少精確 outbound', result.stdout)
        self.assertFalse(self.receipt_path.exists())

    def test_contract_without_scene_preflight_cannot_submit(self):
        del self.d['preflight']
        self.rehash()
        self.has('缺少 preflight')

    def test_missing_repair_baseline_cannot_make_receipt(self):
        result = self.cli(include_baseline=False)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('repair preflight 缺少 --baseline', result.stdout)
        self.assertFalse(self.receipt_path.exists())

    def test_v16_style_generation_log_is_not_a_contract(self):
        self.d = {'version': 'V16', 'request': self.outbound['request'], 'inputs': [],
                  'material_changes': ['changed driver crop'], 'preflight_limits': ['parking unverified']}
        result = self.cli()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('contract_version', result.stdout)
        self.assertFalse(self.receipt_path.exists())

    def test_omitting_parking_from_current_locks_is_blocked(self):
        self.d['hard_locks'].remove(self.parking)
        self.d['preflight']['coverage'].pop()
        self.rehash()
        self.has('baseline hard_locks 被移除')

    def test_omitting_only_parking_coverage_is_blocked(self):
        self.d['preflight']['coverage'].pop()
        self.rehash()
        self.has('preflight 缺少 hard_lock 覆蓋')

    def test_previous_unresolved_lock_requires_specific_remediation(self):
        del self.d['preflight']['coverage'][-1]['remediation']
        self.d['material_changes'] = ['new driver face and seating']
        self.rehash()
        self.has('缺少上一輪未解決問題的具體 remediation')

    def test_unverified_partial_and_contradicted_never_count_as_supported(self):
        for status in ('unverified', 'partial', 'contradicted'):
            with self.subTest(status=status):
                self.d['preflight']['coverage'][-1]['status'] = status
                self.rehash()
                self.has('不是 supported')

    def test_self_attested_supported_without_evidence_is_blocked(self):
        self.d['preflight']['coverage'][-1]['evidence'] = []
        self.rehash()
        self.has('缺少當前輸入的可定位證據')

    def test_changed_account_prompt_setting_and_media_order_are_blocked(self):
        original = copy.deepcopy(self.outbound)
        mutations = [
            lambda: self.outbound.update(account='another-account'),
            lambda: self.outbound['request'].update(prompt='changed prompt'),
            lambda: self.outbound['request'].update(duration=15),
            lambda: self.outbound['request'].update(count=2),
            lambda: self.outbound['request'].update(use_unlim=True),
            lambda: self.outbound['request']['medias'].reverse(),
            lambda: self.outbound['request']['medias'][0].update(value='different-asset'),
        ]
        for index, mutate in enumerate(mutations):
            with self.subTest(mutation=index):
                self.outbound = copy.deepcopy(original)
                mutate()
                self.has('outbound 請求與合約不一致')

    def test_updated_request_does_not_reuse_old_input_evidence(self):
        self.d['references'][0]['asset_id'] = 'replacement-input'
        self.outbound = copy.deepcopy(m.request_envelope(self.d))
        self.rehash()
        self.has('證據 asset_id 並非當前輸入')

    def test_unknown_evidence_alias_is_blocked(self):
        self.d['preflight']['coverage'][-1]['evidence'][0]['alias'] = '@Image99'
        self.rehash()
        self.has('證據引用未送入的 alias')

    def test_actual_input_bytes_must_match_reviewed_hash(self):
        Path(self.d['references'][0]['local_path']).write_bytes(b'changed input bytes')
        self.has('檔案 SHA-256 不符')

    def test_missing_source_path_is_blocked(self):
        del self.d['references'][0]['local_path']
        self.rehash()
        self.has('缺少本地路徑／有效 SHA-256')

    def test_local_provenance_does_not_fetch_source_urls(self):
        self.d['references'][0]['local_path'] = 'https://example.invalid/input.mp4'
        self.rehash()
        self.has('須使用絕對本地路徑，不抓取 URL')

    def test_legitimate_derived_frame_binds_current_parent(self):
        self.extracted_frame()
        self.rehash()
        self.assertEqual(self.errors(), [])

    def test_old_parent_hash_cannot_close_replaced_proxy_failure(self):
        source, evidence, unused = self.extracted_frame()
        content = b'NEW SYNTHETIC SOURCE VIDEO BYTES'
        Path(source['local_path']).write_bytes(content)
        source.update(asset_id='replacement-proxy', sha256=hashlib.sha256(content).hexdigest())
        evidence['asset_id'] = source['asset_id']
        self.outbound = copy.deepcopy(m.request_envelope(self.d))
        self.rehash()
        self.has('parent_media_sha256 未綁定當前輸入')

    def test_missing_or_changed_inspection_artifact_is_blocked(self):
        source, evidence, path = self.extracted_frame()
        self.rehash()
        path.write_bytes(b'changed inspected artifact')
        self.has('檔案 SHA-256 不符')
        path.unlink()
        self.has('檔案不可讀')

    def test_evidence_needs_locator_and_observation(self):
        evidence = self.d['preflight']['coverage'][-1]['evidence'][0]
        for field in ('locator', 'observation'):
            with self.subTest(field=field):
                old = evidence.pop(field)
                self.rehash()
                self.has('證據缺少 '+field)
                evidence[field] = old

    def test_one_wheel_binding_cannot_replace_all_required_contacts(self):
        self.d['spatial']['supports'][0]['contact_keys'] = ['taxi.front_left_tire']
        self.rehash()
        self.has('baseline 必要支撐接觸點未完整覆蓋')

    def test_removing_support_and_marking_na_cannot_remove_baseline_requirement(self):
        self.d['spatial']['supports'] = []
        self.d['spatial']['vehicle_reviews'][0]['support'] = 'not_applicable'
        self.rehash()
        self.has('baseline 必要支撐接觸點未完整覆蓋')

    def test_contact_coverage_must_survive_every_snapshot(self):
        self.d['spatial']['supports'][0]['when'] = {'mother.position': self.d['initial_state']['mother']['position']}
        self.rehash()
        self.has('baseline 必要支撐接觸點未完整覆蓋')

    def test_contact_requirement_does_not_assume_four_wheels(self):
        lock = 'SYNTHETIC: preserve the two required contacts'
        self.d['hard_locks'][-1] = lock
        self.d['preflight']['coverage'][-1]['hard_lock'] = lock
        self.baseline['hard_locks'][-1] = lock
        self.baseline['unresolved'] = [lock]
        keys = ['taxi.front_left_tire', 'taxi.rear_left_tire']
        self.baseline['required_support_contacts'][0]['contact_keys'] = keys
        self.d['spatial']['supports'][0]['contact_keys'] = keys
        self.seal_baseline()
        self.rehash()
        self.assertEqual(self.errors(), [])

    def test_review_and_preflight_are_bound_by_plan_fingerprint(self):
        before = m.fingerprint(self.d)
        self.d['review']['spatial_integrity']['evidence'] += ' changed'
        self.assertNotEqual(before, m.fingerprint(self.d))
        before = m.fingerprint(self.d)
        self.d['preflight']['coverage'][-1]['remediation'] += ' changed'
        self.assertNotEqual(before, m.fingerprint(self.d))

    def test_cli_baseline_hash_uses_exact_file_bytes(self):
        self.baseline_path.write_bytes(self.baseline_path.read_bytes()+b'\n')
        result = self.cli()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('baseline 檔案不符', result.stdout)
        self.assertFalse(self.receipt_path.exists())

    def test_cli_receipt_binds_exact_files_without_claiming_visual_validation(self):
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        receipt = json.loads(self.receipt_path.read_text(encoding='utf-8'))
        for field, path in [('contract_sha256', self.contract_path), ('request_sha256', self.request_path), ('baseline_sha256', self.baseline_path)]:
            self.assertEqual(receipt[field], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(receipt['result'], 'structural_provenance_pass')
        self.assertIn('不證明影像內容', receipt['scope'])
        self.assertIn('不攔截生成工具', receipt['scope'])
        self.assertEqual(receipt['plan_fingerprint'], m.fingerprint(self.d))

    def test_cli_receipt_cannot_overwrite_existing_artifact(self):
        first = self.cli()
        self.assertEqual(first.returncode, 0, first.stdout+first.stderr)
        content = self.receipt_path.read_bytes()
        second = self.cli()
        self.assertEqual(second.returncode, 2)
        self.assertEqual(self.receipt_path.read_bytes(), content)

    def test_new_reference_preflight_needs_no_repair_baseline(self):
        self.d['preflight'].update(mode='new', baseline_sha256=None)
        self.rehash()
        errors, warnings = m.validate(self.d, 'submit', self.outbound)
        self.assertEqual(errors, [])

    def test_new_mode_cannot_ignore_supplied_repair_baseline(self):
        self.d['preflight'].update(mode='new', baseline_sha256=None)
        self.rehash()
        self.has('不可忽略已提供的 baseline')

    def test_t2v_planning_remains_available_but_provenance_submit_is_unsupported(self):
        self.d['references'] = []
        self.d['settings'].update(model='seedance_2_5', mode='t2v', draft=False)
        self.d['blockout_duration_locked'] = False
        self.d['camera'].update(authority='director', blocking_authority='director', timing_authority='director')
        for anchor in self.d['spatial']['anchors']: anchor['source'] = 'director'
        self.d['prompt'] = 'SYNTHETIC t2v plan without input references'
        self.d['preflight'] = {'mode': 'new', 'baseline_sha256': None, 'coverage': []}
        self.rehash()
        self.assertEqual(m.validate(self.d, 'plan')[0], [])
        errors, warnings = m.validate(self.d, 'submit', m.request_envelope(self.d))
        self.assertTrue(any('不支援無參考素材的提交' in message for message in errors), errors)


if __name__ == '__main__': unittest.main()

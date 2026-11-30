"""純本地宣告測試：所有證據／授權字串均為合成測資，不讀媒體、不送出工作。"""
import copy
import importlib.util
import json
from pathlib import Path
import unittest
from preflight_test_support import prepare_preflight


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('portal_validator', ROOT/'scripts/validate_shot.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def synthetic_evidence(kind, covers):
    return {'kind': kind, 'source': 'SYNTHETIC TEST ONLY', 'locator': 'synthetic-record',
            'observation': 'SYNTHETIC TEST ONLY; no media was observed', 'covers': covers}


def fixture(owner='cabinet', owner_kind='environment', slots=('upper', 'lower')):
    """Same identity rules work for a cabinet, car, or other owner; no taxi assumptions."""
    d = {
        'contract_version': 4, 'shot_id': 'SYNTHETIC-IDENTITY-TEST', 'example_only': True,
        'source': {'screenplay_revision': 'SYNTHETIC', 'scene': 'SYNTHETIC', 'shot_boundary': 'SYNTHETIC'},
        'duration_seconds': 4, 'blockout_duration_locked': False, 'blockout_duration_seconds': None,
        'camera': {'authority': 'director', 'blocking_authority': 'director', 'timing_authority': 'director',
                   'locked': True, 'cuts': 0, 'framing': 'SYNTHETIC'},
        'settings': {'model': 'seedance_2_5', 'mode': 't2v', 'duration': 4, 'resolution': '720p',
                     'aspect_ratio': '16:9', 'bitrate_mode': 'standard', 'generate_audio': False,
                     'draft': False, 'count': 1},
        'references': [], 'required_entities': ['actor_a', owner, 'portal_a', 'portal_b'],
        'initial_state': {'actor_a': {'left_hand': 'contact_a', 'right_hand': 'contact_b'}, owner: {'state': 'stationary'}},
        'invariants': {'portal_b.state': 'closed'}, 'state_rules': [], 'guards': [],
        'beats': [
            {'id': 'B01', 'start': 0, 'end': 2, 'description': 'SYNTHETIC: close the designated portal',
             'requires': {'portal_a.state': 'ajar'}, 'sets': {'portal_a.state': 'closed'}},
            {'id': 'B02', 'start': 2, 'end': 4, 'description': 'SYNTHETIC: hold the end state', 'requires': {}, 'sets': {}},
        ],
        'required_final_state': {'portal_a.state': 'closed', 'portal_b.state': 'closed'},
        'bridge': {'incoming': {}, 'outgoing': {}}, 'hard_locks': ['SYNTHETIC: preserve object identity'],
        'risks': [], 'prompt': 'SYNTHETIC TEST ONLY; never submit.',
        'destination': {'account': '', 'workspace': '', 'folder': ''},
        'review': {key: {'status': 'pending', 'evidence': ''} for key in m.GATES + ('behavior_realism', 'spatial_integrity')},
        'approval': {'status': 'review_only', 'quote_ref': None, 'quoted_credits': None, 'billing': None,
                     'approved_fingerprint': None, 'approval_evidence': None, 'job_id': None},
        'behavior': {
            'entity_kinds': {'actor_a': 'actor', owner: owner_kind, 'portal_a': 'prop', 'portal_b': 'prop'},
            'cast': [{'entity': 'actor_a', 'role': 'foreground', 'objective': 'SYNTHETIC', 'attention': 'SYNTHETIC',
                      'baseline': 'SYNTHETIC', 'rationale': 'SYNTHETIC'}],
            'actions': [{'beat_id': bid, 'entity': 'actor_a', 'action': 'SYNTHETIC', 'purpose': 'practical',
                         'trigger': 'SYNTHETIC', 'rationale': 'SYNTHETIC', 'alternative': 'SYNTHETIC'} for bid in ('B01', 'B02')],
            'reversal_keys': [], 'reversal_reviews': [], 'introduced_props': [],
        },
        'spatial': {'anchors': [], 'occupancies': [], 'supports': [], 'vehicle_reviews': [], 'object_identities': []},
    }
    if owner_kind == 'vehicle':
        d['spatial']['vehicle_reviews'].append({'entity': owner, 'occupancy': 'not_applicable',
            'support': 'not_applicable', 'evidence': 'SYNTHETIC TEST ONLY; tests identity, not vehicle geometry'})
    for suffix, slot, start in zip(('a', 'b'), slots, ('ajar', 'closed')):
        entity = 'portal_'+suffix
        descriptors = {'owner': owner, 'local_side': 'right', 'row_or_portal': slot, 'hinge_anchor': 'hinge_'+suffix}
        d['initial_state'][entity] = dict(descriptors, state=start)
        for kind in ('hinge', 'contact'):
            d['spatial']['anchors'].append({'id': kind+'_'+suffix, 'kind': kind, 'owner': owner,
                'frame': 'entity_local', 'binds_entity': entity, 'local_side': 'right', 'row_or_portal': slot,
                'source': 'director', 'evidence': 'SYNTHETIC TEST ONLY'})
        d['spatial']['object_identities'].append(dict(descriptors, entity=entity, kind='portal', critical=True,
            frame='entity_local', mechanism='hinged', required_initial_state={entity+'.state': start},
            required_end_state={entity+'.state': 'closed'}, expected_events=[],
            evidence=[synthetic_evidence('still', ['identity', 'initial_state', 'end_state'])]))
    d['spatial']['object_identities'][0]['expected_events'] = [{
        'id': 'CLOSE_A', 'beat_id': 'B01', 'entity': 'portal_a', 'state_key': 'portal_a.state',
        'from': 'ajar', 'to': 'closed',
        'operator': {'entity': 'actor_a', 'hand': 'left', 'contact_key': 'actor_a.left_hand', 'contact_anchor': 'contact_a'},
        'evidence': [synthetic_evidence('proxy_video', ['motion', 'contact'])],
    }]
    return d


class IdentityTests(unittest.TestCase):
    def setUp(self): self.d = fixture()
    @property
    def identity(self): return self.d['spatial']['object_identities'][0]
    @property
    def event(self): return self.identity['expected_events'][0]
    def errors(self, stage='plan'): return m.validate(self.d, stage, request=getattr(self, 'outbound', None))[0]
    def has(self, fragment, stage='plan'):
        errors = self.errors(stage)
        self.assertTrue(any(fragment in message for message in errors), errors)
    def warnings_have(self, fragment):
        errors, warnings = m.validate(self.d, 'plan')
        self.assertEqual(errors, [], errors)
        self.assertTrue(any(fragment in message for message in warnings), warnings)
    def declared_submit(self):
        """Only exercises record completeness; none of these strings authorizes generation."""
        self.d['example_only'] = False
        self.d['destination']['account'] = 'SYNTHETIC TEST ONLY'
        for gate in self.d['review'].values(): gate.update(status='pass', evidence='SYNTHETIC TEST ONLY')
        self.d['approval'].update(status='approved', quote_ref='SYNTHETIC TEST ONLY', quoted_credits=0,
                                 billing='free', approval_evidence='SYNTHETIC TEST ONLY')
        prepare_preflight(self, self.d)
        self.outbound = copy.deepcopy(m.request_envelope(self.d))
        self.d['approval']['approved_fingerprint'] = m.fingerprint(self.d)

    def test_generic_cabinet_plan(self): self.assertEqual(self.errors(), [])
    def test_optional_extension_preserves_v4_shape(self):
        del self.d['spatial']['object_identities']
        self.assertEqual(self.errors(), [])
    def test_two_doors_on_same_car_bind_rear_event(self):
        self.d = fixture('car', 'vehicle', ('rear', 'front'))
        self.assertEqual(self.errors(), [])
        self.event['entity'] = 'portal_b'
        self.has('事件綁定了不同實體')
    def test_same_car_other_door_state_cannot_substitute(self):
        self.d = fixture('car', 'vehicle', ('rear', 'front'))
        self.event['state_key'] = 'portal_b.state'
        self.has('state_key 不屬於同一實體')
    def test_same_car_other_door_hinge_cannot_substitute(self):
        self.d = fixture('car', 'vehicle', ('rear', 'front'))
        self.identity['hinge_anchor'] = 'hinge_b'
        self.has('hinge_anchor 錨點綁定了不同實體')
    def test_anchor_owner_must_match(self):
        self.d['spatial']['anchors'][0]['owner'] = 'actor_a'
        self.has('hinge_anchor 錨點 owner 不符')
    def test_anchor_local_side_must_match(self):
        self.d['spatial']['anchors'][0]['local_side'] = 'left'
        self.has('hinge_anchor 錨點 local_side 不符')
    def test_anchor_row_must_match(self):
        self.d['spatial']['anchors'][0]['row_or_portal'] = 'lower'
        self.has('hinge_anchor 錨點 row_or_portal 不符')
    def test_anchor_binding_is_required(self):
        del self.d['spatial']['anchors'][0]['binds_entity']
        self.has('缺少 binds_entity')
    def test_anchor_must_use_owner_local_frame(self):
        self.d['spatial']['anchors'][0]['frame'] = 'world'
        self.has('鉸鏈及接觸錨點須用實體局部座標')
    def test_identity_cannot_change_during_beat(self):
        self.d['beats'][0]['sets']['portal_a.row_or_portal'] = 'lower'
        self.has('與物件身分不一致')
    def test_identity_must_match_initial_owner(self):
        self.d['initial_state']['portal_a']['owner'] = 'actor_a'
        self.has('與物件身分不一致')
    def test_local_side_is_not_screen_side(self):
        self.identity['local_side'] = 'screen_right'
        self.has('不能填畫面近遠側')
    def test_duplicate_local_identity_rejected(self):
        self.d['spatial']['object_identities'][1]['row_or_portal'] = 'upper'
        self.has('被不同實體重複使用')
    def test_critical_missing_state_identity_warns_plan_blocks_submit(self):
        del self.d['initial_state']['portal_a']['row_or_portal']
        self.warnings_have('缺少可鎖定的身分狀態')
        self.declared_submit(); self.has('缺少可鎖定的身分狀態', 'submit')
    def test_critical_missing_hinge_warns_plan_blocks_submit(self):
        del self.identity['hinge_anchor']
        self.warnings_have('缺少 hinge_anchor')
        self.declared_submit(); self.has('缺少 hinge_anchor', 'submit')
    def test_critical_missing_mechanism_warns_plan_blocks_submit(self):
        del self.identity['mechanism']
        self.warnings_have('缺少 mechanism')
        self.declared_submit(); self.has('缺少 mechanism', 'submit')
    def test_critical_missing_local_slot_warns_plan_blocks_submit(self):
        del self.identity['row_or_portal']
        self.warnings_have('缺少 row_or_portal')
        self.declared_submit(); self.has('缺少 row_or_portal', 'submit')
    def test_wrong_required_initial_state(self):
        self.identity['required_initial_state']['portal_a.state'] = 'closed'
        self.has('必要初始狀態')
    def test_wrong_required_end_state(self):
        self.identity['required_end_state']['portal_a.state'] = 'ajar'
        self.has('必要結束狀態')
    def test_critical_missing_initial_requirement(self):
        del self.identity['required_initial_state']
        self.warnings_have('缺少 required_initial_state')
        self.declared_submit(); self.has('缺少 required_initial_state', 'submit')
    def test_critical_missing_end_requirement(self):
        del self.identity['required_end_state']
        self.warnings_have('缺少 required_end_state')
        self.declared_submit(); self.has('缺少 required_end_state', 'submit')
    def test_end_requirement_must_reach_contract_final(self):
        del self.d['required_final_state']['portal_a.state']
        self.warnings_have('未納入 required_final_state')
        self.declared_submit(); self.has('未納入 required_final_state', 'submit')
    def test_wrong_event_beat(self):
        self.event['beat_id'] = 'B02'
        self.has('預期事件與該節拍')
    def test_unbound_transition_rejected(self):
        self.identity['expected_events'] = []
        self.has('有未綁定的狀態事件')
    def test_narrow_requirements_cannot_hide_declared_transition(self):
        self.identity['required_initial_state'] = {'portal_a.owner': 'cabinet'}
        self.identity['required_end_state'] = {'portal_a.owner': 'cabinet'}
        self.identity['expected_events'] = []
        self.has('有未綁定的狀態事件')
    def test_duplicate_event_rejected(self):
        self.identity['expected_events'].append(copy.deepcopy(self.event))
        self.has('事件 ID 缺失／重複')
    def test_other_door_contact_cannot_substitute(self):
        self.event['operator']['contact_anchor'] = 'contact_b'
        self.has('contact_anchor 錨點綁定了不同實體')
    def test_wrong_hand_cannot_substitute(self):
        self.event['operator']['hand'] = 'right'
        self.has('手／接觸狀態鍵不一致')
    def test_contact_must_exist_before_event(self):
        self.d['initial_state']['actor_a']['left_hand'] = 'free'
        self.d['beats'][0]['sets']['actor_a.left_hand'] = 'contact_a'
        self.has('不可用本節拍稍後的接觸解鎖')
    def test_critical_missing_operator(self):
        del self.event['operator']
        self.warnings_have('缺少 operator')
        self.declared_submit(); self.has('缺少 operator', 'submit')
    def test_critical_missing_event_entity(self):
        del self.event['entity']
        self.warnings_have('缺少 entity')
        self.declared_submit(); self.has('缺少 entity', 'submit')
    def test_still_image_does_not_cover_motion(self):
        self.event['evidence'] = [synthetic_evidence('still', ['motion', 'contact'])]
        self.warnings_have('尚未覆蓋 motion')
        self.declared_submit(); self.has('尚未覆蓋 motion', 'submit')
        self.has('尚未覆蓋 contact', 'submit')
    def test_multiple_frames_do_not_cover_continuous_motion(self):
        self.event['evidence'] = [synthetic_evidence('frame', ['motion', 'contact']) for _ in range(3)]
        self.warnings_have('尚未覆蓋 motion')
        self.declared_submit(); self.has('尚未覆蓋 motion', 'submit')
    def test_plan_is_not_observed_evidence(self):
        self.event['evidence'] = [synthetic_evidence('plan', ['motion', 'contact'])]
        self.warnings_have('尚未覆蓋 motion')
    def test_labeling_an_image_as_video_is_inconsistent(self):
        self.d['settings']['mode'] = 'omni_reference'
        self.d['references'] = [{'alias': '@Image1', 'role': 'image', 'asset_id': 'synthetic-image',
            'confirmed': False, 'confirmation_evidence': '', 'controls': ['appearance'], 'excludes': []}]
        self.d['prompt'] += ' @Image1'
        self.event['evidence'][0]['source'] = '@Image1'
        self.has('時間證據引用非影片素材')
    def test_missing_evidence_locator_is_incomplete(self):
        del self.event['evidence'][0]['locator']
        self.warnings_have('缺少 locator')
        self.declared_submit(); self.has('尚未覆蓋 motion', 'submit')
    def test_noncritical_evidence_gap_stays_a_note(self):
        self.identity['critical'] = False
        self.identity['evidence'] = []
        self.event['evidence'] = []
        self.declared_submit()
        self.assertEqual(self.errors('submit'), [])
    def test_noncritical_binding_contradiction_still_fails(self):
        self.identity['critical'] = False
        self.event['entity'] = 'portal_b'
        self.has('事件綁定了不同實體')
    def test_generic_object_does_not_require_hinge(self):
        self.identity['kind'] = 'object'
        del self.identity['mechanism']
        del self.identity['hinge_anchor']
        del self.d['initial_state']['portal_a']['hinge_anchor']
        self.assertEqual(self.errors(), [])
    def test_standalone_object_can_use_its_own_local_frame(self):
        self.identity.update(kind='object', owner='portal_a')
        self.d['initial_state']['portal_a']['owner'] = 'portal_a'
        for anchor in self.d['spatial']['anchors']:
            if anchor['binds_entity'] == 'portal_a': anchor['owner'] = 'portal_a'
        self.assertEqual(self.errors(), [])
    def test_sliding_portal_has_explicit_no_hinge(self):
        self.identity.update(mechanism='sliding', hinge_anchor=None)
        self.d['initial_state']['portal_a']['hinge_anchor'] = None
        self.assertEqual(self.errors(), [])
    def test_nonhuman_operator_uses_declared_effector(self):
        self.d['required_entities'].append('motor')
        self.d['initial_state']['motor'] = {'shaft': 'contact_a'}
        self.d['behavior']['entity_kinds']['motor'] = 'prop'
        self.event['operator'] = {'entity': 'motor', 'effector': 'shaft', 'contact_key': 'motor.shaft', 'contact_anchor': 'contact_a'}
        self.assertEqual(self.errors(), [])
    def test_fingerprint_binds_identity_and_evidence(self):
        before = m.fingerprint(self.d)
        self.event['evidence'][0]['observation'] = 'Changed declaration'
        self.assertNotEqual(before, m.fingerprint(self.d))
    def test_legacy_version_cannot_silently_ignore_extension(self):
        self.d['contract_version'] = 3
        self.has('不可降版略過身分檢查')
    def test_complete_synthetic_records_are_not_authentication(self):
        self.declared_submit()
        errors, warnings = m.validate(self.d, 'submit', request=self.outbound)
        self.assertEqual(errors, [])
        self.assertTrue(any('不驗證' in message and '真人授權' in message and '成片' in message for message in warnings))
    def test_neutral_template_needs_scene_data_and_remains_unapproved(self):
        self.d = json.loads((ROOT/'assets/templates/shot-contract.json').read_text(encoding='utf-8'))
        self.assertTrue(self.errors())
        self.assertIsNone(self.d['duration_seconds'])
        self.assertEqual(self.d['required_entities'], [])
        self.assertTrue(self.d['example_only'])
        self.assertEqual(self.d['approval']['status'], 'review_only')
        self.assertIsNone(self.d['approval']['approved_fingerprint'])
        self.assertIsNone(self.d['approval']['approval_evidence'])
        self.assertTrue(all(gate['status'] == 'pending' and gate['evidence'] == '' for gate in self.d['review'].values()))
        self.has('範例／教學合約不可送出', 'submit')


if __name__ == '__main__': unittest.main()

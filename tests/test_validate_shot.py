"""純本地測試。模擬批准及證據皆為測試資料，絕非真正的生成授權。"""
import copy
import importlib.util
import json
from pathlib import Path
import unittest
from preflight_test_support import prepare_preflight

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('validate_shot', ROOT/'scripts/validate_shot.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


class ShotTests(unittest.TestCase):
    def setUp(self):
        self.d = json.loads((ROOT/'tests/fixtures/taxi-v12-contract.json').read_text(encoding='utf-8'))

    def errors(self, stage='plan'):
        return m.validate(self.d, stage, request=getattr(self, 'outbound', None))[0]

    def reject(self, stage='plan'):
        self.assertTrue(self.errors(stage))

    def fixture(self):
        """Synthetic data for testing structural gates only; never send to a provider."""
        self.d['contract_version'] = 4
        self.d['spatial'] = {'anchors':[], 'occupancies':[], 'supports':[], 'vehicle_reviews':[{'entity':'taxi','occupancy':'not_applicable','support':'not_applicable','evidence':'SYNTHETIC TEST ONLY; this fixture tests authorization records, not actual vehicle geometry'}]}
        self.d['review']['spatial_integrity'] = {'status':'pending','evidence':''}
        # Synthetic model of a *different* situation with a justified hat cycle, never the approved taxi performance.
        self.d['behavior'] = {
            'entity_kinds': {e: 'actor' if e in ('driver','xiucan','mother') else 'vehicle' if e == 'taxi' else 'prop' for e in self.d['required_entities']},
            'cast': [{'entity': e, 'role': 'background' if e=='driver' else 'foreground', 'objective':'SYNTHETIC', 'attention':'SYNTHETIC', 'baseline':'SYNTHETIC', 'rationale':'SYNTHETIC'} for e in ('driver','xiucan','mother')],
            'actions': [{'beat_id': b['id'], 'entity':'xiucan','action':'SYNTHETIC','purpose':'practical','trigger':'SYNTHETIC','rationale':'SYNTHETIC','alternative':'SYNTHETIC'} for b in self.d['beats']] + [{'beat_id':'B01','entity':e,'action':'SYNTHETIC','purpose':'rest','trigger':'SYNTHETIC','rationale':'SYNTHETIC','alternative':'SYNTHETIC'} for e in ('driver','mother')],
            'reversal_keys':[],
            'reversal_reviews':[{'key':'hat.state','first_beat':'B02','return_beat':'B04','decision':'justified','purpose':'practical','trigger':'SYNTHETIC','rationale':'SYNTHETIC TEST ONLY','alternative':'SYNTHETIC','evidence':'SYNTHETIC TEST ONLY'}],
            'introduced_props':[]}
        self.d['review']['behavior_realism'] = {'status':'pending','evidence':''}
        self.d['example_only'] = False
        for i,r in enumerate(self.d['references']):
            r.update(asset_id=f'test-media-{i}', confirmed=True, confirmation_evidence='SYNTHETIC TEST ONLY')
        self.d['destination']['account']='SYNTHETIC TEST ONLY'
        for gate in self.d['review'].values(): gate.update(status='pass', evidence='SYNTHETIC TEST ONLY')
        for risk in self.d['risks']: risk.update(status='resolved', evidence='SYNTHETIC TEST ONLY')
        self.d['approval'].update(status='approved',quote_ref='synthetic-test-quote', quoted_credits=192,billing='credits',approval_evidence='SYNTHETIC TEST ONLY')
        prepare_preflight(self, self.d)
        self.outbound = copy.deepcopy(m.request_envelope(self.d))
        self.rehash()

    def rehash(self): self.d['approval']['approved_fingerprint']=m.fingerprint(self.d)

    def test_01_plan_pass(self): self.assertEqual(self.errors(), [])
    def test_02_missing_driver(self): del self.d['initial_state']['driver']; self.reject()
    def test_03_driver_disappears(self): self.d['beats'][2]['sets']['driver.position']='absent'; self.reject()
    def test_04_wrong_hat_initial(self): self.d['initial_state']['hat']['state']='worn'; self.reject()
    def test_05_missing_door(self): del self.d['initial_state']['hut_door']; self.reject()
    def test_06_mother_not_entering(self): self.d['beats'][5]['sets']={}; self.reject()
    def test_07_duration_drift(self): self.d['duration_seconds']=30; self.reject()
    def test_08_conflicting_camera(self): self.d['references'][0]['controls'].append('camera'); self.reject()
    def test_09_overlap(self): self.d['beats'][2]['start']=2; self.reject()
    def test_10_wrong_mode(self): self.d['settings']['mode']='std'; self.reject()
    def test_11_unknown_resolution(self): self.d['settings']['resolution']='999p'; self.reject()
    def test_12_count(self): self.d['settings']['count']=99; self.reject()
    def test_13_camera_authority_missing(self): self.d['camera'].pop('authority'); self.reject()
    def test_14_ref_role_mismatch(self): self.d['references'][-1]['role']='image'; self.reject()
    def test_15_reference_count(self):
        self.d['references'].extend({'alias':f'@Image{i}', 'role':'image','asset_id':f'test{i}', 'controls':['appearance'],'excludes':[], 'confirmed':False, 'confirmation_evidence':''} for i in range(6,36)); self.reject()
    def test_16_empty_state_constraints(self): self.d.update(required_entities=[],invariants={},required_final_state={},guards=[],state_rules=[]); self.reject()
    def test_17_wrong_edit_mode(self): self.d['settings']['mode']='video_edit'; self.reject()
    def test_18_wrong_ratio(self): self.d['settings']['aspect_ratio']='55:1'; self.reject()
    def test_19_example_blocks_submission(self): self.reject('submit')
    def test_20_synthetic_submission_fields_complete(self): self.fixture(); self.assertEqual(self.errors('submit'), [])
    def test_21_missing_approval(self): self.fixture(); self.d['approval']['status']='not_approved'; self.reject('submit')
    def test_22_prompt_changed_after_approval(self): self.fixture(); self.d['prompt']+=' 改寫。'; self.reject('submit')
    def test_23_asset_order_changed_after_approval(self): self.fixture(); self.d['references'][0]['asset_id'],self.d['references'][1]['asset_id']=self.d['references'][1]['asset_id'],self.d['references'][0]['asset_id']; self.reject('submit')
    def test_24_price_changed_after_approval(self): self.fixture(); self.d['approval']['quoted_credits']=300; self.reject('submit')
    def test_25_account_changed_after_approval(self): self.fixture(); self.d['destination']['account']='different'; self.reject('submit')
    def test_26_unresolved_critical(self): self.fixture(); self.d['risks'][0].update(status='accepted_risk',evidence='SYNTHETIC TEST ONLY'); self.rehash(); self.reject('submit')
    def test_27_prompt_semantics_unreviewed(self): self.fixture(); self.d['beats'][5]['description']='修參先進屋。'; self.d['review']['prompt_consistency'].update(status='pending',evidence=''); self.rehash(); self.reject('submit')
    def test_28_unconfirmed_ref(self): self.fixture(); self.d['references'][0]['confirmed']=False; self.rehash(); self.reject('submit')
    def test_29_existing_job_id(self): self.fixture(); self.d['approval']['job_id']='test-job'; self.reject('submit')
    def test_30_combined_video_length(self): self.d['references'].append({'alias':'@Video2','role':'video','asset_id':'test-video','controls':['appearance'],'excludes':[],'confirmed':False,'confirmation_evidence':'','duration_seconds':19}); self.reject()
    def test_31_unbound_prompt_alias(self): self.d['prompt']+=' @Image99'; self.reject()
    def test_32_guard_independent_of_beat_requires(self):
        # Try to enter both in the same beat and erase the second actor's authored preconditions.
        self.d['beats'][5]['sets']['xiucan.position']='inside'; self.d['beats'][6]['requires']={}; self.d['beats'][6]['sets']={}; self.reject()
    def test_33_hat_hand_rule(self): self.d['beats'][1]['sets']['xiucan.right_hand']='hat'; self.reject()
    def test_34_bridge_mismatch(self): self.d['bridge']['outgoing']['hat.state']='worn'; self.reject()
    def test_35_2_0_fast_resolution(self): self.d['settings'].update(model='seedance_2_0',mode='fast'); self.d['settings'].pop('draft'); self.reject()
    def test_36_2_0_std_supported(self): self.d['settings'].update(model='seedance_2_0',mode='std'); self.d['settings'].pop('draft'); self.assertEqual(self.errors(),[])
    def test_37_2_0_video_duration(self): self.d['settings'].update(model='seedance_2_0',mode='std'); self.d['settings'].pop('draft'); self.d['references'].append({'alias':'@Video2','role':'video','asset_id':'test-video','controls':['motion'],'excludes':[],'confirmed':False,'confirmation_evidence':'','duration_seconds':16}); self.reject()
    def test_38_bad_shape(self): self.d['initial_state']=[]; self.reject()
    def test_39_nonfinite(self): self.d['duration_seconds']=float('nan'); self.reject()
    def test_40_draft_not_final(self): self.d['settings']['draft']=True; self.reject()
    def test_41_t2v_with_refs(self): self.d['settings']['mode']='t2v'; self.reject()
    def test_42_timing_authority_conflict(self): self.d['references'][0]['controls'].append('duration'); self.reject()
    def test_43_placeholder_submission(self): self.fixture(); self.d['shot_id']='REPLACE_ME'; self.rehash(); self.reject('submit')
    def test_44_ref_duration_mismatch(self): self.d['references'][-1]['duration_seconds']=11; self.reject()
    def test_45_evidence_required(self): self.fixture(); self.d['review']['action_feasibility']['evidence']=''; self.reject('submit')
    def test_46_changed_blocking_after_approval(self): self.fixture(); self.d['camera']['framing']+=' 略微推近'; self.reject('submit')
    def test_47_free_quote_inconsistent(self): self.fixture(); self.d['approval']['billing']='free'; self.rehash(); self.reject('submit')
    def test_48_unknown_model_blocks_submit(self): self.fixture(); self.d['settings']['model']='unknown-model'; self.rehash(); self.reject('submit')
    def test_49_control_exclusion_overlap(self): self.d['references'][0]['excludes'].append('light'); self.reject()
    def test_50_no_story_boundary(self): self.d['source']['shot_boundary']=''; self.reject()

    def happy_wan(self, model='happy_wan'):
        for k in ('bitrate_mode', 'draft'): self.d['settings'].pop(k, None)
        self.d['settings'].update(model=model, mode='generate')
    def reject_with(self, text): self.assertTrue(any(text in e for e in self.errors()), self.errors())
    def media(self, kind, n, seconds): return {'alias':f'@{kind.title()}{n}','role':kind,'asset_id':f'test-{kind}-{n}','controls':['appearance'],'excludes':[],'confirmed':False,'confirmation_evidence':'','duration_seconds':seconds}
    def test_51_happy_wan_plan_pass(self):
        for model in ('happy_wan', 'happy_wan_prime'):
            with self.subTest(model=model): self.happy_wan(model); self.assertEqual(self.errors(), [])
    def test_52_happy_wan_rejects_unsupported_settings(self):
        cases = (('bitrate_mode', 'high', '不接受 bitrate_mode'), ('draft', False, '不接受 draft'), ('draft_job_id', None, '不接受 draft_job_id'),
                 ('negative_prompt', '', '不接受 negative_prompt'), ('fps', 60, '不接受 fps'), ('resolution', '4k', '不支援的解析度'),
                 ('mode', 'video_edit', '模式不屬於'), ('duration', 12.0000001, '須為整數'))
        for key, value, text in cases:
            with self.subTest(key=key): self.setUp(); self.happy_wan(); self.d['settings'][key] = value; self.reject_with(text)
    def test_53_happy_wan_frames_exclude_references(self):
        self.happy_wan(); self.d['references'].insert(0, {'alias':'@Image1','role':'start_image','asset_id':'test-frame','controls':['appearance'],'excludes':[],'confirmed':False,'confirmation_evidence':''})
        for i, r in enumerate(x for x in self.d['references'] if x['role'] == 'image'): r['alias'] = f'@Image{i+2}'
        self.reject_with('首尾格不可與參考素材並用')
    def test_54_happy_wan_reference_seconds(self):
        self.happy_wan(); self.d['references'].append(self.media('video', 2, 33.5)); self.reject_with('video 參考合計超過 45 秒')
        self.d['references'][-1]['duration_seconds'] = 33; self.assertEqual(self.errors(), [])
        self.d['references'] += [self.media('audio', 1, 30), self.media('audio', 2, 15)]; self.assertEqual(self.errors(), [])
        self.d['references'][-1]['duration_seconds'] = 15.5; self.reject_with('audio 參考合計超過 45 秒')
        self.d['references'][-1]['duration_seconds'] = 1.5; self.reject_with('每段需 2–45 秒')


if __name__ == '__main__': unittest.main()

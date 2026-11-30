"""純本地：新生活行為關卡；所有資料皆為教學或合成測試，不代表影片已驗收。"""
import copy, importlib.util, json, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('v',ROOT/'scripts/validate_shot.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class BehaviorTests(unittest.TestCase):
    def setUp(self): self.d=json.loads((ROOT/'tests/fixtures/taxi-v13-contract.json').read_text())
    def errors(self,stage='plan'): return m.validate(self.d,stage)[0]
    def has(self,part,stage='plan'): self.assertTrue(any(part in e for e in self.errors(stage)),self.errors(stage))
    def test_01_plan(self): self.assertEqual(self.errors(),[])
    def test_02_tea_reversal_justified(self): self.assertEqual(self.errors(),[])
    def test_03_reversal_missing(self): self.d['behavior']['reversal_reviews']=[];self.has('未審查 A→B→A')
    def test_04_reversal_empty_rationale(self): self.d['behavior']['reversal_reviews'][0]['rationale']='';self.has('缺少 rationale')
    def test_05_reversal_unjustified(self): self.d['behavior']['reversal_reviews'][0]['decision']='unnecessary';self.has('無合理目的')
    def test_06_wrong_cycle_beat(self): self.d['behavior']['reversal_reviews'][0]['return_beat']='B05';self.has('轉換不符')
    def test_07_background_missing(self): self.d['behavior']['cast']=[r for r in self.d['behavior']['cast'] if r['entity']!='driver'];self.has('有角色未覆蓋')
    def test_08_background_actions_missing(self): self.d['behavior']['actions']=[r for r in self.d['behavior']['actions'] if r['entity']!='driver'];self.has('未記錄活動或靜候理由')
    def test_09_quiet_waiting_not_forced_to_act(self):
        c=next(c for c in self.d['behavior']['cast'] if c['entity']=='driver');c.update(baseline='坐在車內安靜等待',rationale='休息時不須多餘小動作');
        # A single scene where the driver truly waits, with no introduced tea or tea activity.
        d=self.d;d['required_entities'].remove('tea');del d['initial_state']['tea'];del d['invariants']['tea.state'];del d['behavior']['entity_kinds']['tea'];d['behavior']['introduced_props']=[];d['behavior']['reversal_reviews']=[]
        for b in d['beats']:
            for k in ('requires','sets'):
                b[k]={x:v for x,v in b[k].items() if not x.startswith('tea.') and x not in ('driver.right_hand','driver.activity','driver.attention')}
        for k in ('required_final_state',):d[k]={x:v for x,v in d[k].items() if not x.startswith('tea.') and x not in ('driver.activity','driver.attention')}
        d['bridge']['outgoing']={x:v for x,v in d['bridge']['outgoing'].items() if not x.startswith('tea.') and x!='driver.attention'}
        d['guards']=[g for g in d['guards'] if not g['id'].startswith('TEA_')];d['state_rules']=[g for g in d['state_rules'] if not g['id'].startswith('TEA_')]
        d['behavior']['actions']=[a for a in d['behavior']['actions'] if a['entity']!='driver']
        for bid in ('B03','B04'):d['behavior']['actions'].append(dict(beat_id=bid,entity='driver',action='安靜等候',purpose='rest',trigger='乘客走向木屋',rationale='停妥車，等乘客回來',alternative='不需要喝水或做手勢'))
        self.assertEqual(self.errors(),[])
    def test_10_missing_action_trigger(self): self.d['behavior']['actions'][0]['trigger']='';self.has('缺少 trigger')
    def test_11_missing_alt(self): self.d['behavior']['actions'][0]['alternative']='';self.has('缺少 alternative')
    def test_12_new_prop_era_unknown_blocks_submit(self): self.has('新增道具年代／造型未證實','submit')
    def test_13_new_prop_access_missing(self): self.d['behavior']['introduced_props'][0]['initial_access']='';self.has('缺少 initial_access')
    def test_14_behavior_review_required(self): self.has('behavior_realism','submit')
    def test_15_hat_cannot_be_worn(self): self.d['beats'][1]['sets']['hat.state']='worn';self.has('不變條件')
    def test_16_legacy_never_submit(self): self.d=json.loads((ROOT/'tests/fixtures/taxi-v12-contract.json').read_text());self.has('舊 v2 合約','submit')
    def test_17_old_hat_cycle_rejected_if_migrated_unreviewed(self):
        d=json.loads((ROOT/'tests/fixtures/taxi-v12-contract.json').read_text());d['contract_version']=3
        d['behavior']={'entity_kinds':{e:'actor' if e in ('driver','xiucan','mother') else 'vehicle' if e=='taxi' else 'prop' for e in d['required_entities']},'cast':[],'actions':[],'introduced_props':[],'reversal_keys':[],'reversal_reviews':[]};self.d=d;self.has("未審查 A→B→A 反轉 ('hat.state', 'B02', 'B04')")
    def test_18_behavior_fingerprint(self):
        h=m.fingerprint(self.d);self.d['behavior']['actions'][0]['rationale']='different';self.assertNotEqual(h,m.fingerprint(self.d))
    def test_19_missing_prop(self): del self.d['initial_state']['tea'];self.has('必要實體缺失')
    def test_20_no_drink_while_moving(self): self.d['beats'][1]['sets']['taxi.motion']='moving';self.has('不變條件')
    def test_21_tea_not_returned(self): self.d['beats'][3]['sets'].pop('tea.holder');self.has('結束狀態')
    def test_22_extra_loop_caught(self): self.d['beats'][4]['sets']['tea.holder']='driver_right_hand';self.d['beats'][5]['sets']['tea.holder']='vehicle_rest';self.has('未審查 A→B→A')
    def test_23_unbound_action_beat(self): self.d['behavior']['actions'][0]['beat_id']='B99';self.has('不存在的實體或節拍')
    def test_24_missing_behavior_object(self): del self.d['behavior'];self.has('behavior 必須是物件')
if __name__=='__main__': unittest.main()

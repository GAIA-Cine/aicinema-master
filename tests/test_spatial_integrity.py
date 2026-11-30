"""宣告資料測試；不驗證像素、車輛模型或實際授權。"""
import importlib.util,json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('v4',ROOT/'scripts/validate_shot.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class SpatialTests(unittest.TestCase):
 def setUp(self): self.d=json.loads((ROOT/'tests/fixtures/taxi-v14-contract.json').read_text())
 def errors(self,stage='plan'): return m.validate(self.d,stage)[0]
 def has(self,p,stage='plan'): self.assertTrue(any(p in s for s in self.errors(stage)),self.errors(stage))
 def test_valid_plan(self): self.assertEqual(self.errors(),[])
 def test_correct_model(self): self.assertEqual(self.d['settings']['model'],'seedance_2_0');self.assertEqual(self.d['settings']['mode'],'std');self.assertNotIn('draft',self.d['settings'])
 def test_wrong_seat(self): self.d['initial_state']['driver']['position']='front_passenger_seat';self.has('坐錯座位')
 def test_seat_shift_midshot(self): self.d['beats'][2]['sets']['driver.position']='front_passenger_seat';self.has('坐錯座位')
 def test_near_seat_occupied(self): self.d['initial_state']['taxi']['front_passenger_occupant']='driver';self.has('應保持空位')
 def test_wheel_on_grass(self): self.d['initial_state']['taxi']['front_left_tire']='grass';self.has('不在允許的支撐面')
 def test_wheel_drift(self): self.d['beats'][2]['sets']['taxi.rear_right_tire']='grass';self.has('不在允許的支撐面')
 def test_steering_position(self): self.d['spatial']['anchors'][2]['control_for']='front_passenger_seat';self.has('操作者座位與操作件不一致')
 def test_missing_steering_binding(self): self.d['spatial']['occupancies'][0]['control']=None;self.has('缺少操作件綁定')
 def test_missing_road(self): self.d['spatial']['supports'][0]['allowed_surfaces']=['unknown_road'];self.has('未宣告空間錨點')
 def test_no_support(self): self.d['spatial']['supports']=[];self.has('審查與實際綁定不一致')
 def test_no_vehicle_review(self): self.d['spatial']['vehicle_reviews']=[];self.has('有車輛未審查')
 def test_false_condition(self): self.d['spatial']['supports'][0]['when']={'taxi.motion':'flying'};self.has('適用條件從未成立')
 def test_missing_contact_key(self): self.d['spatial']['supports'][0]['contact_keys'].append('taxi.no_such_wheel');self.has('支撐接觸點狀態鍵無效')
 def test_unknown_source(self): self.d['spatial']['anchors'][0]['source']='@Image99';self.has('缺少可追溯')
 def test_local_seat_required(self): self.d['spatial']['anchors'][0]['frame']='world';self.has('座位及操作件須用實體局部座標')
 def test_legacy_review_only(self): self.d['contract_version']=3;self.has('舊 v3 合約','submit')
 def test_human_evidence(self): self.has('spatial_integrity','submit')
 def test_fingerprint(self): h=m.fingerprint(self.d);self.d['spatial']['anchors'][0]['evidence']='changed';self.assertNotEqual(h,m.fingerprint(self.d))
 def test_empty_spatial(self): del self.d['spatial'];self.has('spatial 必須是物件')
if __name__=='__main__':unittest.main()

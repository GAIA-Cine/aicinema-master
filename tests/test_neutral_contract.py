"""中性模板的跨鏡頭結構回歸。全部資料為合成計畫，不是生成授權。"""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("neutral_validator", ROOT / "scripts/validate_shot.py")
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)


def empty_template():
    return json.loads((ROOT / "assets/templates/shot-contract.json").read_text(encoding="utf-8"))


def environment_plan(model):
    plan = empty_template()
    plan.update(
        shot_id="SYNTHETIC_ENVIRONMENT",
        source={"screenplay_revision": "SYNTHETIC", "scene": "Abstract mist", "shot_boundary": "Mist thins; no actors"},
        duration_seconds=6,
        camera={"authority": "director", "blocking_authority": "director", "timing_authority": "director",
                "locked": False, "cuts": 0, "framing": "SYNTHETIC gentle orbit, portrait"},
        required_entities=["mist"],
        initial_state={"mist": {"location": "over_water", "phase": "thick"}},
        invariants={"mist.location": "over_water"},
        required_final_state={"mist.phase": "thin"},
        beats=[{"id": "B1", "start": 0, "end": 6, "description": "Mist thins while camera orbits",
                "requires": {"mist.phase": "thick"}, "sets": {"mist.phase": "thin"}}],
        hard_locks=["SYNTHETIC portrait framing with no actors"],
        prompt="合成測資：霧在水面上逐漸變薄，相機緩慢繞行；不是待提交請求。"
    )
    plan["settings"] = {
        "model": model, "mode": "std" if model == "seedance_2_0" else "t2v",
        "duration": 6, "resolution": "720p", "aspect_ratio": "9:16",
        "bitrate_mode": "standard", "generate_audio": False, "count": 1
    }
    if model == "seedance_2_5":
        plan["settings"]["draft"] = False
    plan["behavior"] = {
        "entity_kinds": {"mist": "environment"}, "cast": [],
        "actions": [{"beat_id": "B1", "entity": "mist", "action": "thin", "purpose": "environmental",
                     "trigger": "SYNTHETIC design", "rationale": "Observe material", "alternative": "Hold still"}],
        "reversal_keys": [], "reversal_reviews": [], "introduced_props": []
    }
    plan["preflight"] = {"mode": "new", "baseline_sha256": None,
                         "coverage": [{"hard_lock": plan["hard_locks"][0], "status": "unverified",
                                       "remediation": "", "evidence": []}]}
    plan["timing"] = {"basis": "SYNTHETIC design estimate, not observed motion",
                      "actions": [{"id": "T1", "beat_id": "B1", "duration_range_seconds": [4, 6],
                                   "after": [], "exclusive_resources": [], "start": 0, "end": 6,
                                   "evidence": {"kind": "estimate", "source": "SYNTHETIC",
                                                "note": "Declared visual transition only"}}]}
    return plan


class NeutralContractTests(unittest.TestCase):
    def test_nonhuman_portrait_moving_camera_plan_in_both_models(self):
        for model in ("seedance_2_0", "seedance_2_5"):
            with self.subTest(model=model):
                errors, notes = validator.validate(environment_plan(model), "plan")
                self.assertEqual(errors, [])
                self.assertTrue(notes)  # Honest preparation gaps remain.

    def test_generic_plan_does_not_hide_known_timing_overrun(self):
        plan = environment_plan("seedance_2_5")
        plan["timing"]["actions"][0]["duration_range_seconds"] = [7, 9]
        errors, _ = validator.validate(plan, "plan")
        self.assertTrue(errors)
        self.assertTrue(any("時間" in e or "耗時" in e or "超" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()

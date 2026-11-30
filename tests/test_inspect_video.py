"""影片檢查器：實際本機媒體、取幀時序與失敗邊界。"""

import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "inspect_video.py"
SPEC = importlib.util.spec_from_file_location("inspect_video", SCRIPT)
iv = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(iv)


class MetadataTests(unittest.TestCase):
    def test_missing_values_stay_null_and_bitrates_are_separate(self):
        result = iv.normalize_probe({"streams": [
            {"codec_type": "video", "avg_frame_rate": "30000/1001", "duration": "2",
             "bit_rate": "120000", "width": 96, "height": 64},
            {"codec_type": "audio", "bit_rate": "64000"}],
            "format": {"duration": "3", "bit_rate": "190000"}})
        self.assertAlmostEqual(result["video"]["fps_decimal"], 29.97002997003)
        self.assertEqual(result["video"]["duration_seconds"], 2)
        self.assertEqual(result["container"]["duration_seconds"], 3)
        self.assertEqual(result["video"]["bit_rate_bps"], 120000)
        self.assertEqual(result["audio"][0]["bit_rate_bps"], 64000)
        self.assertEqual(result["container"]["bit_rate_bps"], 190000)
        self.assertIsNone(result["video"]["frame_count"])
        self.assertIsNone(result["audio"][0]["sample_rate_hz"])

    def test_invalid_metadata_and_rate_fallback(self):
        result = iv.normalize_probe({"streams": [{"codec_type": "video", "avg_frame_rate": "0/0",
            "r_frame_rate": "25/1", "duration": "N/A", "bit_rate": "NaN", "width": "-1", "start_time": "-0.02"}]})
        self.assertEqual(result["video"]["fps_decimal"], 25)
        self.assertEqual(result["video"]["fps_decimal_source"], "r_frame_rate")
        self.assertIsNone(result["video"]["duration_seconds"])
        self.assertIsNone(result["video"]["bit_rate_bps"])
        self.assertIsNone(result["video"]["width"])
        self.assertEqual(result["video"]["start_time_seconds"], -0.02)
        self.assertEqual(result["audio"], [])
        with self.assertRaises(iv.InspectionError):
            iv.validate_times([0], result["video"])
        with self.assertRaises(iv.InspectionError):
            iv.normalize_probe({"streams": [{"codec_type": "audio"}]})

    def test_timestamp_and_budget_errors(self):
        self.assertEqual(iv.parse_times("0, 0.125,1"), [0, 0.125, 1])
        for value in ("NaN", "inf", "-0.1", "", "0,,1", "1e999", ",".join(["0"] * 49)):
            with self.subTest(value=value), self.assertRaises(iv.InspectionError):
                iv.parse_times(value)
        video = {"duration_seconds": 2, "duration_from_ticks_seconds": None,
                 "width": 1920, "height": 1080, "stream_index": 0}
        for times in ([2], [-1], [float("nan")]):
            with self.assertRaises(iv.InspectionError):
                iv.validate_times(times, video)
        source = {"metadata": {"video": video}, "times": [0] * 48}
        with self.assertRaises(iv.InspectionError):
            iv.check_budget([source], True, False)
        video["width"], video["height"] = 7680, 4320
        source["times"] = [0] * 4
        with self.assertRaises(iv.InspectionError):
            iv.check_budget([source], False, False)

    def test_missing_binary_and_paths(self):
        with patch.object(iv.shutil, "which", return_value=None), self.assertRaises(iv.InspectionError):
            iv.binaries()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(iv.InspectionError):
                iv.inspect(root / "missing.mp4", root / "out")
            self.assertFalse((root / "out").exists())
            with self.assertRaises(iv.InspectionError):
                iv.inspect(root / "missing.mp4", root / "out", reference_times="0")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要本機 ffmpeg 與 ffprobe")
class LocalVideoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        cls.video = cls.root / "colors.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                        "color=c=red:s=96x64:r=10:d=0.6", "-f", "lavfi", "-i",
                        "color=c=blue:s=96x64:r=10:d=0.6", "-filter_complex",
                        "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-c:v", "mpeg4",
                        "-g", "100", "-q:v", "2", "-threads", "1", str(cls.video)], check=True, timeout=30)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_metadata_measurement(self):
        report = iv.inspect(self.video, self.root / "metadata")
        video = report["sources"][0]["metadata"]["video"]
        self.assertEqual((video["width"], video["height"]), (96, 64))
        self.assertEqual(video["fps_decimal"], 10)
        self.assertAlmostEqual(video["duration_seconds"], 1.2)
        self.assertEqual(video["frame_count"], 12)
        self.assertEqual(report["checks_done"], ["metadata"])
        self.assertEqual(report["sources"][0]["sha256"], iv.sha256(self.video))
        self.assertFalse(report["full_playback_reviewed"])
        self.assertFalse(report["audio_reviewed"])
        self.assertTrue(report["tool_versions"]["ffprobe"].startswith("ffprobe version"))

    def test_decode_time_selection_and_reference_mapping(self):
        before = iv.sha256(self.video)
        out = self.root / "frames"
        report = iv.inspect(self.video, out, "0.09,0.59", self.video, "0.2,0.9", thumbnail=True)
        frames = report["frames"]
        self.assertEqual(len(frames), 6)
        self.assertAlmostEqual(frames[0]["actual_relative_seconds"], 0.1)
        self.assertAlmostEqual(frames[1]["actual_relative_seconds"], 0.2)
        self.assertAlmostEqual(frames[2]["requested_seconds"], 0.59)
        self.assertAlmostEqual(frames[2]["actual_relative_seconds"], 0.6)
        self.assertAlmostEqual(frames[3]["actual_relative_seconds"], 0.9)
        pixel = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out / frames[2]["file"]),
            "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
            check=True, capture_output=True, timeout=30).stdout
        self.assertGreater(pixel[2], 200, "0.59s 應選到 0.6s 藍色畫格，不能停在先前關鍵幀")
        self.assertLess(pixel[0], 30)
        self.assertEqual(iv.sha256(self.video), before)
        self.assertEqual(json.loads((out / "inspection.json").read_text())["checks_done"], ["metadata", "frames"])

    def test_existing_output_and_invalid_times_publish_nothing(self):
        existing = self.root / "existing"
        existing.mkdir()
        (existing / "keep.txt").write_text("keep")
        with self.assertRaises(iv.InspectionError):
            iv.inspect(self.video, existing, "0")
        self.assertEqual((existing / "keep.txt").read_text(), "keep")
        for index, kwargs in enumerate(({"times": "1.2"}, {"times": "0,0.5", "reference": self.video, "reference_times": "0"},
                                         {"times": "1.19"}, {"contactsheet": True})):
            out = self.root / f"invalid_{index}"
            with self.assertRaises(iv.InspectionError):
                iv.inspect(self.video, out, **kwargs)
            self.assertFalse(out.exists())

    def test_optional_contactsheet(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("可選的 Pillow 未安裝")
        out = self.root / "sheet"
        report = iv.inspect(self.video, out, "0,0.6", contactsheet=True)
        with Image.open(out / report["contactsheet"]) as sheet:
            self.assertEqual(sheet.size, (640, 224))


if __name__ == "__main__":
    unittest.main()

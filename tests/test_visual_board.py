"""測試裁切座標、來源／輸出保護與兩份實用示例。只需 unittest 與 Pillow。"""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
IMPORT = importlib.util.spec_from_file_location("spatial_board", ROOT / "scripts" / "render_spatial_board.py")
board = importlib.util.module_from_spec(IMPORT)
IMPORT.loader.exec_module(board)


class VisualBoardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.font_path, cls.face = board.find_font()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="aicinema-board-test-")
        self.directory = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def font_at(self, size):
        return ImageFont.truetype(str(self.font_path), size, index=self.face)

    def basic(self, annotations=None):
        return {"version": 1, "width": 900, "title": "測試空間關係", "subtitle": "本機示意",
                "panels": [{"title": "面板", "height": 300,
                            "annotations": annotations or []}]}

    def save_spec(self, spec=None):
        path = self.directory / "board.json"
        path.write_text(json.dumps(spec or self.basic(), ensure_ascii=False), encoding="utf-8")
        return path

    def test_crop_coordinates_match_normalized_and_preserve_aspect(self):
        transform = board.Transform(800, 300, (1200, 800), [200, 100, 1000, 700])
        self.assertEqual(transform.scale, 0.5)
        self.assertEqual(transform.display, (200.0, 0.0, 400.0, 300.0))
        self.assertEqual(transform.point([200, 100], "source"), (200.0, 0.0))
        self.assertEqual(transform.point([1000, 700], "source"), (600.0, 300.0))
        self.assertEqual(transform.point([600, 400], "source"), transform.point([0.5, 0.5]))
        self.assertEqual(transform.point([0, 0], "panel"), (0.0, 0.0))
        self.assertEqual(transform.radius(20, "source"), 10.0)
        self.assertEqual(transform.radius(0.1, "normalized"), 30.0)

    def test_reference_crop_pixels_align_with_source_annotation(self):
        image = Image.new("RGB", (800, 400), "white")
        ImageDraw.Draw(image).rectangle((296, 196, 304, 204), fill="red")
        image.save(self.directory / "source.png")
        panel = {"height": 400, "reference": {"path": "source.png", "crop": [200, 100, 600, 300]},
                 "annotations": [{"type": "circle", "space": "source", "center": [300, 200],
                                  "radius": 12, "color": "blue", "width": 3}]}
        rendered, record, _ = board.render_panel(panel, 600, self.font_at, self.directory)
        self.assertEqual(record["transform"]["display_xywh_in_panel"], (0.0, 50.0, 600.0, 300.0))
        self.assertEqual(rendered.getpixel((150, 200)), (255, 0, 0))
        self.assertEqual(rendered.getpixel((168, 200)), (0, 0, 255))
        self.assertEqual(record["source"]["sha256"], board.sha256(self.directory / "source.png"))

    def test_exif_rotation_precedes_crop_and_source_coordinates(self):
        image = Image.new("RGB", (80, 40), "white")
        exif = image.getexif()
        exif[274] = 6
        image.save(self.directory / "rotated.jpg", exif=exif)
        _, record, _ = board.render_panel(
            {"height": 300, "reference": {"path": "rotated.jpg", "crop": [0, 0, 40, 80]}},
            300, self.font_at, self.directory)
        self.assertEqual(record["source"]["raw_size"], [80, 40])
        self.assertEqual(record["source"]["exif_orientation"], 6)
        self.assertEqual(record["transform"]["source_size_after_exif"], (40, 80))

    def test_invalid_coordinates_and_crops_fail(self):
        transform = board.Transform(800, 300, (1200, 800), [200, 100, 1000, 700])
        for point, space in (([199, 300], "source"), ([0.3, 1.01], "normalized"),
                             ([-0.1, 0.3], "panel"), ([float("nan"), 0.5], "normalized"),
                             ([float("inf"), 0.5], "normalized"), ([True, 0.5], "normalized")):
            with self.subTest(point=point, space=space), self.assertRaises(board.BoardError):
                transform.point(point, space)
        with self.assertRaises(board.BoardError):
            board.Transform(800, 300).point([10, 10], "source")
        for crop in ([100, 100, 99, 200], [0, 0, 1201, 700], [0, 0, 500, 800.5]):
            with self.subTest(crop=crop), self.assertRaises(board.BoardError):
                board.Transform(800, 300, (1200, 800), crop)

    def test_assets_must_exist_and_remain_within_root(self):
        asset_root = self.directory / "assets"
        asset_root.mkdir()
        external = self.directory / "outside.png"
        Image.new("RGB", (10, 10)).save(external)
        for name in ("missing.png", "../outside.png", str(external)):
            with self.subTest(name=name), self.assertRaises(board.BoardError):
                board.resolve_asset(asset_root, name)
        (asset_root / "escape.png").symlink_to(external)
        with self.assertRaises(board.BoardError):
            board.resolve_asset(asset_root, "escape.png")

    def test_clipped_and_overlapping_labels_fail(self):
        label = {"type": "text", "at": [0.05, 0.2], "text": "不可重疊", "size": 24}
        for annotations in ([dict(label, at=[0.99, 0.9])], [label, label.copy()]):
            with self.subTest(annotations=annotations), self.assertRaises(board.BoardError):
                board.render_panel({"height": 300, "annotations": annotations}, 600, self.font_at, self.directory)

    def test_output_refuses_clobber_and_symlink(self):
        spec_path = self.save_spec()
        output = self.directory / "render.png"
        board.render_spec(spec_path, output)
        before = output.read_bytes()
        with self.assertRaises(board.BoardError):
            board.render_spec(spec_path, output)
        self.assertEqual(output.read_bytes(), before)
        linked = self.directory / "linked.png"
        linked.symlink_to(output)
        with self.assertRaises(board.BoardError):
            board.render_spec(spec_path, linked, overwrite=True)
        self.assertEqual(output.read_bytes(), before)

    def test_sidecar_conflict_is_detected_before_png_is_written(self):
        spec_path = self.save_spec()
        output = self.directory / "conflict.png"
        sidecar = output.with_suffix(".provenance.json")
        sidecar.write_text("existing", encoding="utf-8")
        with self.assertRaises(board.BoardError):
            board.render_spec(spec_path, output)
        self.assertFalse(output.exists())
        self.assertEqual(sidecar.read_text(encoding="utf-8"), "existing")

    def test_overwrite_cannot_destroy_source_image(self):
        source = self.directory / "source.png"
        Image.new("RGB", (100, 100), "white").save(source)
        before = source.read_bytes()
        spec = self.basic()
        spec["panels"][0]["reference"] = {"path": "source.png"}
        with self.assertRaises(board.BoardError):
            board.render_spec(self.save_spec(spec), source, overwrite=True)
        self.assertEqual(source.read_bytes(), before)

    def test_png_and_provenance_are_deterministic(self):
        spec_path = self.save_spec(self.basic([{"type": "text", "at": [0.1, 0.1], "text": "繁體中文：門扇與鉸鏈"}]))
        output = self.directory / "deterministic.png"
        _, sidecar = board.render_spec(spec_path, output)
        before = output.read_bytes(), sidecar.read_bytes()
        board.render_spec(spec_path, output, overwrite=True)
        self.assertEqual(before, (output.read_bytes(), sidecar.read_bytes()))
        record = json.loads(sidecar.read_text(encoding="utf-8"))
        self.assertEqual(record["spec"]["sha256"], board.sha256(spec_path))
        self.assertEqual(record["output"]["sha256"], board.sha256(output))
        self.assertTrue(record["claims"]["schematic_not_measured"])
        self.assertFalse(record["claims"]["physical_verification"])
        self.assertFalse(record["claims"]["proof_of_scene"])
        self.assertFalse(record["claims"]["generative_model_used"])
        self.assertFalse(record["claims"]["network_used"])

    def test_both_examples_have_readable_unclipped_nonoverlapping_labels(self):
        for name in ("taxi-spatial-board", "room-contact-board"):
            with self.subTest(example=name):
                output, sidecar = board.render_spec(ROOT / "assets" / "examples" / f"{name}.json",
                                                     self.directory / f"{name}.png")
                record = json.loads(sidecar.read_text(encoding="utf-8"))
                with Image.open(output) as image:
                    self.assertEqual(image.width, 1600)
                    self.assertLess(image.height, 2000)
                self.assertEqual(len(record["panels"]), 2)
                for panel in record["panels"]:
                    self.assertEqual(panel["kind"], "schematic")
                    self.assertIsNone(panel["source"])
                    width, height = panel["panel_size"]
                    self.assertGreater(len(panel["labels"]), 4)
                    for index, label in enumerate(panel["labels"]):
                        box = label["bbox_in_panel"]
                        self.assertFalse(label["allow_overlap"])
                        self.assertGreaterEqual(box[0], 0)
                        self.assertGreaterEqual(box[1], 0)
                        self.assertLessEqual(box[2], width)
                        self.assertLessEqual(box[3], height)
                        self.assertGreaterEqual(label["font_px"], 23)
                        for previous in panel["labels"][:index]:
                            other = previous["bbox_in_panel"]
                            intersects = (min(box[2], other[2]) > max(box[0], other[0]) and
                                          min(box[3], other[3]) > max(box[1], other[1]))
                            self.assertFalse(intersects, (name, label["text"], previous["text"]))


if __name__ == "__main__":
    unittest.main()

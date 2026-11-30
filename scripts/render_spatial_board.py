#!/usr/bin/env python3
"""離線、確定性的空間關係說明圖。只需要 Pillow；不呼叫生成服務。"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps, __version__ as PIL_VERSION


class BoardError(ValueError):
    """可供使用者修正的規格或檔案錯誤。"""


FONT_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKtc-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansTC-Regular.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "C:/Windows/Fonts/msjh.ttc",
)
INK = "#26343c"
BACKGROUND = "#f3f3ed"
MUTED = "#5e6b70"
NOTICE = "技術說明圖｜示意比例；非量測、非物理驗證，亦非成片畫面。"


def require(ok, message):
    if not ok:
        raise BoardError(message)


def number(value, name, lo=None, hi=None):
    require(isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value), f"{name} 必須是有限數字")
    require(lo is None or value >= lo, f"{name} 不得小於 {lo}")
    require(hi is None or value <= hi, f"{name} 不得大於 {hi}")
    return float(value)


def integer(value, name, lo, hi):
    result = number(value, name, lo, hi)
    require(result.is_integer(), f"{name} 必須是整數")
    return int(result)


def sequence(value, length, name):
    require(isinstance(value, list) and len(value) == length,
            f"{name} 必須是長度 {length} 的陣列")
    return value


def string(value, name, max_length=1000):
    require(isinstance(value, str) and 0 < len(value) <= max_length,
            f"{name} 必須是非空文字，最多 {max_length} 字")
    return value


def color(value, name="color", optional=False):
    if optional and value is None:
        return None
    require(isinstance(value, str), f"{name} 必須是色碼文字")
    try:
        return ImageColor.getrgb(value)
    except ValueError as exc:
        raise BoardError(f"{name} 無法辨識：{value}") from exc


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_font(requested=None, index=None):
    paths = [Path(requested)] if requested else [Path(p) for p in FONT_CANDIDATES]
    for path in paths:
        if not path.is_file():
            continue
        choices = [index] if index is not None else range(12)
        first = None
        for face in choices:
            try:
                probe = ImageFont.truetype(str(path), 24, index=face)
            except (OSError, ValueError):
                continue
            first = first or (path.resolve(), face)
            family = probe.getname()[0]
            if index is not None or " TC" in family or "Traditional" in family or "JhengHei" in family:
                return path.resolve(), face
        if first:
            return first
    raise BoardError("找不到繁體中文字型；請安裝 Noto Sans CJK TC，或以 --font 指定本機中文字型")


def resolve_asset(root, name):
    string(name, "reference.path")
    relative = Path(name)
    require(not relative.is_absolute(), "reference.path 必須是 asset-root 內的相對路徑")
    path = (root / relative).resolve()
    require(path.is_relative_to(root), "參考檔案不得越出 asset-root（包含符號連結）")
    require(path.is_file(), f"找不到參考圖：{name}")
    return path


class Transform:
    """將原圖／裁切正規化座標映射至面板；影像僅等比例縮放。"""

    def __init__(self, width, height, source_size=None, crop=None):
        self.width, self.height = width, height
        self.source_size = source_size
        if source_size:
            source_w, source_h = source_size
            self.crop = tuple(sequence(crop, 4, "reference.crop")) if crop is not None else (0, 0, source_w, source_h)
            self.crop = tuple(integer(v, f"crop[{i}]", 0, max(source_size)) for i, v in enumerate(self.crop))
            left, top, right, bottom = self.crop
            require(0 <= left < right <= source_w and 0 <= top < bottom <= source_h,
                    "crop 必須位於原圖內，且寬高皆大於零")
            self.scale = min(width / (right - left), height / (bottom - top))
            # 保留浮點位置，影像與標註共用此等比仿射映射。
            self.display = ((width - (right - left) * self.scale) / 2,
                            (height - (bottom - top) * self.scale) / 2,
                            (right - left) * self.scale, (bottom - top) * self.scale)
        else:
            require(crop is None, "沒有參考圖時不可指定 crop")
            self.crop = None
            self.scale = 1.0
            self.display = (0.0, 0.0, float(width), float(height))

    def point(self, point, space="normalized"):
        x, y = sequence(point, 2, "座標")
        x, y = number(x, "x"), number(y, "y")
        require(space in ("normalized", "panel", "source"), f"未知座標空間：{space}")
        if space == "source":
            require(self.source_size is not None, "source 座標需要 reference")
            left, top, right, bottom = self.crop
            require(left <= x <= right and top <= y <= bottom,
                    f"source 座標 {point} 不在可見 crop 內；請調整裁切或刪除不可見標註")
            return (self.display[0] + (x - left) * self.scale,
                    self.display[1] + (y - top) * self.scale)
        require(0 <= x <= 1 and 0 <= y <= 1, f"{space} 座標必須在 0..1 內：{point}")
        if space == "panel":
            return x * self.width, y * self.height
        dx, dy, dw, dh = self.display
        return dx + x * dw, dy + y * dh

    def radius(self, value, space):
        radius = number(value, "radius", 0.000001)
        if space == "source":
            require(self.source_size is not None, "source 半徑需要 reference")
            return radius * self.scale
        require(radius <= 1, "正規化 radius 必須在 0..1 內")
        return radius * min((self.width, self.height) if space == "panel" else self.display[2:])

    def record(self):
        return {"source_size_after_exif": self.source_size, "crop_xyxy": self.crop,
                "display_xywh_in_panel": self.display, "uniform_scale": self.scale,
                "source_to_panel": None if self.crop is None else {
                    "scale": self.scale,
                    "translate_xy": [self.display[0] - self.crop[0] * self.scale,
                                     self.display[1] - self.crop[1] * self.scale]}}


def text_measure(draw, text, font):
    return draw.multiline_textbbox((0, 0), text, font=font, spacing=6)


def wrapped(draw, text, font, max_width):
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for character in paragraph:
            candidate = line + character
            if line and draw.textlength(candidate, font=font) > max_width:
                lines.append(line.rstrip())
                line = character.lstrip()
            else:
                line = candidate
        lines.append(line.rstrip())
    return "\n".join(lines)


def label(draw, annotation, transform, font_at, previous):
    value = string(annotation.get("text"), "text", 600)
    font = font_at(integer(annotation.get("size", 24), "text.size", 12, 96))
    space = annotation.get("space", "normalized")
    x, y = transform.point(annotation.get("at"), space)
    align = annotation.get("align", "left")
    valign = annotation.get("valign", "top")
    require(align in ("left", "center", "right"), "text.align 需為 left／center／right")
    require(valign in ("top", "middle", "bottom"), "text.valign 需為 top／middle／bottom")
    bbox = text_measure(draw, value, font)
    width, height = bbox[2] - bbox[0], bbox[3] - bbox[1]
    left = x - {"left": 0, "center": width / 2, "right": width}[align]
    top = y - {"top": 0, "middle": height / 2, "bottom": height}[valign]
    padding = integer(annotation.get("padding", 4 if annotation.get("background") else 0), "text.padding", 0, 30)
    extent = [left - padding, top - padding, left + width + padding, top + height + padding]
    require(extent[0] >= 0 and extent[1] >= 0 and extent[2] <= transform.width and extent[3] <= transform.height,
            f"文字會超出面板：{value!r}；請移動位置、換行或縮小字級")
    allow_overlap = annotation.get("allow_overlap", False)
    require(isinstance(allow_overlap, bool), "allow_overlap 必須為 true／false")
    for old in previous:
        old_box = old["bbox_in_panel"]
        intersects = (min(extent[2], old_box[2]) > max(extent[0], old_box[0]) and
                      min(extent[3], old_box[3]) > max(extent[1], old_box[1]))
        require(not intersects or allow_overlap or old["allow_overlap"],
                f"文字互相重疊：{value!r} 與 {old['text']!r}；請調整標籤位置")
    if annotation.get("background"):
        draw.rectangle(extent, fill=color(annotation["background"], "text.background"))
    draw.multiline_text((left - bbox[0], top - bbox[1]), value, font=font,
                        fill=color(annotation.get("color", INK)), spacing=6, align=align)
    previous.append({"text": value, "font_px": font.size, "bbox_in_panel": extent, "allow_overlap": allow_overlap})


def draw_line(draw, points, fill, width, dash=None):
    if dash is None:
        draw.line(points, fill=fill, width=width, joint="curve")
        return
    on, off = sequence(dash, 2, "dash")
    on, off = number(on, "dash.on", 1, 100), number(off, "dash.off", 1, 100)
    for start, end in zip(points, points[1:]):
        dx, dy = end[0] - start[0], end[1] - start[1]
        length = math.hypot(dx, dy)
        distance = 0.0
        while distance < length:
            stop = min(distance + on, length)
            draw.line([(start[0] + dx * distance / length, start[1] + dy * distance / length),
                       (start[0] + dx * stop / length, start[1] + dy * stop / length)],
                      fill=fill, width=width)
            distance += on + off


def geometry(draw, annotation, transform):
    kind = annotation.get("type")
    space = annotation.get("space", "normalized")
    fill = color(annotation.get("color", INK))
    interior = color(annotation.get("fill"), "fill", optional=True)
    width = integer(annotation.get("width", 3), "width", 1, 30)
    if kind in ("line", "arrow", "polygon"):
        points = annotation.get("points")
        require(isinstance(points, list) and (3 if kind == "polygon" else 2) <= len(points) <= 200,
                f"{kind}.points 需有至少 {3 if kind == 'polygon' else 2} 個點，最多 200 點")
        points = [transform.point(point, space) for point in points]
        if kind == "polygon":
            draw.polygon(points, fill=interior)
            draw.line(points + [points[0]], fill=fill, width=width, joint="curve")
        else:
            draw_line(draw, points, fill, width, annotation.get("dash"))
            if kind == "arrow":
                end = points[-1]
                start = next((point for point in reversed(points[:-1]) if point != end), None)
                require(start is not None, "arrow 需要有非零長度")
                angle = math.atan2(end[1] - start[1], end[0] - start[0])
                head = number(annotation.get("head", max(13, width * 3)), "arrow.head", 4, 80)
                wing = head * 0.44
                base = (end[0] - head * math.cos(angle), end[1] - head * math.sin(angle))
                draw.polygon([end, (base[0] + wing * math.sin(angle), base[1] - wing * math.cos(angle)),
                              (base[0] - wing * math.sin(angle), base[1] + wing * math.cos(angle))], fill=fill)
    elif kind == "rect":
        box = sequence(annotation.get("box"), 4, "rect.box")
        left, top = transform.point(box[:2], space)
        right, bottom = transform.point(box[2:], space)
        require(right > left and bottom > top, "rect.box 寬高必須大於零")
        radius = integer(annotation.get("corner", 0), "rect.corner", 0, 100)
        draw.rounded_rectangle((left, top, right, bottom), radius=radius, fill=interior, outline=fill, width=width)
    elif kind == "circle":
        x, y = transform.point(annotation.get("center"), space)
        radius = transform.radius(annotation.get("radius"), space)
        require(x - radius >= 0 and y - radius >= 0 and x + radius <= transform.width and y + radius <= transform.height,
                "circle 超出面板；請縮小半徑或移動圓心")
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=interior, outline=fill, width=width)
    else:
        raise BoardError(f"未知標註 type：{kind}；支援 line／arrow／polygon／rect／circle／text")


def render_panel(panel, width, font_at, asset_root):
    require(isinstance(panel, dict), "panel 必須是物件")
    height = integer(panel.get("height", 600), "panel.height", 180, 1800)
    canvas = Image.new("RGB", (width, height), color(panel.get("background", "#f8f9f5")))
    reference = panel.get("reference")
    source = None
    protected = []
    if reference is not None:
        require(isinstance(reference, dict), "reference 必須是物件")
        path = resolve_asset(asset_root, reference.get("path"))
        protected.append(path)
        try:
            with Image.open(path) as opened:
                require(opened.width * opened.height <= 60_000_000, "參考圖超過 6,000 萬像素，請先縮小")
                raw_size = list(opened.size)
                orientation = opened.getexif().get(274, 1)
                photo = ImageOps.exif_transpose(opened).convert("RGB")
        except (OSError, Image.DecompressionBombError) as exc:
            raise BoardError(f"無法讀取參考圖 {reference['path']}：{exc}") from exc
        transform = Transform(width, height, photo.size, reference.get("crop"))
        dx, dy, _, _ = transform.display
        inverse = 1 / transform.scale
        # 不分別把寬高取整後 resize；單一仿射比例避免形狀與標註產生不同倍率。
        canvas = photo.crop(transform.crop).transform(
            (width, height), Image.Transform.AFFINE,
            (inverse, 0, -dx * inverse, 0, inverse, -dy * inverse),
            resample=Image.Resampling.BICUBIC, fillcolor=color(panel.get("background", "#f8f9f5")))
        source = {"path": reference["path"], "sha256": sha256(path), "raw_size": raw_size,
                  "exif_orientation": orientation,
                  "user_declared_label": string(reference.get("label", "提供的參考圖"), "reference.label", 300),
                  "resampling": "bicubic_uniform_affine", "raster_canvas_size": [width, height]}
        kind = "reference"
    else:
        transform = Transform(width, height)
        kind = "schematic"
    annotations = panel.get("annotations", [])
    require(isinstance(annotations, list) and len(annotations) <= 400, "annotations 必須是最多 400 個項目的陣列")
    draw = ImageDraw.Draw(canvas)
    labels = []
    for annotation in annotations:
        require(isinstance(annotation, dict), "annotation 必須是物件")
        if annotation.get("type") != "text":
            geometry(draw, annotation, transform)
    for annotation in annotations:
        if annotation.get("type") == "text":
            label(draw, annotation, transform, font_at, labels)
    return canvas, {"kind": kind, "source": source, "transform": transform.record(),
                    "labels": labels, "schematic_not_measured": True,
                    "physical_verification": False, "source_authenticity_verified": False}, protected


def build_board(spec, asset_root, font_path, font_index):
    require(isinstance(spec, dict) and type(spec.get("version")) is int and spec["version"] == 1,
            "規格需為 JSON 物件，version 必須是整數 1")
    width = integer(spec.get("width", 1600), "width", 640, 3200)
    panels = spec.get("panels")
    require(isinstance(panels, list) and 1 <= len(panels) <= 12, "panels 需有 1 至 12 個面板")
    title = string(spec.get("title"), "title", 160)
    subtitle = string(spec.get("subtitle", "空間、接觸與運動關係"), "subtitle", 400)
    margin, padding, gap = max(24, round(width * 0.03)), 24, 24
    panel_width = width - 2 * margin - 2 * padding
    fonts = {}

    def font_at(size):
        if size not in fonts:
            fonts[size] = ImageFont.truetype(str(font_path), size, index=font_index)
        return fonts[size]

    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    title_size = 44 if width >= 1200 else 32
    subtitle_size = 25 if width >= 1200 else 20
    block = []
    y = margin
    for text, size, fill, after in ((title, title_size, INK, 12), (subtitle, subtitle_size, MUTED, 12),
                                     (NOTICE, 19, MUTED, 28)):
        text = wrapped(probe, text, font_at(size), width - 2 * margin)
        box = text_measure(probe, text, font_at(size))
        block.append((text, size, fill, y, box))
        y += box[3] - box[1] + after
    rendered, protected = [], []
    for index, panel in enumerate(panels):
        picture, metadata, inputs = render_panel(panel, panel_width, font_at, asset_root)
        protected.extend(inputs)
        panel_title = string(panel.get("title", f"面板 {index + 1}"), "panel.title", 160)
        kind_label = "構想示意｜非原始影格" if metadata["kind"] == "schematic" else "參考圖＋說明標註｜影像僅裁切與等比例縮放"
        caption = string(panel.get("caption", "位置與尺寸須回到原始素材確認。"), "panel.caption", 500)
        header = wrapped(probe, panel_title, font_at(28), panel_width)
        header_bbox = text_measure(probe, header, font_at(28))
        header_height = header_bbox[3] - header_bbox[1]
        caption = wrapped(probe, kind_label + "\n" + caption, font_at(19), panel_width)
        caption_bbox = text_measure(probe, caption, font_at(19))
        caption_height = caption_bbox[3] - caption_bbox[1]
        content_y = y + padding + header_height + 20
        frame_height = padding + header_height + 20 + picture.height + 16 + caption_height + padding
        metadata.update({"title": panel_title, "caption": caption,
                         "panel_origin_xy_in_board": [margin + padding, content_y],
                         "panel_size": list(picture.size)})
        rendered.append((picture, metadata, y, frame_height, header, header_bbox, caption, caption_bbox))
        y += frame_height + gap
    height = y - gap + margin
    require(width * height <= 32_000_000, "說明圖超過 3,200 萬像素，請減少面板或尺寸")
    board = Image.new("RGB", (width, height), BACKGROUND)
    draw = ImageDraw.Draw(board)
    for text, size, fill, line_y, box in block:
        draw.multiline_text((margin - box[0], line_y - box[1]), text, font=font_at(size), fill=fill, spacing=6)
    for picture, metadata, frame_y, frame_height, header, hb, caption, cb in rendered:
        draw.rounded_rectangle((margin, frame_y, width - margin, frame_y + frame_height), radius=16,
                               fill="#ffffff", outline="#ccd1c9", width=2)
        draw.multiline_text((margin + padding - hb[0], frame_y + padding - hb[1]), header, font=font_at(28), fill=INK, spacing=6)
        origin = metadata["panel_origin_xy_in_board"]
        board.paste(picture, tuple(origin))
        draw.multiline_text((margin + padding - cb[0], origin[1] + picture.height + 16 - cb[1]),
                            caption, font=font_at(19), fill=MUTED, spacing=6)
    return board, [entry[1] for entry in rendered], protected


def write_outputs(board, metadata, output, overwrite, protected):
    output = Path(output).expanduser().absolute()
    require(output.suffix.lower() == ".png", "--output 必須以 .png 結尾")
    sidecar = output.with_suffix(".provenance.json")
    require(not output.is_symlink() and not sidecar.is_symlink(), "輸出檔不得是符號連結")
    protected = {Path(path).resolve() for path in protected}
    for path in (output, sidecar):
        require(path.resolve() not in protected, "輸出路徑不可覆寫規格、參考圖或字型")
        require(not path.exists() or (overwrite and path.is_file()),
                f"輸出已存在或不是一般檔案：{path}；確認後可加 --overwrite")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporaries = []
    try:
        for destination in (output, sidecar):
            fd, name = tempfile.mkstemp(prefix=".spatial-board-", dir=output.parent)
            os.close(fd)
            temporaries.append(Path(name))
        board.save(temporaries[0], format="PNG", compress_level=6)
        metadata["output"] = {"filename": output.name, "size": list(board.size), "sha256": sha256(temporaries[0])}
        temporaries[1].write_text(json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        for temporary, destination in zip(temporaries, (output, sidecar)):
            if overwrite:
                os.replace(temporary, destination)
            else:
                # 同檔案系統的原子、不覆寫建立，避免檢查與寫入間的名稱競爭。
                os.link(temporary, destination)
                temporary.unlink()
    finally:
        for temporary in temporaries:
            temporary.unlink(missing_ok=True)
    return output, sidecar


def render_spec(spec_path, output, asset_root=None, font=None, font_index=None, overwrite=False):
    spec_path = Path(spec_path).expanduser().resolve()
    require(spec_path.is_file(), f"找不到規格：{spec_path}")
    try:
        require(spec_path.stat().st_size <= 2_000_000, "規格不得超過 2 MB")
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BoardError(f"無法讀取 JSON 規格：{exc}") from exc
    root = Path(asset_root).expanduser().resolve() if asset_root else spec_path.parent
    require(root.is_dir(), "asset-root 必須是存在的資料夾")
    font_path, face = find_font(font, font_index)
    board, panels, protected = build_board(spec, root, font_path, face)
    metadata = {"format_version": 1, "renderer": "render_spatial_board.py", "renderer_sha256": sha256(__file__),
                "spec": {"filename": spec_path.name, "sha256": sha256(spec_path)},
                "font": {"filename": font_path.name, "face_index": face, "sha256": sha256(font_path)},
                "pillow_version": PIL_VERSION, "panels": panels,
                "claims": {"schematic_not_measured": True, "physical_verification": False,
                           "proof_of_scene": False, "generative_model_used": False, "network_used": False},
                "coordinate_note": "source 以 EXIF 方向校正後原圖為準；crop 為整數像素半開區間；縮放使用單一比例。"}
    return write_outputs(board, metadata, output, overwrite, [spec_path, font_path, *protected])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", help="本機 JSON 規格")
    parser.add_argument("--output", required=True, help="輸出 PNG；同位置建立 .provenance.json")
    parser.add_argument("--asset-root", help="參考圖片容許的根目錄，預設為 JSON 所在資料夾")
    parser.add_argument("--font", help="本機繁體中文字型 TTF／OTF／TTC")
    parser.add_argument("--font-index", type=int, help="TTC 字型索引；預設優先選 TC")
    parser.add_argument("--overwrite", action="store_true", help="允許覆寫既有輸出；仍保護來源與符號連結")
    args = parser.parse_args()
    try:
        output, sidecar = render_spec(args.spec, args.output, args.asset_root, args.font, args.font_index, args.overwrite)
    except (BoardError, OSError) as exc:
        parser.exit(2, f"錯誤：{exc}\n")
    print(json.dumps({"png": str(output), "provenance": str(sidecar)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""離線讀取影片規格及指定時間畫格；不評判表演、完整動態或音訊。"""

import argparse
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


MAX_FRAMES = 48
MAX_FRAME_PIXELS = 33_554_432
MAX_TOTAL_PIXELS = 100_000_000
CELL_WIDTH, CELL_HEIGHT = 320, 224


class InspectionError(ValueError):
    pass


def number(value, integer=False, positive=False, signed=False):
    try:
        result = float(value)
        if not math.isfinite(result) or (result < 0 and not signed) or (positive and result <= 0):
            return None
        if integer and result != int(result):
            return None
        return int(result) if integer else result
    except (TypeError, ValueError, OverflowError):
        return None


def rational(value):
    try:
        result = Fraction(str(value))
        return result if result > 0 and math.isfinite(float(result)) else None
    except (ValueError, ZeroDivisionError, OverflowError):
        return None


def parse_times(text):
    if text is None:
        return []
    parts = text.split(",")
    if not parts or len(parts) > MAX_FRAMES:
        raise InspectionError(f"時間點最多 {MAX_FRAMES} 個。")
    values = [number(part.strip()) for part in parts]
    if any(value is None for value in values):
        raise InspectionError("時間點須為有限、非負秒數，以逗號分隔；不可留空。")
    return values


def run(command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InspectionError(f"工具無法完成：{exc}") from exc
    if result.returncode:
        raise InspectionError(f"{Path(command[0]).name} 失敗：{result.stderr[-1800:].strip()}")
    return result


def binaries():
    found = {name: shutil.which(name) for name in ("ffprobe", "ffmpeg")}
    missing = [name for name, path in found.items() if not path]
    if missing:
        raise InspectionError("缺少本機工具：" + ", ".join(missing))
    return found


def normalize_probe(raw):
    streams = raw.get("streams", [])
    videos = [s for s in streams if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")]
    if not videos:
        raise InspectionError("檔案沒有可用的影片串流。")
    video = videos[0]
    avg, nominal = rational(video.get("avg_frame_rate")), rational(video.get("r_frame_rate"))
    time_base = rational(video.get("time_base"))
    ticks = number(video.get("duration_ts"), integer=True)
    duration = number(video.get("duration"), positive=True)
    derived = float(ticks * time_base) if ticks is not None and time_base else None
    fmt = raw.get("format", {})
    return {
        "video": {
            "stream_index": number(video.get("index"), integer=True),
            "width": number(video.get("width"), integer=True, positive=True),
            "height": number(video.get("height"), integer=True, positive=True),
            "codec": video.get("codec_name"), "pixel_format": video.get("pix_fmt"),
            "duration_seconds": duration, "duration_from_ticks_seconds": derived,
            "start_time_seconds": number(video.get("start_time"), signed=True),
            "time_base": video.get("time_base"),
            "frame_count": number(video.get("nb_frames"), integer=True),
            "fps_average_rational": video.get("avg_frame_rate"),
            "fps_nominal_rational": video.get("r_frame_rate"),
            "fps_decimal": float(avg or nominal) if (avg or nominal) else None,
            "fps_decimal_source": "avg_frame_rate" if avg else ("r_frame_rate" if nominal else None),
            "bit_rate_bps": number(video.get("bit_rate"), integer=True),
            "sample_aspect_ratio": video.get("sample_aspect_ratio"),
        },
        "container": {
            "format": fmt.get("format_name"),
            "duration_seconds": number(fmt.get("duration"), positive=True),
            "bit_rate_bps": number(fmt.get("bit_rate"), integer=True),
            "size_bytes": number(fmt.get("size"), integer=True),
        },
        "audio": [{
            "stream_index": number(s.get("index"), integer=True),
            "codec": s.get("codec_name"),
            "duration_seconds": number(s.get("duration"), positive=True),
            "bit_rate_bps": number(s.get("bit_rate"), integer=True),
            "sample_rate_hz": number(s.get("sample_rate"), integer=True, positive=True),
            "channels": number(s.get("channels"), integer=True, positive=True),
        } for s in streams if s.get("codec_type") == "audio"],
    }


def probe(path, ffprobe):
    result = run([ffprobe, "-v", "error", "-protocol_whitelist", "file,pipe",
                  "-show_streams", "-show_format", "-of", "json", str(path)])
    try:
        return normalize_probe(json.loads(result.stdout))
    except (json.JSONDecodeError, TypeError, AttributeError) as exc:
        raise InspectionError("ffprobe 回傳的 metadata 無法讀取。") from exc


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_times(times, video):
    duration = video["duration_seconds"] or video["duration_from_ticks_seconds"]
    if times and duration is None:
        raise InspectionError("缺少影片串流時長，僅能讀 metadata，不能驗證取幀範圍。")
    if any(not math.isfinite(t) or t < 0 or t >= duration for t in times):
        raise InspectionError(f"取幀時間須在 0 ≤ t < {duration} 秒。")


def check_budget(sources, thumbnail, contactsheet):
    count, pixels = 0, 0
    for source in sources:
        video, times = source["metadata"]["video"], source["times"]
        requests = times + ([times[0] if times else 0.0] if thumbnail else [])
        validate_times(requests, video)
        if requests:
            width, height = video["width"], video["height"]
            if not width or not height or video["stream_index"] is None:
                raise InspectionError("缺少影片尺寸或串流編號，不能取幀。")
            if width * height > MAX_FRAME_PIXELS:
                raise InspectionError(f"單幀超過 {MAX_FRAME_PIXELS:,} 像素上限。")
            pixels += len(times) * width * height + (480 * 270 if thumbnail else 0)
        count += len(requests)
    if contactsheet:
        if count == 0:
            raise InspectionError("素材板需要 --times 或 --thumbnail。")
        columns = 2 if len(sources) == 2 else min(3, count)
        pixels += columns * CELL_WIDTH * math.ceil(count / columns) * CELL_HEIGHT
    if count > MAX_FRAMES or pixels > MAX_TOTAL_PIXELS:
        raise InspectionError(f"輸出超過上限：總計 {MAX_FRAMES} 幀、{MAX_TOTAL_PIXELS:,} 像素。")
    return count, pixels


def extract(source, requested, destination, ffmpeg, thumbnail=False):
    video = source["metadata"]["video"]
    filters = ["setpts=PTS-STARTPTS", f"select=gte(t\\,{requested:.12f})", "trim=end_frame=1"]
    if thumbnail:
        filters.append("scale=480:270:force_original_aspect_ratio=decrease")
    filters.append("showinfo")
    result = run([ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "info",
                  "-protocol_whitelist", "file,pipe", "-noautorotate",
                  "-max_pixels", str(MAX_FRAME_PIXELS), "-i", source["path"],
                  "-map", f"0:{video['stream_index']}", "-an", "-sn", "-dn",
                  "-vf", ",".join(filters), "-frames:v", "1", "-fps_mode", "vfr",
                  "-threads", "1", "-n", str(destination)])
    match = re.search(r"\bn:\s*0\s+pts:\s*(-?\d+)\s+pts_time:\s*([^\s]+)", result.stderr)
    if not destination.is_file() or destination.stat().st_size == 0 or not match:
        raise InspectionError(f"{requested:g} 秒後沒有可取畫格；請選擇較早時間。")
    with destination.open("rb") as file:
        header = file.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n" or len(header) != 24:
        raise InspectionError("取幀結果不是完整 PNG。")
    width, height = int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")
    if (thumbnail and (width > 480 or height > 270)) or (
            not thumbnail and (width, height) != (video["width"], video["height"])):
        raise InspectionError("實際畫格尺寸超出原規格／像素預算；請另行檢查變動解析度。")
    pts = int(match.group(1))
    base = rational(video["time_base"])
    actual = float(pts * base) if base else float(match.group(2))
    return {
        "source_role": source["role"], "kind": "thumbnail" if thumbnail else "frame",
        "file": destination.name, "requested_seconds": requested,
        "width": width, "height": height,
        "actual_relative_seconds": actual, "relative_pts": pts,
        "time_base": video["time_base"], "selection_error_seconds": actual - requested,
        "label": f"{source['role']} | requested {requested:.6f}s | frame {actual:.6f}s",
    }


def make_contactsheet(frames, directory, two_sources):
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise InspectionError("--contactsheet 需要 Pillow；metadata 與 PNG 取幀不需要。") from exc
    columns = 2 if two_sources else min(3, len(frames))
    sheet = Image.new("RGB", (columns * CELL_WIDTH, math.ceil(len(frames) / columns) * CELL_HEIGHT), "#202020")
    draw = ImageDraw.Draw(sheet)
    for index, frame in enumerate(frames):
        x, y = (index % columns) * CELL_WIDTH, (index // columns) * CELL_HEIGHT
        with Image.open(directory / frame["file"]) as image:
            image = image.convert("RGB")
            image.thumbnail((CELL_WIDTH - 12, CELL_HEIGHT - 46))
            sheet.paste(image, (x + (CELL_WIDTH - image.width) // 2, y))
        draw.text((x + 6, y + CELL_HEIGHT - 40),
                  f"{frame['source_role']} / {frame['kind']}  requested {frame['requested_seconds']:.6f}s\n"
                  f"frame {frame['actual_relative_seconds']:.6f}s", fill="white")
    sheet.save(directory / "contactsheet.jpg", quality=90)


def inspect(video_path, output_dir, times=None, reference=None, reference_times=None,
            thumbnail=False, contactsheet=False):
    output = Path(output_dir).expanduser().absolute()
    if output.exists() or output.is_symlink():
        raise InspectionError(f"輸出目錄已存在，拒絕覆寫：{output}")
    if reference_times is not None and reference is None:
        raise InspectionError("--reference-times 必須搭配 --reference。")
    selected = parse_times(times)
    ref_selected = selected if reference_times is None else parse_times(reference_times)
    if reference is not None and len(ref_selected) != len(selected):
        raise InspectionError("主片與參考片時間點數量必須一致。")
    paths = [("video", video_path, selected)]
    if reference is not None:
        paths.append(("reference", reference, ref_selected))
    sources = []
    for role, value, timestamps in paths:
        path = Path(value).expanduser()
        if not path.is_file():
            raise InspectionError(f"找不到本機影片：{path}")
        path = path.resolve()
        stat = path.stat()
        sources.append({"role": role, "path": str(path), "times": timestamps,
                        "size_bytes": stat.st_size, "mtime_ns": stat.st_mtime_ns})
    commands = binaries()
    for source in sources:
        source["metadata"] = probe(source["path"], commands["ffprobe"])
    count, pixels = check_budget(sources, thumbnail, contactsheet)
    if contactsheet:
        try:
            import PIL  # noqa: F401
        except ImportError as exc:
            raise InspectionError("--contactsheet 需要 Pillow。") from exc
    for source in sources:
        source["sha256"] = sha256(Path(source["path"]))
    versions = {name: run([binary, "-version"]).stdout.splitlines()[0]
                for name, binary in commands.items()}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".video-inspection-", dir=output.parent) as temporary:
        work = Path(temporary)
        frames = []
        for index in range(len(selected)):
            for source in sources:
                filename = f"{source['role']}_{index + 1:03d}.png"
                frames.append(extract(source, source["times"][index], work / filename, commands["ffmpeg"]))
        if thumbnail:
            for source in sources:
                stamp = source["times"][0] if source["times"] else 0.0
                frames.append(extract(source, stamp, work / f"{source['role']}_thumbnail.png",
                                      commands["ffmpeg"], thumbnail=True))
        if contactsheet:
            make_contactsheet(frames, work, len(sources) == 2)
        for source in sources:
            stat = Path(source["path"]).stat()
            if (stat.st_size, stat.st_mtime_ns) != (source["size_bytes"], source["mtime_ns"]):
                raise InspectionError("處理期間來源檔案已變動，未發布檢查結果。")
        report = {
            "schema_version": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
            "sources": sources, "tool_versions": versions, "frames": frames,
            "contactsheet": "contactsheet.jpg" if contactsheet else None,
            "checks_done": ["metadata"] + (["frames"] if frames else []),
            "full_playback_reviewed": False, "audio_reviewed": False, "semantic_film_evaluation": False,
            "timing_method": "Decode from start; normalize first video PTS to zero; select first frame at or after requested time. No interpolation. Actual time = selected PTS × stream time_base.",
            "raster_method": "Coded raster, autorotate disabled; full PNGs unscaled; optional thumbnails fit within 480×270.",
            "bitrate_method": "Separate ffprobe video, audio and container bit_rate values; unavailable values remain null; no bitrate inference.",
            "limits": {"max_frames": MAX_FRAMES, "max_total_pixels": MAX_TOTAL_PIXELS,
                       "planned_frames": count, "planned_pixels_upper_bound": pixels},
        }
        (work / "inspection.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        try:
            output.mkdir()
        except FileExistsError as exc:
            raise InspectionError(f"輸出目錄已存在，拒絕覆寫：{output}") from exc
        for item in work.iterdir():
            shutil.move(str(item), output / item.name)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", help="本機影片路徑")
    parser.add_argument("output_dir", help="新的輸出目錄；不覆寫既有目錄")
    parser.add_argument("--times", "--timestamps", help="取幀秒數，例如 0,0.3,12；省略只讀規格")
    parser.add_argument("--reference", "--reference-video", help="可選的本機對照影片")
    parser.add_argument("--reference-times", "--reference-timestamps", help="對照秒數；省略時沿用主片時間點")
    parser.add_argument("--thumbnail", action="store_true", help="另取首個請求時間的小圖；未指定時間時取 0 秒")
    parser.add_argument("--contactsheet", "--contact-sheet", action="store_true", help="另製作標明請求／實際時間的素材板（需 Pillow）")
    args = parser.parse_args(argv)
    try:
        report = inspect(args.video, args.output_dir, args.times, args.reference,
                         args.reference_times, args.thumbnail, args.contactsheet)
    except (InspectionError, OSError) as exc:
        print(f"錯誤：{exc}", file=sys.stderr)
        return 2
    print(f"已寫入 {Path(args.output_dir).absolute() / 'inspection.json'}；取幀 {len(report['frames'])} 張。未驗收完整動態或音訊。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

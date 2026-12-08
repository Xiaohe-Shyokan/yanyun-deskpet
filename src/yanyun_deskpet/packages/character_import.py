"""Turn user-selected stills and animations into a local desk-pet package."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import uuid4

from PIL import Image, ImageChops, ImageOps

from .petgen_manifest import AnimationSpec, FrameAtlas, FrameSpec, ManifestError, PetManifest, load_manifest

ACTION_LABELS = {
    "idle": "角色立绘或待机",
    "reading": "阅读",
    "page_turn": "翻页",
    "typing_ready": "工作坐姿",
    "key_press": "打字动作",
    "rest": "休息",
    "dragging": "拖动",
}
ONE_SHOTS = {"page_turn": "reading", "key_press": "typing_ready"}
IMAGE_FORMATS = ("PNG", "GIF", "WEBP", "JPEG")
IMAGE_EXTENSIONS = (".png", ".gif", ".webp", ".jpg", ".jpeg")
GENERATION_GUIDE = "角色生成指南.md"
MAX_SOURCE_SIDE = 4096
MAX_SOURCE_FRAMES = 60
MAX_SOURCE_BYTES = 24 * 1024 * 1024
MAX_DECODE_PIXELS = 150_000_000
MAX_BUNDLE_FRAMES = 180
WORK_SIDE = 320
FRAME_SIDE = 176
PADDING = 10
MAX_COLUMNS = 12
_COLOR_RUN = re.compile(b"\xff+")


class CharacterImportError(ValueError):
    """A chosen file or prepared character could not be imported."""


def generation_instruction(installation: Path | None = None) -> str:
    guide = f"燕云桌宠安装目录或消息附件中的《{GENERATION_GUIDE}》"
    if installation is not None:
        guide = f"《{installation / GENERATION_GUIDE}》"
    return f"请读取{guide}，先提醒我选择画风，再按指南列出需要的参考图、动作素材、分项生图提示词和导入文件名。"


def find_character_sources(directory: Path) -> dict[str, Path]:
    """Match named output files to import fields in a single character folder."""
    sources: dict[str, Path] = {}
    try:
        for file in directory.iterdir():
            action = file.stem.casefold()
            if action not in ACTION_LABELS or file.suffix.casefold() not in IMAGE_EXTENSIONS:
                continue
            if file.is_symlink() or not file.is_file():
                continue
            if action in sources:
                raise CharacterImportError(f"「{ACTION_LABELS[action]}」有多个文件，请每种动作保留一个。")
            sources[action] = file
    except OSError as error:
        raise CharacterImportError("无法读取素材文件夹，请检查文件夹是否存在且可访问。") from error
    if "idle" not in sources:
        raise CharacterImportError("没有找到角色立绘或待机素材，请将该文件命名为 idle.png 或 idle.gif 等。")
    return sources


@dataclass(slots=True)
class PreparedCharacter:
    name: str
    sheet: Image.Image
    frame_spec: FrameSpec
    animations: dict[str, AnimationSpec]

    def preview_atlas(self) -> FrameAtlas:
        return FrameAtlas(self.sheet, self.frame_spec)

    def manifest_data(self) -> dict:
        spec = self.frame_spec
        return {
            "displayName": self.name,
            "spritesheetPath": "sprite.png",
            "frame": {"width": spec.width, "height": spec.height, "columns": spec.columns, "rows": spec.rows},
            "animations": {
                action: {"frames": clip.frames, "fps": clip.fps, "loop": clip.loop,
                         "fallback": clip.fallback, "frameDurationsMs": clip.frame_durations_ms}
                for action, clip in self.animations.items()
            },
        }


@dataclass(slots=True)
class _SourceClip:
    frames: list[Image.Image]
    durations: list[int]
    bounds: tuple[int, int, int, int]


def _flat_background(image: Image.Image) -> Image.Image:
    """Remove only edge-connected pixels matching a flat background."""
    width, height = image.size
    rgb = image.convert("RGB")
    corners = [rgb.getpixel(point) for point in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1))]
    tolerance = 20
    if any(max(band) - min(band) > tolerance for band in zip(*corners)):
        raise CharacterImportError("四角底色不一致。请使用透明图，或请生成工具更换成连续纯色背景。")
    background = tuple(sum(band) // len(band) for band in zip(*corners))
    red, green, blue = ImageChops.difference(rgb, Image.new("RGB", rgb.size, background)).split()
    difference = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    matches = difference.point([255 if value <= tolerance else 0 for value in range(256)]).tobytes()

    # Work with contiguous row runs so a flat backdrop does not require a Python operation per pixel.
    rows = [list(_COLOR_RUN.finditer(matches[y * width:(y + 1) * width])) for y in range(height)]
    edges = deque(
        (y, index) for y, runs in enumerate(rows) for index, run in enumerate(runs)
        if y in (0, height - 1) or run.start() == 0 or run.end() == width
    )
    queued = set(edges)
    alpha = bytearray(b"\xff" * (width * height))
    removed = 0
    while edges:
        y, index = edges.popleft()
        left, right = rows[y][index].span()
        alpha[y * width + left:y * width + right] = b"\x00" * (right - left)
        removed += right - left
        for other_y in (y - 1, y + 1):
            if 0 <= other_y < height:
                for other_index, run in enumerate(rows[other_y]):
                    if run.start() >= right:
                        break
                    neighbour = other_y, other_index
                    if run.end() > left and neighbour not in queued:
                        edges.append(neighbour)
                        queued.add(neighbour)

    if removed < width * height * 0.05:
        raise CharacterImportError("可识别的纯色背景太少。请保留边距，或提供透明素材。")
    image.putalpha(Image.frombytes("L", (width, height), bytes(alpha)))
    return image


def _read_clip(path: Path, action: str, pixel_budget: int, frame_budget: int) -> tuple[_SourceClip, int]:
    try:
        if not 0 < path.stat().st_size <= MAX_SOURCE_BYTES:
            raise CharacterImportError("文件须为非空图片，单份不超过 24 MB。")
        with Image.open(path, formats=IMAGE_FORMATS) as source:
            total = getattr(source, "n_frames", 1)
            start = int(bool(source.info.get("default_image", False) and total > 1))
            count = total - start
            if max(source.size) > MAX_SOURCE_SIDE or count > MAX_SOURCE_FRAMES:
                raise CharacterImportError("图片边长上限为 4096 像素，每个动作用 60 帧以内的动图。")
            decoded_pixels = source.width * source.height * count
            if decoded_pixels > pixel_budget or count > frame_budget:
                raise CharacterImportError("整套素材过大，请先缩小画布或缩短一个动图。")
            if action in ONE_SHOTS and count < 2:
                raise CharacterImportError("一次性动作需要至少两帧，可选择 GIF 或动态 WebP。")

            frames: list[Image.Image] = []
            durations: list[int] = []
            bounds: tuple[int, int, int, int] | None = None
            for index in range(start, total):
                source.seek(index)
                source.load()
                duration = source.info.get("duration")
                durations.append(max(20, min(10_000, round(duration))) if duration else 125)
                frame = ImageOps.exif_transpose(source).convert("RGBA")
                scale = WORK_SIDE / max(frame.size)
                frame = frame.resize(tuple(max(1, round(side * scale)) for side in frame.size),
                                     Image.Resampling.LANCZOS)
                if frame.getchannel("A").getextrema()[0] == 255:
                    frame = _flat_background(frame)
                visible = frame.getchannel("A").point([0] * 12 + [255] * 244).getbbox()
                if not visible:
                    raise CharacterImportError(f"第 {index - start + 1} 帧没有可见角色。")
                if bounds is None:
                    bounds = visible
                else:
                    bounds = (min(bounds[0], visible[0]), min(bounds[1], visible[1]),
                              max(bounds[2], visible[2]), max(bounds[3], visible[3]))
                frames.append(frame)
            if bounds is None:
                raise CharacterImportError("素材没有可读取的帧。")
            return _SourceClip(frames, durations, bounds), decoded_pixels
    except CharacterImportError as error:
        raise CharacterImportError(f"{ACTION_LABELS[action]}（{path.name}）{error}") from error
    except (OSError, Image.DecompressionBombError, EOFError, ValueError, OverflowError) as error:
        raise CharacterImportError(f"无法读取{ACTION_LABELS[action]}（{path.name}），请检查图片格式或重新导出。") from error


def prepare_character(name: str, sources: dict[str, Path]) -> PreparedCharacter:
    if "idle" not in sources:
        raise CharacterImportError("请先选择一张角色立绘或待机动图。")
    if any(action not in ACTION_LABELS for action in sources):
        raise CharacterImportError("出现了当前版本未定义的动作。")
    for action, fallback in ONE_SHOTS.items():
        if action in sources and fallback not in sources:
            raise CharacterImportError(f"导入{ACTION_LABELS[action]}时请同时选择{ACTION_LABELS[fallback]}素材。")

    clips: dict[str, _SourceClip] = {}
    pixel_budget, frame_budget = MAX_DECODE_PIXELS, MAX_BUNDLE_FRAMES
    for action in ACTION_LABELS:
        if action not in sources:
            continue
        clip, pixels = _read_clip(sources[action], action, pixel_budget, frame_budget)
        clips[action] = clip
        pixel_budget -= pixels
        frame_budget -= len(clip.frames)

    largest = max(max(clip.bounds[2] - clip.bounds[0], clip.bounds[3] - clip.bounds[1]) for clip in clips.values())
    scale = (FRAME_SIDE - 2 * PADDING) / largest
    frame_count = MAX_BUNDLE_FRAMES - frame_budget
    columns = min(MAX_COLUMNS, frame_count)
    rows = (frame_count + columns - 1) // columns
    sheet = Image.new("RGBA", (columns * FRAME_SIDE, rows * FRAME_SIDE))
    animations: dict[str, AnimationSpec] = {}
    index = 0
    for action, clip in clips.items():
        first = index
        left, top, right, bottom = clip.bounds
        size = (max(1, round((right - left) * scale)), max(1, round((bottom - top) * scale)))
        for source in clip.frames:
            frame = source.crop(clip.bounds).resize(size, Image.Resampling.LANCZOS)
            x = index % columns * FRAME_SIDE + (FRAME_SIDE - frame.width) // 2
            y = index // columns * FRAME_SIDE + FRAME_SIDE - PADDING - frame.height
            sheet.paste(frame, (x, y))
            index += 1
        timings = tuple(clip.durations)
        animations[action] = AnimationSpec(tuple(range(first, index)), 1000 * len(timings) / sum(timings),
                                           action not in ONE_SHOTS, ONE_SHOTS.get(action, "idle"), timings)

    label = (name.strip() or sources["idle"].stem.strip() or "新角色")[:48]
    return PreparedCharacter(label, sheet, FrameSpec(FRAME_SIDE, FRAME_SIDE, columns, rows), animations)


def valid_character_id(identifier: object) -> bool:
    return isinstance(identifier, str) and bool(re.fullmatch(r"[a-f0-9]{32}", identifier))


class CharacterLibrary:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _directory(self, identifier: str) -> Path:
        if not valid_character_id(identifier):
            raise CharacterImportError("角色包编号无效。")
        directory = (self.root / identifier).resolve()
        if directory.parent != self.root or directory.name != identifier:
            raise CharacterImportError("角色包不在本机素材库中。")
        return directory

    def load(self, identifier: str) -> tuple[PetManifest, FrameAtlas]:
        try:
            manifest = load_manifest(self._directory(identifier))
            return manifest, FrameAtlas.load(manifest.sprite_path, manifest.frame)
        except (ManifestError, OSError) as error:
            raise CharacterImportError("这个角色包无法读取，请重新导入素材。") from error

    def entries(self) -> list[tuple[str, str]]:
        try:
            directories = list(self.root.iterdir())
        except OSError:
            return []
        entries = []
        for directory in directories:
            if not valid_character_id(directory.name):
                continue
            try:
                manifest = load_manifest(self._directory(directory.name))
                if manifest.sprite_path.is_file():
                    entries.append((directory.name, manifest.display_name))
            except (ManifestError, CharacterImportError, OSError):
                continue
        return sorted(entries, key=lambda entry: (entry[1].casefold(), entry[0]))

    def publish(self, prepared: PreparedCharacter) -> str:
        identifier = uuid4().hex
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            destination = self._directory(identifier)
            with TemporaryDirectory(prefix=".preparing-", dir=self.root) as working:
                staging = Path(working)
                prepared.sheet.save(staging / "sprite.png")
                (staging / "pet.json").write_text(
                    json.dumps(prepared.manifest_data(), ensure_ascii=False, indent=2), encoding="utf-8")
                manifest = load_manifest(staging)
                FrameAtlas.load(manifest.sprite_path, manifest.frame)
                staging.rename(destination)
        except (OSError, ManifestError) as error:
            raise CharacterImportError("角色包保存失败，请检查本机磁盘空间与权限后重试。") from error
        return identifier

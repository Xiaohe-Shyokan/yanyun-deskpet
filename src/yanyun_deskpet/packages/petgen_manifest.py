"""Adapted from PetGen's pet_manifest.py. See LICENSES/PetGen-MIT.txt."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from PIL import Image


class ManifestError(ValueError):
    """A pet manifest or sprite sheet could not be loaded."""


@dataclass(frozen=True)
class FrameSpec:
    width: int
    height: int
    columns: int
    rows: int

    @property
    def frame_count(self) -> int:
        return self.columns * self.rows


@dataclass(frozen=True)
class AnimationSpec:
    frames: tuple[int, ...]
    fps: float
    loop: bool
    fallback: str
    frame_durations_ms: tuple[int, ...] | None = None


@dataclass(frozen=True)
class PetManifest:
    display_name: str
    sprite_path: Path
    frame: FrameSpec
    animations: dict[str, AnimationSpec]


def load_manifest(directory: Path) -> PetManifest:
    directory = directory.resolve()
    manifest_path = directory / "pet.json"
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ManifestError(f"cannot read {manifest_path}: {error}") from error
    return parse_manifest(raw, directory)


def parse_manifest(raw: object, directory: Path) -> PetManifest:
    if not isinstance(raw, dict):
        raise ManifestError("pet.json must be a JSON object")
    name = raw.get("displayName")
    if not isinstance(name, str) or not name.strip():
        raise ManifestError("pet.json requires a displayName")
    source = raw.get("spritesheetPath")
    if not isinstance(source, str) or not source or Path(source).anchor:
        raise ManifestError("spritesheetPath must be a relative path")
    sprite_path = (directory / source).resolve()
    if not sprite_path.is_relative_to(directory):
        raise ManifestError("spritesheetPath points outside the pet resource directory")

    frame = _load_frame(raw.get("frame"))
    return PetManifest(
        display_name=name,
        sprite_path=sprite_path,
        frame=frame,
        animations=_load_animations(raw.get("animations"), frame),
    )


def _load_frame(raw: object) -> FrameSpec:
    if not isinstance(raw, dict):
        raise ManifestError("frame must be an object")
    keys = ("width", "height", "columns", "rows")
    sizes = {}
    for key in keys:
        size = raw.get(key)
        if type(size) is not int or size <= 0:
            raise ManifestError(f"frame.{key} must be a positive integer")
        sizes[key] = size
    return FrameSpec(**sizes)


def _load_animations(raw: object, frame: FrameSpec) -> dict[str, AnimationSpec]:
    if not isinstance(raw, dict) or not raw:
        raise ManifestError("pet.json requires at least one animation")
    animations = {}
    for name, definition in raw.items():
        if not isinstance(definition, dict):
            raise ManifestError(f"animation {name!r} must be an object")
        indices = definition.get("frames")
        if not isinstance(indices, list) or not indices:
            raise ManifestError(f"animation {name!r} requires at least one frame")
        if any(type(index) is not int or not 0 <= index < frame.frame_count for index in indices):
            raise ManifestError(f"animation {name!r} has an invalid frame index")
        try:
            fps = float(definition.get("fps", 1.0))
        except (TypeError, ValueError, OverflowError) as error:
            raise ManifestError(f"animation {name!r} has an invalid frame rate") from error
        if not math.isfinite(fps) or fps <= 0:
            raise ManifestError(f"animation {name!r} has an invalid frame rate")
        loop = definition.get("loop", True)
        fallback = definition.get("fallback", "idle")
        if not isinstance(loop, bool) or not isinstance(fallback, str):
            raise ManifestError(f"animation {name!r} has an invalid loop or fallback")
        durations = definition.get("frameDurationsMs")
        if durations is not None and (
            not isinstance(durations, list) or len(durations) != len(indices)
            or any(type(ms) is not int or not 1 <= ms <= 60_000 for ms in durations)
        ):
            raise ManifestError(f"animation {name!r} has invalid frame durations")
        timings = tuple(durations) if durations is not None else None
        animations[name] = AnimationSpec(tuple(indices), fps, loop, fallback, timings)
    return animations


class FrameAtlas:
    """Crop the RGBA image for each frame from the PetGen sprite sheet."""

    def __init__(self, image: Image.Image, spec: FrameSpec) -> None:
        self._image = image
        self._spec = spec

    @classmethod
    def load(cls, sprite_path: Path, spec: FrameSpec) -> FrameAtlas:
        expected = (spec.width * spec.columns, spec.height * spec.rows)
        try:
            with Image.open(sprite_path) as image:
                if image.size != expected:
                    raise ManifestError(
                        f"sprite sheet is {image.width}×{image.height}, "
                        f"expected {expected[0]}×{expected[1]}"
                    )
                pixels = image.convert("RGBA")
        except (OSError, Image.DecompressionBombError) as error:
            raise ManifestError(f"cannot open sprite sheet {sprite_path}: {error}") from error
        return cls(pixels, spec)

    def crop(self, index: int) -> Image.Image:
        spec = self._spec
        if not 0 <= index < spec.frame_count:
            raise ManifestError(f"frame index {index} out of range")
        row, column = divmod(index, spec.columns)
        box = (
            column * spec.width,
            row * spec.height,
            (column + 1) * spec.width,
            (row + 1) * spec.height,
        )
        return self._image.crop(box)

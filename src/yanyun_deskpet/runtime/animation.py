"""Adapted from PetGen's animation.py. See LICENSES/PetGen-MIT.txt."""

from __future__ import annotations

from math import cos, sin, tau

from PIL import Image

from ..packages.character_import import HAND_CLIPS, page_turn_timing_valid
from ..packages.petgen_manifest import AnimationSpec, FrameAtlas


def frame_interval_ms(fps: float) -> int:
    """Convert the validated frame rate to a Qt timer interval."""
    return max(1, round(min(1000.0 / fps, 2_147_483_647)))


class AnimationScheduler:
    """Advance a PetGen animation one frame at a time."""

    def __init__(self, animations: dict[str, AnimationSpec]) -> None:
        self._animations = dict(animations)
        turn = self._animations.get("page_turn")
        if turn is not None and len(self._animations) > 1:
            timings = turn.frame_durations_ms or (frame_interval_ms(turn.fps),) * len(turn.frames)
            if not page_turn_timing_valid(timings) or "reading" not in animations:
                self._animations.pop("page_turn")
        self._initial = "idle" if "idle" in self._animations else next(iter(self._animations))
        self.play(self._initial)

    def play(self, name: str) -> None:
        self._current = name if name in self._animations else self._initial
        self._pointer = 0

    def advance(self) -> None:
        spec = self._animations[self._current]
        self._pointer += 1
        if self._pointer >= len(spec.frames):
            self.play(self._current if spec.loop else spec.fallback)

    def current_index(self) -> int:
        return self._animations[self._current].frames[self._pointer]

    @property
    def name(self) -> str:
        return self._current

    def has_clip(self, name: str) -> bool:
        return name in self._animations

    @property
    def interval_ms(self) -> int:
        spec = self._animations[self._current]
        timings = spec.frame_durations_ms
        return timings[self._pointer] if timings else frame_interval_ms(spec.fps)


def press_clip(scheduler: AnimationScheduler, hand: int) -> str | None:
    left, right = HAND_CLIPS
    choices = (left, "key_press", right) if hand < 0 else (right, "key_press", left)
    return next((name for name in choices if scheduler.has_clip(name)), None)


def _breathe(frame: Image.Image, phase: float) -> Image.Image:
    box = frame.getbbox(alpha_only=True)
    if box is None:
        return frame
    body = frame.crop(box)
    height = max(1, round(body.height * (0.98 + 0.02 * (1 - cos(phase)) / 2)))
    breathed = Image.new("RGBA", frame.size)
    breathed.paste(body.resize((body.width, height), Image.Resampling.BICUBIC), (box[0], box[3] - height))
    return breathed


def motion_fallbacks(animations: dict[str, AnimationSpec], atlas: FrameAtlas, next_index: int
                     ) -> tuple[dict[str, AnimationSpec], dict[int, Image.Image]]:
    """Give still and older characters gentle breathing and a moving default drag."""
    clips = dict(animations)
    extra: dict[int, Image.Image] = {}
    idle = clips.get("idle") or next(iter(clips.values()))
    steps = 16
    for action, interval in (("idle", 150), ("dragging", 80)):
        authored = clips.get(action)
        if authored is not None and len(set(authored.frames)) > 1:
            continue
        frame = atlas.crop((authored or idle).frames[0])
        indices = tuple(range(next_index, next_index + steps))
        for step, index in enumerate(indices):
            phase = tau * step / steps
            extra[index] = (_breathe(frame, phase) if action == "idle"
                            else frame.rotate(6 * sin(phase), Image.Resampling.BICUBIC))
        clips[action] = AnimationSpec(indices, 1000 / interval, True, "idle")
        next_index += steps
    return clips, extra


def active_scene(mode: str, *, dragging: bool, resting: bool, idle_after_work: bool) -> str:
    if dragging:
        return "dragging"
    if resting:
        return "rest"
    if mode == "work" and idle_after_work:
        return "idle"
    return mode


def work_idle_due(now: float, last_input: float, seconds: int, monitoring: bool) -> bool:
    return monitoring and seconds > 0 and now >= last_input + seconds

"""Adapted from PetGen's animation.py. See LICENSES/PetGen-MIT.txt."""

from __future__ import annotations

from ..packages.petgen_manifest import AnimationSpec


def frame_interval_ms(fps: float) -> int:
    """Convert the validated frame rate to a Qt timer interval."""
    return max(1, round(min(1000.0 / fps, 2_147_483_647)))


class AnimationScheduler:
    """Advance a PetGen animation one frame at a time."""

    def __init__(self, animations: dict[str, AnimationSpec]) -> None:
        self._animations = animations
        self._initial = "idle" if "idle" in animations else next(iter(animations))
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
    def current_fps(self) -> float:
        return self._animations[self._current].fps

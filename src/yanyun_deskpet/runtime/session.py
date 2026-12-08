"""Interaction state shared by the Windows UI and headless tests."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
import json
import math

from ..packages.character_import import DRAG_CHOICES, IDLE_CHOICES, valid_character_id

MODES = {"idle": "待机", "study": "学习", "work": "工作"}
POSES = {"breathing": "呼吸", "looking": "张望", "stretching": "伸懒腰"}
OUTFITS = {"daily": ("日常装", 0), "school": ("门派装", 78), "festival": ("节日装", -18)}
PHASES = {"focus": "专注", "rest": "休息"}


def valid_number(value: object) -> bool:
    return type(value) in (int, float) and -1e15 <= value <= 1e15


def bounded_int(value: object, low: int, high: int, default: int) -> int:
    return value if type(value) is int and low <= value <= high else default


def valid_choice(value: object, choices: dict, default: str) -> str:
    return value if isinstance(value, str) and value in choices else default


@dataclass(slots=True)
class Preferences:
    mode: str = "idle"
    outfit: str = "daily"
    pose: str = "breathing"
    reading_seconds: int = 60
    focus_minutes: int = 25
    rest_minutes: int = 5
    keyboard_enabled: bool = False
    scale: float = 1.0
    position: tuple[int, int] | None = None
    work_idle_seconds: int = 15
    character_id: str | None = None
    character_pose: str = "idle"
    drag_pose: str = "dragging"

    @classmethod
    def read(cls, stored: dict) -> Preferences:
        scale = stored.get("scale")
        position = stored.get("position")
        character_id = stored.get("character_id")
        if not (isinstance(position, list) and len(position) == 2
                and all(type(point) is int and -100_000 <= point <= 100_000 for point in position)):
            position = None
        return cls(
            mode=valid_choice(stored.get("mode"), MODES, "idle"),
            outfit=valid_choice(stored.get("outfit"), OUTFITS, "daily"),
            pose=valid_choice(stored.get("pose"), POSES, "breathing"),
            reading_seconds=bounded_int(stored.get("reading_seconds"), 5, 600, 60),
            focus_minutes=bounded_int(stored.get("focus_minutes"), 1, 120, 25),
            rest_minutes=bounded_int(stored.get("rest_minutes"), 1, 60, 5),
            keyboard_enabled=stored.get("keyboard_enabled") is True,
            scale=float(scale) if valid_number(scale) and 0.5 <= scale <= 3.0 else 1.0,
            position=tuple(position) if position is not None else None,
            work_idle_seconds=bounded_int(stored.get("work_idle_seconds"), 0, 600, 15),
            character_id=character_id if valid_character_id(character_id) else None,
            character_pose=valid_choice(stored.get("character_pose"), IDLE_CHOICES, "idle"),
            drag_pose=valid_choice(stored.get("drag_pose"), DRAG_CHOICES, "dragging"),
        )


@dataclass(slots=True)
class KeyCounts:
    day: date
    today: int = 0
    total: int = 0
    current_run: int = 0

    def roll_to(self, day: date) -> None:
        if self.day != day:
            self.day = day
            self.today = 0

    def record(self, day: date) -> None:
        self.roll_to(day)
        self.today += 1
        self.total += 1
        self.current_run += 1

    def reset(self, day: date) -> None:
        self.day = day
        self.today = self.total = self.current_run = 0

    @classmethod
    def read(cls, stored: dict, day: date) -> KeyCounts:
        total = bounded_int(stored.get("total"), 0, 2**63 - 1, 0)
        today = bounded_int(stored.get("today"), 0, total, 0) if stored.get("day") == day.isoformat() else 0
        return cls(day, today, total)


class PressTracker:
    """Deduplicate repeats without keeping or persisting a history of keys."""

    def __init__(self) -> None:
        self._down: set[tuple[int, int]] = set()

    def accept(self, device: int, key: int, released: bool, *, momentary: bool = False) -> bool:
        identity = device, key
        if released:
            self._down.discard(identity)
            return False
        if identity in self._down:
            return False
        if not momentary:
            self._down.add(identity)
        return True

    def clear(self) -> None:
        self._down.clear()

    def remove_device(self, device: int) -> None:
        self._down = {identity for identity in self._down if identity[0] != device}


@dataclass(slots=True)
class Pomodoro:
    focus_until: float = 0.0
    rest_until: float = 0.0

    def start(self, now: float, focus_minutes: int, rest_minutes: int) -> None:
        self.focus_until = now + focus_minutes * 60
        self.rest_until = self.focus_until + rest_minutes * 60

    def stop(self) -> None:
        self.focus_until = self.rest_until = 0.0

    def current(self, now: float) -> tuple[str, int] | None:
        if now < self.focus_until:
            return "focus", math.ceil(self.focus_until - now)
        if now < self.rest_until:
            return "rest", math.ceil(self.rest_until - now)
        return None

    @classmethod
    def read(cls, stored: dict, now: float) -> Pomodoro:
        focus, rest = stored.get("focus_until"), stored.get("rest_until")
        if (valid_number(focus) and valid_number(rest) and now < rest <= now + 3 * 3600
                and 0 < rest - focus <= 3600):
            return cls(focus, rest)
        return cls()


def status_text(counts: KeyCounts, timing: tuple[str, int] | None) -> str:
    if timing is None:
        return f"今日按键 {counts.today:,}"
    phase, seconds = timing
    minutes, seconds = divmod(seconds, 60)
    return f"{PHASES[phase]} {minutes:02d}:{seconds:02d}"


@dataclass(slots=True)
class Session:
    preferences: Preferences
    counts: KeyCounts
    timer: Pomodoro

    @classmethod
    def load(cls, value: str, day: date, now: float) -> Session:
        try:
            stored = json.loads(value)
        except (ValueError, TypeError):
            stored = {}
        if not isinstance(stored, dict):
            stored = {}

        def section(name: str) -> dict:
            item = stored.get(name)
            return item if isinstance(item, dict) else {}

        return cls(Preferences.read(section("preferences")), KeyCounts.read(section("counts"), day),
                   Pomodoro.read(section("timer"), now))

    def dump(self) -> str:
        counts = self.counts
        return json.dumps({
            "preferences": asdict(self.preferences),
            "counts": {"day": counts.day.isoformat(), "today": counts.today, "total": counts.total},
            "timer": asdict(self.timer),
        }, separators=(",", ":"))

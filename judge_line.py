from bisect import bisect_right
from dataclasses import dataclass
import math
from typing import Any, Optional

from note import Note


@dataclass(slots=True)
class SpeedEvent:
    start_time: float
    end_time: float
    floor: float
    value: float

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SpeedEvent":
        return cls(
            start_time=float(d["startTime"]),
            end_time=float(d["endTime"]),
            floor=float(d.get("floorPosition", 0.0)),
            value=float(d["value"]),
        )


@dataclass(slots=True)
class NormalEvent:
    start_time: float
    end_time: float
    start: float
    end: float
    start2: float = 0.0
    end2: float = 0.0

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "NormalEvent":
        return cls(
            start_time=float(d["startTime"]),
            end_time=float(d["endTime"]),
            start=float(d["start"]),
            end=float(d["end"]),
            start2=float(d.get("start2", 0.0)),
            end2=float(d.get("end2", 0.0)),
        )

    @classmethod
    def from_dict_v1(cls, d: dict[str, Any]) -> "NormalEvent":
        start = float(d["start"])
        end = float(d["end"])
        return cls(
            start_time=float(d["startTime"]),
            end_time=float(d["endTime"]),
            start=(start // 1000) / 880.0,
            end=(end // 1000) / 880.0,
            start2=(start % 1000) / 520.0,
            end2=(end % 1000) / 520.0,
        )


def _find_event(events: list[NormalEvent], starts: list[float], t: float) -> Optional[NormalEvent]:
    if not events:
        return None
    idx = bisect_right(starts, t) - 1
    if idx < 0:
        idx = 0
    ev = events[idx]
    if ev.start_time <= t <= ev.end_time:
        return ev
    # Fallback scan for overlapping or slightly out-of-order events
    for e in events:
        if e.start_time <= t <= e.end_time:
            return e
    return events[-1] if t > events[-1].end_time else events[0]


def _lerp(ev: NormalEvent, t: float) -> float:
    span = ev.end_time - ev.start_time
    if span == 0:
        return 0.0
    return (t - ev.start_time) / span


class JudgeLine:
    """Represents a Phigros judgment line and interpolates its 1280x720 kinematics."""

    def __init__(
        self,
        notes_above: list[Note],
        notes_below: list[Note],
        bpm: float,
        speed_events: list[SpeedEvent],
        disappear_events: list[NormalEvent],
        move_events: list[NormalEvent],
        rotate_events: list[NormalEvent],
    ):
        self.notes_above = notes_above
        self.notes_below = notes_below
        self.bpm = float(bpm)
        self.speed_events = sorted(speed_events, key=lambda e: e.start_time)
        self.disappear_events = sorted(disappear_events, key=lambda e: e.start_time)
        self.move_events = sorted(move_events, key=lambda e: e.start_time)
        self.rotate_events = sorted(rotate_events, key=lambda e: e.start_time)

        self._move_starts = [e.start_time for e in self.move_events]
        self._rotate_starts = [e.start_time for e in self.rotate_events]
        self._disappear_starts = [e.start_time for e in self.disappear_events]

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "JudgeLine":
        return cls(
            notes_above=[Note.from_dict(n) for n in d.get("notesAbove", [])],
            notes_below=[Note.from_dict(n) for n in d.get("notesBelow", [])],
            bpm=float(d["bpm"]),
            speed_events=[SpeedEvent.from_dict(e) for e in d.get("speedEvents", [])],
            disappear_events=[NormalEvent.from_dict(e) for e in d.get("judgeLineDisappearEvents", [])],
            move_events=[NormalEvent.from_dict(e) for e in d.get("judgeLineMoveEvents", [])],
            rotate_events=[NormalEvent.from_dict(e) for e in d.get("judgeLineRotateEvents", [])],
        )

    @classmethod
    def from_dict_v1(cls, d: dict[str, Any]) -> "JudgeLine":
        speed_events_raw = [dict(ev) for ev in d.get("speedEvents", [])]
        current_floor = 0.0
        bpm = float(d["bpm"])
        for ev in speed_events_raw:
            if "floorPosition" not in ev:
                ev["floorPosition"] = current_floor
                current_floor += 1.875 * (ev["endTime"] - ev["startTime"]) * ev["value"] / bpm

        return cls(
            notes_above=[Note.from_dict(n) for n in d.get("notesAbove", [])],
            notes_below=[Note.from_dict(n) for n in d.get("notesBelow", [])],
            bpm=bpm,
            speed_events=[SpeedEvent.from_dict(e) for e in speed_events_raw],
            disappear_events=[NormalEvent.from_dict(e) for e in d.get("judgeLineDisappearEvents", [])],
            move_events=[NormalEvent.from_dict_v1(e) for e in d.get("judgeLineMoveEvents", [])],
            rotate_events=[NormalEvent.from_dict(e) for e in d.get("judgeLineRotateEvents", [])],
        )

    def seconds(self, t: float) -> float:
        return t * 1.875 / self.bpm

    def time(self, second: float) -> float:
        return second * self.bpm / 1.875

    def opacity(self, t: float) -> float:
        ev = _find_event(self.disappear_events, self._disappear_starts, t)
        if ev is None:
            return 1.0
        return ev.start + (ev.end - ev.start) * _lerp(ev, t)

    def pos(self, t: float) -> tuple[float, float]:
        ev = _find_event(self.move_events, self._move_starts, t)
        if ev is None:
            return 640.0, 360.0
        ratio = _lerp(ev, t)
        x = (ev.start + (ev.end - ev.start) * ratio) * 1280.0
        y = 720.0 - (ev.start2 + (ev.end2 - ev.start2) * ratio) * 720.0
        return x, y

    def angle(self, t: float) -> float:
        ev = _find_event(self.rotate_events, self._rotate_starts, t)
        if ev is None:
            return 0.0
        return ev.start + (ev.end - ev.start) * _lerp(ev, t)

    @property
    def notes(self) -> list[Note]:
        return self.notes_above + self.notes_below

    def pos_of(self, note: Note, time: Optional[float] = None) -> tuple[float, float]:
        t = note.time if time is None else time
        off_x = note.x * 72.0
        x, y = self.pos(t)
        a = -self.angle(t) * math.pi / 180.0
        return x + off_x * math.cos(a), y + off_x * math.sin(a)

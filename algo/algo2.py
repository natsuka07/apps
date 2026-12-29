"""Aggressive pointer-planning algorithm (splits holds into tap + drags, fixed 10-pointer pool)."""

import math
from typing import Iterator, Optional

from chart import Chart
from note import Note
from utils import recalc_pos
from .algo_base import TouchAction, TouchEvent

FLICK_START = -30
FLICK_END = 30
FLICK_STEP = 3
FLICK_SCALE = 100.0


class SimpleNote:
    __slots__ = ("note_type", "timestamp", "pos", "angle")

    def __init__(self, note_type: int, timestamp: int, pos: tuple[float, float], angle: float):
        self.note_type = note_type
        self.timestamp = timestamp
        self.pos = pos
        self.angle = angle


class Frame:
    def __init__(self, timestamp: int):
        self.timestamp = timestamp
        self.unallocated: list[list[SimpleNote]] = [[] for _ in range(4)]

    def add(self, note_type: int, pos: tuple[float, float], angle: float) -> None:
        pos = recalc_pos(pos, math.sin(angle), math.cos(angle))
        self.unallocated[note_type - 1].append(SimpleNote(note_type, self.timestamp, pos, angle))

    def taps(self) -> Iterator[SimpleNote]:
        bucket = self.unallocated[Note.TAP - 1]
        while bucket:
            yield bucket.pop(0)

    def drags(self) -> Iterator[SimpleNote]:
        bucket = self.unallocated[Note.DRAG - 1]
        while bucket:
            yield bucket.pop(0)

    def flicks(self) -> Iterator[SimpleNote]:
        bucket = self.unallocated[Note.FLICK - 1]
        while bucket:
            yield bucket.pop(0)


class Frames:
    def __init__(self) -> None:
        self.frames: dict[int, Frame] = {}

    def __getitem__(self, timestamp: int) -> Frame:
        if timestamp not in self.frames:
            self.frames[timestamp] = Frame(timestamp)
        return self.frames[timestamp]

    def __iter__(self) -> Iterator[Frame]:
        return iter(sorted(self.frames.values(), key=lambda f: f.timestamp))

    def __len__(self) -> int:
        return len(self.frames)


class Pointer:
    __slots__ = ("id", "note", "age", "last_ts")

    def __init__(self, pid: int):
        self.id = pid
        self.note: Optional[SimpleNote] = None
        self.age = 0
        self.last_ts = 0


def _sq_distance(note1: Optional[SimpleNote], note2: SimpleNote) -> float:
    if note1 is None:
        return math.inf
    dx = note2.pos[0] - note1.pos[0]
    dy = note2.pos[1] - note1.pos[1]
    return dx * dx + dy * dy


class PointerAllocator:
    def __init__(self, max_pointers: int = 10, begin_at: int = 1000):
        self.pointers = [Pointer(i + begin_at) for i in range(max_pointers)]
        self.events: dict[int, list[TouchEvent]] = {}
        self.last_timestamp: Optional[int] = None
        self.now = 0

    def alloc(self, note: SimpleNote) -> Pointer:
        usable = [p for p in self.pointers if p.note is None or p.age > 0]
        if not usable:
            # Fallback to oldest pointer if >10 simultaneous taps occur in the same millisecond
            usable = self.pointers
        return min(usable, key=lambda p: _sq_distance(p.note, note))

    def check(self, note: SimpleNote) -> Optional[Pointer]:
        ox, oy = note.pos
        ca, sa = math.cos(note.angle), math.sin(note.angle)
        for pointer in self.pointers:
            if pointer.note is None or pointer.age < 0:
                continue
            px, py = pointer.note.pos
            if abs((px - ox) * ca + (py - oy) * sa) < 100.0:
                return pointer
        return None

    def _insert(self, timestamp: int, event: TouchEvent) -> None:
        self.events.setdefault(timestamp, []).append(event)

    def _tap(self, pointer: Pointer, note: SimpleNote) -> None:
        if pointer.note is not None:
            up_ts = min(self.now - 1, pointer.last_ts + 1)
            self._insert(up_ts, TouchEvent(pointer.note.pos, TouchAction.UP, pointer.id))
        pointer.note = note
        pointer.age = 0
        pointer.last_ts = self.now
        self._insert(self.now, TouchEvent(note.pos, TouchAction.DOWN, pointer.id))

    def _flick(self, pointer: Pointer, note: SimpleNote) -> None:
        action = TouchAction.DOWN if pointer.note is None else TouchAction.MOVE
        self._insert(self.now, TouchEvent(note.pos, action, pointer.id))

        sa, ca = math.sin(note.angle), math.cos(note.angle)
        px, py = note.pos
        last_ts = self.now
        for off in range(0, FLICK_END - FLICK_START + 1, FLICK_STEP):
            offset = off + FLICK_START
            disp = math.sin(offset * math.pi / 10.0) * FLICK_SCALE
            px, py = recalc_pos((note.pos[0] + disp * sa, note.pos[1] + disp * ca), sa, ca)
            last_ts = self.now + off
            self._insert(last_ts, TouchEvent((px, py), TouchAction.MOVE, pointer.id))

        note.pos = (px, py)
        pointer.note = note
        pointer.age = FLICK_START - FLICK_END
        pointer.last_ts = last_ts

    def _drag(self, pointer: Pointer, note: SimpleNote) -> None:
        action = TouchAction.DOWN if pointer.note is None else TouchAction.MOVE
        self._insert(self.now, TouchEvent(note.pos, action, pointer.id))
        pointer.note = note
        pointer.age = 0
        pointer.last_ts = self.now

    def allocate(self, frame: Frame) -> None:
        self.now = frame.timestamp
        if self.last_timestamp is not None:
            dt = self.now - self.last_timestamp
            for pointer in self.pointers:
                pointer.age += dt

        for note in frame.taps():
            self._tap(self.alloc(note), note)

        for note in frame.flicks():
            self._flick(self.alloc(note), note)

        for note in frame.drags():
            existing = self.check(note)
            if existing is not None:
                existing.age = 0
                existing.last_ts = self.now
                continue
            self._drag(self.alloc(note), note)

        self.last_timestamp = frame.timestamp

    def done(self) -> dict[int, list[TouchEvent]]:
        # Release all active pointers cleanly at the end of the chart
        for pointer in self.pointers:
            if pointer.note is not None:
                self._insert(pointer.last_ts + 1, TouchEvent(pointer.note.pos, TouchAction.UP, pointer.id))
                pointer.note = None
        return self.events


def solve(chart: Chart) -> dict[int, list[TouchEvent]]:
    frames = Frames()
    for line in chart.judge_lines:
        for note in line.notes:
            ms = round(line.seconds(note.time) * 1000)
            off_x = note.x * 72.0
            x, y = line.pos(note.time)
            alpha = -line.angle(note.time) * math.pi / 180.0
            pos = (x + off_x * math.cos(alpha), y + off_x * math.sin(alpha))

            if note.typ == Note.HOLD:
                hold_ms = max(1, math.ceil(line.seconds(note.hold) * 1000))
                frames[ms].add(Note.TAP, pos, alpha)
                for offset in range(1, hold_ms + 1):
                    t_cur = line.time((ms + offset) / 1000.0)
                    a_cur = -line.angle(t_cur) * math.pi / 180.0
                    frames[ms + offset].add(Note.DRAG, line.pos_of(note, t_cur), a_cur)
            elif note.typ == Note.FLICK:
                frames[ms + FLICK_START].add(Note.FLICK, pos, alpha)
            else:
                frames[ms].add(note.typ, pos, alpha)

    allocator = PointerAllocator()
    for frame in frames:
        allocator.allocate(frame)
    return allocator.done()

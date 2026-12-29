"""Conservative pointer-planning algorithm (tracks each note/hold by event ID)."""

import math
from typing import Any, Iterator

from chart import Chart
from note import Note
from utils import distance_of, recalc_pos
from .algo_base import TouchAction, TouchEvent


class Pointer:
    def __init__(self, pid: int, pos: tuple[float, float], timestamp: int):
        self.pid = pid
        self.pos = pos
        self.timestamp = timestamp
        self.occupied = 0


class Pointers:
    def __init__(self, begin: int = 0, direction: int = 1, max_pointers: int = 10):
        self.begin = begin
        self.max_pointer_id = begin
        self.direction = direction
        self.max_pointers = max_pointers
        self.now = 0
        self.pointers: dict[int, Pointer] = {}
        self.recycled: set[int] = set()
        self.unused: dict[int, Pointer] = {}
        self.unused_now: dict[int, Pointer] = {}
        self.mark_as_released: list[int] = []

    def _new(self) -> int:
        if not self.recycled:
            pid = self.max_pointer_id
            self.max_pointer_id += self.direction
            return pid
        return self.recycled.pop()

    def _del(self, pointer_id: int) -> None:
        self.recycled.add(pointer_id)
        if len(self.recycled) == (self.max_pointer_id - self.begin) / self.direction:
            self.max_pointer_id = self.begin
            self.recycled.clear()

    def acquire(self, note: dict[str, Any], new: bool = True) -> tuple[int, bool]:
        event_id = note["i"]
        if event_id in self.pointers:
            ptr = self.pointers[event_id]
            ptr.timestamp = self.now
            ptr.pos = note["p"]
            return ptr.pid, False
        if not new:
            nearest_distance = 200.0
            nearest_pid = None
            for pid, ptr in self.unused.items():
                d = distance_of(note["p"], ptr.pos)
                if d < nearest_distance:
                    nearest_pid = pid
                    nearest_distance = d
            if nearest_pid is not None:
                ptr = self.unused.pop(nearest_pid)
                ptr.timestamp = self.now
                ptr.pos = note["p"]
                ptr.occupied = 0
                self.pointers[event_id] = ptr
                return ptr.pid, False
        pid = self._new()
        self.pointers[event_id] = Pointer(pid, note["p"], self.now)
        return pid, True

    def release(self, note: dict[str, Any]) -> None:
        event_id = note["i"]
        if event_id in self.pointers:
            ptr = self.pointers[event_id]
            self.unused_now[ptr.pid] = ptr
            self.mark_as_released.append(event_id)

    def recycle(self, is_keyframe: bool) -> Iterator[tuple[int, int, tuple[float, float]]]:
        for event_id in self.mark_as_released:
            self.pointers.pop(event_id, None)
        self.mark_as_released.clear()

        marked: list[int] = []
        if is_keyframe:
            for ptr in self.unused.values():
                ptr.occupied += 1
                if ptr.occupied > 0:
                    yield ptr.pid, ptr.timestamp + 1, ptr.pos
                    self._del(ptr.pid)
                    marked.append(ptr.pid)
        for pid in marked:
            self.unused.pop(pid, None)
        self.unused |= self.unused_now
        self.unused_now.clear()

        if len(self.unused) + len(self.pointers) > self.max_pointers:
            raise RuntimeError(
                f"Exceeded {self.max_pointers} simultaneous pointers "
                f"(unused={len(self.unused)}, active={len(self.pointers)}) @ {self.now} ms. "
                "Try algo2 for dense charts."
            )

    def finish(self) -> Iterator[tuple[int, int, tuple[float, float]]]:
        emitted: set[int] = set()
        for pool in (self.unused, self.unused_now):
            for ptr in pool.values():
                if ptr.pid not in emitted:
                    emitted.add(ptr.pid)
                    yield ptr.pid, ptr.timestamp + 1, ptr.pos
        for ptr in self.pointers.values():
            if ptr.pid not in emitted:
                emitted.add(ptr.pid)
                yield ptr.pid, ptr.timestamp + 1, ptr.pos


def solve(chart: Chart) -> dict[int, list[TouchEvent]]:
    flick_start = -30
    flick_end = 30
    flick_scale = 100.0

    frames: dict[int, list[dict[str, Any]]] = {}
    result: dict[int, list[TouchEvent]] = {}

    def insert(ms: int, event: dict[str, Any]) -> None:
        frames.setdefault(ms, []).append(event)

    def ins(ms: int, event: TouchEvent) -> None:
        result.setdefault(ms, []).append(event)

    current_event_id = 0
    for line in chart.judge_lines:
        for note in line.notes:
            ms = round(line.seconds(note.time) * 1000)
            off_x = note.x * 72.0
            x, y = line.pos(note.time)
            alpha = -line.angle(note.time) * math.pi / 180.0
            sa, ca = math.sin(alpha), math.cos(alpha)
            px, py = x + off_x * ca, y + off_x * sa

            def flick_pos(offset: int) -> tuple[float, float]:
                disp = math.sin(offset * math.pi / 10.0) * flick_scale
                return px + disp * sa, py + disp * ca

            if note.typ == Note.TAP:
                insert(ms, {"a": "tap", "p": recalc_pos((px, py), sa, ca), "i": current_event_id})
            elif note.typ == Note.DRAG:
                insert(ms, {"a": "drag", "p": recalc_pos((px, py), sa, ca), "i": current_event_id})
            elif note.typ == Note.FLICK:
                insert(ms + flick_start, {"a": "flick_start", "p": recalc_pos(flick_pos(flick_start), sa, ca), "i": current_event_id})
                for offset in range(flick_start + 1, flick_end):
                    insert(ms + offset, {"a": "flick", "p": recalc_pos(flick_pos(offset), sa, ca), "i": current_event_id})
                insert(ms + flick_end, {"a": "flick_end", "p": recalc_pos(flick_pos(flick_end), sa, ca), "i": current_event_id})
            elif note.typ == Note.HOLD:
                hold_ms = max(1, math.ceil(line.seconds(note.hold) * 1000))
                insert(ms, {"a": "hold_start", "p": recalc_pos((px, py), sa, ca), "i": current_event_id})
                for offset in range(1, hold_ms):
                    t_cur = line.time((ms + offset) / 1000.0)
                    a_cur = -line.angle(t_cur) * math.pi / 180.0
                    insert(
                        ms + offset,
                        {"a": "hold", "p": recalc_pos(line.pos_of(note, t_cur), math.sin(a_cur), math.cos(a_cur)), "i": current_event_id},
                    )
                t_end = line.time((ms + hold_ms) / 1000.0)
                a_end = -line.angle(t_end) * math.pi / 180.0
                insert(
                    ms + hold_ms,
                    {"a": "hold_end", "p": recalc_pos(line.pos_of(note, t_end), math.sin(a_end), math.cos(a_end)), "i": current_event_id},
                )
            current_event_id += 1

    pointers = Pointers(0)
    for ms, frame in sorted(frames.items()):
        pointers.now = ms
        is_keyframe = False
        for note in frame:
            action = note["a"]
            if action == "tap":
                ins(ms, TouchEvent(note["p"], TouchAction.DOWN, pointers.acquire(note)[0]))
                pointers.release(note)
                is_keyframe = True
            elif action == "drag":
                pid, is_new = pointers.acquire(note, new=False)
                ins(ms, TouchEvent(note["p"], TouchAction.DOWN if is_new else TouchAction.MOVE, pid))
                pointers.release(note)
            elif action == "flick_start":
                pid, is_new = pointers.acquire(note, new=False)
                ins(ms, TouchEvent(note["p"], TouchAction.DOWN if is_new else TouchAction.MOVE, pid))
            elif action == "flick":
                ins(ms, TouchEvent(note["p"], TouchAction.MOVE, pointers.acquire(note)[0]))
            elif action == "flick_end":
                ins(ms, TouchEvent(note["p"], TouchAction.MOVE, pointers.acquire(note)[0]))
                pointers.release(note)
            elif action == "hold_start":
                ins(ms, TouchEvent(note["p"], TouchAction.DOWN, pointers.acquire(note)[0]))
                is_keyframe = True
            elif action == "hold":
                ins(ms, TouchEvent(note["p"], TouchAction.MOVE, pointers.acquire(note)[0]))
            elif action == "hold_end":
                ins(ms, TouchEvent(note["p"], TouchAction.MOVE, pointers.acquire(note)[0]))
                pointers.release(note)

        for pid, ts, pos in pointers.recycle(is_keyframe):
            ins(ts, TouchEvent(pos, TouchAction.UP, pid))

    for pid, ts, pos in pointers.finish():
        ins(ts, TouchEvent(pos, TouchAction.UP, pid))

    return result

from typing import Any

from judge_line import JudgeLine


class Chart:
    """Parsed Phigros chart (supports official formatVersion 1 and 3)."""

    def __init__(self, version: int, offset: float, notes_count: int, judge_lines: list[JudgeLine]):
        self.version = version
        self.offset = offset
        self.notes_count = notes_count
        self.judge_lines = judge_lines

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Chart":
        version = int(d.get("formatVersion", 3))
        offset = float(d.get("offset", 0.0))
        lines_raw = d.get("judgeLineList", [])
        if version == 1:
            lines = [JudgeLine.from_dict_v1(line) for line in lines_raw]
        else:
            lines = [JudgeLine.from_dict(line) for line in lines_raw]
        notes_count = int(d.get("numOfNotes", sum(len(line.notes) for line in lines)))
        return cls(version, offset, notes_count, lines)

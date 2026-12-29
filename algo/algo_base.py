from enum import Enum
from typing import Any, NamedTuple


class TouchAction(Enum):
    DOWN = 0
    UP = 1
    MOVE = 2

    @classmethod
    def from_str(cls, string: str) -> "TouchAction":
        return cls[string]


class TouchEvent(NamedTuple):
    pos: tuple[float, float]
    action: TouchAction
    pointer: int

    def __str__(self) -> str:
        x, y = self.pos
        return f"TouchEvent<{self.pointer} {self.action.name} @ ({x:4.2f}, {y:4.2f})>"

    def to_serializable(self) -> dict[str, Any]:
        return {
            "pos": [self.pos[0], self.pos[1]],
            "action": self.action.name,
            "pointer": self.pointer,
        }

    @classmethod
    def from_serializable(cls, obj: dict[str, Any]) -> "TouchEvent":
        pos = obj["pos"]
        return cls((float(pos[0]), float(pos[1])), TouchAction.from_str(obj["action"]), int(obj["pointer"]))

from dataclasses import dataclass
from typing import Any, ClassVar


@dataclass(slots=True)
class Note:
    typ: int
    time: float
    x: float
    hold: float
    speed: float
    floor: float

    TAP: ClassVar[int] = 1
    DRAG: ClassVar[int] = 2
    HOLD: ClassVar[int] = 3
    FLICK: ClassVar[int] = 4

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Note":
        return cls(
            typ=int(d["type"]),
            time=float(d["time"]),
            x=float(d["positionX"]),
            hold=float(d.get("holdTime", 0.0)),
            speed=float(d.get("speed", 1.0)),
            floor=float(d.get("floorPosition", 0.0)),
        )

    @property
    def type_name(self) -> str:
        names = {1: "TAP", 2: "DRAG", 3: "HOLD", 4: "FLICK"}
        return names.get(self.typ, f"UNKNOWN({self.typ})")

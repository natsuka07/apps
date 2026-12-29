import math


def distance_of(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    return math.hypot(p2[0] - p1[0], p2[1] - p1[1])


def _safe_div(x: float, y: float) -> float:
    if abs(y) < 1e-9:
        return math.nan
    return x / y


def recalc_pos(position: tuple[float, float], sa: float, ca: float) -> tuple[float, float]:
    """Projects an off-screen note back inside the 1280x720 playfield.

    Phigros judges notes along an infinite strip perpendicular to the judgment line.
    When a note's nominal coordinate lies outside [0, 1280] x [0, 720], this intersects
    that perpendicular line with the screen edges and returns the midpoint of the
    intersections (falling back to clamped coordinates if no edge intersects).
    """
    px, py = position
    if 0.0 <= px <= 1280.0 and 0.0 <= py <= 720.0:
        return px, py

    pts: list[tuple[float, float]] = []
    tan_a = _safe_div(sa, ca)
    cot_a = _safe_div(ca, sa)

    if not math.isnan(tan_a):
        x_top = px + py * tan_a
        if 0.0 <= x_top <= 1280.0:
            pts.append((x_top, 0.0))
        x_bot = px - (720.0 - py) * tan_a
        if 0.0 <= x_bot <= 1280.0:
            pts.append((x_bot, 720.0))

    if not math.isnan(cot_a):
        y_left = py + px * cot_a
        if 0.0 <= y_left <= 720.0:
            pts.append((0.0, y_left))
        y_right = py - (1280.0 - px) * cot_a
        if 0.0 <= y_right <= 720.0:
            pts.append((1280.0, y_right))

    if len(pts) >= 2:
        return (pts[0][0] + pts[1][0]) / 2.0, (pts[0][1] + pts[1][1]) / 2.0
    if len(pts) == 1:
        return pts[0]

    return min(max(px, 0.0), 1280.0), min(max(py, 0.0), 720.0)

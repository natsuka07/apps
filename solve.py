import json
from typing import IO

from algo.algo_base import TouchEvent

def export_to_json(ans: dict[int, list[TouchEvent]], out_file: IO[str]) -> None:
    payload = {str(ts): [ev.to_serializable() for ev in events] for ts, events in ans.items()}
    json.dump(payload, out_file)


def load_from_json(in_file: IO[str]) -> dict[int, list[TouchEvent]]:
    raw = json.load(in_file)
    return {int(ts): [TouchEvent.from_serializable(ev) for ev in events] for ts, events in raw.items()}

def scale_schedule(
    ans: dict[int, list[TouchEvent]],
    device_size: tuple[int, int],
    mirror: bool = False,
) -> dict[int, list[TouchEvent]]:
    """Maps virtual 1280x720 coordinates onto the device's playfield (phones & 3:2/4:3 tablets)."""
    dev_w, dev_h = device_size

    if dev_w * 9 >= dev_h * 16:
        # 16:9 or wider (phones): fit height, center horizontally
        play_h = dev_h
        play_w = round(dev_h * 16 / 9)
    else:
        # Narrower than 16:9 (3:2 / 4:3 tablets like Xiaomi Pad 7): fit width, center vertically
        play_w = dev_w
        play_h = round(dev_w * 9 / 16)

    x_offset = (dev_w - play_w) // 2
    y_offset = (dev_h - play_h) // 2
    scale_factor = play_w / 1280.0

    scaled: dict[int, list[TouchEvent]] = {}
    for ts, events in ans.items():
        out_events: list[TouchEvent] = []
        for ev in events:
            x = x_offset + round(ev.pos[0] * scale_factor)
            if mirror:
                x = dev_w - x
            y = round(ev.pos[1] * dev_h / 720.0)
            x = min(max(x, 0), dev_w - 1)
            y = min(max(y, 0), dev_h - 1)
            out_events.append(ev._replace(pos=(x, y)))
        scaled[ts] = out_events
    return scaled


# def scale_schedule(
#     ans: dict[int, list[TouchEvent]],
#     device_size: tuple[int, int],
#     mirror: bool = False,
# ) -> dict[int, list[TouchEvent]]:
#     """Maps virtual 1280x720 coordinates onto the device's centered 16:9 playfield."""
#     dev_w, dev_h = device_size
#     play_h = dev_h
#     play_w = play_h * 16 // 9
#     x_offset = (dev_w - play_w) // 2
#     y_offset = (dev_h - play_h) // 2
#     scale_factor = play_h / 720.0

#     scaled: dict[int, list[TouchEvent]] = {}
#     for ts, events in ans.items():
#         out_events: list[TouchEvent] = []
#         for ev in events:
#             x = x_offset + round(ev.pos[0] * scale_factor)
#             if mirror:
#                 x = dev_w - x
#             y = y_offset + round(ev.pos[1] * scale_factor)
#             x = min(max(x, 0), dev_w - 1)
#             y = min(max(y, 0), dev_h - 1)
#             out_events.append(ev._replace(pos=(x, y)))
#         scaled[ts] = out_events
#     return scaled

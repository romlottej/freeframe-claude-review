"""Draw FreeFrame's fabric.js (v7) annotation JSON onto a video frame, and describe it in words.

Coordinates are in the picture box (_frameSpace "media") of size _canvasWidth x _canvasHeight,
so they scale straight to video pixels. Our page also saves `_shapes`: every shape as it ended up
after moving, turning and reshaping. Drawings without it are older and were never moved, so
Polygon points and Path commands are already absolute; Line points are relative to its centre.
"""
from __future__ import annotations

import colorsys
import math

from PIL import Image, ImageColor, ImageDraw

YELLOW, BLACK, WHITE = (255, 212, 0), (0, 0, 0), (255, 255, 255)
HUES = ((15, "red"), (45, "orange"), (70, "yellow"), (165, "green"), (200, "cyan"), (255, "blue"), (290, "purple"), (345, "pink"))
WIDTH = 6


def _rgb(value) -> tuple[int, int, int] | None:
    try:
        return ImageColor.getrgb(value)[:3]
    except (ValueError, TypeError, AttributeError):
        return None


def colour_name(value) -> str:
    """A plain word for a CSS colour, "" when it cannot be read."""
    rgb = _rgb(value)
    if rgb is None:
        return ""
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    if v < 0.2:
        return "black"
    if s < 0.15:
        return "white" if v > 0.85 else "grey"
    return next((name for end, name in HUES if h * 360 < end), "red")


def _origin_center(o: dict) -> tuple[float, float]:
    left, top = o.get("left", 0), o.get("top", 0)
    w = o.get("width", 0) * o.get("scaleX", 1)
    h = o.get("height", 0) * o.get("scaleY", 1)
    cx = left if o.get("originX", "center") == "center" else left + w / 2 if o.get("originX") == "left" else left - w / 2
    cy = top if o.get("originY", "center") == "center" else top + h / 2 if o.get("originY") == "top" else top - h / 2
    return cx, cy


def _path_points(path: list) -> list[tuple[float, float]]:
    pts, cur = [], (0.0, 0.0)
    for cmd in path:
        op, a = cmd[0].upper(), cmd[1:]
        if op in ("M", "L"):
            cur = (a[0], a[1]); pts.append(cur)
        elif op == "Q":
            for t in (0.25, 0.5, 0.75, 1.0):
                x = (1 - t) ** 2 * cur[0] + 2 * (1 - t) * t * a[0] + t * t * a[2]
                y = (1 - t) ** 2 * cur[1] + 2 * (1 - t) * t * a[1] + t * t * a[3]
                pts.append((x, y))
            cur = (a[2], a[3])
        elif op == "C":
            for t in (0.25, 0.5, 0.75, 1.0):
                x = (1-t)**3*cur[0] + 3*(1-t)**2*t*a[0] + 3*(1-t)*t*t*a[2] + t**3*a[4]
                y = (1-t)**3*cur[1] + 3*(1-t)**2*t*a[1] + 3*(1-t)*t*t*a[3] + t**3*a[5]
                pts.append((x, y))
            cur = (a[4], a[5])
    return pts


def shapes(data: dict, w: int, h: int) -> list[dict]:
    """Normalised shapes in video pixels: {"kind": box|line|arrow|pen, "colour": as saved, "pts": [(x,y),...]}.
    A box has its four corners, clockwise from its own top left."""
    sx = w / (data.get("_canvasWidth") or w)
    sy = h / (data.get("_canvasHeight") or h)
    S = lambda p: (p[0] * sx, p[1] * sy)  # noqa: E731
    if "_shapes" in data:
        return [{"kind": s["kind"], "colour": s.get("colour"), "pts": [S(p) for p in s["pts"]]} for s in data["_shapes"]]
    out, objs = [], data.get("objects", [])
    for i, o in enumerate(objs):
        t, colour = o.get("type", "").lower(), o.get("stroke")
        if t == "rect":
            cx, cy = _origin_center(o)
            hw, hh = o["width"] * o.get("scaleX", 1) / 2, o["height"] * o.get("scaleY", 1) / 2
            out.append({"kind": "box", "colour": colour, "pts": [S((cx + a * hw, cy + b * hh)) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]})
        elif t == "line":
            cx, cy = _origin_center(o)
            a, b = S((cx + o["x1"], cy + o["y1"])), S((cx + o["x2"], cy + o["y2"]))
            nxt = objs[i + 1].get("type", "").lower() if i + 1 < len(objs) else ""
            out.append({"kind": "arrow" if nxt == "polygon" else "line", "colour": colour, "pts": [a, b]})
        elif t == "path":
            out.append({"kind": "pen", "colour": colour, "pts": [S(p) for p in _path_points(o.get("path", []))]})
        # polygons are arrow heads: drawn by the arrow itself
    return out


def _turn(p: list) -> int:
    """Degrees a box is turned, 0 for an upright one."""
    deg = round(math.degrees(math.atan2(p[1][1] - p[0][1], p[1][0] - p[0][0])))
    return 0 if deg % 90 == 0 else deg


def _bounds(p: list) -> tuple[int, int, int, int]:
    xs, ys = [q[0] for q in p], [q[1] for q in p]
    return min(xs), min(ys), max(xs), max(ys)


def draw_shapes(img: Image.Image, data: dict) -> Image.Image:
    img = img.convert("RGB")
    d = ImageDraw.Draw(img)
    for s in shapes(data, *img.size):
        p = [tuple(map(round, q)) for q in s["pts"]]
        own = _rgb(s["colour"]) or YELLOW
        edge = BLACK if max(own) > 90 else WHITE  # keeps a dark drawing visible on a dark picture
        for colour, width in ((edge, WIDTH + 4), (own, WIDTH)):
            if s["kind"] == "box" and not _turn(p):
                d.rectangle(_bounds(p), outline=colour, width=width)
            elif s["kind"] == "box":
                d.line([*p, p[0], p[1]], fill=colour, width=width, joint="curve")
            elif s["kind"] != "arrow" and len(p) > 1:
                d.line(p, fill=colour, width=width, joint="curve")
            if s["kind"] == "arrow":
                (x1, y1), (x2, y2) = p
                ang, L = math.atan2(y2 - y1, x2 - x1), 36
                # The line stops inside the head, so the tip stays sharp and exact.
                d.line([(x1, y1), (x2 - L / 2 * math.cos(ang), y2 - L / 2 * math.sin(ang))], fill=colour, width=width)
                head = [(x2, y2)] + [(x2 - L * math.cos(ang + k), y2 - L * math.sin(ang + k)) for k in (-math.pi / 6, math.pi / 6)]
                d.polygon(head, fill=colour)
    return img


def shape_summary(data: dict, w: int, h: int) -> str:
    parts = []
    for s in shapes(data, w, h):
        p = [tuple(map(round, q)) for q in s["pts"]]
        name = f"{colour_name(s['colour'])} ".lstrip()
        if s["kind"] == "box":
            x1, y1, x2, y2 = _bounds(p)
            corners = " ".join(f"({x},{y})" for x, y in p)
            parts.append(f"{name}box turned {_turn(p)}°, corners {corners}" if _turn(p) else f"{name}box ({x1},{y1})-({x2},{y2})")
        elif s["kind"] in ("arrow", "line"):
            parts.append(f"{name}{s['kind']} ({p[0][0]},{p[0][1]})→({p[1][0]},{p[1][1]})")
        elif p:
            x1, y1, x2, y2 = _bounds(p)
            parts.append(f"{name}pen stroke around ({x1},{y1})-({x2},{y2})")
    return "; ".join(parts)

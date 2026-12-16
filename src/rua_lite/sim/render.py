"""A tiny pure-stdlib raster renderer for the simulator camera.

No Pillow, no NumPy: shaped fills, a 5x7 bitmap font, and a small PNG encoder
built on :mod:`zlib`.  The simulator uses it to write camera frames that are
saved with a run and can be attached to a vision model.
"""

from __future__ import annotations

import math
import struct
import zlib
from collections.abc import Sequence
from typing import Any

RGB = tuple[int, int, int]

BG: RGB = (248, 248, 246)
MAP_BG: RGB = (255, 255, 253)
GRID: RGB = (229, 233, 238)
BORDER: RGB = (148, 163, 184)
TEXT: RGB = (17, 24, 39)
MUTED: RGB = (100, 116, 139)
ROBOT: RGB = (31, 41, 55)
ROBOT_ACCENT: RGB = (250, 204, 21)
LABEL_BG: RGB = (255, 255, 253)

_FONT: dict[str, tuple[str, ...]] = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "10101", "01010"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    ",": ("00000", "00000", "00000", "00000", "01100", "00100", "01000"),
    ":": ("00000", "01100", "01100", "00000", "01100", "01100", "00000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    "_": ("00000", "00000", "00000", "00000", "00000", "00000", "11111"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    "(": ("00010", "00100", "01000", "01000", "01000", "00100", "00010"),
    ")": ("01000", "00100", "00010", "00010", "00010", "00100", "01000"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "=": ("00000", "00000", "11111", "00000", "11111", "00000", "00000"),
    "'": ("00100", "00100", "00000", "00000", "00000", "00000", "00000"),
    "!": ("00100", "00100", "00100", "00100", "00100", "00000", "00100"),
    "?": ("01110", "10001", "00001", "00010", "00100", "00000", "00100"),
    "|": ("00100", "00100", "00100", "00100", "00100", "00100", "00100"),
}

FONT_WIDTH = 5
FONT_HEIGHT = 7


def hex_rgb(value: str | Sequence[int] | None, default: RGB = (100, 116, 139)) -> RGB:
    if isinstance(value, str):
        text = value.strip().lstrip("#")
        if len(text) == 3:
            text = "".join(ch * 2 for ch in text)
        if len(text) == 6:
            try:
                return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
            except ValueError:
                return default
    if isinstance(value, (tuple, list)) and len(value) == 3:
        try:
            return tuple(max(0, min(255, int(v))) for v in value)  # type: ignore[return-value]
        except (TypeError, ValueError):
            return default
    return default


def mix(color: RGB, other: RGB, amount: float) -> RGB:
    return tuple(round(a * (1 - amount) + b * amount) for a, b in zip(color, other, strict=True))  # type: ignore[return-value]


def text_width(text: str, scale: int = 1) -> int:
    return max(0, len(text) * (FONT_WIDTH + 1) * scale - scale)


class Canvas:
    """An RGB canvas with the handful of drawing operations the simulator needs."""

    def __init__(self, width: int, height: int, background: RGB = BG):
        self.width = width
        self.height = height
        self.buffer = bytearray(bytes(background) * (width * height))

    def _set(self, x: int, y: int, color: RGB) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            offset = (y * self.width + x) * 3
            self.buffer[offset : offset + 3] = bytes(color)

    def fill_rect(self, x: int, y: int, w: int, h: int, color: RGB) -> None:
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.width, x + w)
        y1 = min(self.height, y + h)
        if x0 >= x1 or y0 >= y1:
            return
        row = bytes(color) * (x1 - x0)
        for yy in range(y0, y1):
            offset = (yy * self.width + x0) * 3
            self.buffer[offset : offset + len(row)] = row

    def fill_circle(self, cx: float, cy: float, radius: float, color: RGB) -> None:
        if radius <= 0:
            return
        r = int(radius + 0.999)
        x0 = max(0, int(cx) - r)
        x1 = min(self.width - 1, int(cx) + r + 1)
        y0 = max(0, int(cy) - r)
        y1 = min(self.height - 1, int(cy) + r + 1)
        rr = radius * radius
        for y in range(y0, y1 + 1):
            dy = y - cy
            for x in range(x0, x1 + 1):
                dx = x - cx
                if dx * dx + dy * dy <= rr:
                    self._set(x, y, color)

    def circle_outline(self, cx: float, cy: float, radius: float, color: RGB, thickness: int = 1) -> None:
        outer = radius + thickness / 2
        inner = max(0.0, radius - thickness / 2)
        r = int(outer + 0.999)
        x0 = max(0, int(cx) - r)
        x1 = min(self.width - 1, int(cx) + r + 1)
        y0 = max(0, int(cy) - r)
        y1 = min(self.height - 1, int(cy) + r + 1)
        for y in range(y0, y1 + 1):
            dy = y - cy
            for x in range(x0, x1 + 1):
                dx = x - cx
                dist = dx * dx + dy * dy
                if inner * inner <= dist <= outer * outer:
                    self._set(x, y, color)

    def line(self, x0: float, y0: float, x1: float, y1: float, color: RGB, thickness: int = 1) -> None:
        radius = max(0.5, thickness / 2)
        steps = int(max(abs(x1 - x0), abs(y1 - y0)) * 1.5) + 1
        for i in range(steps + 1):
            t = i / steps if steps else 0.0
            self.fill_circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, radius, color)

    def text(
        self,
        x: int,
        y: int,
        text: str,
        color: RGB = TEXT,
        scale: int = 1,
        background: RGB | None = None,
        padding: int = 2,
    ) -> None:
        upper = text.upper()
        width = text_width(upper, scale)
        height = FONT_HEIGHT * scale
        if background is not None:
            self.fill_rect(x - padding, y - padding, width + 2 * padding, height + 2 * padding, background)
        cursor = x
        advance = (FONT_WIDTH + 1) * scale
        for char in upper:
            glyph = _FONT.get(char, _FONT["?"])
            for row_index, row in enumerate(glyph):
                for col_index, bit in enumerate(row):
                    if bit == "1":
                        self.fill_rect(
                            cursor + col_index * scale,
                            y + row_index * scale,
                            scale,
                            scale,
                            color,
                        )
            cursor += advance

    def to_png(self) -> bytes:
        raw = bytearray()
        stride = self.width * 3
        for y in range(self.height):
            raw.append(0)  # filter type 0 (None)
            raw.extend(self.buffer[y * stride : (y + 1) * stride])

        def chunk(kind: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b"")
        )


def _nice_text(value: str, limit: int = 42) -> str:
    text = value.strip()
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def render_scene(scene: dict[str, Any]) -> bytes:
    """Render a simulator snapshot (see :meth:`SimWorld.render_snapshot`)."""
    width, height = 640, 500
    canvas = Canvas(width, height)

    workspace = scene.get("workspace") or {"x": [-1.0, 1.0], "y": [-1.0, 1.0]}
    wx0, wx1 = (float(workspace["x"][0]), float(workspace["x"][1]))
    wy0, wy1 = (float(workspace["y"][0]), float(workspace["y"][1]))
    world_w = max(1e-6, wx1 - wx0)
    world_h = max(1e-6, wy1 - wy0)

    map_x, map_y, map_w, map_h = 40, 64, 560, 340
    scale = min(map_w / world_w, map_h / world_h)
    used_w = world_w * scale
    used_h = world_h * scale
    left = map_x + (map_w - used_w) / 2
    top = map_y + (map_h - used_h) / 2

    def to_px(x: float, y: float) -> tuple[float, float]:
        return left + (x - wx0) * scale, top + (wy1 - y) * scale

    # Header.
    title = str(scene.get("title") or scene.get("id") or "OpenSkyRUA simulator")
    canvas.text(24, 12, _nice_text(title, 52), TEXT, scale=2)
    canvas.text(24, 38, "OPENSKYRUA SIMULATOR | X, Y IN METRES | +X RIGHT, +Y UP", MUTED, scale=1)

    # Map background and grid.
    canvas.fill_rect(map_x, map_y, map_w, map_h, MAP_BG)
    grid_step = 0.5 if max(world_w, world_h) <= 6 else 1.0
    grid_color = GRID
    gx = (int(wx0 / grid_step) - 1) * grid_step
    while gx <= wx1 + 1e-9:
        if wx0 - 1e-9 <= gx <= wx1 + 1e-9:
            px, _ = to_px(gx, wy0)
            canvas.line(px, top, px, top + used_h, grid_color, 1)
        gx += grid_step
    gy = (int(wy0 / grid_step) - 1) * grid_step
    while gy <= wy1 + 1e-9:
        if wy0 - 1e-9 <= gy <= wy1 + 1e-9:
            _, py = to_px(wx0, gy)
            canvas.line(left, py, left + used_w, py, grid_color, 1)
        gy += grid_step

    # Workspace border.
    x0, y0 = to_px(wx0, wy1)
    x1, y1 = to_px(wx1, wy0)
    canvas.line(x0, y0, x1, y0, BORDER, 2)
    canvas.line(x1, y0, x1, y1, BORDER, 2)
    canvas.line(x1, y1, x0, y1, BORDER, 2)
    canvas.line(x0, y1, x0, y0, BORDER, 2)

    # Zones.
    legends: list[tuple[RGB, str]] = []
    for zone in scene.get("zones", []):
        zx, zy = to_px(zone["x"], zone["y"])
        radius = max(4.0, zone["radius"] * scale)
        color = hex_rgb(zone.get("color"), (37, 99, 235))
        canvas.fill_circle(zx, zy, radius, mix(color, MAP_BG, 0.80))
        canvas.circle_outline(zx, zy, radius, color, 2)
        label = str(zone.get("label") or zone["id"])
        label_x = max(map_x, int(zx - text_width(label.upper(), 1) / 2))
        label_x = min(label_x, width - text_width(label.upper(), 1) - 6)
        canvas.text(label_x, int(zy + radius + 4), label, color, scale=1, background=MAP_BG)
        legends.append((color, label))

    # Objects, held objects drawn with the robot below.
    robot = scene.get("robot") or {"x": 0.0, "y": 0.0, "yaw_deg": 0.0, "radius_m": 0.14}
    held_ids = set(scene.get("held", []))
    for item in scene.get("objects", []):
        if item["id"] in held_ids:
            continue
        ox, oy = to_px(item["x"], item["y"])
        radius = max(4.0, item["radius"] * scale)
        color = hex_rgb(item.get("color"), (100, 116, 139))
        canvas.fill_circle(ox, oy, radius, color)
        canvas.circle_outline(ox, oy, radius, mix(color, (0, 0, 0), 0.3), 1)
        label = str(item.get("label") or item["id"])
        label_w = text_width(label.upper(), 1)
        label_x = int(ox + radius + 4)
        if label_x + label_w > width - 8:
            label_x = int(ox - radius - 4 - label_w)
        label_x = max(map_x, label_x)
        label_y = int(oy - radius - 14)
        if label_y < map_y:
            label_y = int(oy + radius + 4)
        canvas.text(label_x, label_y, label, TEXT, scale=1, background=MAP_BG)
        legends.append((color, label))

    # Robot.
    rx, ry = to_px(robot["x"], robot["y"])
    robot_radius = max(5.0, float(robot.get("radius_m", 0.14)) * scale)
    yaw = math_radians(robot.get("yaw_deg", 0.0))
    canvas.fill_circle(rx, ry, robot_radius, ROBOT)
    canvas.circle_outline(rx, ry, robot_radius, mix(ROBOT, MAP_BG, 0.55), 1)
    heading_x = rx + math.cos(yaw) * robot_radius * 0.72
    heading_y = ry - math.sin(yaw) * robot_radius * 0.72
    canvas.line(rx, ry, heading_x, heading_y, ROBOT_ACCENT, 2)
    canvas.fill_circle(heading_x, heading_y, 2.2, ROBOT_ACCENT)
    legends.append((ROBOT, "robot"))

    # A released object can sit at the robot's position (for example when it
    # was placed in a small zone).  Redraw any such object on top so the scene
    # state stays visible instead of hiding under the robot icon.
    for item in scene.get("objects", []):
        if item["id"] in held_ids:
            continue
        ox, oy = to_px(item["x"], item["y"])
        if math.hypot(ox - rx, oy - ry) <= robot_radius:
            color = hex_rgb(item.get("color"), (100, 116, 139))
            radius = max(4.0, item["radius"] * scale)
            canvas.fill_circle(ox, oy, radius, color)
            canvas.circle_outline(ox, oy, radius, mix(color, (0, 0, 0), 0.3), 1)

    # Held objects at the gripper, drawn after the robot so they stay visible.
    for item in scene.get("objects", []):
        if item["id"] not in held_ids:
            continue
        color = hex_rgb(item.get("color"), (100, 116, 139))
        radius = max(4.0, item["radius"] * scale)
        offset = robot_radius + radius * 0.35
        ox = rx + math.cos(yaw) * offset
        oy = ry - math.sin(yaw) * offset
        canvas.fill_circle(ox, oy, radius * 0.85, color)
        canvas.circle_outline(ox, oy, radius * 0.85, mix(color, (0, 0, 0), 0.3), 1)
        label = str(item.get("label") or item["id"])
        label_x = int(ox + radius + 4)
        label_w = text_width(label.upper(), 1)
        if label_x + label_w > width - 8:
            label_x = int(ox - radius - 4 - label_w)
        canvas.text(max(map_x, label_x), int(oy - radius - 14), label, TEXT, scale=1, background=MAP_BG)
        legends.append((color, label))

    # Legend, wrapped.
    legend_x, legend_y = 24, 424
    cursor_x = legend_x
    for color, label in legends:
        item_w = 14 + text_width(label.upper(), 1) + 18
        if cursor_x + item_w > width - 16:
            cursor_x = legend_x
            legend_y += 18
        canvas.fill_circle(cursor_x + 5, legend_y + 4, 4, color)
        canvas.text(cursor_x + 14, legend_y, label, TEXT, scale=1)
        cursor_x += item_w

    # Scale bar.
    bar_world = 1.0 if world_w >= 1.0 else 0.5
    bar_px = bar_world * scale
    bar_x, bar_y = 24, 474
    canvas.line(bar_x, bar_y, bar_x + bar_px, bar_y, TEXT, 2)
    canvas.line(bar_x, bar_y - 4, bar_x, bar_y + 4, TEXT, 2)
    canvas.line(bar_x + bar_px, bar_y - 4, bar_x + bar_px, bar_y + 4, TEXT, 2)
    canvas.text(int(bar_x + bar_px + 8), bar_y - 4, f"{bar_world:g} m", MUTED, scale=1)

    return canvas.to_png()


def math_radians(degrees: float) -> float:
    return math.radians(float(degrees))


__all__ = ["Canvas", "hex_rgb", "mix", "render_scene", "text_width"]

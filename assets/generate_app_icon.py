from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parent
ICONSET = ROOT / "AppIcon.iconset"
ICNS = ROOT / "AppIcon.icns"
ICO = ROOT / "AppIcon.ico"


def clamp(value: float, low: int = 0, high: int = 255) -> int:
    return max(low, min(high, int(round(value))))


def mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(clamp(a[i] * (1 - t) + b[i] * t) for i in range(3))


def rounded_alpha(x: float, y: float, cx: float, cy: float, w: float, h: float, r: float) -> float:
    qx = abs(x - cx) - (w / 2 - r)
    qy = abs(y - cy) - (h / 2 - r)
    ox = max(qx, 0)
    oy = max(qy, 0)
    outside = math.hypot(ox, oy)
    inside = min(max(qx, qy), 0)
    distance = outside + inside - r
    return max(0.0, min(1.0, 0.5 - distance))


def rect_alpha(x: float, y: float, left: float, top: float, right: float, bottom: float, radius: float = 0) -> float:
    cx = (left + right) / 2
    cy = (top + bottom) / 2
    return rounded_alpha(x, y, cx, cy, right - left, bottom - top, radius)


def blend(dst: tuple[int, int, int, int], src: tuple[int, int, int], alpha: float) -> tuple[int, int, int, int]:
    alpha = max(0.0, min(1.0, alpha))
    if alpha <= 0:
        return dst
    da = dst[3] / 255
    out_a = alpha + da * (1 - alpha)
    if out_a <= 0:
        return (0, 0, 0, 0)
    out_rgb = []
    for i in range(3):
        out = (src[i] * alpha + dst[i] * da * (1 - alpha)) / out_a
        out_rgb.append(clamp(out))
    return (out_rgb[0], out_rgb[1], out_rgb[2], clamp(out_a * 255))


def stroke_distance_to_polyline(x: float, y: float, points: list[tuple[float, float]]) -> float:
    best = 10**9
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        dx = x2 - x1
        dy = y2 - y1
        length2 = dx * dx + dy * dy
        if length2 == 0:
            distance = math.hypot(x - x1, y - y1)
        else:
            t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / length2))
            px = x1 + t * dx
            py = y1 + t * dy
            distance = math.hypot(x - px, y - py)
        best = min(best, distance)
    return best


def encode_png(path: Path, width: int, height: int, rgba: list[tuple[int, int, int, int]]) -> None:
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        start = y * width
        for r, g, b, a in rgba[start : start + width]:
            raw.extend((r, g, b, a))

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    path.write_bytes(png)


def encode_icns(path: Path) -> None:
    entries = [
        (b"icp4", ICONSET / "icon_16x16.png"),
        (b"icp5", ICONSET / "icon_32x32.png"),
        (b"icp6", ICONSET / "icon_32x32@2x.png"),
        (b"ic07", ICONSET / "icon_128x128.png"),
        (b"ic08", ICONSET / "icon_256x256.png"),
        (b"ic09", ICONSET / "icon_512x512.png"),
        (b"ic10", ICONSET / "icon_512x512@2x.png"),
    ]
    payload = bytearray()
    for kind, png_path in entries:
        data = png_path.read_bytes()
        payload.extend(kind)
        payload.extend(struct.pack(">I", len(data) + 8))
        payload.extend(data)
    path.write_bytes(b"icns" + struct.pack(">I", len(payload) + 8) + payload)


def encode_ico(path: Path) -> None:
    entries = [
        (16, ICONSET / "icon_16x16.png"),
        (32, ICONSET / "icon_32x32.png"),
        (48, ICONSET / "icon_32x32@2x.png"),
        (256, ICONSET / "icon_256x256.png"),
    ]
    header = bytearray()
    image_data = bytearray()
    header.extend(struct.pack("<HHH", 0, 1, len(entries)))
    offset = 6 + len(entries) * 16
    for size, png_path in entries:
        data = png_path.read_bytes()
        width_byte = 0 if size >= 256 else size
        height_byte = 0 if size >= 256 else size
        header.extend(struct.pack("<BBBBHHII", width_byte, height_byte, 0, 0, 1, 32, len(data), offset))
        image_data.extend(data)
        offset += len(data)
    path.write_bytes(bytes(header) + bytes(image_data))


def render_icon(size: int) -> list[tuple[int, int, int, int]]:
    pixels: list[tuple[int, int, int, int]] = []
    s = float(size)
    bg_top = (89, 190, 217)
    bg_bottom = (67, 126, 205)
    accent = (74, 214, 166)
    shadow = (24, 48, 80)

    sheet_left = 0.215 * s
    sheet_top = 0.175 * s
    sheet_right = 0.785 * s
    sheet_bottom = 0.835 * s
    sheet_radius = 0.085 * s

    graph_points = [
        (0.315 * s, 0.625 * s),
        (0.425 * s, 0.545 * s),
        (0.535 * s, 0.575 * s),
        (0.665 * s, 0.425 * s),
    ]

    for py in range(size):
        for px in range(size):
            x = px + 0.5
            y = py + 0.5
            color = (0, 0, 0, 0)

            bg_alpha = rounded_alpha(x, y, s / 2, s / 2, 0.93 * s, 0.93 * s, 0.205 * s)
            if bg_alpha > 0:
                t = y / s
                base = mix(bg_top, bg_bottom, t)
                radial = max(0.0, 1 - math.hypot(x - 0.28 * s, y - 0.2 * s) / (0.68 * s))
                base = mix(base, (152, 226, 221), 0.34 * radial)
                color = blend(color, base, bg_alpha)

            glow_alpha = max(0.0, 1 - math.hypot(x - 0.72 * s, y - 0.82 * s) / (0.48 * s)) * 0.28 * bg_alpha
            color = blend(color, accent, glow_alpha)

            shadow_alpha = rect_alpha(x, y, sheet_left + 0.018 * s, sheet_top + 0.025 * s, sheet_right + 0.018 * s, sheet_bottom + 0.025 * s, sheet_radius)
            color = blend(color, shadow, shadow_alpha * 0.18)

            sheet_alpha = rect_alpha(x, y, sheet_left, sheet_top, sheet_right, sheet_bottom, sheet_radius)
            color = blend(color, (250, 253, 255), sheet_alpha * 0.96)

            header_alpha = rect_alpha(x, y, sheet_left, sheet_top, sheet_right, sheet_top + 0.16 * s, sheet_radius)
            color = blend(color, (228, 239, 249), header_alpha * 0.92)

            inner_left = sheet_left + 0.078 * s
            inner_right = sheet_right - 0.078 * s
            top_line = sheet_top + 0.255 * s
            bottom_line = sheet_bottom - 0.145 * s
            grid_color = (180, 194, 209)
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                gx = inner_left + (inner_right - inner_left) * frac
                line_alpha = max(0.0, 1 - abs(x - gx) / max(1.0, 0.006 * s))
                y_alpha = 1.0 if top_line <= y <= bottom_line else 0.0
                color = blend(color, grid_color, line_alpha * y_alpha * sheet_alpha * 0.38)
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                gy = top_line + (bottom_line - top_line) * frac
                line_alpha = max(0.0, 1 - abs(y - gy) / max(1.0, 0.006 * s))
                x_alpha = 1.0 if inner_left <= x <= inner_right else 0.0
                color = blend(color, grid_color, line_alpha * x_alpha * sheet_alpha * 0.38)

            pill_alpha = rect_alpha(x, y, sheet_left + 0.08 * s, sheet_top + 0.07 * s, sheet_left + 0.31 * s, sheet_top + 0.105 * s, 0.018 * s)
            color = blend(color, (94, 166, 223), pill_alpha * 0.94)
            dot_alpha = rounded_alpha(x, y, sheet_right - 0.11 * s, sheet_top + 0.087 * s, 0.044 * s, 0.044 * s, 0.022 * s)
            color = blend(color, accent, dot_alpha * 0.95)

            distance = stroke_distance_to_polyline(x, y, graph_points)
            stroke = max(0.0, 1 - distance / max(1.2, 0.02 * s))
            color = blend(color, (40, 128, 210), stroke * sheet_alpha)
            for gx, gy in graph_points:
                point_alpha = rounded_alpha(x, y, gx, gy, 0.048 * s, 0.048 * s, 0.024 * s)
                color = blend(color, (64, 204, 159), point_alpha * sheet_alpha)

            pixels.append(color)
    return pixels


def main() -> None:
    ICONSET.mkdir(parents=True, exist_ok=True)
    sizes = [
        ("icon_16x16.png", 16),
        ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32),
        ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128),
        ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256),
        ("icon_256x256@2x.png", 512),
        ("icon_512x512.png", 512),
        ("icon_512x512@2x.png", 1024),
    ]
    for name, size in sizes:
        encode_png(ICONSET / name, size, size, render_icon(size))
    encode_icns(ICNS)
    encode_ico(ICO)
    print(f"iconset: {ICONSET}")
    print(f"icns: {ICNS}")
    print(f"ico: {ICO}")


if __name__ == "__main__":
    main()

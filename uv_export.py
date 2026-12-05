import os
import struct
import zlib
import bpy


def _png_rgba(path, width, height, pixels):
    raw = bytearray()
    for y in range(height - 1, -1, -1):
        raw.append(0)
        raw.extend(pixels[y * width * 4:(y + 1) * width * 4])

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)

    data = b"\x89PNG\r\n\x1a\n"
    data += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    data += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    data += chunk(b"IEND", b"")
    with open(path, "wb") as handle:
        handle.write(data)


def _plot(pixels, width, height, x, y, color):
    if 0 <= x < width and 0 <= y < height:
        index = (y * width + x) * 4
        pixels[index:index + 4] = bytes(color)


def _line(pixels, width, height, x0, y0, x1, y1, color, line_width):
    dx, sx = abs(x1 - x0), 1 if x0 < x1 else -1
    dy, sy = -abs(y1 - y0), 1 if y0 < y1 else -1
    error = dx + dy
    radius = max(0, line_width // 2)
    while True:
        for oy in range(-radius, radius + 1):
            for ox in range(-radius, radius + 1):
                _plot(pixels, width, height, x0 + ox, y0 + oy, color)
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * error
        if e2 >= dy:
            error += dy
            x0 += sx
        if e2 <= dx:
            error += dx
            y0 += sy


def export_uv_png(obj, image, path, settings):
    if obj is None or obj.type != "MESH":
        raise RuntimeError("当前对象不是网格对象。")
    if not obj.data.uv_layers:
        raise RuntimeError("当前对象没有 UV Map。")
    width, height = image.size[:2]
    if width <= 0 or height <= 0:
        raise RuntimeError("当前图像没有有效尺寸。")
    pixels = bytearray(width * height * 4)
    color = tuple(max(0, min(255, int(c * 255))) for c in settings.line_color[:3]) + (max(0, min(255, int(settings.line_opacity * 255))),)
    uv_layer = obj.data.uv_layers.active
    selected = {p.index for p in obj.data.polygons if p.select}
    for poly in obj.data.polygons:
        if settings.export_scope == "SELECTED" and poly.index not in selected:
            continue
        loop_indices = list(poly.loop_indices)
        for i, loop_index in enumerate(loop_indices):
            a = uv_layer.data[loop_index].uv
            b = uv_layer.data[loop_indices[(i + 1) % len(loop_indices)]].uv
            ax, ay = round(a.x * (width - 1)), round(a.y * (height - 1))
            bx, by = round(b.x * (width - 1)), round(b.y * (height - 1))
            _line(pixels, width, height, ax, ay, bx, by, color, settings.line_width)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _png_rgba(path, width, height, pixels)
    return path

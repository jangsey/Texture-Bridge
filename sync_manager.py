import os
import struct
import bpy


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def png_has_alpha(handle, path, allow_transparency_chunk=False):
    header = handle.read(33)
    if len(header) != 33 or header[:8] != PNG_SIGNATURE or header[8:16] != b"\0\0\0\rIHDR":
        raise RuntimeError(f"无法读取 PNG 文件头：{path}")
    if header[25] in (4, 6):
        return True
    if allow_transparency_chunk:
        # Indexed or RGB source PNGs may encode transparency before IDAT.
        while chunk := handle.read(8):
            if len(chunk) != 8:
                break
            size, kind = struct.unpack(">I4s", chunk)
            if kind in (b"IDAT", b"IEND"):
                break
            if kind == b"tRNS" and size:
                return True
            handle.seek(size + 4, os.SEEK_CUR)
    return False


def requires_alpha(image, original_path):
    if original_path and os.path.isfile(original_path):
        with open(original_path, "rb") as handle:
            if handle.read(8) == PNG_SIGNATURE:
                handle.seek(0)
                if png_has_alpha(handle, original_path, allow_transparency_chunk=True):
                    return True
    # Blender exposes RGB byte textures as four API channels too. Depth is
    # needed to distinguish an RGB byte buffer from an RGBA byte buffer.
    return image.depth == 128 if image.is_float else image.depth in (32, 64)


def validate_png(path, expected_size, require_alpha):
    with open(path, "rb") as handle:
        has_alpha = png_has_alpha(handle, path)
    if require_alpha and not has_alpha:
        raise RuntimeError(f"导出的 PNG 缺少 Alpha 通道，已取消同步：{path}")
    probe = bpy.data.images.load(path, check_existing=False)
    try:
        actual_size = tuple(probe.size)
        if min(actual_size) <= 0 or not probe.has_data:
            raise RuntimeError("无法解码导出的贴图。")
        if actual_size != expected_size:
            raise RuntimeError("导出贴图尺寸与当前图像不一致。")
        return probe.depth, probe.channels
    finally:
        bpy.data.images.remove(probe)


def image_state(image):
    return (f"image={image.name!r}, filepath={image.filepath!r}, "
            f"depth={image.depth}, channels={image.channels}, "
            f"alpha_mode={image.alpha_mode}, is_dirty={image.is_dirty}")


def reload_image(image, path, expected_size, expected_format):
    if image.is_dirty:
        raise RuntimeError("当前图像有未保存的绘画内容，请先保存。")
    previous_path = image.filepath
    previous_mode = image.alpha_mode
    previous_colorspace = image.colorspace_settings.name
    before = image_state(image)
    try:
        image.filepath = path
        image.reload()
        if (tuple(image.size) != expected_size or not image.has_data
                or (image.depth, image.channels) != expected_format
                or image.alpha_mode != previous_mode or image.colorspace_settings.name != previous_colorspace
                or image.is_dirty):
            raise RuntimeError(f"贴图重载后的状态异常：{path}")
    except Exception:
        print(f"[PS Texture Bridge] Reload rejected. Before: {before}. After: {image_state(image)}")
        image.filepath = previous_path
        image.reload()
        raise

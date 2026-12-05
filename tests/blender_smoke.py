"""Run in Blender background mode. Only synthetic temporary images are used."""

from pathlib import Path
import sys
import tempfile

import bpy

sys.dont_write_bytecode = True
project = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project.parent))

package = __import__(project.name, fromlist=["uv_export", "sync_manager"])
package.register()
try:
    assert package.bl_info["version"] == (0, 2, 0)
    settings = bpy.context.scene.ps_texture_bridge
    assert settings.editor == "PHOTOSHOP" and not settings.auto_sync
    with tempfile.TemporaryDirectory(prefix="texture-bridge-test-") as temporary:
        png = Path(temporary) / "synthetic.png"
        pixels = bytes((255, 0, 0, 128, 0, 0, 0, 0))
        package.uv_export._png_rgba(str(png), 2, 1, pixels)
        expected = package.sync_manager.validate_png(str(png), (2, 1), True)
        assert expected == (32, 4), expected
        image = bpy.data.images.load(str(png))
        try:
            assert abs(image.pixels[3] - 128 / 255) < 0.01
            assert image.pixels[7] == 0
            assert not image.is_dirty
        finally:
            bpy.data.images.remove(image)
finally:
    package.unregister()

assert not hasattr(bpy.types.Scene, "ps_texture_bridge")
print("PASS: Blender registration, default settings and synthetic Alpha")

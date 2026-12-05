bl_info = {
    "name": "Texture Bridge",
    "author": "Codex",
    "version": (0, 2, 0),
    "blender": (5, 1, 0),
    "location": "Image Editor > Sidebar > PS 联动",
    "description": "导出 UV 参考线并调用 Photoshop 或 Krita 进行外部贴图编辑",
    "category": "Paint",
}

from . import settings, operators, panels


def register():
    settings.register()
    operators.register()
    panels.register()


def unregister():
    panels.unregister()
    operators.unregister()
    settings.unregister()

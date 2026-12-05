import bpy
from . import operators, save_watcher, krita_bridge


class PSBRIDGE_PT_panel(bpy.types.Panel):
    bl_label = "Texture Bridge"
    bl_idname = "PSBRIDGE_PT_panel"
    bl_space_type = "IMAGE_EDITOR"
    bl_region_type = "UI"
    bl_category = "PS 联动"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.ps_texture_bridge
        backend = settings.editor
        editor = "Krita" if backend == "KRITA" else "Photoshop"
        layout.prop(settings, "editor", expand=True)
        layout.operator("ps_texture_bridge.edit_in_photoshop", text=f"在 {editor} 中编辑", icon="EXPORT").backend = backend
        layout.operator("ps_texture_bridge.update_uv", icon="UV")
        layout.operator("ps_texture_bridge.sync_texture", icon="FILE_REFRESH").backend = backend
        if backend == "PHOTOSHOP":
            layout.operator("ps_texture_bridge.open_psd", icon="FILE")
        layout.operator("ps_texture_bridge.open_folder", icon="FILE_FOLDER")
        layout.prop(settings, "auto_sync")
        layout.separator()
        layout.label(text="UV 显示设置")
        layout.prop(settings, "line_color")
        layout.prop(settings, "line_width")
        layout.prop(settings, "line_opacity")
        layout.prop(settings, "fill_opacity")
        layout.prop(settings, "export_scope")
        layout.separator()
        layout.prop(settings, "krita_path" if backend == "KRITA" else "photoshop_path")
        if backend == "KRITA":
            layout.label(text=f"Krita：{krita_bridge.connection()}")
        layout.prop(settings, "output_dir")
        image = operators.current_image(context)
        link = operators.get_link(image, backend)
        if link:
            layout.label(text=operators.project_path(link), icon="FILE")
        elif backend == "PHOTOSHOP" and image and settings.linked_image == image.name and settings.linked_psd_path:
            layout.label(text="旧联动将在同步时校验", icon="INFO")
        if image and (link or operators.get_link(image) or operators.get_link(image, "KRITA")):
            active = "Krita" if operators.effective_backend(image) == "KRITA" else "Photoshop"
            layout.label(text=f"当前生效：{active}")
        waiting = save_watcher.busy() or operators.active_sync is not None
        layout.label(text="正在同步" if waiting else ("监听保存中" if settings.auto_sync else "自动监听已关闭"))
        result = save_watcher.status(image, backend)
        if "time" in result:
            layout.label(text=f"最近成功：{result['time']}")
        if "duration" in result:
            layout.label(text=f"{result['mode']} · {result['method']} · {result['duration']:.2f} 秒")
        if result.get("error"):
            layout.label(text=result["error"], icon="ERROR")


def register():
    bpy.utils.register_class(PSBRIDGE_PT_panel)


def unregister():
    bpy.utils.unregister_class(PSBRIDGE_PT_panel)

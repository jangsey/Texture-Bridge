import bpy
from bpy.props import StringProperty, FloatProperty, IntProperty, BoolProperty, EnumProperty, PointerProperty


class PSBridgeSettings(bpy.types.PropertyGroup):
    editor: EnumProperty(name="编辑软件", items=[("PHOTOSHOP", "Photoshop", ""), ("KRITA", "Krita", "")],
                         default="PHOTOSHOP")
    krita_path: StringProperty(name="Krita 路径", subtype="FILE_PATH", default="")
    photoshop_path: StringProperty(name="Photoshop 路径", subtype="FILE_PATH", default="")
    output_dir: StringProperty(name="联动文件夹", subtype="DIR_PATH", default="",
                               options={"PATH_SUPPORTS_BLEND_RELATIVE"})
    line_color: bpy.props.FloatVectorProperty(name="UV 线条颜色", subtype="COLOR", size=4, min=0, max=1, default=(1, 0.25, 0.05, 1))
    line_width: IntProperty(name="UV 线宽", min=1, max=32, default=2)
    line_opacity: FloatProperty(name="UV 线条不透明度", min=0, max=1, default=1.0)
    fill_opacity: FloatProperty(name="UV 面填充不透明度", min=0, max=1, default=0.0)
    export_scope: EnumProperty(name="导出范围", items=[("ALL", "全部 UV", "导出当前网格全部 UV"), ("SELECTED", "选中 UV", "仅导出编辑模式下选中的 UV")], default="ALL")
    auto_sync: BoolProperty(name="自动同步", default=False)
    linked_image: StringProperty(name="联动图像", default="")
    linked_texture_path: StringProperty(name="实际贴图", default="")
    linked_psd_path: StringProperty(name="PSD 源文件", default="")


def register():
    bpy.utils.register_class(PSBridgeSettings)
    bpy.types.Scene.ps_texture_bridge = PointerProperty(type=PSBridgeSettings)


def unregister():
    del bpy.types.Scene.ps_texture_bridge
    bpy.utils.unregister_class(PSBridgeSettings)

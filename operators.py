import os
import tempfile
import re
import time
import uuid
import bpy
from bpy.app.handlers import persistent
from . import uv_export, photoshop_bridge, sync_manager, krita_bridge, save_watcher


def current_image(context):
    space = context.space_data
    image = getattr(space, "image", None)
    if image:
        return image
    return None


def output_folder(settings):
    if settings.output_dir:
        if settings.output_dir.startswith("//") and not bpy.data.filepath:
            raise RuntimeError("请先保存 Blender 工程，再使用工程相对联动路径。")
        return bpy.path.abspath(settings.output_dir)
    if bpy.data.filepath:
        return bpy.path.abspath("//ps_texture_bridge")
    raise RuntimeError("请先保存 Blender 工程，或指定持久的联动文件夹。")


def source_path(image):
    return bpy.path.abspath(image.filepath, library=image.library) if image.filepath else ""


def check_distinct_paths(*paths):
    existing = []
    keys = set()
    for path in filter(None, paths):
        key = os.path.normcase(os.path.realpath(path))
        if key in keys or (os.path.exists(path) and any(
            os.path.samefile(path, other) for other in existing
        )):
            raise RuntimeError(f"联动路径与现有输入或输出重叠：{path}")
        keys.add(key)
        if os.path.exists(path):
            existing.append(path)


LINK_KEY = "ps_texture_bridge_link"
KRA_LINK_KEY = "texture_bridge_krita"
ACTIVE_BACKEND = "texture_bridge_active"
active_sync = None
active_edit = None


def link_key(backend):
    return KRA_LINK_KEY if backend == "KRITA" else LINK_KEY


def get_link(image, backend="PHOTOSHOP"):
    return image.get(link_key(backend)) if image is not None else None


def project_path(link):
    return link.get("kra") or link.get("psd")


def effective_backend(image):
    return image.get(ACTIVE_BACKEND, "PHOTOSHOP")


def migrate_link(settings, image):
    # Old scenes stored only the last link. Verify its generated script against
    # the current image and both recorded output paths before adopting it.
    if settings.linked_image != image.name or not settings.linked_psd_path:
        raise RuntimeError("当前图像没有 Photoshop 联动。请先点击「在 PS 中编辑贴图」。")
    psd = bpy.path.abspath(settings.linked_psd_path)
    old_export = bpy.path.abspath(settings.linked_texture_path)
    job = os.path.dirname(psd)
    jsx = os.path.join(job, "ps_texture_bridge.jsx")
    if not os.path.isfile(jsx):
        raise RuntimeError("找不到旧联动脚本，无法安全确认 PSD 归属。旧 PSD 未被修改。")
    with open(jsx, encoding="utf-8-sig") as handle:
        script = handle.read()
    source = source_path(image)
    matches = all(photoshop_bridge.file_literal(path) in script for path in (psd, old_export, source))
    if not source or not (matches or (source == old_export and
                                      photoshop_bridge.file_literal(psd) in script and
                                      photoshop_bridge.file_literal(old_export) in script)):
        raise RuntimeError("旧联动与当前图像或 PSD 路径不匹配。旧 PSD 未被修改。")
    modern = bool(re.fullmatch(r"psbridge-[a-z0-9_]+", os.path.basename(job))) and 'findOwnedUv' in script
    folder = output_folder(settings)
    os.makedirs(folder, exist_ok=True)
    new_job = tempfile.mkdtemp(prefix="psbridge-", dir=folder)
    return {
        "psd": psd, "export": os.path.join(new_job, "texture_export.png"),
        "source": source,
        "marker": photoshop_bridge.uv_marker(psd) if modern else "UV 参考线",
        "uv": os.path.join(job, "uv.png") if modern else "",
    }


class PSBRIDGE_OT_edit(bpy.types.Operator):
    bl_idname = "ps_texture_bridge.edit_in_photoshop"
    bl_label = "在 PS 中编辑贴图"
    bl_options = {"REGISTER"}
    backend: bpy.props.EnumProperty(items=[("PHOTOSHOP", "Photoshop", ""), ("KRITA", "Krita", "")],
                                    default="PHOTOSHOP", options={"SKIP_SAVE"})

    def execute(self, context):
        global active_edit
        if active_edit is not None or active_sync is not None or save_watcher.busy():
            self.report({"WARNING"}, "Photoshop 联动正在执行，请稍候。")
            return {"CANCELLED"}
        image = current_image(context)
        obj = context.active_object
        if not image:
            self.report({"ERROR"}, "当前图像编辑器没有图像。")
            return {"CANCELLED"}
        settings = context.scene.ps_texture_bridge
        backend = self.backend
        try:
            link = get_link(image, backend)
            if backend == "KRITA":
                exe = krita_bridge.executable(bpy.path.abspath(settings.krita_path) if settings.krita_path else "")
                if link:
                    kra = project_path(link)
                    if not os.path.isfile(kra):
                        raise RuntimeError(f"找不到已关联的 KRA：{kra}")
                    self.job = krita_bridge.Job(exe, kra, link["marker"], activate=True)
                else:
                    if image.source != "FILE" or image.packed_file or image.library or image.is_dirty:
                        raise RuntimeError("请先保存当前贴图，使用未打包的外部文件。")
                    source = source_path(image)
                    if not os.path.isfile(source):
                        raise RuntimeError("找不到当前贴图的源文件。")
                    base = output_folder(settings)
                    os.makedirs(base, exist_ok=True)
                    directory = tempfile.mkdtemp(prefix="kritabridge-", dir=base)
                    kra = os.path.join(directory, "texture.kra")
                    uv_path = os.path.join(directory, "uv.png")
                    marker = "UV 参考线 [" + os.path.basename(directory) + "]"
                    uv_export.export_uv_png(obj, image, uv_path, settings)
                    self.pending_link = {
                        "kra": kra, "uv": uv_path, "marker": marker, "source": source,
                        "export": os.path.join(directory, "texture_export.png"),
                        "requires_alpha": sync_manager.requires_alpha(image, source),
                    }
                    self.image = image
                    self.job = krita_bridge.Job(exe, kra, marker, source=source, uv=uv_path, size=list(image.size))
            elif link:
                psd_path = link["psd"]
                jsx = None if os.path.isfile(psd_path) else os.path.join(
                    os.path.dirname(psd_path), "ps_texture_bridge.jsx")
                if jsx and not os.path.isfile(jsx):
                    raise RuntimeError(f"联动 PSD 和创建脚本均不存在：{psd_path}")
                self.job = photoshop_bridge.EditJob(psd_path, jsx)
            else:
                if image.source != "FILE" or image.packed_file or image.library:
                    raise RuntimeError("请选择已保存的外部文件贴图。")
                source = source_path(image)
                if not source or not os.path.isfile(source):
                    raise RuntimeError("当前贴图尚未保存到本地。")
                base = output_folder(settings)
                os.makedirs(base, exist_ok=True)
                job = tempfile.mkdtemp(prefix="psbridge-", dir=base)
                uv_path = os.path.join(job, "uv.png")
                psd_path = os.path.join(job, "texture.psd")
                export_path = os.path.join(job, "texture_export.png")
                jsx = os.path.join(job, "ps_texture_bridge.jsx")
                check_distinct_paths(source, uv_path, psd_path, export_path, jsx)
                uv_export.export_uv_png(obj, image, uv_path, settings)
                photoshop_bridge.write_jsx(jsx, source, uv_path, psd_path, export_path)
                image[LINK_KEY] = {
                    "psd": psd_path, "export": export_path, "source": source,
                    "marker": photoshop_bridge.uv_marker(psd_path), "uv": uv_path,
                    "requires_alpha": sync_manager.requires_alpha(image, source),
                }
                self.job = photoshop_bridge.EditJob(psd_path, jsx)
            self.image = image
            active_edit = self
            if bpy.app.background:
                while not self.job.ready():
                    time.sleep(0.1)
                return self.finish(context)
            self.timer = context.window_manager.event_timer_add(0.2, window=context.window)
            context.window_manager.modal_handler_add(self)
        except Exception as exc:
            self.cancel(context)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, "正在准备编辑文档…")
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        try:
            if self.job.ready():
                return self.finish(context)
        except Exception as exc:
            self.cancel(context)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"PASS_THROUGH"}

    def finish(self, context):
        pending = getattr(self, "pending_link", None)
        if pending:
            self.image[KRA_LINK_KEY] = pending
        self.image[ACTIVE_BACKEND] = self.backend
        self.cancel(context)
        self.report({"INFO"}, f"编辑文档：{self.job.psd}")
        return {"FINISHED"}

    def cancel(self, context):
        global active_edit
        if active_edit is not self:
            return
        active_edit = None
        timer = getattr(self, "timer", None)
        if timer is not None:
            context.window_manager.event_timer_remove(timer)
        self.job.close()


class PSBRIDGE_OT_update_uv(bpy.types.Operator):
    bl_idname = "ps_texture_bridge.update_uv"
    bl_label = "更新 UV 参考线"

    def execute(self, context):
        image = current_image(context)
        if not image:
            self.report({"ERROR"}, "当前没有图像。")
            return {"CANCELLED"}
        settings = context.scene.ps_texture_bridge
        try:
            link = get_link(image, settings.editor)
            if not link or not link["uv"]:
                raise RuntimeError("当前贴图没有可更新的 UV 联动。")
            psd_path, uv_path = project_path(link), link["uv"]
            if settings.editor == "KRITA":
                check_distinct_paths(link["source"], psd_path, uv_path, link["export"])
                uv_export.export_uv_png(context.active_object, image, uv_path, settings)
                self.report({"INFO"}, f"已生成更新的 UV PNG。请在 Krita 替换联动 UV 层内容并保留层名：{uv_path}")
                return {"FINISHED"}
            jsx_path = os.path.join(os.path.dirname(psd_path), "ps_texture_bridge.jsx")
            if not os.path.isfile(jsx_path) or not os.path.isfile(uv_path):
                raise RuntimeError("联动脚本或 UV 文件已丢失。")
            check_distinct_paths(link["source"], uv_path, psd_path, link["export"], jsx_path)
            uv_export.export_uv_png(context.active_object, image, uv_path, settings)
            self.report({"INFO"}, "UV 参考线已更新。重新执行联动脚本即可刷新 PSD。")
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class SyncTask:
    def __init__(self, image, settings, backend, automatic=False):
        if not image or image.source != "FILE" or image.packed_file or image.library:
            raise RuntimeError("请选择要同步的外部文件贴图。")
        if image.is_dirty:
            raise RuntimeError("当前图像有未保存的绘制，请先保存。")
        saved = get_link(image, backend)
        if not saved and backend == "KRITA":
            raise RuntimeError("当前贴图未关联 KRA。")
        self.link = dict(saved or migrate_link(settings, image))
        self.saved = dict(saved) if saved else None
        project = project_path(self.link)
        target = self.link["export"]
        if not os.path.isfile(project):
            raise RuntimeError(f"找不到已保存的联动工程：{project}")
        check_distinct_paths(self.link["source"], project, target)
        self.image, self.backend = image, backend
        self.automatic = automatic
        self.path = image.filepath
        self.size = tuple(image.size)
        self.colorspace = image.colorspace_settings.name
        self.require_alpha = bool(self.link.get("requires_alpha")) or sync_manager.requires_alpha(image, self.link["source"])
        self.signature = krita_bridge.version(project)
        self.started = time.monotonic()
        if backend == "KRITA":
            exe = krita_bridge.executable(bpy.path.abspath(settings.krita_path) if settings.krita_path else "")
            self.job = krita_bridge.Job(exe, project, self.link["marker"], output=target)
        else:
            self.job = photoshop_bridge.ExportJob(project, target, self.link["marker"])

    def finish(self):
        image = self.image
        if image.is_dirty:
            raise RuntimeError("导出期间图像产生了未保存的绘画内容，请先保存。")
        if image.filepath != self.path or tuple(image.size) != self.size or image.colorspace_settings.name != self.colorspace:
            raise RuntimeError("导出期间 Blender 图像已更改，请重新同步。")
        if self.automatic and effective_backend(image) != self.backend:
            raise RuntimeError("生效的编辑端已切换。")
        saved = get_link(image, self.backend)
        if (dict(saved) if saved else None) != self.saved:
            raise RuntimeError("导出期间联动关系已切换。")
        if krita_bridge.version(project_path(self.link)) != self.signature:
            raise RuntimeError("导出期间工程再次保存，请同步最后保存版本。")
        target = self.link["export"]
        check_distinct_paths(self.link["source"], project_path(self.link), target)
        expected = sync_manager.validate_png(self.job.png, self.size, self.require_alpha)
        try:
            os.rename(self.job.png, target)
        except FileExistsError:
            target = os.path.join(os.path.dirname(target), f"texture_export-{uuid.uuid4().hex}.png")
            os.rename(self.job.png, target)
        try:
            sync_manager.reload_image(image, target, self.size, expected)
        except Exception:
            if image.filepath != target:
                os.remove(target)
            raise
        self.link["export"] = target
        self.link["requires_alpha"] = self.require_alpha
        image[link_key(self.backend)] = self.link
        image[ACTIVE_BACKEND] = self.backend
        save_watcher.record(self, True)

    def failure(self, exc):
        save_watcher.record(self, False, str(exc))

    def close(self):
        self.job.close()


class PSBRIDGE_OT_sync(bpy.types.Operator):
    bl_idname = "ps_texture_bridge.sync_texture"
    bl_label = "同步贴图"
    backend: bpy.props.EnumProperty(items=[("PHOTOSHOP", "Photoshop", ""), ("KRITA", "Krita", "")],
                                    default="PHOTOSHOP", options={"SKIP_SAVE"})

    def execute(self, context):
        global active_sync
        if active_sync is not None or active_edit is not None or save_watcher.busy():
            self.report({"WARNING"}, "贴图联动正在执行，请稍候。")
            return {"CANCELLED"}
        image = current_image(context)
        try:
            self.task = SyncTask(image, context.scene.ps_texture_bridge, self.backend)
            active_sync = self
            if bpy.app.background:
                while not self.task.job.ready():
                    time.sleep(0.1)
                return self.finish(context)
            self.timer = context.window_manager.event_timer_add(0.2, window=context.window)
            context.window_manager.modal_handler_add(self)
        except Exception as exc:
            self.failed(context, image, exc)
            return {"CANCELLED"}
        self.report({"INFO"}, "正在从已保存的编辑文档导出贴图…")
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type == "ESC":
            self.cancel(context)
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        try:
            if self.task.job.ready():
                return self.finish(context)
        except Exception as exc:
            self.failed(context, self.task.image, exc)
            return {"CANCELLED"}
        return {"PASS_THROUGH"}

    def finish(self, context):
        self.task.finish()
        self.cancel(context)
        self.report({"INFO"}, "已更新贴图。")
        return {"FINISHED"}

    def failed(self, context, image, exc):
        if active_sync is self:
            self.task.failure(exc)
        else:
            save_watcher.note_error(image, self.backend, str(exc))
        self.cancel(context)
        self.report({"ERROR"}, str(exc))

    def cancel(self, context):
        global active_sync
        if active_sync is not self:
            return
        active_sync = None
        timer = getattr(self, "timer", None)
        if timer is not None:
            context.window_manager.event_timer_remove(timer)
        self.task.close()


class PSBRIDGE_OT_open_psd(bpy.types.Operator):
    bl_idname = "ps_texture_bridge.open_psd"
    bl_label = "打开 PSD 源文件"

    def execute(self, context):
        image = current_image(context)
        link = get_link(image)
        settings = context.scene.ps_texture_bridge
        legacy = settings.linked_psd_path if image and settings.linked_image == image.name else ""
        psd = link["psd"] if link else legacy
        if not psd or not os.path.isfile(psd):
            self.report({"ERROR"}, "当前还没有生成 PSD 源文件。请先点击“在 PS 中编辑贴图”。")
            return {"CANCELLED"}
        os.startfile(psd)
        return {"FINISHED"}


class PSBRIDGE_OT_open_folder(bpy.types.Operator):
    bl_idname = "ps_texture_bridge.open_folder"
    bl_label = "打开联动文件夹"

    def execute(self, context):
        settings = context.scene.ps_texture_bridge
        link = get_link(current_image(context), settings.editor)
        folder = os.path.dirname(project_path(link)) if link else bpy.path.abspath(settings.output_dir)
        if not folder or not os.path.isdir(folder):
            self.report({"ERROR"}, "联动文件夹不存在。")
            return {"CANCELLED"}
        os.startfile(folder)
        return {"FINISHED"}


classes = (PSBRIDGE_OT_edit, PSBRIDGE_OT_update_uv, PSBRIDGE_OT_sync, PSBRIDGE_OT_open_psd, PSBRIDGE_OT_open_folder)


@persistent
def cancel_before_load(_):
    save_watcher.reset()
    if active_edit is not None:
        active_edit.cancel(bpy.context)
    if active_sync is not None:
        active_sync.cleanup(bpy.context)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.app.handlers.load_pre.append(cancel_before_load)
    save_watcher.register()


def unregister():
    cancel_before_load(None)
    bpy.app.handlers.load_pre.remove(cancel_before_load)
    save_watcher.unregister()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

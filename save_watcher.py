import os
import time

import bpy


observed = {}
results = {}
auto_task = None


def busy():
    return auto_task is not None


def note_error(image, backend, reason):
    if image is not None:
        item = results.setdefault((image.session_uid, backend), {})
        if item.get("error") != reason:
            item["error"] = reason
            redraw()


def record(task, success, error=""):
    key = task.image.session_uid, task.backend
    item = results.setdefault(key, {})
    item.update(duration=time.monotonic() - task.started,
                mode="自动" if task.automatic else "手动",
                method=getattr(task.job, "method", "") or "Photoshop 导出",
                render_seconds=getattr(task.job, "render_seconds", 0), error=error)
    if success:
        item["time"] = time.strftime("%H:%M:%S")
        observed[key] = (task.signature, task.signature, time.monotonic())
    redraw()


def status(image, backend):
    return results.get((image.session_uid, backend), {}) if image else {}


def redraw():
    manager = bpy.context.window_manager
    if manager:
        for window in manager.windows:
            for area in window.screen.areas:
                if area.type == "IMAGE_EDITOR":
                    area.tag_redraw()


def reset():
    global auto_task
    if auto_task is not None:
        auto_task.close()
        auto_task = None
    observed.clear()
    results.clear()


def tick():
    from . import operators
    from .krita_bridge import version
    global auto_task
    scene = bpy.context.scene
    settings = getattr(scene, "ps_texture_bridge", None)
    if not settings or not settings.auto_sync:
        if auto_task is not None:
            auto_task.close()
            auto_task = None
        observed.clear()
        return 0.75
    if auto_task is not None:
        try:
            if not auto_task.job.ready():
                return 0.2
            auto_task.finish()
        except (ReferenceError, RuntimeError, OSError, ValueError) as exc:
            try:
                auto_task.failure(exc)
            except ReferenceError:
                pass
        auto_task.close()
        auto_task = None
    if operators.active_edit is not None or operators.active_sync is not None:
        return 0.5
    now = time.monotonic()
    live = set()
    for image in bpy.data.images:
        backend = operators.effective_backend(image)
        link = operators.get_link(image, backend)
        if not link:
            continue
        key = image.session_uid, backend
        live.add(key)
        try:
            signature = version(operators.project_path(link))
        except OSError:
            if key in observed:
                note_error(image, backend, "联动工程暂时不可读。")
            continue
        done, pending, since = observed.setdefault(key, (signature, signature, now))
        if signature != pending:
            observed[key] = (done, signature, now)
            continue
        if signature == done or now - since < 0.8:
            continue
        if image.is_dirty:
            note_error(image, backend, "图像有未保存的绘制，保存后恢复监听。")
            continue
        try:
            auto_task = operators.SyncTask(image, settings, backend, automatic=True)
        except (RuntimeError, OSError, ValueError) as exc:
            note_error(image, backend, str(exc))
            observed[key] = (signature, signature, now)
            continue
        observed[key] = (signature, signature, now)
        redraw()
        return 0.2
    for key in observed.keys() - live:
        observed.pop(key, None)
    return 0.5


def register():
    bpy.app.timers.register(tick, first_interval=0.5, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
    reset()


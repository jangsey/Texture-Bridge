import json
import os
from pathlib import Path
import tempfile
import time

from krita import Extension, InfoObject, Krita
from PyQt5.QtCore import QEvent, QTimer
from PyQt5.QtWidgets import QApplication


ROOT = Path(tempfile.gettempdir()) / "texture-bridge-ipc-v1"
PID = os.getpid()


def write_json(path, data):
    temporary = path.with_suffix(".new")
    temporary.write_text(json.dumps(data), encoding="utf-8")
    os.replace(str(temporary), str(path))


def png_configuration():
    settings = InfoObject()
    for key, value in {
        "alpha": True, "compression": 1, "forceSRGB": False,
        "indexed": False, "interlaced": False, "saveSRGBProfile": True,
    }.items():
        settings.setProperty(key, value)
    return settings


def open_editor(app, path):
    window = app.activeWindow()
    if window is None:
        raise RuntimeError("Krita 的工作窗口尚未就绪。")
    wanted = os.path.normcase(os.path.realpath(path))
    for view in window.views():
        document = view.document()
        if document.fileName() and os.path.normcase(os.path.realpath(document.fileName())) == wanted:
            window.showView(view)
            return
    for document in app.documents():
        if document.fileName() and os.path.normcase(os.path.realpath(document.fileName())) == wanted:
            app.setActiveDocument(document)
            return
    document = app.openDocument(path)
    if document is None:
        raise RuntimeError("Krita 无法打开所选 KRA。")
    window.addView(document)


def process(folder, request):
    operation = request["operation"]
    app = Krita.instance()
    if operation == "open":
        target = Path(request["path"])
        if target.suffix.lower() != ".kra" or not target.is_file():
            raise RuntimeError("找不到要打开的 KRA。")
        open_editor(app, str(target))
        return
    if operation == "create":
        source, target = folder / "input.ora", folder / "output.kra"
    elif operation == "render":
        source, target = folder / "input.kra", folder / "output.png"
    elif operation == "convert":
        suffix = request["suffix"]
        if suffix not in (".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".tga", ".exr"):
            raise RuntimeError("此源图片格式暂不支持建立 Krita 联动。")
        source, target = folder / ("input" + suffix), folder / "output.png"
    else:
        raise RuntimeError("无法识别的 Texture Bridge 请求。")
    document = app.openDocument(str(source))
    if document is None:
        raise RuntimeError("Krita 无法读取临时联动文档。")
    try:
        document.setBatchmode(True)
        if operation == "create":
            paint = document.nodeByName("绘制图层")
            if paint:
                document.setActiveNode(paint)
            if not document.saveAs(str(target)):
                raise RuntimeError("Krita 无法保存临时 KRA。")
        else:
            if operation == "render":
                guides = [layer for layer in document.rootNode().childNodes()
                          if layer.name() == request["marker"] and layer.type() == "paintlayer"]
                if len(guides) != 1:
                    raise RuntimeError("找不到唯一的顶层 UV 参考层。")
                guides[0].setVisible(False)
                document.refreshProjection()
                document.waitForDone()
            if not document.exportImage(str(target), png_configuration()):
                raise RuntimeError("Krita 无法导出临时 PNG。")
        document.waitForDone()
    finally:
        document.setModified(False)
        document.close()


class TextureBridge(Extension):
    def __init__(self, parent):
        super().__init__(parent)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.last_heartbeat = 0.0
        self.last_input = 0.0
        self.working = False

    def setup(self):
        ROOT.mkdir(exist_ok=True)
        QApplication.instance().installEventFilter(self)
        self.timer.start(300)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.TabletPress,
                            QEvent.TabletMove, QEvent.TabletRelease, QEvent.KeyPress):
            self.last_input = time.monotonic()
        return False

    def createActions(self, window):
        pass

    def heartbeat(self):
        write_json(ROOT / ("heartbeat-%d.json" % PID),
                   {"protocol": 1, "pid": PID, "time": time.time()})

    def poll(self):
        if self.working:
            return
        try:
            now = time.monotonic()
            if now - self.last_heartbeat > 2:
                self.heartbeat()
                self.last_heartbeat = now
            if Krita.instance().activeWindow() is None:
                return
            for folder in ROOT.glob("job-*"):
                request_path = folder / "request.json"
                if not request_path.is_file():
                    continue
                request = json.loads(request_path.read_text(encoding="utf-8"))
                if request.get("pid") != PID or time.time() - request.get("time", 0) > 90:
                    continue
                if request.get("operation") == "render" and (
                    QApplication.mouseButtons() or now - self.last_input < 0.6
                ):
                    continue
                claimed = folder / "claimed.json"
                try:
                    request_path.rename(claimed)
                except (FileNotFoundError, FileExistsError):
                    continue
                self.working = True
                started = time.monotonic()
                try:
                    process(folder, request)
                    reply = {"seconds": time.monotonic() - started}
                except Exception as exc:
                    reply = {"error": str(exc)}
                finally:
                    self.working = False
                claimed.unlink()
                write_json(folder / "result.json", reply)
                self.heartbeat()
                return
        except (OSError, ValueError):
            self.working = False


Krita.instance().addExtension(TextureBridge(Krita.instance()))


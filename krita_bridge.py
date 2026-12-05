import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile


def executable(configured=""):
    if configured:
        path = Path(configured)
        if path.is_dir():
            path = path / "bin" / "krita.exe" if (path / "bin" / "krita.exe").is_file() else path / "krita.exe"
        if not path.is_file():
            raise RuntimeError(f"找不到指定的 Krita：{path}")
        return str(path)
    import winreg
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for flags in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", 0,
                                    winreg.KEY_READ | flags) as root:
                    for i in range(winreg.QueryInfoKey(root)[0]):
                        with winreg.OpenKey(root, winreg.EnumKey(root, i)) as entry:
                            try:
                                name = winreg.QueryValueEx(entry, "DisplayName")[0]
                                if not name.startswith("Krita"):
                                    continue
                                path = Path(winreg.QueryValueEx(entry, "InstallLocation")[0]) / "bin" / "krita.exe"
                                if path.is_file():
                                    return str(path)
                            except OSError:
                                continue
            except OSError:
                continue
    found = shutil.which("krita.exe")
    if found:
        return found
    for root in (os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if root:
            for name in ("Krita (x64)", "Krita", "Programs/Krita"):
                path = Path(root) / name / "bin" / "krita.exe"
                if path.is_file():
                    return str(path)
    raise RuntimeError("未找到 Krita，请指定安装版或便携版的 krita.exe。")


def version(path):
    stat = os.stat(path)
    return stat.st_size, stat.st_mtime_ns, stat.st_ino


def layer_metadata(archive, marker):
    xml = archive.read("maindoc.xml")
    root = ET.fromstring(xml)
    images = root.findall("{*}IMAGE")
    if len(images) != 1:
        raise RuntimeError("无法识别 KRA 画布。")
    layers = images[0].find("{*}layers")
    matches = [node for node in root.iter() if node.get("name") == marker]
    if len(matches) != 1 or layers is None or matches[0] not in list(layers):
        raise RuntimeError("找不到唯一的顶层 UV 参考层，请保留图层原名。")
    guide = matches[0]
    if guide.get("nodetype") != "paintlayer" or guide.get("visible") not in ("0", "1"):
        raise RuntimeError("无法确认 UV 参考层类型或可见性。")
    return xml, guide


IPC = Path(tempfile.gettempdir()) / "texture-bridge-ipc-v1"
PLUGIN = "texture_bridge_krita"


def process_is_live(pid):
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
    finally:
        kernel.CloseHandle(handle)


def live_endpoint():
    latest = None
    for endpoint in IPC.glob("heartbeat-*.json"):
        try:
            data = json.loads(endpoint.read_text(encoding="utf-8"))
            if (data.get("protocol") == 1 and 0 <= time.time() - data["time"] < 10
                    and process_is_live(data["pid"])):
                if latest is None or data["time"] > latest["time"]:
                    latest = data
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return latest


def connection():
    if live_endpoint():
        return "扩展已连接"
    resources = Path(os.environ.get("APPDATA", "")) / "krita" / "pykrita"
    if not (resources / (PLUGIN + ".desktop")).is_file() or not (resources / PLUGIN / "__init__.py").is_file():
        return "未检测到 Krita 扩展"
    settings = Path(os.environ.get("LOCALAPPDATA", "")) / "kritarc"
    try:
        configured = re.search(r"(?m)^enable_texture_bridge_krita[ \t]*=[ \t]*true[ \t]*\r?$",
                               settings.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        configured = None
    return "扩展已启用，等待 Krita 连接" if configured else "扩展已安装，请在 Krita 启用"


def wait_endpoint(exe=None):
    endpoint = live_endpoint()
    if endpoint or exe is None:
        if endpoint:
            return endpoint
        raise RuntimeError(f"{connection()}。请打开 Krita 并确认扩展已启用。")
    if connection() == "未检测到 Krita 扩展" or connection() == "扩展已安装，请在 Krita 启用":
        raise RuntimeError(f"{connection()}。")
    open_document(exe)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        endpoint = live_endpoint()
        if endpoint:
            return endpoint
        time.sleep(0.2)
    raise RuntimeError("Krita 未在 30 秒内连接，请检查扩展状态并重启 Krita。")


def request(endpoint, folder, operation, **extra):
    payload = dict(extra, operation=operation, pid=endpoint["pid"], time=time.time())
    temporary = folder / "request.new"
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(temporary, folder / "request.json")
    result = folder / "result.json"
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if result.is_file():
            response = json.loads(result.read_text(encoding="utf-8"))
            result.unlink()
            if "error" in response:
                raise RuntimeError(response["error"])
            return response
        time.sleep(0.1)
    raise RuntimeError("Krita 扩展未完成任务，请检查扩展或 Krita 是否被对话框阻塞。")


def make_ora(path, base, uv, width, height, marker):
    image = ET.Element("image", w=str(width), h=str(height), version="0.0.3")
    stack = ET.SubElement(image, "stack")
    for name, source in ((marker, "uv"), ("绘制图层", "paint"), ("原始贴图", "base")):
        ET.SubElement(stack, "layer", name=name, src=f"data/{source}.png", x="0", y="0",
                      opacity="1.0", visibility="visible", attrib={"composite-op": "svg:src-over"})
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "image/openraster")
        archive.writestr("stack.xml", ET.tostring(image, encoding="utf-8"))
        archive.write(base, "data/base.png")
        archive.write(uv, "data/uv.png")
        # A one-pixel transparent paint layer expands naturally when painted.
        import struct
        import zlib
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        transparent = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
        archive.writestr("data/paint.png", transparent + chunk(b"IDAT", zlib.compress(bytes(5))) + chunk(b"IEND", b""))


def export(source, result, marker):
    with zipfile.ZipFile(source) as archive:
        _, node = layer_metadata(archive, marker)
        if node.get("visible") == "0" and "mergedimage.png" in archive.namelist():
            with archive.open("mergedimage.png") as merged, result.open("xb") as handle:
                shutil.copyfileobj(merged, handle)
            return {"method": "KRA 合成图"}
    endpoint = wait_endpoint()
    IPC.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="job-", dir=IPC) as folder:
        task = Path(folder)
        shutil.copyfile(source, task / "input.kra")
        reply = request(endpoint, task, "render", marker=marker)
        shutil.copyfile(task / "output.png", result)
    return {"method": "Krita 扩展重渲染", "render_seconds": reply["seconds"]}


def worker(config_path):
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    work = Path(config_path).parent
    try:
        result = work / config["result"]
        project = Path(config["project"])
        if config["edit"] or config["activate"]:
            endpoint = wait_endpoint(config["exe"])
            IPC.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="job-", dir=IPC) as folder:
                task = Path(folder)
                if config["edit"]:
                    source = Path(config["source"])
                    if source.suffix.lower() != ".png":
                        suffix = source.suffix.lower()
                        shutil.copyfile(source, task / ("input" + suffix))
                        request(endpoint, task, "convert", suffix=suffix)
                        source = task / "output.png"
                    make_ora(task / "input.ora", source, config["uv"], *config["size"], config["marker"])
                    request(endpoint, task, "create")
                    shutil.copyfile(task / "output.kra", result)
                    with zipfile.ZipFile(result) as archive:
                        layer_metadata(archive, config["marker"])
                    # Windows rename does not overwrite a concurrently created KRA.
                    os.rename(result, project)
                request(endpoint, task, "open", path=str(project))
            summary = {"method": "Krita 扩展打开"}
        else:
            summary = export(project, result, config["marker"])
        (work / "status.json").write_text(json.dumps(summary), encoding="utf-8")
    except Exception as exc:
        (work / "status.json").write_text(json.dumps({"error": str(exc)}), encoding="utf-8")
        raise


def open_document(exe):
    subprocess.Popen([exe], cwd=Path(exe).parent, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Job:
    def __init__(self, exe, project, marker, *, source=None, uv=None, size=None, output=None, activate=False):
        self.psd = project   # Existing Blender edit operator uses this as the document path.
        self.edit = source is not None
        self.activate = activate
        self.project = project
        self.exe = exe
        self.signature = None if self.edit or activate else version(project)
        self.started = time.monotonic()
        self.directory = Path(tempfile.mkdtemp(prefix=".krita-", dir=os.path.dirname(output or project)))
        self.png = str(self.directory / "export.png")
        self.status = self.directory / "status.json"
        self.method = ""
        self.render_seconds = 0
        result = "created.kra" if self.edit else "export.png"
        config = self.directory / "job.json"
        python = Path(sys.prefix) / "bin" / "python.exe"
        try:
            config.write_text(json.dumps(dict(exe=exe, project=project, marker=marker, edit=self.edit, activate=activate,
                                              source=source, uv=uv, size=size, result=result)), encoding="utf-8")
            log = self.directory / "worker.log"
            with log.open("wb") as handle:
                self.process = subprocess.Popen([str(python), __file__, str(config)], stdout=handle,
                                                stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        except Exception:
            shutil.rmtree(self.directory, ignore_errors=True)
            raise

    def ready(self):
        status = self.process.poll()
        if status is None:
            if time.monotonic() - self.started > 120:
                raise RuntimeError(f"Krita 批处理超时：{self.project}")
            return False
        if not self.status.is_file():
            raise RuntimeError(f"Krita 任务未返回结果（退出码 {status}）。")
        result = json.loads(self.status.read_text(encoding="utf-8"))
        if status or "error" in result:
            raise RuntimeError(result.get("error", f"Krita 任务失败（退出码 {status}）。"))
        self.method = result["method"]
        self.render_seconds = result.get("render_seconds", 0)
        if not (self.edit or self.activate) and version(self.project) != self.signature:
            raise RuntimeError("导出期间 KRA 已更新，请同步最新保存版本。")
        return True

    def close(self):
        if self.process.poll() is None:
            # The Krita application is a peer, not a subprocess to stop.
            self.process.terminate()
            return
        shutil.rmtree(self.directory, ignore_errors=True)


if __name__ == "__main__":
    worker(sys.argv[1])


import os
import json
import subprocess
import base64
import shutil
import tempfile
import time


def file_literal(path):
    return json.dumps(os.fspath(path).replace("\\", "/"))


def uv_marker(psd_path):
    return f"UV 参考线 [{os.path.basename(os.path.dirname(psd_path))}]"


def write_jsx(path, source_path, uv_path, psd_path, export_path):
    source, uv, psd, export = map(file_literal, (source_path, uv_path, psd_path, export_path))
    marker = json.dumps(uv_marker(psd_path))
    script = f'''#target photoshop
function openOwned(file) {{
    for (var i = 0; i < app.documents.length; i++) {{
        var existing = app.documents[i];
        var existingPath;
        try {{ existingPath = existing.fullName.fsName; }}
        catch (unsaved) {{ continue; }}
        if (existingPath.toLowerCase() === file.fsName.toLowerCase()) {{
            throw new Error("请先关闭已打开的联动输入文档：" + file.fsName);
        }}
    }}
    return app.open(file);
}}

function findOwnedUv(doc, name) {{
    var match = null;
    for (var i = 0; i < doc.layers.length; i++) {{
        var layer = doc.layers[i];
        if (layer.name !== name) continue;
        if (match || layer.typename !== "ArtLayer" || !layer.allLocked) {{
            throw new Error("无法确认现有 UV 图层的归属。");
        }}
        match = layer;
    }}
    return match;
}}

var previousDialogs = app.displayDialogs;
var doc = null, uvDoc = null, exportDoc = null, keepEditor = false;
try {{
    app.displayDialogs = DialogModes.NO;
    var psdFile = new File({psd});
    var exportFile = new File({export});
    var updating = psdFile.exists;
    if (!updating && exportFile.exists) {{
        throw new Error("联动目录已有无法确认归属的导出贴图。");
    }}
    doc = openOwned(updating ? psdFile : new File({source}));
    var marker = {marker};
    var oldUv = updating ? findOwnedUv(doc, marker) : null;
    if (updating && !oldUv) {{
        throw new Error("无法确认已有 PSD 的归属，请使用新的联动目录。");
    }}
    if (!updating) {{
        doc.activeLayer.name = "原始贴图";
        var paint = doc.artLayers.add();
        paint.name = "绘制图层";
    }}
    uvDoc = openOwned(new File({uv}));
    if (uvDoc.width.as("px") !== doc.width.as("px") ||
        uvDoc.height.as("px") !== doc.height.as("px")) {{
        throw new Error("UV 参考图和 Photoshop 文档尺寸不一致。");
    }}
    var uvLayer = uvDoc.activeLayer.duplicate(doc, ElementPlacement.PLACEATBEGINNING);
    app.activeDocument = doc;
    uvLayer.name = marker;
    uvLayer.visible = true;
    uvLayer.allLocked = true;
    if (oldUv) oldUv.remove();

    doc.saveAs(psdFile, new PhotoshopSaveOptions(), false, Extension.LOWERCASE);
    keepEditor = true;
    if (!updating) doc.activeLayer = paint;
    exportDoc = doc.duplicate();
    findOwnedUv(exportDoc, marker).visible = false;
    exportDoc.saveAs(exportFile, new PNGSaveOptions(), true, Extension.LOWERCASE);
}} finally {{
    try {{
        if (exportDoc) exportDoc.close(SaveOptions.DONOTSAVECHANGES);
    }} finally {{
        try {{
            if (uvDoc) uvDoc.close(SaveOptions.DONOTSAVECHANGES);
        }} finally {{
            try {{
                if (keepEditor) app.activeDocument = doc;
                else if (doc) doc.close(SaveOptions.DONOTSAVECHANGES);
            }} finally {{
                app.displayDialogs = previousDialogs;
            }}
        }}
    }}
}}
'''
    with open(path, "x", encoding="utf-8-sig") as handle:
        handle.write(script)




def activate_script(psd):
    return f'''#target photoshop
var target = new File({file_literal(psd)});
if (!target.exists) throw new Error("找不到联动 PSD：" + target.fsName);
var editor = null;
for (var i = 0; i < app.documents.length; i++) {{
    var item = app.documents[i];
    var itemPath;
    try {{ itemPath = item.fullName.fsName; }}
    catch (unsaved) {{ continue; }}
    if (itemPath.toLowerCase() === target.fsName.toLowerCase()) {{
        editor = item;
        break;
    }}
}}
app.activeDocument = editor || app.open(target);
'''


class EditJob:
    def __init__(self, psd, jsx=None):
        self.psd = psd
        self.started = time.monotonic()
        self.directory = tempfile.mkdtemp(prefix=".edit-", dir=os.path.dirname(psd))
        self.log = os.path.join(self.directory, "worker.log")
        wrapper = os.path.join(self.directory, "edit.jsx")
        self.success = os.path.join(self.directory, "result.txt")
        self.error = os.path.join(self.directory, "error.txt")
        body = f"$.evalFile(new File({file_literal(jsx)}));" if jsx else activate_script(psd)
        script = f'''#target photoshop
function bridgeResult(path, message) {{
    var result = new File(path);
    result.encoding = "UTF-8";
    if (!result.open("w")) throw new Error("无法写入联动状态：" + path);
    result.write(message);
    result.close();
}}
try {{
    {body}
    if (app.activeDocument.fullName.fsName.toLowerCase() !==
        new File({file_literal(psd)}).fsName.toLowerCase()) {{
        throw new Error("Photoshop 未激活目标 PSD。");
    }}
    bridgeResult({file_literal(self.success)}, app.activeDocument.fullName.fsName);
}} catch (err) {{
    bridgeResult({file_literal(self.error)}, err.message);
}}
'''
        worker = """
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$app = $null
try {
    for ($attempt = 0; ; $attempt++) {
        try {
            if ($null -eq $app) { $app = New-Object -ComObject Photoshop.Application }
            $null = $app.DoJavaScriptFile($env:PSBRIDGE_SCRIPT)
            break
        } catch {
            if ($_.Exception.HResult -notin -2147417846, -2147418111, -2146959355 -or $attempt -ge 79) { throw }
            Start-Sleep -Milliseconds 500
        }
    }
} catch {
    [IO.File]::WriteAllText($env:PSBRIDGE_ERROR, $_.Exception.Message)
    exit 1
} finally {
    if ($null -ne $app) { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app) }
}
"""
        try:
            with open(wrapper, "x", encoding="utf-8-sig") as handle:
                handle.write(script)
            powershell = os.path.join(os.environ["SystemRoot"], "System32",
                                      "WindowsPowerShell", "v1.0", "powershell.exe")
            command = base64.b64encode(worker.encode("utf-16le")).decode("ascii")
            environment = dict(os.environ, PSBRIDGE_SCRIPT=wrapper, PSBRIDGE_ERROR=self.error)
            with open(self.log, "wb") as log:
                self.process = subprocess.Popen(
                    [powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
                    env=environment, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
        except Exception:
            shutil.rmtree(self.directory, ignore_errors=True)
            raise

    def ready(self):
        status = self.process.poll()
        if status is None:
            if time.monotonic() - self.started > 120:
                raise RuntimeError(f"等待 Photoshop 打开 PSD 超时，请检查启动窗口或对话框：{self.psd}")
            return False
        if os.path.isfile(self.error):
            with open(self.error, encoding="utf-8-sig") as handle:
                raise RuntimeError(f"Photoshop 打开失败：{handle.read().strip()}（{self.psd}）")
        if status or not os.path.isfile(self.success):
            raise RuntimeError(f"Photoshop 未确认目标 PSD 已打开（退出码 {status}）：{self.psd}")
        return True

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            # Photoshop may still be executing the wrapper.
            return
        shutil.rmtree(self.directory, ignore_errors=True)


def file_version(path):
    stat = os.stat(path)
    return stat.st_size, stat.st_mtime_ns, stat.st_ino


def export_script(psd, snapshot, png, marker, error_path):
    return f'''#target photoshop
var source = new File({file_literal(psd)});
var errorFile = new File({file_literal(error_path)});
var previousDialogs = app.displayDialogs;
var doc = null;
try {{
    for (var i = 0; i < app.documents.length; i++) {{
        var existing = app.documents[i];
        var fullPath;
        try {{ fullPath = existing.fullName.fsName; }}
        catch (untitled) {{ continue; }}
        if (fullPath.toLowerCase() === source.fsName.toLowerCase() && !existing.saved) {{
            throw new Error("PSD 有未保存的修改。请在 Photoshop 保存后再同步。");
        }}
    }}
    app.displayDialogs = DialogModes.NO;
    doc = app.open(new File({file_literal(snapshot)}));
    var guide = null, targetMarker = {json.dumps(marker)};
    for (var j = 0; j < doc.layers.length; j++) {{
        var layer = doc.layers[j];
        if (layer.name !== targetMarker) continue;
        if (guide || layer.typename !== "ArtLayer" || !layer.allLocked) {{
            throw new Error("无法确认 PSD 里 UV 参考线的归属。");
        }}
        guide = layer;
    }}
    if (!guide) throw new Error("找不到联动 UV 图层，请将其恢复到 PSD 顶层。");
    guide.visible = false;
    doc.saveAs(new File({file_literal(png)}), new PNGSaveOptions(), true, Extension.LOWERCASE);
}} catch (err) {{
    errorFile.encoding = "UTF-8";
    errorFile.open("w");
    errorFile.write(err.message);
    errorFile.close();
}} finally {{
    try {{ if (doc) doc.close(SaveOptions.DONOTSAVECHANGES); }}
    finally {{ app.displayDialogs = previousDialogs; }}
}}
'''


class ExportJob:
    def __init__(self, psd, target, marker):
        self.psd = psd
        self.version = file_version(psd)
        self.directory = tempfile.mkdtemp(prefix=".sync-", dir=os.path.dirname(target))
        self.png = os.path.join(self.directory, "export.png")
        self.error = os.path.join(self.directory, "photoshop-error.txt")
        self.log = os.path.join(self.directory, "worker.log")
        self.started = time.monotonic()
        snapshot = os.path.join(self.directory, "snapshot.psd")
        script = os.path.join(self.directory, "export.jsx")
        worker = """
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$source = Get-Item -LiteralPath $env:PSBRIDGE_SOURCE
$size = $source.Length
$stamp = $source.LastWriteTimeUtc
[IO.File]::Copy($env:PSBRIDGE_SOURCE, $env:PSBRIDGE_SNAPSHOT)
$source.Refresh()
if ($source.Length -ne $size -or $source.LastWriteTimeUtc -ne $stamp) {
    throw 'PSD changed while creating export snapshot.'
}
$app = New-Object -ComObject Photoshop.Application
try {
    for ($attempt = 0; ; $attempt++) {
        try { $null = $app.DoJavaScriptFile($env:PSBRIDGE_SCRIPT); break }
        catch {
            if ($_.Exception.HResult -notin -2147417846, -2147418111 -or $attempt -ge 14) { throw }
            Start-Sleep -Milliseconds 500
        }
    }
}
finally { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app) }
"""
        try:
            with open(script, "x", encoding="utf-8-sig") as handle:
                handle.write(export_script(psd, snapshot, self.png, marker, self.error))
            environment = dict(os.environ, PSBRIDGE_SOURCE=psd,
                               PSBRIDGE_SNAPSHOT=snapshot, PSBRIDGE_SCRIPT=script)
            powershell = os.path.join(os.environ["SystemRoot"], "System32",
                                      "WindowsPowerShell", "v1.0", "powershell.exe")
            command = base64.b64encode(worker.encode("utf-16le")).decode("ascii")
            with open(self.log, "wb") as log:
                self.process = subprocess.Popen(
                    [powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
                    env=environment, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
        except Exception:
            shutil.rmtree(self.directory, ignore_errors=True)
            raise

    def ready(self):
        status = self.process.poll()
        if status is None:
            if time.monotonic() - self.started > 120:
                raise RuntimeError("Photoshop 导出超时，请检查 Photoshop 是否有对话框挡住脚本。")
            return False
        if os.path.isfile(self.error):
            with open(self.error, encoding="utf-8-sig") as handle:
                raise RuntimeError(f"Photoshop 导出失败：{handle.read().strip()}")
        if status or not os.path.isfile(self.png):
            with open(self.log, encoding="utf-8", errors="replace") as handle:
                detail = handle.read()[-500:].strip()
            raise RuntimeError(f"Photoshop 未生成 PNG（退出码 {status}）。{detail}")
        if file_version(self.psd) != self.version:
            raise RuntimeError("导出期间 PSD 已更新，请再次同步。")
        return True

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            # Photoshop may still own the snapshot after COM is interrupted.
            return
        shutil.rmtree(self.directory, ignore_errors=True)

"""Build only the source files needed by the Blender add-on and Krita extension."""

import hashlib
from pathlib import Path
import zipfile
import ast


ROOT = Path(__file__).resolve().parents[1]
BLENDER = (
    "__init__.py", "operators.py", "panels.py", "settings.py", "uv_export.py",
    "sync_manager.py", "save_watcher.py", "photoshop_bridge.py", "krita_bridge.py",
)
KRITA = ("texture_bridge_krita.desktop", "texture_bridge_krita/__init__.py")


def build_version():
    script = ast.parse((ROOT / "__init__.py").read_text(encoding="utf-8"))
    for node in script.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "bl_info" for target in node.targets
        ):
            return "v" + ".".join(map(str, ast.literal_eval(node.value)["version"]))
    raise RuntimeError("Blender bl_info is missing")


def build_archive(output, source, entries):
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for relative, entry in entries:
            selected = source / relative
            if not selected.is_file() or selected.is_symlink():
                raise RuntimeError(f"Expected a plain source file: {relative}")
            item = zipfile.ZipInfo(entry)
            archive.writestr(item, selected.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() or set(archive.namelist()) != {name for _, name in entries}:
            raise RuntimeError(f"Release archive validation failed: {output.name}")


def main():
    output = ROOT / "dist"
    output.mkdir(exist_ok=True)
    version = build_version()
    archives = (
        (output / f"Texture-Bridge-Blender-{version}.zip", ROOT,
         [(name, f"ps_texture_bridge/{name}") for name in BLENDER]),
        (output / f"Texture-Bridge-Krita-{version}.zip", ROOT / "krita_extension",
         [(name, name) for name in KRITA]),
    )
    checksum_path = output / "SHA256SUMS.txt"
    if any(path.exists() for path, _, _ in archives) or checksum_path.exists():
        raise FileExistsError("dist/ already contains release output")
    lines = []
    for path, source, entries in archives:
        build_archive(path, source, entries)
        lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}")
    checksum_path.write_text("\n".join(lines) + "\n", encoding="ascii")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

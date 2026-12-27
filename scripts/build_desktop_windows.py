"""Assemble an x64 app from the pinned CPython runtime and Windows wheels."""

import hashlib
import subprocess
import zipfile

import bundle_adb
from package_windows import ROOT, SHA256

# A changed lock must not reuse the previous release's binary wheels.
LOCK = ROOT / "requirements.txt"
PKGS = ROOT / ".tools" / ("winpkgs-" + hashlib.sha256(LOCK.read_bytes()).hexdigest()[:16])
MODULES = {
    "Core",
    "Gui",
    "Widgets",
    "Svg",
    "Network",
    "Multimedia",
    "MultimediaWidgets",
    "OpenGL",
    "OpenGLWidgets",
    "Test",
}


def included(rel):
    if "__pycache__" in rel.parts or rel.suffix in (".pyc", ".lib", ".h", ".pyi"):
        return False
    if rel.parts[0] != "PySide6":
        return rel.parts[0] != "bin"
    name = rel.name
    if name == "opengl32sw.dll":  # Optional Mesa fallback, not a dependency of the Widgets UI.
        return False
    if rel.parts[1] == "plugins":
        return (
            rel.parts[2] in {"platforms", "styles", "imageformats", "iconengines", "multimedia", "tls"}
            and name != "qpdf.dll"
        )
    if name.startswith("Qt6") and name.endswith(".dll"):
        return name[3:-4] in MODULES
    if name.startswith("Qt") and name.endswith(".pyd"):
        return name[2:-4] in MODULES
    return len(rel.parts) == 2 and (name.endswith(".py") or name.endswith(".dll") and "qml" not in name)


def main():
    python = ROOT / ".tools/pywin.zip"
    if not python.exists():
        import urllib.request

        from package_windows import URL

        python.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(URL, python)
    if hashlib.sha256(python.read_bytes()).hexdigest() != SHA256:
        raise ValueError("CPython checksum mismatch")
    if not (PKGS / ".ready").is_file():
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--target",
                str(PKGS),
                "--python-version",
                "3.14",
                "--python-platform",
                "x86_64-pc-windows-msvc",
                "--only-binary",
                ":all:",
                "-r",
                str(LOCK),
            ],
            check=True,
        )
        (PKGS / ".ready").touch()
    target = ROOT / "dist/MaterialsOrganize-Windows-x64.zip"
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as package:
        with zipfile.ZipFile(python) as runtime:
            for name in runtime.namelist():
                data = runtime.read(name)
                if name.endswith("._pth"):
                    data += b"\r\n..\r\n..\\scripts\r\n"
                package.writestr("runtime/" + name, data)
        for path in sorted(PKGS.rglob("*")):
            rel = path.relative_to(PKGS)
            if path.is_file() and rel.name != ".ready" and included(rel):
                package.write(path, "runtime/" + rel.as_posix())
        files = [
            "README.md",
            "docs/THIRD_PARTY_NOTICES.md",
            "docs/sources.json",
            "docs/workbench.png",
            "docs/reclassify.png",
            "docs/v0.4.0-validation.md",
            "docs/sources.png",
            "docs/local-workbench.png",
            "docs/preferences.png",
            "docs/update.png",
            "docs/about.png",
            "docs/layout-filmstrip.png",
            "docs/layout-custom.png",
            "requirements.txt",
            "main.py",
            "scripts/__init__.py",
            "scripts/windows_start.py",
            "scripts/bridge.py",
            "scripts/device_probe.py",
            "scripts/check_device.py",
        ]
        bundle_adb.windows(package)
        # The v0.3.0 updater only replaces known top-level paths.
        package.write(ROOT / "LICENSE", "docs/LICENSE")
        for name in files:
            package.write(ROOT / name, name)
        for name in ["check_windows.cmd", "launch_windows.cmd"]:
            package.writestr(name, (ROOT / name).read_text().replace("\n", "\r\n"))
        for folder in ["assets", "studio", "docs/licenses"]:
            for path in sorted((ROOT / folder).rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    package.write(path, path.relative_to(ROOT))
        package.writestr("program-files.txt", "\n".join(sorted(package.namelist())) + "\n")
    with zipfile.ZipFile(target) as archive:
        if archive.testzip():
            raise ValueError("Broken Windows package")
    print(target)


if __name__ == "__main__":
    main()

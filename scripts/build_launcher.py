"""Cross-build the offline Windows GUI launcher with Zig, without running it on the build host."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
from PySide6.QtWidgets import QApplication

from studio.updates import VERSION, WIN
from studio.widgets import LOGO, svg

ROOT = Path(__file__).resolve().parents[1]
EXE = "MaterialsOrganize-Windows-x64.exe"


def verify(dist):
    import pefile

    with pefile.PE(str(dist / EXE), fast_load=True) as pe:
        pe.parse_data_directories(directories=[1, 2])
        if pe.FILE_HEADER.Machine != 0x8664 or pe.OPTIONAL_HEADER.Subsystem != 2:
            raise ValueError("预期 Windows x64 图形启动器")
        imports = {e.dll.lower() for e in pe.DIRECTORY_ENTRY_IMPORT}
        if imports != {b"kernel32.dll", b"shell32.dll", b"user32.dll"}:
            raise ValueError(f"请检查启动器系统依赖 {imports}")
        resources = {e.id: e.directory for e in pe.DIRECTORY_ENTRY_RESOURCE.entries}
        if not {3, 10, 14, 16} <= resources.keys():
            raise ValueError("启动器资源缺失")
        payload = next(e for e in resources[10].entries if e.id == 101)
        entry = payload.directory.entries[0].data.struct
        if pe.get_data(entry.OffsetToData, entry.Size) != (dist / WIN).read_bytes():
            raise ValueError("启动器内嵌应用与 Windows 更新包不一致")
        info = pe.VS_FIXEDFILEINFO[0]
        version = (info.FileVersionMS >> 16, info.FileVersionMS & 65535, info.FileVersionLS >> 16)
        if ".".join(map(str, version)) != VERSION:
            raise ValueError("Windows 启动器版本不匹配")


def compile_resources(zig, work):
    # Zig 0.14 on macOS needs an explicit libc link for the host resource compiler.
    lib = Path(json.loads(subprocess.check_output([zig, "env"]))["lib_dir"]).resolve()
    if os.environ.get("RESINATOR"):
        rc = Path(os.environ["RESINATOR"]).resolve()
    else:
        compiler = lib / "compiler"
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
        rc = work / "rc"
        subprocess.run(
            [
                zig,
                "build-exe",
                "-lc",
                "-target",
                "aarch64-macos.14.0",
                "-L" + sdk + "/usr/lib",
                "-O",
                "ReleaseFast",
                "--dep",
                "aro",
                "-Mroot=" + str(compiler / "resinator/main.zig"),
                "-Maro=" + str(compiler / "aro/aro.zig"),
                "-femit-bin=" + str(rc),
            ],
            check=True,
        )
    subprocess.run([rc, lib, "/foapp.res", "app.rc"], cwd=work, check=True)


def main():
    app = QApplication.instance() or QApplication([])
    payload = ROOT / "dist" / WIN
    zig = os.environ.get("ZIG", "zig")
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        icon = work / "app.png"
        if not svg(LOGO, 256, 256, "0 0 40 40").save(str(icon)):
            raise RuntimeError("图标生成失败")
        with Image.open(icon) as im:
            im.save(work / "app.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
        (work / "app.zip").symlink_to(payload)
        ver = VERSION.replace(".", ",") + ",0"
        (work / "app.rc").write_text(
            f'''1 ICON "app.ico"
101 RCDATA "app.zip"
1 VERSIONINFO
FILEVERSION {ver}
PRODUCTVERSION {ver}
FILEOS 0x40004
FILETYPE 1
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "040904B0"
    BEGIN
      VALUE "CompanyName", "JellyDang"
      VALUE "FileDescription", "Materials Organize"
      VALUE "FileVersion", "{VERSION}"
      VALUE "ProductVersion", "{VERSION}"
      VALUE "ProductName", "Materials Organize"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x409, 1200
  END
END
''',
            encoding="ascii",
        )
        compile_resources(zig, work)
        cc = [zig, "cc", "-target", "x86_64-windows-gnu"]
        subprocess.run(
            [
                *cc,
                "-Os",
                "-c",
                "-fno-stack-protector",
                '-DAPP_VERSION=L"' + VERSION + '"',
                str(ROOT / "scripts/windows_launcher.c"),
                "-o",
                "launcher.o",
            ],
            cwd=work,
            check=True,
        )
        subprocess.run(
            [
                *cc,
                "-s",
                "-nostdlib",
                "-Wl,--subsystem,windows",
                "launcher.o",
                "app.res",
                "-lkernel32",
                "-luser32",
                "-lshell32",
                "-o",
                str(ROOT / "dist" / EXE),
            ],
            cwd=work,
            check=True,
        )
    verify(ROOT / "dist")
    app.quit()
    print(ROOT / "dist" / EXE)


if __name__ == "__main__":
    main()

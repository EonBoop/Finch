# PyInstaller spec: one-file `finch` / `finch.exe`. Build with scripts/build_exe.py.
import os
from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
PKG = os.path.join(ROOT, "finch")

datas = [
    (os.path.join(PKG, "skills", "*.md"), "finch/skills"),
    (os.path.join(PKG, "builtin_souls", "*.md"), "finch/builtin_souls"),
    (os.path.join(PKG, "builtin_profiles", "*.json"), "finch/builtin_profiles"),
    # copied to a temp file and run by the project's own interpreter, so it ships as source
    (os.path.join(PKG, "debug_driver.py"), "finch"),
]

hidden = collect_submodules("finch") + collect_submodules("prompt_toolkit", filter=lambda n: not n.startswith("prompt_toolkit.contrib.ssh")) + collect_submodules("rich")
try:
    import pypdf  # optional: pdf text for read_file
    hidden += collect_submodules("pypdf")
except ImportError:
    pass

a = Analysis(
    [os.path.join(SPECPATH, "finch_entry.py")],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "pytest", "pexpect", "pyte"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="finch",
    console=True,
    upx=False,
    strip=False,
)

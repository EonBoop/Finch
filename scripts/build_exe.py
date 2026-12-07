"""Build a standalone Finch executable for the current OS with PyInstaller.

    python scripts/build_exe.py            # -> dist/finch (Linux/macOS) or dist\\finch.exe (Windows)

PyInstaller does not cross-compile: run this on each OS you want a binary for.
"""
import os
import platform
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        sys.exit("PyInstaller is missing: pip install -e '.[build]'")
    work = os.path.join(ROOT, "build", "pyinstaller")
    shutil.rmtree(work, ignore_errors=True)
    subprocess.check_call([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                           "--distpath", os.path.join(ROOT, "dist"), "--workpath", work,
                           os.path.join(ROOT, "packaging", "finch.spec")])
    exe = os.path.join(ROOT, "dist", "finch.exe" if platform.system() == "Windows" else "finch")
    out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=120)
    if out.returncode:
        sys.exit(f"built {exe} but `--version` failed:\n{out.stdout}{out.stderr}")
    print(f"\nbuilt {exe} ({os.path.getsize(exe) // 2**20} MB): {out.stdout.strip()}")


if __name__ == "__main__":
    main()

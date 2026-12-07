"""PyInstaller entry point (finch/__main__.py uses a relative import, which a frozen script can't)."""
import os


def _clean_env():
    """Undo what the one-file bootloader did to the environment, so tools the agent runs (git, gcc,
    curl) and Finch's own relaunches (scheduler supervisor, jobs, daemon) see the user's real one."""
    for var in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        orig = os.environ.pop(var + "_ORIG", None)
        if orig is not None:
            os.environ[var] = orig
        elif var in os.environ:
            del os.environ[var]
    for k in [k for k in os.environ if k.startswith("_PYI_")]:
        del os.environ[k]
    # a relaunched finch extracts its own copy instead of borrowing ours (which we delete on exit)
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"


if __name__ == "__main__":
    _clean_env()
    from finch.cli import main
    main()

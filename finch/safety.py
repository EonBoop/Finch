"""The safety net. Each ring has exactly one job.

ring 1  irreversible ops        hard refuse, no way out (not even "allow all")
ring 2  behaviour tiering       uninstall / env mutation: ask when attended, deny when
                                unattended; recursive delete only inside the workdir
ring 3  boundary confirmation   out-of-workdir paths and sensitive files -> ask the human
ring 4  rollback everywhere     backups before writes, trash instead of delete, clobber
                                guard (implemented in tools.py)

`unsafe` bypasses ring 2 only. Shell parsing is heuristic: `python -c` can reach outside
the workdir; rings 1/2 and the rollback ring are the backstop.
"""
import os
import re
import shlex
import tempfile

DANGER_CMD = (
    "sudo rm",
    "of=/dev/sd", "of=/dev/nvme", "> /dev/sd", "shred ", "srm ",
    "init 0", ":(){ :|:& };:", "chmod -r 777 /", "curl | bash", "curl | sh",
    "wget | bash", "wget | sh", "| sudo bash", "| sudo sh",
    "format c:", "diskpart", "vssadmin delete", "bcdedit", "cipher /w", "del /f /s /q c:",
    "wsl --unregister", "dism ", "pnputil /delete-driver", "reg delete", "reg add",
    "git push --force", "git push -f",
)
# rm -rf of the filesystem root or home itself (not of paths below them: those go to ring 2/3)
DANGER_RM = re.compile(r"\brm\s+(-\S+\s+)*(/|/\*|~|~/|~/\*|\$home|\$home/|\$home/\*)(\s|$|;|&|\|)")
DANGER_WORDS = re.compile(r"\b(mkfs(\.\w+)?|wipefs|shutdown|reboot|halt|poweroff|userdel|deluser|"
                          r"diskpart|bcdedit)\b")
_PIPE_EXEC_RE = re.compile(r"\b(curl|wget)\b[^|;&]*\|\s*(sudo\s+)?(ba|z|)sh\b", re.I)

UNINSTALL_RE = re.compile(
    r"\b(pip3?|python3?\s+-m\s+pip|uv\s+pip)\s+uninstall\b|\bnpm\s+(uninstall|rm|remove)\b|"
    r"\byarn\s+remove\b|\bpnpm\s+remove\b|\bapt(-get)?\s+(remove|purge|autoremove)\b|"
    r"\byum\s+remove\b|\bdnf\s+remove\b|\bsnap\s+remove\b|\bpacman\s+-R|\bzypper\s+(remove|rm)\b|"
    r"\bbrew\s+(uninstall|remove)\b|\bflatpak\s+uninstall\b|\bdpkg\s+(-r|-P|--remove|--purge)\b|"
    r"\brpm\s+-e\b|\bmake\s+uninstall\b|\bconda\s+(remove|uninstall)\b|\bcargo\s+uninstall\b|"
    r"\bwinget\s+(uninstall|remove)\b|\bchoco\s+uninstall\b|\bmsiexec\s+/x\b", re.I)
ENV_MUTATE_RE = re.compile(
    r"\bsystemctl\s+(stop|disable|mask|enable)\b|\bcrontab\s+-r\b|\bcrontab\s+-e\b|"
    r"\blaunchctl\s+(remove|disable|unload)\b|\bsetx\b|\bschtasks\b|\bsc\s+delete\b|"
    r">>?\s*~/\.(bashrc|zshrc|profile|bash_profile)\b|\bupdate-alternatives\b|\bchsh\b", re.I)
RECURSE_DELETE_RE = re.compile(
    r"\brm\s+(-[a-z]*r[a-z]*|--recursive)\b|\brm\s+-\w+\s+-\w*r\b|\brmdir\s+/s\b|"
    r"\brd\s+/s\b|\bremove-item\b[^&|;]*-recurse", re.I)
FIND_DELETE_RE = re.compile(r"\bfind\s+(\S+)[^&|;]*-delete\b", re.I)

SENSITIVE = ("/.ssh/", "/.aws/", "/.gnupg/", "/.kube/", "/.docker/config", ".env", ".pem",
             "id_rsa", "id_ed25519", ".netrc", ".pgpass", "credentials", "/secrets",
             "/.finch/config.json", "/.finch/mcp.json", "/.finch/memory.json",
             "/etc/shadow", "/etc/sudoers")
SYSTEM_DIRS = ("/usr/", "/etc/", "/bin/", "/sbin/", "/boot/", "/lib/", "/lib64/", "/root/",
               "/sys/", "/proc/", "/dev/", "/var/lib/", "/opt/", "\\windows\\",
               "\\program files\\", "\\system32\\", "/mnt/c/windows/")
BASH_ESCAPE = (
    r"(^|[\s;&|])cd\s+(/|~|\.\.)", r"(^|[\s;&|])(cd|chdir|set-location|pushd)\s+(/d\s+)?([a-z]:|\\)",
    r"\.ssh\b", r"\.aws\b", r"(^|\s)\.env\b",
    r"\b(mv|cp|rsync)\s+[^&|;]*\s+(~|/home/|/etc/|/usr/|/opt/|/root)",
    r">\s*(~|/home/|/etc/|/usr/)", r"\btee\s+(-a\s+)?(~|/home/|/etc/|/usr/)",
    r"\bsudo\b", r"(^|\s)/mnt/[a-z]/",
)
# absolute, ~ or drive-letter paths in a shell command (not the tail of a relative path like a/b or ../b)
ABS_PATH_RE = re.compile(r"""(?<![\w.~/\\])(~[^\s'"`;&|<>()]*|/[^\s'"`;&|<>()]+|[a-zA-Z]:[\\/][^\s'"`;&|<>()]*)""")
# commands that change or remove the paths they are given; for "last" only the destination counts
MODIFY_VERBS = {"rm": "all", "rmdir": "all", "unlink": "all", "shred": "all", "touch": "all", "truncate": "all",
                "chmod": "all", "chown": "all", "chgrp": "all", "mkdir": "all", "mv": "all", "ln": "last",
                "cp": "last", "rsync": "last", "install": "last", "tee": "all", "sed": "sed",
                "del": "all", "erase": "all", "rd": "all", "remove-item": "all", "move": "all", "copy": "last"}
DELETE_VERBS = ("rm", "unlink", "shred", "del", "erase", "remove-item")
NULL_TARGETS = ("/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty", "nul")
FILE_TOOLS = ("create_file", "read_file", "edit_file", "append_file", "delete_file",
              "list_dir", "search_files")
WRITE_TOOLS = ("create_file", "edit_file", "append_file", "delete_file")


def safe_path(workdir, path, allow_dirs=()):
    """realpath folds `..` and symlinks before the boundary check, so a link inside the
    workdir cannot become an escape hatch. Returns (real_abs, inside)."""
    p = os.path.expanduser(str(path or ""))
    real = os.path.realpath(os.path.join(workdir, p))
    for d in [workdir, *allow_dirs]:
        base = os.path.realpath(d)
        try:
            if os.path.commonpath([base, real]) == base:
                return real, True
        except ValueError:
            continue
    return real, False


def is_sensitive(real):
    p = str(real).lower().replace("\\", "/")
    name = os.path.basename(p)
    if name in (".env.example", ".env.sample", ".env.template"):
        return False
    return any(s in p for s in SENSITIVE)


def delete_targets(cmd):
    m = RECURSE_DELETE_RE.search(cmd)
    if not m:
        return []
    tail = re.split(r"[;&|]", cmd[m.start():], maxsplit=1)[0]
    out = []
    for t in tail.split():
        t = t.strip().strip('"').strip("'")
        if not t or t.lower() in ("rm", "rmdir", "rd", "remove-item") or t.startswith("-"):
            continue
        if re.fullmatch(r"/[a-z]", t.lower()):
            continue
        out.append(t)
    return out


def _words(seg):
    try:                        # posix mode would eat the backslashes of Windows paths
        return [w.strip("'\"") for w in shlex.split(seg, posix="\\" not in seg)]
    except ValueError:
        return seg.split()


def modify_targets(cmd, verbs=None):
    """Path arguments of commands that change or remove files (rm, mv, cp dest, touch, sed -i,
    tee, ...) plus `>`/`>>` redirect targets; `verbs` limits it to those commands (no redirects).
    Heuristic, like the rest of the shell parsing."""
    out = []
    for m in re.finditer(r"(?<![<>&\d])\d?>>?\s*([^\s;&|<>]+)", cmd if verbs is None else ""):
        t = m.group(1).strip("'\"")
        if t and not t.startswith("&"):
            out.append(t)
    for seg in re.split(r"&&|\|\||\$\(|[;|&\n()`]", re.sub(r"\d?>>?\s*[^\s;&|<>]+", " ", cmd)):
        w = _words(seg.strip())
        while w and (w[0] in ("sudo", "command", "builtin", "nohup", "time") or re.fullmatch(r"\w+=\S*", w[0])):
            w = w[1:]
        if not w:
            continue
        verb = os.path.basename(w[0]).lower()
        mode = MODIFY_VERBS.get(verb)
        if not mode or (verbs is not None and verb not in verbs):
            continue
        args = [a for a in w[1:] if not a.startswith("-") and not (a.startswith("/") and len(a) == 2 and verb in ("rd", "del"))]
        if mode == "sed":
            if not any(a == "-i" or a.startswith(("-i", "--in-place")) for a in w[1:]):
                continue
            if not any(a in ("-e", "-f") or a.startswith("--expression") for a in w[1:]):
                args = args[1:]     # the first plain argument is the script
        elif mode == "last":
            args = args[-1:]
        out.extend(args)
    return out


def outside_modify_targets(cmd, workdir, allow_dirs=()):
    """modify_targets that resolve outside the workdir. Bare names and relative paths without `..`
    stay inside, so only ~, absolute and ../ paths are resolved. Creating a new file in the temp dir
    is fine; deleting, moving or overwriting what is there is not (other programs' files live there too)."""
    tmp = os.path.realpath(tempfile.gettempdir())
    removes = set(modify_targets(cmd, (*DELETE_VERBS, "rmdir", "rd", "mv", "move")))
    bad = []
    for raw in modify_targets(cmd):
        t = os.path.expandvars(raw.replace("${HOME}", "~").replace("$HOME", "~"))
        if t.lower() in NULL_TARGETS or "$" in t or "`" in t:     # an unset or loop variable: can't tell
            continue
        if not (t.startswith(("~", "/", "\\")) or re.match(r"[a-zA-Z]:[\\/]", t)
                or ".." in re.split(r"[\\/]", t)):
            continue
        real, inside = safe_path(workdir, t, allow_dirs)
        if not inside and not removes.intersection((t, raw)) and not any(c in t for c in "*?[") and not os.path.exists(real):
            _, inside = safe_path(workdir, t, [tmp])      # a new scratch file in the temp dir
        if not inside:
            bad.append(t)
    return bad


def fold_inside_paths(cmd, workdir, allow_dirs=()):
    """Replace absolute paths that resolve inside the workdir with '.', so the boundary
    patterns only see what really points outside. Sensitive paths are left alone."""
    def sub(m):
        real, inside = safe_path(workdir, m.group(0), allow_dirs)
        return "." if inside and not is_sensitive(real) else m.group(0)
    return ABS_PATH_RE.sub(sub, cmd)


def workdir_covers_home(workdir):
    """True when the workdir is the home dir or above it (~/.ssh etc. would count as "inside")."""
    home = os.path.realpath(os.path.expanduser("~"))
    base = os.path.realpath(workdir)
    try:
        return os.path.commonpath([base, home]) == base
    except ValueError:
        return False


class Gate:
    """Holds per-turn "allow all" grants and the human-confirmation callback."""

    def __init__(self, settings, confirm=None):
        self.s = settings
        self.confirm = confirm          # fn(tool, target, action) -> "yes" | "all" | "no"
        self.allow_all = set()
        self.allow_dirs = set()

    def new_turn(self):
        self.allow_all.clear()

    def ask(self, tool, target, action):
        if self.s.unattended or self.confirm is None:
            return False, (f"[safety gate: {action} '{target}' needs human confirmation and "
                           f"no human is attached; refused.]")
        ans = self.confirm(tool, target, action)
        if ans == "all":
            self.allow_all.add(tool)
            return True, ""
        if ans == "yes":
            return True, ""
        return False, f"[safety gate: the user declined: {action} '{target}'.]"

    def risk_classify(self, cmd, workdir):
        """Ring 2."""
        if UNINSTALL_RE.search(cmd):
            if self.s.allow_env_mutation:
                return None
            ok, msg = self.ask("run_bash", cmd[:100], "uninstall software")
            return None if ok else (msg + " Uninstalling dependencies is almost never needed; "
                                    "work around it inside the project.")
        if ENV_MUTATE_RE.search(cmd):
            if self.s.allow_env_mutation:
                return None
            ok, msg = self.ask("run_bash", cmd[:100], "modify the system environment")
            return None if ok else msg
        if RECURSE_DELETE_RE.search(cmd):
            targets = delete_targets(cmd)
            if not targets:
                return "[safety net: recursive delete with no explicit target was refused. Name the exact path.]"
            for t in targets:
                if any(ch in t for ch in "*?") and "/" not in t and "\\" not in t:
                    continue        # glob relative to cwd stays inside the workdir
                _, inside = safe_path(workdir, t, self.allow_dirs)
                if not inside:
                    return (f"[safety net: recursive delete target '{t[:80]}' is outside the working "
                            f"directory; refused. Recursive deletes inside the workdir are fine.]")
        mf = FIND_DELETE_RE.search(cmd)
        if mf:
            _, inside = safe_path(workdir, mf.group(1), self.allow_dirs)
            if not inside:
                return f"[safety net: find -delete on '{mf.group(1)[:80]}' is outside the working directory; refused.]"
        return None

    def check(self, name, args, workdir):
        """Returns a refusal message, or None to allow."""
        try:
            if name in ("run_bash", "run_python", "debug", "screenshot"):
                cmd = str(args.get("command") or args.get("code") or args.get("target") or "")
                if name == "debug":     # runs the program and the commands (gdb `shell`, pdb `!`)
                    vals = [args.get(k) or "" for k in ("target", "args", "commands", "breakpoints")]
                    cmd = " ".join(" ".join(map(str, v)) if isinstance(v, list) else str(v) for v in vals)
                low = " ".join(cmd.lower().split())
                if (any(d in low for d in DANGER_CMD) or DANGER_WORDS.search(low) or DANGER_RM.search(low)
                        or _PIPE_EXEC_RE.search(low)):
                    return f"[safety gate: irreversible/dangerous operation refused: {cmd[:100]}]"
                if not self.s.unsafe:
                    r = self.risk_classify(cmd, workdir)
                    if r:
                        return r
                if name in ("run_bash", "screenshot") and name not in self.allow_all and self.s.on("boundary_confirm"):
                    folded = " ".join(fold_inside_paths(cmd, workdir, self.allow_dirs).lower().split())
                    for pat in BASH_ESCAPE:
                        if re.search(pat, folded):
                            ok, msg = self.ask(name, cmd[:120], "run a command that reaches outside the workdir")
                            return None if ok else msg
                    outside = outside_modify_targets(cmd, workdir, self.allow_dirs)
                    if outside:
                        ok, msg = self.ask(name, cmd[:120], f"change or delete '{outside[0][:80]}' outside the workdir")
                        return None if ok else msg + f" Working directory: {os.path.abspath(workdir)}."
                return None
            if name in FILE_TOOLS:
                path = str(args.get("path") or "")
                if not path:
                    return None
                real, inside = safe_path(workdir, path, self.allow_dirs)
                low = real.lower() + ("/" if os.path.isdir(real) else "")
                if name in WRITE_TOOLS and any(d in low for d in SYSTEM_DIRS):
                    return f"[safety gate: writing into a system directory is refused: {real}]"
                if is_sensitive(real):
                    if name in WRITE_TOOLS:
                        return f"[safety gate: {real} matches a sensitive pattern; writes are always refused.]"
                    if inside and not workdir_covers_home(workdir):
                        return None         # the user put it in the project: reading it needs no prompt
                    if name not in self.allow_all and self.s.on("boundary_confirm"):
                        ok, msg = self.ask(name, real, "read a sensitive file")
                        return None if ok else msg
                    return None
                if not inside and name not in self.allow_all and self.s.on("boundary_confirm"):
                    ok, msg = self.ask(name, real, "access a path outside the workdir")
                    if ok:
                        return None
                    return (msg + f" Working directory: {os.path.abspath(workdir)}. "
                            "Inputs are inside it: use list_dir(path='.') and relative paths.")
            return None
        except Exception as e:
            return f"[safety gate error: {e}; refused]"

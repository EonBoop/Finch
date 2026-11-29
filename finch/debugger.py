"""The debug tool: one-shot batch runs of gdb / lldb (native programs) and pdb (Python).

One call = run the program under the debugger with breakpoints; at each stop print the
location, a backtrace and the locals, run the caller's commands, continue. Up to MAX_STOPS
stops. A crash (signal, uncaught exception) is a stop too, so a run with no breakpoints shows
where a program dies. Commands use gdb's vocabulary everywhere and are translated for lldb
and pdb, so a small model learns one set.

The script is "unrolled" (the per-stop block repeated MAX_STOPS times) instead of using
breakpoint command lists: that works the same in all three debuggers and lets `next`/`step`
inside a block behave as they would interactively. Commands left over after the program
ends only produce errors, which are cut from the transcript.
"""
import json
import os
import re
import shlex
import shutil
import tempfile

from . import osutil

MAX_STOPS = 5
PER_STOP = ["bt", "info locals"]
NATIVE_SRC = (".c", ".cc", ".cpp", ".cxx", ".c++", ".h", ".hpp", ".hh")
OUT_CAP = 7000

# gdb vocabulary -> lldb
LLDB_MAP = [
    (r"^info locals$", "frame variable"),
    (r"^info args$", "frame variable --no-locals"),
    (r"^info frame$", "frame info"),
    (r"^info registers$", "register read"),
    (r"^info threads$", "thread list"),
    (r"^info breakpoints$", "breakpoint list"),
    (r"^(?:bt|backtrace|where)\s*(\d*)$", lambda m: "bt " + (m.group(1) or "10")),
    (r"^ptype\s+(.+)$", lambda m: "frame variable --show-types " + m.group(1)),
    (r"^(?:print|output|call)\s+(.+)$", lambda m: "p " + m.group(1)),
    (r"^until$", "thread until"),
]


def lang_of(target):
    t = target.strip()
    return "python" if t.startswith("-m ") or t.lower().endswith((".py", ".pyw")) else "native"


def native_debugger():
    """('gdb'|'lldb', path) of the first available native debugger, or (None, None)."""
    for name in ("gdb", "lldb"):
        p = shutil.which(name)
        if p:
            return name, p
    return None, None


def split_args(args):
    if isinstance(args, list):
        return [str(a) for a in args]
    try:
        return shlex.split(str(args or ""), posix=not osutil.IS_WIN)
    except ValueError:
        return str(args or "").split()


def as_list(v):
    if v is None or v == "":
        return []
    if isinstance(v, str):
        return [x.strip() for x in re.split(r"[\n;]", v) if x.strip()]
    return [str(x).strip() for x in v if str(x).strip()]


def unrolled(commands, max_stops=MAX_STOPS):
    commands = list(commands)
    while commands and commands[0] in PER_STOP:     # already printed at every stop
        commands.pop(0)
    block = PER_STOP + commands + ["continue"]
    return block * max_stops


def parse_break(spec):
    """'file:line if cond' / 'func' -> (location, cond|None)."""
    m = re.match(r"^(.*?)\s+if\s+(.+)$", spec.strip())
    return (m.group(1).strip(), m.group(2).strip()) if m else (spec.strip(), None)


def to_lldb(cmd):
    c = cmd.strip()
    for pat, rep in LLDB_MAP:
        m = re.match(pat, c)
        if m:
            return rep(m) if callable(rep) else rep
    return c


def gdb_echo(text):
    return "echo " + text.replace("\\", "\\\\").replace('"', '\\"') + "\\n"


def gdb_argv(exe, prog, args, breaks, script, stdin):
    ex = ["set pagination off", "set confirm off", "set width 0", "set height 0", "set print pretty on",
          "set debuginfod enabled off", "set breakpoint pending on", "set print frame-arguments scalars"]
    for b in breaks:
        loc, cond = parse_break(b)
        ex.append(f"break {loc}" + (f" if {cond}" if cond else ""))
    ex.append("run" + (f' < "{stdin}"' if stdin else ""))
    for c in script:
        ex += [gdb_echo("(gdb) " + c), c]
    argv = [exe, "-q", "-nx", "-batch"]
    for e in ex:
        argv += ["-ex", e]
    return argv + ["--args", prog] + args


def lldb_files(prog, breaks, script, stdin, tmpdir):
    lines = []
    for b in breaks:
        loc, cond = parse_break(b)
        m = re.match(r"^(.+?):(\d+)$", loc)
        bp = f"breakpoint set --file {loc_quote(m.group(1))} --line {m.group(2)}" if m else \
            f"breakpoint set --name {loc_quote(loc)}"
        lines.append(bp + (f" --condition {loc_quote(cond)}" if cond else ""))
    if stdin:
        lines.append(f"settings set target.input-path {loc_quote(stdin)}")
    lines.append("run")
    lines += [to_lldb(c) for c in script]
    path = os.path.join(tmpdir, "cmds.lldb")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def loc_quote(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def lldb_argv(exe, prog, args, cmdfile):
    return [exe, "--no-lldbinit", "--batch",
            "-O", "settings set symbols.enable-external-lookup false",
            "-O", "settings set plugin.symbol-locator.debuginfod.server-urls ''",
            "-O", "settings set auto-confirm true",
            "-o", f"command source -e false -c false {loc_quote(cmdfile)}",
            "--", prog] + args


# ---- transcript clean-up ----
NOISE = re.compile(r"^(This GDB supports auto-downloading|  <https://debuginfod|Debuginfod has been disabled|"
                   r"To make this setting permanent|\[Thread debugging using libthread_db|Using host libthread_db|"
                   r"\[Inferior \d+ \(process \d+\) killed\]|Current executable set to|\(lldb\) command source|"
                   r"\(lldb\) settings set|\(lldb\) target create|Executing commands in '|warning: Error disabling address space randomization)")
GDB_END = re.compile(r"^\[Inferior \d+ \(process \d+\) exited|^Program terminated with signal")
LLDB_END = re.compile(r"^Process \d+ exited with status")
AFTER_END_SPAM = re.compile(r"^(\(gdb\) |\(lldb\) |error: |No stack\.|No frame selected\.|The program is not being run\.|"
                            r"error: (Command requires|Process must be launched|invalid (process|thread|frame))|"
                            r"No symbol table is loaded|No registers\.|No frame is currently selected|No symbol \".*\" in current context|"
                            r"error: (?:<user expression|use of undeclared identifier|no variable named))")


def clean(kind, out):
    lines = [ln for ln in out.splitlines() if not NOISE.match(ln)]
    end = GDB_END if kind == "gdb" else LLDB_END
    for i, ln in enumerate(lines):
        if end.search(ln):
            tail = [x for x in lines[i + 1:] if x.strip() and not AFTER_END_SPAM.match(x)]
            lines = lines[:i + 1] + tail
            break
    return "\n".join(lines).strip()


def breakpoint_report(kind, out, breaks):
    """Per-breakpoint hits and unresolved breakpoints, parsed from the transcript."""
    if not breaks:
        return []
    hit_re = r"^Breakpoint (\d+), " if kind == "gdb" else r"^Process \d+ stopped\n\* thread #\d+.*stop reason = breakpoint (\d+)\."
    hits = {}
    for m in re.finditer(hit_re, out, re.M):
        hits[int(m.group(1))] = hits.get(int(m.group(1)), 0) + 1
    pend_re = r"^Breakpoint (\d+) \(.*\) pending\." if kind == "gdb" else r"^Breakpoint (\d+): no locations"
    pending = {int(m.group(1)) for m in re.finditer(pend_re, out, re.M)}
    rep = ["Breakpoints:"]
    for i, b in enumerate(breaks, 1):
        n = hits.get(i, 0)
        state = ("did not resolve to any code (wrong file name or line, or no debug info)" if i in pending
                 else f"hit {n} time{'s' if n != 1 else ''}" if n else "never hit")
        rep.append(f"  {i}: {b}: {state}")
    return rep


def cap(text, n=OUT_CAP):
    if len(text) <= n:
        return text
    head, tail = text[:n * 2 // 3], text[-n // 3:]
    return head + f"\n[... {len(text) - len(head) - len(tail)} chars of the transcript cut; use fewer stops, a " \
                  "condition (file:line if i == 3) or fewer commands ...]\n" + tail


def hints(kind, out, rc):
    h = []
    low = out.lower()
    if kind == "gdb" and "no debugging symbols found" in low:
        h.append("the program has no debug info: rebuild with -g -O0 (e.g. g++ -g -O0 -o prog main.cpp) "
                 "so breakpoints, line numbers and variables work.")
    if kind == "lldb" and "stop reason" in low and " at " not in low.split("stop reason", 1)[1][:400]:
        h.append("no source lines in the stops: rebuild with -g -O0 so line numbers and variables work.")
    if "<optimized out>" in out or "optimized away" in low:
        h.append("variables are optimized out: rebuild with -O0 -g.")
    return h


def run(spec, workdir, timeout, python, runner):
    """spec: {target, args, breakpoints, commands, stdin}. runner(argv, cwd, timeout, env) ->
    (rc, out, err, timed_out). Returns the tool result text."""
    target = str(spec.get("target") or "").strip()
    if not target:
        return "[debug error: target is required: a compiled program (./app) or a Python file (main.py, -m pytest)]"
    breaks = as_list(spec.get("breakpoints"))
    commands = [c for c in as_list(spec.get("commands")) if c.split()[0] not in ("run", "r", "start", "quit", "q",
                                                                                   "kill", "file", "target")]
    args = split_args(spec.get("args"))
    lang = lang_of(target)
    tmpdir = tempfile.mkdtemp(prefix="finch_dbg_")
    try:
        stdin = None
        if spec.get("stdin"):
            stdin = os.path.join(tmpdir, "stdin.txt")
            with open(stdin, "w", encoding="utf-8") as f:
                f.write(str(spec["stdin"]))
        script = unrolled(commands)
        if lang == "python":
            return _run_python(target, args, breaks, script, stdin, workdir, timeout, python, runner, tmpdir)
        return _run_native(target, args, breaks, script, stdin, workdir, timeout, runner, tmpdir)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _run_python(target, args, breaks, script, stdin, workdir, timeout, python, runner, tmpdir):
    if not python:
        return "[debug error: no Python interpreter found]"
    if not target.startswith("-m ") and not os.path.isfile(os.path.join(workdir, target)):
        return f"[debug error: no such file: {target} (paths are relative to the workdir)]"
    driver = os.path.join(tmpdir, "finch_debug_driver.py")
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "debug_driver.py"), encoding="utf-8") as f:
        src = f.read()
    with open(driver, "w", encoding="utf-8") as f:
        f.write(src)
    specf = os.path.join(tmpdir, "spec.json")
    with open(specf, "w", encoding="utf-8") as f:
        json.dump({"target": target, "args": args, "breakpoints": breaks, "script": script, "stdin": stdin,
                   "cwd": workdir, "max_stops": MAX_STOPS}, f)
    rc, out, err, timed_out = runner([python, driver, specf], workdir, timeout, {"PYTHONUNBUFFERED": "1"})
    body = out.replace(driver, "<debugger>")
    if err.strip():
        body += "\nSTDERR:\n" + err[-1500:].replace(driver, "<debugger>")
    head = f"[debugger: pdb · {target}]"
    if timed_out:
        body += (f"\n[timed out after {timeout}s and killed: the program may be waiting for input (pass stdin) or "
                 "looping; put a conditional breakpoint inside the loop]")
    return head + "\n" + cap(body.strip())


def _run_native(target, args, breaks, script, stdin, workdir, timeout, runner, tmpdir):
    if target.lower().endswith(NATIVE_SRC):
        exe = os.path.splitext(os.path.basename(target))[0]
        return (f"[debug error: {target} is source code; the debugger runs a compiled program. Build it with debug "
                f"info first, e.g. run_bash: g++ -g -O0 -o {exe} {target}  then debug(target='./{exe}')]")
    prog = os.path.join(workdir, target) if not os.path.isabs(target) else target
    if not os.path.isfile(prog) and os.path.isfile(prog + ".exe"):
        prog += ".exe"
    if not os.path.isfile(prog):
        found = shutil.which(target)
        if not found:
            return f"[debug error: no such program: {target} (paths are relative to the workdir; build it first)]"
        prog = found
    kind, exe = native_debugger()
    if not kind:
        return ("[debug error: no native debugger found: install gdb or lldb (e.g. sudo apt install gdb). "
                "Meanwhile, add prints or use run_bash with sanitizers: g++ -g -fsanitize=address,undefined]")
    if kind == "gdb":
        argv = gdb_argv(exe, prog, args, breaks, script, stdin)
    else:
        argv = lldb_argv(exe, prog, args, lldb_files(prog, breaks, script, stdin, tmpdir))
    # debuginfod makes gdb/lldb download symbols for system libraries (slow; crashes lldb 21)
    rc, out, err, timed_out = runner(argv, workdir, timeout, {"DEBUGINFOD_URLS": ""})
    text = clean(kind, out + ("\n" + err if err.strip() else ""))
    rep = breakpoint_report(kind, out, breaks)
    extra = hints(kind, out + err, rc)
    if timed_out:
        extra.append(f"timed out after {timeout}s and killed: the program may be waiting for input (pass stdin) "
                     "or looping; put a conditional breakpoint inside the loop.")
    body = cap(text) + ("\n" + "\n".join(rep) if rep else "") + "".join(f"\n[hint: {h}]" for h in extra)
    return f"[debugger: {kind} · {target}]\n" + body.strip()

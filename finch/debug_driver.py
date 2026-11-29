"""Batch pdb driver for the debug tool. Runs standalone under the project's interpreter
(copied to a temp file, stdlib only, Python 3.8+): python debug_driver.py spec.json

The spec's `script` is a flat command list (gdb vocabulary, translated here). Commands run
in order at each stop; a movement command (continue/next/step/finish/until) resumes the
program and the rest of the list waits for the next stop. When the program ends, the
remaining commands are dropped. An uncaught exception gets one post-mortem block.
"""
import ast
import bdb
import json
import linecache
import os
import pdb
import re
import sys
import traceback

MOVE = {"continue": "continue", "c": "continue", "cont": "continue", "next": "next", "n": "next",
        "step": "step", "s": "step", "finish": "return", "return": "return", "r": "return",
        "until": "until", "unt": "until"}
SKIP_DIRS = {".git", ".finch", "node_modules", "__pycache__", ".venv", "venv", ".tox", "build", "dist"}


def say(text=""):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def short_repr(v, n=200):
    try:
        r = repr(v)
    except Exception as e:
        r = f"<repr failed: {type(e).__name__}>"
    return r if len(r) <= n else r[:n - 3] + "..."


def find_function(name, root):
    """(file, first line, co_name) of `def name` / `Class.method` under root, or None."""
    want = name.split(".")
    count = 0
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".")]
        for f in files:
            if not f.endswith(".py"):
                continue
            count += 1
            if count > 3000:
                return None
            p = os.path.join(d, f)
            try:
                with open(p, encoding="utf-8") as fh:
                    tree = ast.parse(fh.read())
            except Exception:
                continue
            hit = _find_def(tree.body, want)
            if hit:
                return p, hit[0], hit[1]
    return None


def _find_def(body, want):
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == want[0]:
            if len(want) == 1 and not isinstance(node, ast.ClassDef):
                first = min([node.lineno] + [x.lineno for x in node.decorator_list])
                return first, node.name
            if len(want) > 1 and isinstance(node, ast.ClassDef):
                hit = _find_def(node.body, want[1:])
                if hit:
                    return hit
    if len(want) == 1:      # methods: allow a bare method name too
        for node in body:
            if isinstance(node, ast.ClassDef):
                hit = _find_def(node.body, want)
                if hit:
                    return hit
    return None


def code_line(path, line):
    """First line at or after `line` that holds code (blank lines and comments never stop)."""
    for n in range(line, line + 50):
        text = linecache.getline(path, n)
        if not text:
            return None
        s = text.strip()
        if s and not s.startswith("#"):
            return n
    return None


class Driver(pdb.Pdb):
    def __init__(self, script, max_stops):
        pdb.Pdb.__init__(self, stdout=sys.stdout, nosigint=True)
        self.prompt = "(pdb) "
        self.script = list(script)
        self.max_stops = max_stops
        self.stops = 0
        self.started = False
        self.moving = False
        self.specs = {}             # bp number -> (spec text, where, Breakpoint); kept after clear_all_breaks
        self.root = os.getcwd()
        self.hits = {}
        self.post_mortem = False

    # ---- breakpoints ----
    def add_break(self, spec, root):
        text, cond = spec, None
        m = re.match(r"^(.*?)\s+if\s+(.+)$", spec)
        if m:
            text, cond = m.group(1).strip(), m.group(2).strip()
        m = re.match(r"^(.+?):(\d+)$", text)
        funcname = None
        if m:
            path = os.path.abspath(os.path.join(root, m.group(1)))
            if not os.path.isfile(path):
                return f"breakpoint '{spec}': no file {m.group(1)}"
            line = code_line(path, int(m.group(2)))
            if line is None:
                return f"breakpoint '{spec}': no code at or after line {m.group(2)}"
            if line != int(m.group(2)):
                say(f"(breakpoint {text} moved to line {line}: the next line with code)")
        else:
            hit = find_function(text, root)
            if not hit:
                return f"breakpoint '{spec}': no function named {text} under {root}"
            path, line, funcname = hit
        err = self.set_break(self.canonic(path), line, False, cond, funcname)
        if err:
            return f"breakpoint '{spec}': {err}"
        bp = self.get_breaks(self.canonic(path), line)[-1]
        where = f"{os.path.relpath(path, root)}:{line}"
        self.specs[bp.number] = (spec, where, bp)
        say(f"Breakpoint {bp.number} at {where}" + (f" (function {funcname})" if funcname else "")
            + (f" if {cond}" if cond else ""))
        return None

    # ---- stops ----
    def interaction(self, frame, tb, *rest):
        if not self.started and tb is None:
            self.started = True
            if not self._at_breakpoint(frame):     # the first line of the script: run to a breakpoint
                self.set_continue()
                return
        self.setup(frame, tb)
        # hide the debugger's own frames (bdb.run, runpy) from `where`
        drop = 0
        while drop < len(self.stack) - 1 and self._internal(self.stack[drop][0]):
            drop += 1
        if drop:
            self.stack = self.stack[drop:]
            self.curindex = max(0, self.curindex - drop)
        try:
            # bdb.break_here sets currentbp on a hit; we clear it before resuming, so a value here means
            # this stop is a breakpoint (also when a `next` ran into one)
            bp = getattr(self, "currentbp", None) if tb is None else None
            self.currentbp = None
            stepped = self.moving and not bp
            if not stepped and not self.post_mortem:
                self.stops += 1
            if bp:
                self.hits[bp] = self.hits.get(bp, 0) + 1
            self.moving = False
            self.show_location(stepped, bp)
            while self.script:
                cmd = self.script.pop(0).strip()
                if not cmd:
                    continue
                verb = cmd.split()[0]
                if verb in MOVE:
                    if self.post_mortem:
                        self.script = []
                        return
                    self.moving = MOVE[verb] != "continue"
                    say(self.prompt + cmd)
                    self.onecmd(MOVE[verb])
                    return
                say(self.prompt + cmd)
                self.run_cmd(cmd)
            # out of commands: let the program finish without stopping again
            self.clear_all_breaks()
            self.set_continue()
        finally:
            self.forget()

    @staticmethod
    def _internal(f):
        fn = f.f_code.co_filename
        base = os.path.basename(fn)
        return fn.startswith("<debug") or base in ("bdb.py", "runpy.py", "finch_debug_driver.py") or \
            fn == "<string>"

    def _at_breakpoint(self, frame):
        """A real hit here? (bdb.effective checks function names and conditions; it also counts the hit)"""
        fn = self.canonic(frame.f_code.co_filename)
        if not self.get_breaks(fn, frame.f_lineno):
            return False
        bp, _ = bdb.effective(fn, frame.f_lineno, frame)
        if bp:
            self.currentbp = bp.number
        return bool(bp)

    def show_location(self, stepped=False, num=None):
        f = self.curframe
        fn, line = self.canonic(f.f_code.co_filename), f.f_lineno
        src = linecache.getline(fn, line).rstrip()
        rel = self.rel(fn)
        if self.post_mortem:
            head = "Post-mortem: stopped where the exception was raised"
        elif stepped:
            head = "Stepped to"
        else:
            head = f"Breakpoint {num}, stop {self.stops}" if num else f"Stopped (stop {self.stops})"
        say(f"\n{head}: {f.f_code.co_name}() at {rel}:{line}")
        say(f"{line:>5} -> {src.strip()}")

    def run_cmd(self, cmd):
        verb, _, rest = cmd.partition(" ")
        rest = rest.strip()
        if cmd in ("info locals", "locals"):
            self.print_vars(self.curframe.f_locals)
        elif cmd in ("info args", "args"):
            self.onecmd("args")
        elif cmd == "info frame":
            self.onecmd("where 1" if sys.version_info >= (3, 11) else "where")
        elif verb in ("bt", "backtrace", "where", "w"):
            self.onecmd("where")
        elif verb in ("print", "p", "output", "call") and rest:
            self.onecmd("p " + rest)
        elif verb == "ptype" and rest:
            self.onecmd(f"p type({rest})")
        elif verb in ("info",):
            say(f"*** unsupported in Python: {cmd} (use: bt, info locals, info args, p <expr>, up, down, list)")
        else:
            self.onecmd(cmd)

    def rel(self, fn):
        if fn.startswith("<"):
            return fn
        r = os.path.relpath(fn, self.root)
        return fn if r.startswith("..") else r

    def format_stack_entry(self, frame_lineno, *a, **k):
        text = pdb.Pdb.format_stack_entry(self, frame_lineno, *a, **k)
        return text.replace(self.root + os.sep, "")

    def print_vars(self, ns):
        shown = 0
        for k, v in ns.items():
            if k.startswith("__"):
                continue
            if type(v).__name__ in ("module", "function", "type", "builtin_function_or_method"):
                continue
            say(f"{k} = {short_repr(v)}")
            shown += 1
            if shown >= 40:
                say("... (more locals not shown)")
                break
        if not shown:
            say("No locals.")

    def summary(self):
        lines = []
        for num, (spec, where, bp) in sorted(self.specs.items()):
            hits = self.hits.get(num, 0)
            lines.append(f"  {num}: {spec}" + (f" ({where})" if where != spec.split(" if ")[0] else "") + ": " + (f"hit {hits} time{'s' if hits != 1 else ''}"
                                                           if hits else "never hit"))
        return lines


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        spec = json.load(f)
    root = os.path.abspath(spec.get("cwd") or os.getcwd())
    target, args = spec["target"], spec.get("args") or []
    d = Driver(spec.get("script") or [], int(spec.get("max_stops") or 5))
    d.root = root
    if spec.get("stdin"):
        sys.stdin = open(spec["stdin"], encoding="utf-8")
    if target.startswith("-m "):
        mod = target[3:].strip()
        sys.argv = [mod] + args
        sys.path[0] = root
        code = compile(f"import runpy\nrunpy.run_module({mod!r}, run_name='__main__', alter_sys=True)\n",
                       "<debug -m>", "exec")
        label = f"-m {mod}"
    else:
        path = os.path.abspath(os.path.join(root, target))
        if not os.path.isfile(path):
            say(f"[debug error: no such file: {target}]")
            return 2
        sys.argv = [path] + args
        sys.path[0] = os.path.dirname(path)
        with open(path, "rb") as fh:
            code = compile(fh.read(), path, "exec")
        label = os.path.relpath(path, root)
    # the target gets a fresh __main__ (this driver is the real one; clearing it would wipe our globals)
    import types
    main_mod = types.ModuleType("__main__")
    main_mod.__dict__.update({"__file__": sys.argv[0], "__builtins__": __builtins__})
    sys.modules["__main__"] = main_mod
    bad = [e for e in (d.add_break(b, root) for b in spec.get("breakpoints") or []) if e]
    for e in bad:
        say("*** " + e)
    say(f"Running {label} {' '.join(args)}".rstrip())
    rc = 0
    try:
        d.run(code, main_mod.__dict__)
        say("\n[program exited normally]")
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        say(f"\n[program exited with code {rc}]")
    except bdb.BdbQuit:
        say("\n[stopped by the debugger]")
    except BaseException as e:
        rc = 1
        sys.stdout.flush()
        say("\nTraceback (most recent call last):")
        frames = [fs for fs in traceback.extract_tb(e.__traceback__)
                  if os.path.basename(fs.filename) not in ("bdb.py", "runpy.py", "finch_debug_driver.py")
                  and not fs.filename.startswith("<debug")]
        for fs in frames:
            fs.filename = d.rel(fs.filename)
        sys.stdout.write("".join(traceback.format_list(frames)))
        say(f"{type(e).__name__}: {e}")
        say(f"\n[program stopped on an uncaught {type(e).__name__}]")
        tb = e.__traceback__
        d.post_mortem = True
        d.reset()
        # one post-mortem block: the next stop's commands, minus movement
        block = []
        for c in d.script:
            if c.strip().split()[:1] and c.strip().split()[0] in MOVE:
                break
            block.append(c)
        d.script = block or ["bt", "info locals"]
        try:
            d.interaction(None, tb)
        except Exception as e2:
            say(f"(post-mortem failed: {e2})")
    say(f"[stops: {d.stops} of max {d.max_stops}]")
    s = d.summary()
    if s:
        say("Breakpoints:")
        for ln in s:
            say(ln)
    return rc


if __name__ == "__main__":
    sys.exit(main())

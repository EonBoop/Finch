---
name: code_diagrams
description: Diagrams of a codebase's structure or architecture: Mermaid module map, classes
preload: diagram
---
# Diagramming a codebase
A script draws the diagrams from the real code. Hand-drawn ones invent names and break Mermaid.
1. Your NEXT call is run_python with this code, before reading any file. Only set OUT to the file asked for
   (ROOT "." covers the whole project). It writes OUT and prints the start of the README:
```
import ast, os, re
ROOT, OUT = ".", "docs/diagrams.md"
mods, cls = {}, {}
for d, ds, fs in os.walk(ROOT):
    ds[:] = [x for x in ds if not x.startswith((".", "_")) and x not in ("node_modules", "venv", "build", "dist", "tests")]
    for f in fs:
        if not f.endswith((".py", ".js", ".ts", ".jsx", ".tsx")): continue
        p = os.path.join(d, f); m = os.path.relpath(p, ROOT).rsplit(".", 1)[0].replace(os.sep, ".")
        src = open(p, encoding="utf-8", errors="replace").read()
        if f.endswith(".py"):
            try: t = ast.parse(src)
            except SyntaxError: continue
            mods[m] = []                                      # per import: (names, package to fall back to)
            for n in ast.walk(t):
                if isinstance(n, ast.Import): mods[m] += [([a.name], "") for a in n.names]
                if isinstance(n, ast.ImportFrom):
                    base = ".".join(m.split(".")[:-n.level] + [n.module or ""]).strip(".") if n.level else n.module or ""
                    mods[m].append(([(base + "." + a.name).strip(".") for a in n.names], base))
            for c in t.body:
                if isinstance(c, ast.ClassDef):
                    used = {getattr(x, "id", None) or getattr(x, "attr", None) for x in ast.walk(c)}
                    cls[c.name] = (m, {ast.unparse(b).split(".")[-1] for b in c.bases}, used)
        else:
            mods[m] = [([os.path.normpath(os.path.join(os.path.dirname(m.replace(".", "/")), s)).replace(os.sep, ".")], "")
                       for s in re.findall(r"""(?:from|require\()\s*['"](\.[^'"]+?)(?:\.[jt]sx?)?['"]""", src)]
            for body in re.split(r"(?=\bclass \w)", src)[1:]:
                c, b = re.match(r"class (\w+)(?:\s+extends\s+([\w.]+))?", body).groups()
                cls[c] = (m, {b.split(".")[-1]} if b else set(), set(re.findall(r"new (\w+)", body)))
pkg = os.path.basename(os.path.abspath(ROOT))
full = {}
for m in mods:
    for k in (m, m.removesuffix(".__init__")):
        full[k] = full[pkg + "." + k] = m                     # ROOT may be the package itself
edges = set()
for m, imps in mods.items():
    for names, base in imps:
        hit = {full[i] for i in names if i in full} or {full.get(base)}
        edges |= {(m, x) for x in hit if x and x != m}
nid = lambda m: "m_" + re.sub(r"\W", "_", m)
g = ["graph LR"] + [f'  {nid(m)}["{m}"]' for m in sorted(mods)] + [f"  {nid(a)} --> {nid(b)}" for a, b in sorted(edges)]
rel = set()
for k, (m, bases, used) in cls.items():
    rel |= {(b, "<|--", k) for b in bases if b in cls and b != k}
    rel |= {(k, "-->", u) for u in used if u in cls and u != k and u not in bases}
deg = {k: sum(k in (a, b) for a, _, b in rel) for k in cls}
keep = set(sorted(cls, key=lambda k: (-deg[k], k))[:30])          # more is unreadable: the most connected
rel = {r for r in rel if r[0] in keep and r[2] in keep}
c = ["classDiagram"]
for m in sorted({cls[k][0] for k in keep}):
    c += [f"  namespace {nid(m)[2:]} {{"] + [f"    class {k}" for k in sorted(keep) if cls[k][0] == m] + ["  }"]
c += [f"  {a} {op} {b}" for a, op, b in sorted(rel)]
os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
T1, T2 = "TODO: what the modules are for, in one sentence.", "TODO: what the main classes do, in one sentence."
with open(OUT, "w", encoding="utf-8") as fh:
    fh.write(f"# Diagrams\n\n## Module map\n\n{T1}\n\n```mermaid\n" + "\n".join(g) + "\n```\n")
    if cls: fh.write(f"\n## Classes\n\n{T2}\n\n`A <|-- B`: B inherits A. `A --> B`: A uses B."
                     + (f" The {len(keep)} most connected of {len(cls)} classes." if len(cls) > len(keep) else "")
                     + "\n\n```mermaid\n"
                     + "\n".join(c) + "\n```\n")
print(f"wrote {OUT}: {len(mods)} modules, {len(edges)} imports, {len(cls)} classes ({len(keep)} drawn), {len(rel)} class links")
rd = [x for x in os.listdir(".") if x.lower().startswith("readme")]
if rd: print("README start:\n" + "\n".join(open(rd[0], encoding="utf-8", errors="replace").read().splitlines()[:25]))
```
2. edit_file OUT: replace each line that starts with "TODO:" (the whole line is old) with one true
   sentence from the README start and the names in the diagram. Change nothing else in OUT.
3. Over 30 modules in the map: run it again with ROOT set to the main package folder only.
4. Only if asked for a call flow: read ONE real path from the entry point, then append_file a "## Call flow"
   section with a ```mermaid sequenceDiagram (participant X, X->>Y: call). Use only names you read.
5. read_file OUT once: no "TODO:" left. Finish.

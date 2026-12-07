"""Settings: defaults < ~/.finch/config.json < environment variables < CLI flags.

Nothing machine-specific is hardcoded. The Ollama endpoint comes from OLLAMA_HOST
(bind addresses such as 0.0.0.0 are rewritten to loopback for the client side), unless the user
picked a server with /server (server_pinned), which then beats OLLAMA_HOST. FINCH_HOST always wins.
"""
import copy
import json
import os
import re
from dataclasses import dataclass, field, asdict

from . import osutil
from .tricks import DEFAULT_OFF

FINCH_HOME = os.path.expanduser(os.environ.get("FINCH_HOME") or "~/.finch")
CONFIG_FILE = os.path.join(FINCH_HOME, "config.json")
SESSIONS_DIR = os.path.join(FINCH_HOME, "sessions")
MEMORY_FILE = os.path.join(FINCH_HOME, "memory.json")
SKILLS_DIR_HOME = os.path.join(FINCH_HOME, "skills")
MCP_CONFIG = os.path.join(FINCH_HOME, "mcp.json")
CACHE_DIR = os.path.join(FINCH_HOME, "cache")
HISTORY_FILE = os.path.join(FINCH_HOME, "history")
PROFILES_DIR = os.path.join(FINCH_HOME, "profiles")


def normalize_host(raw):
    """'0.0.0.0:11434' / 'http://0.0.0.0:11434' / 'OLLAMA_HOST:http://..' -> client URL."""
    h = (raw or "").strip().strip('"').strip("'")
    if h.upper().startswith("OLLAMA_HOST"):
        h = h.split(":", 1)[1].lstrip("=").strip()
    if not h:
        h = "http://127.0.0.1:11434"
    if "://" not in h:
        h = "http://" + h
    scheme, rest = h.split("://", 1)
    hostport = rest.split("/", 1)[0]
    if ":" not in hostport.rsplit("]", 1)[-1]:
        hostport += ":11434"
    host, port = hostport.rsplit(":", 1)
    if host in ("0.0.0.0", "", "[::]", "::"):
        host = "127.0.0.1"   # bind-all address is a server setting, not a destination
    return f"{scheme}://{host}:{port}"


def normalize_base_url(raw):
    """OpenAI-compatible base URL: add a scheme, drop the trailing slash ('localhost:1234/v1' -> 'http://localhost:1234/v1')."""
    u = (raw or "").strip().strip('"').strip("'").rstrip("/")
    if not u:
        return "http://127.0.0.1:1234/v1"
    if "://" not in u:
        u = "http://" + u
    scheme, rest = u.split("://", 1)
    hostport, _, path = rest.partition("/")
    host = hostport.rsplit(":", 1)[0] if ":" in hostport.rsplit("]", 1)[-1] else hostport
    if host in ("0.0.0.0", "[::]"):
        hostport = "127.0.0.1" + hostport[len(host):]
    return f"{scheme}://{hostport}" + (f"/{path}" if path else "")


def server_url(s):
    """Address of the model server the active backend talks to."""
    return s.openai_base_url if s.backend == "openai" else s.host


def set_server(s, url=None, backend=None):
    """Point the settings at a model server. Pins it so OLLAMA_HOST no longer overrides it at startup."""
    if backend:
        if backend not in BACKENDS:
            raise ValueError(f"unknown engine '{backend}' (use {' or '.join(BACKENDS)})")
        s.backend = backend
    if url:
        if s.backend == "openai":
            s.openai_base_url = normalize_base_url(url)
        else:
            s.host = normalize_host(url)
    s.server_pinned = True
    return server_url(s)


BACKENDS = ("ollama", "openai")


def _tri(raw):
    """'1'/'on'/'true' -> True, '0'/'off'/'false' -> False, unset/'auto' -> None."""
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if s in ("", "auto", "none", "default"):
        return None
    return s in ("1", "on", "true", "yes")


LOCKED_TOOLS = ("finish",)     # the finish gates hang off it, so it can't be switched off


def _set_member(lst, item, present):
    if present and item not in lst:
        lst.append(item)
    elif not present and item in lst:
        lst.remove(item)


@dataclass
class Settings:
    host: str = "http://127.0.0.1:11434"
    backend: str = "ollama"            # ollama | openai  (any OpenAI-compatible local server)
    openai_base_url: str = "http://127.0.0.1:1234/v1"
    openai_api_key: str = ""
    server_pinned: bool = False        # set by /server: the saved address beats OLLAMA_HOST
    model: str = ""
    num_ctx: int = 32768
    num_predict: int = 8192            # per-call output cap (a cap, not a target)
    temperature: float = None          # None = don't send; let the model manifest decide
    think: bool = None                 # tri-state: None = model default
    keep_alive: str = "30m"            # keep the model resident through long tool chains
    bash_timeout: int = 120
    stream_timeout: int = 900          # silence allowed in a reply (Ollama sends nothing while a tool call is written)
    subagent_steps: int = 40           # model calls a spawn_agent child gets before it is stopped
    timebox: float = 0.0               # default time budget per task in minutes (0 = none); --timebox overrides
    timebox_grace: int = 5             # model calls allowed after the timebox runs out (timebox_stop trick)
    python: str = ""                   # interpreter for run_python / test guard
    offline: bool = False              # web tools are not even assembled into the prompt
    allow_env_mutation: bool = False
    unattended: bool = False           # no human to confirm -> deny by default
    search_backends: list = field(default_factory=list)
    lang_hint: str = "en"
    verbose: bool = False
    ablation: list = field(default_factory=list)
    theme: str = "claude"
    soul: str = ""                     # active SOUL.md persona ("" = none), see souls.py
    system_prompt: str = ""            # user's custom system prompt text
    system_prompt_mode: str = "builtin"  # builtin (text ignored) | append (after built-in) | replace (task prompt)
    tricks: dict = field(default_factory=dict)   # trick key -> bool (missing = on, except tricks.DEFAULT_OFF)
    tools_off: list = field(default_factory=list)    # built-in tool names and "mcp:<server>" turned off
    skills_off: list = field(default_factory=list)   # skill names hidden from the skills tool

    def on(self, key):
        """Is this harness trick enabled? (see tricks.py)"""
        return bool(self.tricks.get(key, key not in DEFAULT_OFF))

    def set_trick(self, key, value):
        self.tricks[key] = bool(value)

    def tool_on(self, name):
        """Is this tool allowed? MCP tools ("server.tool") follow their server's switch."""
        if name in LOCKED_TOOLS:
            return True
        if "." in name:
            return "mcp:" + name.split(".", 1)[0] not in self.tools_off
        return name not in self.tools_off

    def set_tool(self, name, value):
        _set_member(self.tools_off, name, not value and name not in LOCKED_TOOLS)

    def skill_on(self, name):
        return name not in self.skills_off

    def set_skill(self, name, value):
        _set_member(self.skills_off, name, not value)

    @property
    def unsafe(self):
        return not self.on("behaviour_tiering")

    def to_json(self):
        return asdict(self)


def load_settings():
    s = Settings()
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
        from dataclasses import fields
        names = {f.name for f in fields(s)}
        for k, v in data.items():
            if k in names:
                setattr(s, k, v)
        if "api_timeout" in data and "stream_timeout" not in data:    # legacy key (was 240s)
            s.stream_timeout = max(s.stream_timeout, int(data["api_timeout"]))
        if data.get("unsafe"):                     # legacy key
            s.set_trick("behaviour_tiering", False)
    except Exception:
        pass
    env = os.environ
    if env.get("FINCH_HOST"):
        s.host = env["FINCH_HOST"]
    elif env.get("OLLAMA_HOST") and not s.server_pinned:
        s.host = env["OLLAMA_HOST"]
    s.host = normalize_host(s.host)
    if env.get("FINCH_BACKEND") in BACKENDS:
        s.backend = env["FINCH_BACKEND"]
    if env.get("FINCH_BASE_URL"):
        s.openai_base_url = env["FINCH_BASE_URL"]
    s.openai_base_url = normalize_base_url(s.openai_base_url)
    if env.get("FINCH_MODEL"):
        s.model = env["FINCH_MODEL"]
    if env.get("FINCH_CTX"):
        s.num_ctx = int(env["FINCH_CTX"])
    if env.get("FINCH_NUMPREDICT"):
        s.num_predict = int(env["FINCH_NUMPREDICT"])
    if env.get("FINCH_TEMP"):
        try:
            s.temperature = float(env["FINCH_TEMP"])
        except ValueError:
            pass
    if "FINCH_THINK" in env:
        s.think = _tri(env["FINCH_THINK"])
    if env.get("FINCH_KEEPALIVE"):
        s.keep_alive = env["FINCH_KEEPALIVE"]
    if env.get("FINCH_TIMEBOX"):
        from .heuristics import parse_duration
        s.timebox = parse_duration(env["FINCH_TIMEBOX"]) or 0.0
    if env.get("FINCH_TIMEBOX_GRACE"):
        s.timebox_grace = int(env["FINCH_TIMEBOX_GRACE"])
    if env.get("FINCH_BASH_TIMEOUT"):
        s.bash_timeout = int(env["FINCH_BASH_TIMEOUT"])
    if env.get("FINCH_UNSAFE") == "1":
        s.set_trick("behaviour_tiering", False)
    if env.get("FINCH_ALLOW_ENV_MUTATION") == "1":
        s.allow_env_mutation = True
    if env.get("FINCH_OFFLINE") == "1":
        s.offline = True
    if env.get("FINCH_ABLATION"):
        s.ablation = [x.strip() for x in env["FINCH_ABLATION"].split(",") if x.strip()]
    if s.ablation:
        from .tricks import expand
        for k in expand(s.ablation):
            s.set_trick(k, False)
    if "FINCH_SOUL" in env:
        s.soul = env["FINCH_SOUL"]
    if env.get("FINCH_THEME"):
        s.theme = env["FINCH_THEME"]
    if not s.python:
        s.python = osutil.find_python()
    return s


PERSISTED = ("model", "num_ctx", "num_predict", "think", "offline", "host", "backend", "openai_base_url", "server_pinned",
             "temperature", "keep_alive", "bash_timeout", "stream_timeout", "subagent_steps", "timebox", "timebox_grace", "theme", "soul", "system_prompt", "system_prompt_mode", "tricks", "tools_off", "skills_off",
             "verbose", "lang_hint")


def save_settings(s, keys=PERSISTED):
    """Persist user-facing preferences changed via slash commands."""
    os.makedirs(FINCH_HOME, exist_ok=True)
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    for k in keys:
        data[k] = getattr(s, k)
    atomic_write_json(CONFIG_FILE, data)


# ---- profiles: named snapshots of the PERSISTED settings ----
WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
PROFILE_NAME = re.compile(r"^[\w][\w.-]{0,47}$")


PKG_PROFILES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "builtin_profiles")
# Merge keys (built-in profiles use them so loading one doesn't wipe your own toggles):
# names listed are switched on / hidden, everything else keeps its current value.
MERGE_KEYS = ("tools_on", "skills_on", "skills_hide", "tricks_on")


def profile_path(name):
    return os.path.join(PROFILES_DIR, name + ".json")


def builtin_profile_path(name):
    return os.path.join(PKG_PROFILES, name + ".json")


def _read_profiles(base, builtin):
    out = []
    if os.path.isdir(base):
        for f in sorted(os.listdir(base)):
            if f.endswith(".json"):
                p = os.path.join(base, f)
                try:
                    with open(p, encoding="utf-8") as fh:
                        data = json.load(fh)
                except Exception:
                    continue
                if isinstance(data, dict):
                    out.append({"name": f[:-5], "path": p, "data": data, "mtime": os.path.getmtime(p),
                                "builtin": builtin, "desc": str(data.get("description") or "")})
    return out


def list_profiles(include_builtin=True):
    """[{name, path, data, mtime, builtin, desc}] sorted by name; unreadable files are skipped.
    A saved profile with a built-in's name replaces it."""
    out = _read_profiles(PROFILES_DIR, False)
    if include_builtin:
        mine = {p["name"] for p in out}
        out += [p for p in _read_profiles(PKG_PROFILES, True) if p["name"] not in mine]
    return sorted(out, key=lambda p: p["name"])


def is_builtin_profile(name):
    return not os.path.exists(profile_path(name)) and os.path.isfile(builtin_profile_path(name))


def snapshot(s):
    return {k: copy.deepcopy(getattr(s, k)) for k in PERSISTED}


def save_profile(s, name):
    if not PROFILE_NAME.match(name or ""):
        raise ValueError("profile names are letters, digits, _ . - (max 48)")
    if name.split(".")[0].upper() in WIN_RESERVED:
        raise ValueError(f"'{name}' is a reserved file name on Windows")
    atomic_write_json(profile_path(name), snapshot(s))
    return profile_path(name)


def load_profile(name):
    path = profile_path(name)
    if not os.path.exists(path) and PROFILE_NAME.match(name or "") and os.path.isfile(builtin_profile_path(name)):
        path = builtin_profile_path(name)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise ValueError(f"no profile named '{name}'")
    except Exception as e:
        raise ValueError(f"profile '{name}' is unreadable: {e}")
    return {k: v for k, v in data.items() if k in PERSISTED or k in MERGE_KEYS}


def apply_profile(s, data):
    """Copy a profile's values onto the settings. Keys the profile lacks keep their current value."""
    for k, v in data.items():
        if k in PERSISTED:
            setattr(s, k, copy.deepcopy(v))
    for n in data.get("tools_on") or []:
        s.set_tool(n, True)
    for n in data.get("skills_on") or []:
        s.set_skill(n, True)
    for n in data.get("skills_hide") or []:
        s.set_skill(n, False)
    for n in data.get("tricks_on") or []:
        s.set_trick(n, True)
    s.host = normalize_host(s.host)
    s.openai_base_url = normalize_base_url(s.openai_base_url)


def profile_diff(s, data):
    """Settings keys where the profile differs from the current settings."""
    norm = lambda v: sorted(map(str, v)) if isinstance(v, list) else v      # toggle lists are sets
    cur = snapshot(s)
    out = [k for k in PERSISTED if k in data and norm(cur.get(k)) != norm(data[k])]
    if any(not s.tool_on(n) for n in data.get("tools_on") or []):
        out.append("tools_off")
    if any(not s.skill_on(n) for n in data.get("skills_on") or []) or \
            any(s.skill_on(n) for n in data.get("skills_hide") or []):
        out.append("skills_off")
    if any(not s.on(n) for n in data.get("tricks_on") or []):
        out.append("tricks")
    return list(dict.fromkeys(out))


def delete_profile(name):
    """Delete a saved profile (a built-in of the same name shows again). Built-ins can't be deleted."""
    try:
        os.remove(profile_path(name))
        return True
    except FileNotFoundError:
        if is_builtin_profile(name):
            raise ValueError(f"'{name}' is a built-in profile and can't be deleted")
        return False


def atomic_write_json(path, obj):
    """Write to .tmp then os.replace: a kill mid-write never leaves a truncated file."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    osutil.replace(tmp, path)


def ensure_dirs():
    for d in (FINCH_HOME, SESSIONS_DIR, SKILLS_DIR_HOME, CACHE_DIR, PROFILES_DIR):
        os.makedirs(d, exist_ok=True)

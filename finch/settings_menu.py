"""/settings: an inline, keyboard-driven settings menu (prompt_toolkit Application).

Tabs: General · Tricks · Tools · Skills · Theme · Soul · Schedule · Profiles.  ↑/↓ move · ←/→ change · space/enter toggle or edit ·
tab switch tabs · esc/q save & close. Changes apply live and are persisted on close."""
from prompt_toolkit.application import Application
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import HSplit, Layout, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.styles import Style

import os
import subprocess
import tempfile
import textwrap

from . import config, heuristics as H, osutil, scheduler as SCH, souls, themes, tools as T, tricks as TR

TABS = ("General", "Tricks", "Tools", "Skills", "Theme", "Soul", "Schedule", "Profiles")
GENERAL, TRICKS, TOOLS, SKILLS, THEME, SOUL, SCHEDULE, PROFILES = range(len(TABS))
BACK_DESC = "Return to the General tab (or backspace / 1)."


class Item:
    def __init__(self, key, label, kind, get, set=None, options=None, desc="", fmt=None, group=None, target=None, detail="",
                 parse=None):
        self.key, self.label, self.kind = key, label, kind      # kind: bool|choice|int|action|nav|theme|header|locked|profile
        self.target = target                                     # nav: tab index to open
        self.get, self.set = get, set
        self.options = options or []
        self.desc = desc
        self.detail = detail                                     # longer explanation under desc
        self.fmt = fmt or (lambda v: str(v))
        self.group = group
        self.parse = parse                                       # int: custom-entry parser (text -> value)


def _cycle(options, cur, step):
    if not options:
        return cur
    try:
        i = options.index(cur)
    except ValueError:
        i = -1 if step > 0 else 0
    return options[(i + step) % len(options)]


class SettingsMenu:
    def __init__(self, app):
        self.app = app                      # cli.App
        self.s = app.s
        self.tab = 0
        self.cursor = {i: 0 for i in range(len(TABS))}
        self.edit_request = None
        self.soul_request = None
        self.skill_request = None
        self.sched_request = None
        self.prof_request = None
        self.flash = ""
        try:
            self.models = app.backend.list_models()
        except Exception:
            self.models = [self.s.model] if self.s.model else []

    # ---------------- item lists ----------------
    def general_items(self):
        s, app = self.s, self.app
        think_fmt = {None: "auto (model default)", True: "on", False: "off"}
        sys_fmt = {"builtin": "built-in", "append": "built-in + yours", "replace": "yours (replaces built-in)"}

        def set_model(v):
            app.set_model(v, quiet=True)

        n_on = sum(1 for k in TR.KEYS if s.on(k))
        tools, skills = self._tool_keys(), self._skill_names()
        n_tools = sum(1 for k in tools if k not in s.tools_off)
        n_skills = sum(1 for n in skills if s.skill_on(n))
        return [
            Item("_nav_tricks", "Harness tricks", "nav", lambda: f"{n_on}/{len(TR.KEYS)} on", target=TRICKS,
                 desc="Turn Mingbird's small-model mechanisms on or off individually. Enter to open (or press 2)."),
            Item("_nav_tools", "Tools", "nav", lambda: f"{n_tools}/{len(tools)} on", target=TOOLS,
                 desc="Choose which tools the model may use (built-in and MCP servers). Enter to open (or press 3)."),
            Item("_nav_skills", "Skills", "nav", lambda: f"{n_skills}/{len(skills)} on", target=SKILLS,
                 desc="Choose which skills the model can list and load. Enter to open (or press 4)."),
            Item("_nav_theme", "Theme", "nav", lambda: s.theme, target=THEME,
                 desc="Pick a colour theme with live preview. Enter to open (or press 5)."),
            Item("_nav_soul", "Soul", "nav", lambda: s.soul or "none", target=SOUL,
                 desc="Switch the SOUL.md persona injected into every system prompt. Enter to open (or press 6)."),
            Item("_nav_sched", "Scheduled jobs", "nav", self._sched_summary, target=SCHEDULE,
                 desc="One-off and recurring jobs Finch runs on its own. Enter to open (or press 7)."),
            Item("_nav_prof", "Profiles", "nav", self._prof_summary, target=PROFILES,
                 desc="Save all these settings under a name and switch between them. Enter to open (or press 8)."),
            Item("_h_general", "General", "header", lambda: None),
            Item("_server", "Model server", "action", lambda: f"{s.backend} @ {config.server_url(s)}",
                 lambda v: self.application.exit(result="server"),
                 desc="Where Finch looks for the model: Ollama, or any OpenAI-compatible server (llama.cpp, LM Studio, "
                      "vLLM). Enter to change. Saved, and beats $OLLAMA_HOST from then on. Same as /server."),
            Item("model", "Model", "choice", lambda: s.model, set_model, self.models,
                 "Model used for new turns. ←/→ to cycle through installed models."),
            Item("think", "Thinking", "choice", lambda: s.think, lambda v: setattr(s, "think", v),
                 [None, True, False], "Tri-state: auto sends no 'think' field; on/off sends it top-level.",
                 fmt=lambda v: think_fmt[v]),
            Item("num_ctx", "Context window", "int", lambda: s.num_ctx, lambda v: setattr(s, "num_ctx", max(2048, int(v))),
                 [4096, 8192, 16384, 32768, 65536, 131072, 262144],
                 "num_ctx sent to the model. Bigger = more memory; the model reloads when it changes. Enter = custom.",
                 fmt=lambda v: f"{v // 1024}K ({v})"),
            Item("num_predict", "Output cap", "int", lambda: s.num_predict,
                 lambda v: setattr(s, "num_predict", max(256, int(v))), [2048, 4096, 8192, 16384, 32768],
                 "Max tokens per model call (a cap, not a target). Mingbird uses 8192.", fmt=lambda v: f"{v} tokens"),
            Item("temperature", "Temperature", "choice", lambda: s.temperature,
                 lambda v: setattr(s, "temperature", v), [None, 0.0, 0.2, 0.4, 0.7, 1.0],
                 "None = don't send it (the model manifest decides).",
                 fmt=lambda v: "model default" if v is None else str(v)),
            Item("keep_alive", "Keep model loaded", "choice", lambda: s.keep_alive,
                 lambda v: setattr(s, "keep_alive", v), ["5m", "30m", "1h", "4h", "-1"],
                 "keep_alive sent with every request, so long tool chains don't unload the model. -1 = forever."),
            Item("bash_timeout", "Command timeout", "int", lambda: s.bash_timeout,
                 lambda v: setattr(s, "bash_timeout", max(5, int(v))), [30, 60, 120, 300, 600, 1800],
                 "Seconds before run_bash / run_python is killed (whole process tree).", fmt=lambda v: f"{v}s"),
            Item("stream_timeout", "Stall timeout", "int", lambda: s.stream_timeout,
                 lambda v: setattr(s, "stream_timeout", max(60, int(v))), [300, 600, 900, 1800, 3600],
                 "Silence allowed once a reply is streaming. Ollama sends nothing while the model writes a tool "
                 "call, so a big file on a slow model needs minutes.", fmt=lambda v: f"{v}s"),
            Item("subagent_steps", "Subagent step limit", "int", lambda: s.subagent_steps,
                 lambda v: setattr(s, "subagent_steps", max(5, int(v))), [20, 40, 60, 100],
                 "Model calls a spawn_agent subagent gets before it is stopped and its partial work handed "
                 "back. A top-level task gets 200.", fmt=lambda v: f"{v} steps"),
            Item("mode", "Routing", "choice", lambda: app.agent.force_mode,
                 lambda v: setattr(app.agent, "force_mode", v), [None, "task", "chat"],
                 "Force every message to task or chat mode, or let Q&A layering decide (auto). Not persisted.",
                 fmt=lambda v: v or "auto"),
            Item("timebox", "Timebox", "int", lambda: float(app.agent.timebox_min or 0),
                 self._set_timebox, [0.0, 10.0, 20.0, 30.0, 45.0, 60.0, 90.0, 120.0, 180.0, 240.0],
                 "Per-task time budget with pacing nudges at 50/75/90% (saved; --timebox overrides one run). "
                 "Enter = custom, e.g. 150, 2.5h, off.",
                 fmt=lambda v: "off" if not v else f"{v:g} min", parse=self._parse_timebox),
            Item("timebox_grace", "Timebox grace", "int", lambda: s.timebox_grace,
                 lambda v: setattr(s, "timebox_grace", max(1, int(v))), [1, 3, 5, 10, 20],
                 "Model calls allowed after the timebox runs out before the run stops (hard stop on). "
                 "The last one offers only finish. Enter = custom.", fmt=lambda v: f"{v} steps"),
            Item("timebox_stop", "Timebox hard stop", "bool", lambda: s.on("timebox_stop"),
                 lambda v: s.set_trick("timebox_stop", v),
                 desc="When the timebox runs out, the model gets the grace steps (Timebox grace) to finish, then the run stops. "
                      "Off: the timebox only paces the run. Same switch as Tricks › Timebox hard stop.",
                 detail=TR.DETAILS.get("timebox_stop", "")),
            Item("offline", "Offline mode", "bool", lambda: s.offline, lambda v: setattr(s, "offline", v),
                 desc="Web tools are not assembled into the prompt at all."),
            Item("verbose", "Verbose output", "bool", lambda: s.verbose, lambda v: (setattr(s, "verbose", v),
                 setattr(app.ui, "verbose", v)), desc="Show full thinking and full tool output."),
            Item("lang_hint", "Force English", "bool", lambda: s.lang_hint == "en",
                 lambda v: setattr(s, "lang_hint", "en" if v else ""),
                 desc="Append 'Always respond in English' to the system prompt."),
            Item("system_prompt_mode", "System prompt", "choice", lambda: s.system_prompt_mode,
                 lambda v: setattr(s, "system_prompt_mode", v), ["builtin", "append", "replace"],
                 "built-in: Finch's own. built-in + yours: your text is added to every prompt (task and chat). "
                 "yours: your text replaces the task prompt (chat keeps its own). Soul, FINCH.md still apply.",
                 fmt=lambda v: sys_fmt.get(v, v)),
            Item("_sys_edit", "Edit system prompt…", "action", self._sys_summary, lambda v: self._sys_req(),
                 desc="Open your system prompt in $VISUAL / $EDITOR. In 'yours' mode an empty prompt starts from "
                      "the built-in one. {workdir} {home} {os} {shell} {python} are filled in."),
            Item("_sys_reset", "Reset system prompt", "action", lambda: None, lambda v: self._sys_reset(),
                 desc="Delete your text and go back to the built-in system prompt."),
        ]

    def _set_timebox(self, v):
        v = float(v or 0)
        self.s.timebox = v
        self.app.agent.timebox_min = v or None

    @staticmethod
    def _parse_timebox(text):
        if text in ("off", "none", "0"):
            return 0.0
        v = H.parse_duration(text)
        if v is None:
            raise ValueError(text)
        return v

    def _sys_summary(self):
        text = (self.s.system_prompt or "").strip()
        if not text:
            return "empty"
        n = text.count("\n") + 1
        return f"{n} line{'s' if n != 1 else ''}" + ("" if self.s.system_prompt_mode != "builtin" else ", unused")

    def _sys_req(self):
        self.application.exit(result="sysprompt")

    def _sys_reset(self):
        self.s.system_prompt, self.s.system_prompt_mode = "", "builtin"
        self.flash = "system prompt reset to built-in"

    def trick_items(self):
        s = self.s
        out = [
            Item("_back", "‹ Back to General", "nav", lambda: "", target=GENERAL, desc=BACK_DESC),
            Item("_all_on", "Enable all tricks", "action", lambda: None, lambda v: self._all(True),
                 desc="The full Mingbird harness (default)."),
            Item("_all_off", "Disable all tricks (raw model)", "action", lambda: None, lambda v: self._all(False),
                 desc="Plain agent loop: useful to see how much the harness is doing. The hard safety ring stays on."),
        ]
        for g in TR.groups():
            out.append(Item("_h_" + g, g, "header", lambda: None))
            for key, grp, label, desc in TR.TRICKS:
                if grp == g:
                    out.append(Item(key, label, "bool", (lambda k=key: s.on(k)),
                                    (lambda v, k=key: s.set_trick(k, v)), desc=desc, group=g,
                                    detail=TR.DETAILS.get(key, "")))
        return out

    def _mcp_servers(self):
        try:
            return list(self.app.mcp.config()) if getattr(self.app, "mcp", None) else []
        except Exception:
            return []

    def _tool_keys(self):
        """Switchable tools: built-in names (minus the locked ones) and "mcp:<server>"."""
        return ([n for n in T.ALL_BUILTIN if n not in config.LOCKED_TOOLS]
                + ["mcp:" + srv for srv in self._mcp_servers()])

    def _skill_names(self):
        return [i["name"] for i in T.skill_infos(self.app.tb.workdir)]

    def tool_items(self):
        s = self.s

        def tool(name, label=None, desc=None):
            return Item(name, label or name, "bool", lambda: s.tool_on(name), lambda v: s.set_tool(name, v),
                        desc=desc or T.ALL_BUILTIN[name]["function"]["description"])
        out = [Item("_back", "‹ Back to General", "nav", lambda: "", target=GENERAL, desc=BACK_DESC),
               Item("_all_on", "Enable all tools", "action", lambda: None, lambda v: self._all_tools(True),
                    desc="Every tool available again (default)."),
               Item("_all_off", "Disable all tools", "action", lambda: None, lambda v: self._all_tools(False),
                    desc="The model can only answer in text and call finish. Useful to test a model's raw replies."),
               Item("_h_core", "Core (always offered on tasks)", "header", lambda: None)]
        for d in T.CORE_TOOLS:
            n = d["function"]["name"]
            if n in config.LOCKED_TOOLS:
                out.append(Item(n, n, "locked", lambda: True,
                                desc=d["function"]["description"] + ". Always on: the finish gates depend on it."))
            else:
                out.append(tool(n))
        out.append(Item("_h_adv", "On demand (category routing / enable_tools)", "header", lambda: None))
        out += [tool(d["function"]["name"]) for d in T.ADVANCED_TOOLS]
        servers = self._mcp_servers()
        out.append(Item("_h_mcp", "MCP servers" if servers else f"MCP servers: none configured ({config.MCP_CONFIG})",
                        "header", lambda: None))
        cfg = self.app.mcp.config() if servers else {}
        for srv in servers:
            c = cfg.get(srv) or {}
            cmd = " ".join([str(c.get("command", c.get("url", "")))] + [str(x) for x in c.get("args", [])])
            out.append(tool("mcp:" + srv, srv, f"All tools of the MCP server '{srv}' ({cmd[:100]})."))
        return out

    def skill_items(self):
        s = self.s
        out = [Item("_back", "‹ Back to General", "nav", lambda: "", target=GENERAL, desc=BACK_DESC),
               Item("_all_on", "Enable all skills", "action", lambda: None, lambda v: self._all_skills(True),
                    desc="Every skill can be listed and loaded (default)."),
               Item("_all_off", "Disable all skills", "action", lambda: None, lambda v: self._all_skills(False),
                    desc="The skills tool is dropped from the prompt entirely (a smaller prompt)."),
               Item("_skill_new", "Create a new skill…", "action", lambda: None, lambda v: self._skill_req("create"),
                    desc=f"Name it and describe it in one line; Finch writes a template to {config.SKILLS_DIR_HOME} "
                         "(or the project's .finch/skills) and opens it in your editor."),
               Item("_skill_import", "Import a skill file…", "action", lambda: None, lambda v: self._skill_req("import"),
                    desc="Copy an existing .md or .txt file (e.g. a Claude-style SKILL.md) in as a skill."),
               Item("_skill_edit", "Edit a skill…", "action", lambda: None, lambda v: self._skill_req("edit"),
                    desc="Open a skill in $VISUAL / $EDITOR. Built-in skills are copied to "
                         f"{config.SKILLS_DIR_HOME} first, and the copy is used from then on."),
               Item("_skill_delete", "Delete a skill…", "action", lambda: None, lambda v: self._skill_req("delete"),
                    desc="Delete one of your project or user skills. Built-ins can only be switched off.")]
        infos = T.skill_infos(self.app.tb.workdir)
        if not infos:
            out.append(Item("_h_none", f"No skills found (add .md files to {config.SKILLS_DIR_HOME})", "header",
                            lambda: None))
        heads = {"project": "Project (.finch/skills)", "user": f"User ({config.SKILLS_DIR_HOME})",
                 "built-in": "Built-in"}
        for scope, head in heads.items():
            group = [i for i in infos if i["scope"] == scope]
            if group:
                out.append(Item("_h_" + scope, head, "header", lambda: None))
            for i in group:
                out.append(Item(i["name"], i["name"], "bool", (lambda n=i["name"]: s.skill_on(n)),
                                (lambda v, n=i["name"]: s.set_skill(n, v)),
                                desc=f"{i['desc'] or '(no description)'}  ·  {i['path']}"))
        return out

    def theme_items(self):
        back = Item("_back", "‹ Back to General", "nav", lambda: "", target=GENERAL, desc=BACK_DESC)
        out = [back]
        for grp, names in themes.GROUPS.items():
            out.append(Item("_h_" + grp, grp, "header", lambda: None))
            for name in names:
                out.append(Item(name, name, "theme", lambda: self.s.theme,
                                lambda v, n=name: self.app.apply_theme(n), desc=themes.get(name)["desc"]))
        return out

    def soul_items(self):
        s = self.s
        wd = self.app.tb.workdir
        back = Item("_back", "‹ Back to General", "nav", lambda: "", target=GENERAL, desc=BACK_DESC)
        out = [back,
               Item("_soul_new", "Create a new soul…", "action", lambda: None, lambda v: self._soul_req("create"),
                    desc="Name it, Finch writes a template to ~/.finch/souls/<name>.md and opens it in your editor."),
               Item("_soul_edit", "Edit the active soul…", "action", lambda: None, lambda v: self._soul_req("edit"),
                    desc="Open the active soul in $VISUAL / $EDITOR (nano / vim fallback). "
                         "Built-in souls are copied to ~/.finch/souls first."),
               Item("_h_souls", "Souls", "header", lambda: None),
               Item("", "none", "soul", lambda: s.soul, lambda v: setattr(s, "soul", ""),
                    desc="No persona: Finch's built-in identity line only (smallest prompt).")]
        for sl in souls.list_souls(wd):
            out.append(Item(sl["name"], sl["name"], "soul", lambda: s.soul,
                            lambda v, n=sl["name"]: setattr(s, "soul", n),
                            desc=f"{sl['desc']}  ·  {sl['scope']} · ~{sl['tokens']} tokens per request · {sl['path']}"))
        return out

    def _sched_summary(self):
        jobs = SCH.load_jobs()
        n_on = sum(1 for j in jobs if j["enabled"] and j.get("next_run"))
        return f"{len(jobs)} job{'s' if len(jobs) != 1 else ''}" + (f", {n_on} active" if jobs else "")

    def schedule_items(self):
        jobs = SCH.load_jobs()
        back = Item("_back", "‹ Back to General", "nav", lambda: "", target=GENERAL, desc=BACK_DESC)
        out = [back,
               Item("_sched_new", "New scheduled job…", "action", lambda: None, lambda v: self._sched_req("new"),
                    desc="Choose when (one-off or recurring, with a live preview of the next runs), what Finch should "
                         "do, and the folder. Jobs run headless and keep a log of every run."),
               Item("_sched_daemon", "Background daemon", "bool", lambda: bool(SCH.daemon_pid()), self._toggle_daemon,
                    desc="On: jobs run even when no Finch window is open (same as `finch schedule start`). "
                         "Off: jobs run only while a Finch window is open. Only one job runs at a time either way."),
               Item("_h_jobs", f"Jobs ({len(jobs)})  ·  enter on a job for actions" if jobs
                    else "No jobs yet: create one above, or type /schedule <when> <task>", "header", lambda: None)]
        for j in jobs:
            flags = " · auto-approve" if j.get("yes") else ""
            last = j.get("last_summary", "").strip().splitlines()
            out.append(Item(j["id"], j["name"], "job", lambda: None,
                            desc=f"{j['prompt'][:160]}  ·  {j['workdir'].replace(os.path.expanduser('~'), '~')}{flags}"
                                 + (f"\n  last output: {last[-1][:150]}" if last else "")))
        return out

    def _prof_summary(self):
        profs = config.list_profiles()
        cur = next((p["name"] for p in profs if not config.profile_diff(self.s, p["data"])), None)
        n = sum(1 for p in profs if not p["builtin"])
        return (f"{n} saved" if n else "none saved") + f" + {len(profs) - n} built-in" * (len(profs) > n) \
            + (f", current: {cur}" if cur else "")

    def profile_items(self):
        profs = config.list_profiles()
        out = [Item("_back", "‹ Back to General", "nav", lambda: "", target=GENERAL, desc=BACK_DESC),
               Item("_prof_save", "Save current settings as a profile…", "action", lambda: None,
                    lambda v: self._prof_req("save"),
                    desc="Stores model, context, thinking, theme, soul, tricks, tools, skills and the rest of the "
                         f"General settings in {config.PROFILES_DIR}/<name>.json."),
               Item("_h_profs", f"Profiles ({len(profs)})  ·  enter on a profile to load, update or delete" if profs
                    else "No profiles yet: save one above, or type /profile save <name>", "header", lambda: None)]
        for p in profs:
            diff = config.profile_diff(self.s, p["data"])
            out.append(Item(p["name"], p["name"], "profile", lambda: None,
                            desc=(p["desc"] + "  ·  " if p["desc"] else "")
                                 + ("Matches the current settings." if not diff else
                                    "Differs from the current settings in: " + ", ".join(diff) + ".")
                                 + ("  ·  built-in: keeps your model, theme and other toggles"
                                    if p["builtin"] else f"  ·  {p['path']}")))
        return out

    def _prof_req(self, kind, name=None):
        self.prof_request = (kind, name)
        self.application.exit(result="profile")

    def _handle_prof_request(self):
        kind, name = self.prof_request
        try:
            if kind == "save":
                name = _ask(self.app, "Profile name (letters, digits, _ . -)")
                if not name:
                    self.flash = "cancelled"
                    return
                if os.path.exists(config.profile_path(name)) and choose(
                        self.app, f"Profile '{name}' exists. Overwrite it?",
                        [("no", "Keep the saved one"), ("yes", f"Overwrite '{name}' with the current settings")]) != "yes":
                    self.flash = "kept"
                    return
                config.save_profile(self.s, name)
                self.flash = f"saved profile '{name}'"
                return
            if config.is_builtin_profile(name):
                acts = [("load", "Load it (changes only the settings it lists)"),
                        ("update", "Save the current settings under this name (replaces the built-in for you)"),
                        ("cancel", "Back")]
            else:
                acts = [("load", "Load it (replaces the current settings)"),
                        ("update", "Update it with the current settings"), ("delete", "Delete…"), ("cancel", "Back")]
            act = choose(self.app, f"Profile '{name}'", acts)
            if act == "load":
                self.flash = self.app.load_profile(name)
                try:
                    self.models = self.app.backend.list_models()
                except Exception:
                    pass
            elif act == "update":
                config.save_profile(self.s, name)
                self.flash = f"profile '{name}' updated with the current settings"
            elif act == "delete":
                if choose(self.app, f"Delete profile '{name}'?",
                          [("no", "Keep it"), ("yes", f"Delete '{name}'")]) == "yes":
                    config.delete_profile(name)
                    self.flash = f"deleted profile '{name}'"
        except (EOFError, KeyboardInterrupt):
            self.flash = "cancelled"
        except ValueError as e:
            self.flash = str(e)

    def _toggle_daemon(self, on):
        self.flash = SCH.start_daemon()[1] if on else SCH.stop_daemon()

    def _sched_req(self, kind, jid=None):
        self.sched_request = (kind, jid)
        self.application.exit(result="sched")

    def _skill_req(self, kind):
        self.skill_request = kind
        self.application.exit(result="skill")

    def _soul_req(self, kind):
        self.soul_request = kind
        self.application.exit(result="soul")

    def _all(self, on):
        for k in TR.KEYS:
            self.s.set_trick(k, on)
        self.flash = "all tricks " + ("enabled" if on else "disabled")

    def _all_tools(self, on):
        for k in self._tool_keys():
            self.s.set_tool(k, on)
        self.flash = "all tools " + ("enabled" if on else "disabled (finish stays on)")

    def _all_skills(self, on):
        for n in self._skill_names():
            self.s.set_skill(n, on)
        self.flash = "all skills " + ("enabled" if on else "disabled")

    def items(self):
        return (self.general_items, self.trick_items, self.tool_items, self.skill_items, self.theme_items,
                self.soul_items, self.schedule_items, self.profile_items)[self.tab]()

    # ---------------- rendering ----------------
    def _selectable(self, items):
        return [i for i, it in enumerate(items) if it.kind != "header"]

    def render(self):
        items = self.items()
        sel = self._selectable(items)
        cur = self.cursor[self.tab] = min(self.cursor[self.tab], len(sel) - 1)
        cur_idx = sel[cur]
        out = [("class:sm.title", " ⚙  Settings  ")]
        for i, t in enumerate(TABS):
            out.append(("class:sm.tab.current" if i == self.tab else "class:sm.tab", f" {i + 1} {t} "))
            out.append(("", " "))
        bools = [it for it in items if it.kind == "bool"]
        if self.tab in (TRICKS, TOOLS, SKILLS) and bools:
            out.append(("class:sm.desc", f"   {sum(1 for it in bools if it.get())}/{len(bools)} on"))
        out.append(("", "\n\n"))
        try:
            size = self.application.output.get_size()
            rows, cols = size.rows, size.columns
        except Exception:
            rows, cols = 30, 100
        cols = max(cols, 20)
        it = items[cur_idx]
        wrap = max(30, cols - 4)
        desc = textwrap.wrap(it.desc or "", wrap) or [""]
        detail = textwrap.wrap(it.detail, wrap)
        help_text = ("  ↑↓ move · ←→ change · enter select/open · "
                     + " · ".join(f"{i + 1} {t}" for i, t in enumerate(TABS)) + " · tab next tab · esc save & close")
        # the list gets whatever the tab bar, description and help line (all of which may wrap) leave over
        lines = lambda frags: -(-len("".join(t for _, t in frags)) // cols)
        budget = (rows - lines(out) - 2 - len(desc) - (len(detail) + 1 if detail else 0)
                  - (1 if self.flash else 0) - -(-len(help_text) // cols))
        used = lambda t, h: (h + sum(1 for i in range(t, min(len(items), t + h)) if i and items[i].kind == "header")
                             + (t > 0) + (t + h < len(items)))
        height = min(len(items), max(6, budget))
        top = max(0, min(cur_idx - height // 2, len(items) - height))
        while height > 6 and used(top, height) > budget:
            height -= 1
            top = max(0, min(cur_idx - height // 2, len(items) - height))
        width = max(len(it.label) for it in items if it.kind != "header") + 2
        if top > 0:
            out.append(("class:sm.desc", "   ↑ more\n"))
        for i in range(top, min(len(items), top + height)):
            it = items[i]
            if it.kind == "header":
                out.append(("class:sm.group", f"\n  {it.label}\n" if i > 0 else f"  {it.label}\n"))
                continue
            selected = i == cur_idx
            out.append(("class:sm.cursor", " ❯ " if selected else "   "))
            out.append(("class:sm.selected" if selected else "class:sm.label", it.label.ljust(width)))
            out += self._value_frag(it)
            out.append(("", "\n"))
        if top + height < len(items):
            out.append(("class:sm.desc", "   ↓ more\n"))
        out.append(("", "\n"))
        out.append(("class:sm.value" if detail else "class:sm.desc", "".join(f"  {ln}\n" for ln in desc)))
        if detail:
            out.append(("class:sm.desc", "\n" + "".join(f"  {ln}\n" for ln in detail)))
        if self.flash:
            out.append(("class:sm.value", "  " + self.flash + "\n"))
        out.append(("class:sm.help", help_text))
        return out

    def _value_frag(self, it):
        if it.kind == "bool":
            return [("class:sm.on", "● on ")] if it.get() else [("class:sm.off", "○ off")]
        if it.kind in ("choice", "int"):
            return [("class:sm.value", f"‹ {it.fmt(it.get())} ›")]
        if it.kind == "action":
            v = it.get()
            return [("class:sm.desc", f"{v}  ↵" if v else "↵")]
        if it.kind == "locked":
            return [("class:sm.on", "● on "), ("class:sm.desc", "  always")]
        if it.kind == "nav":
            v = it.get()
            return [("class:sm.value", f"{v}  ›" if v else "")] if it.target else [("", "")]
        if it.kind == "soul":
            info = next((x for x in souls.list_souls(self.app.tb.workdir) if x["name"] == it.key), None)
            meta = f"  {info['scope']} · ~{info['tokens']} tok" if info else "  0 tok"
            mark = [("class:sm.on", "  ✓ active")] if (it.get() or "") == it.key else []
            return [("class:sm.desc", meta)] + mark
        if it.kind == "profile":
            p = next((x for x in config.list_profiles() if x["name"] == it.key), None)
            if not p:
                return [("", "")]
            d = p["data"]
            mark = [("class:sm.on", "  ✓ current")] if not config.profile_diff(self.s, d) else []
            if p["builtin"]:
                return [("class:sm.desc", f"built-in · soul {d.get('soul') or 'none'}")] + mark
            return [("class:sm.desc", f"{d.get('model') or '-'} · ctx {int(d.get('num_ctx') or 0) // 1024}K · "
                                      f"{d.get('theme', '-')} · soul {d.get('soul') or 'none'}")] + mark
        if it.kind == "job":
            j = SCH.find(it.key)
            if not j:
                return [("", "")]
            st, last = SCH.state_text(j), SCH.last_text(j)
            lcls = ("class:sm.on" if j.get("last_status") == "ok" else
                    "class:sm.off" if j.get("last_status") in ("failed", "timeout", "interrupted") else "class:sm.desc")
            return [("class:sm.value", f"{j['desc'][:34]:<36}"),
                    ("class:sm.desc" if st in ("paused", "done", "missed") else "class:sm.on", f"{st:<22}"),
                    (lcls, last)]
        if it.kind == "theme":
            sw = [(st, "■ ") for st in themes.swatch(it.key)]
            mark = [("class:sm.on", "  ✓ current")] if it.get() == it.key else []
            return sw + [("class:sm.desc", "  " + themes.get(it.key)["desc"])] + mark
        return [("", "")]

    # ---------------- actions ----------------
    def _cur_item(self):
        items = self.items()
        return items[self._selectable(items)[self.cursor[self.tab]]]

    def change(self, step, activate=False):
        it = self._cur_item()
        self.flash = ""
        if it.kind == "bool":
            it.set((not it.get()) if activate or step == 0 else step > 0)
        elif it.kind == "choice":
            it.set(_cycle(it.options, it.get(), step or 1))
        elif it.kind == "int":
            if activate:
                self.edit_request = it
                self.application.exit(result="edit")
                return
            opts = sorted(set(it.options) | {it.get()})
            it.set(_cycle(opts, it.get(), step))
        elif it.kind == "action" and activate:
            it.set(None)
        elif it.kind == "nav" and (activate or (step > 0 and it.target) or (step < 0 and not it.target)):
            self.goto(it.target)
        elif it.kind == "job" and activate:
            self._sched_req("job", it.key)
        elif it.kind == "profile" and activate:
            self._prof_req("actions", it.key)
        elif it.kind == "soul" and (activate or step):
            it.set(it.key)
            self.flash = f"soul set to {it.key or 'none'}"
        elif it.kind == "theme" and (activate or step):
            it.set(it.key)
            self._restyle()
            self.flash = f"theme set to {it.key} (esc to save & close)"

    def goto(self, tab):
        self.tab = tab
        self.flash = ""
        if tab != 0:
            self.cursor.setdefault(tab, 0)

    def _restyle(self):
        self.application.style = Style.from_dict(themes.pt_style_dict(self.s.theme))

    def run(self):
        kb = KeyBindings()

        def move(d):
            sel = self._selectable(self.items())
            self.cursor[self.tab] = (self.cursor[self.tab] + d) % len(sel)

        @kb.add("up")
        @kb.add("k")
        def _(e): move(-1)

        @kb.add("down")
        @kb.add("j")
        def _(e): move(1)

        @kb.add("pageup")
        def _(e): move(-8)

        @kb.add("pagedown")
        def _(e): move(8)

        @kb.add("tab")
        def _(e):
            self.tab = (self.tab + 1) % len(TABS)
            self.flash = ""

        @kb.add("s-tab")
        def _(e):
            self.tab = (self.tab - 1) % len(TABS)
            self.flash = ""

        for n in range(len(TABS)):
            @kb.add(str(n + 1))
            def _(e, n=n):
                self.goto(n)

        @kb.add("backspace")
        def _(e):
            self.goto(0)

        @kb.add("left")
        @kb.add("h")
        def _(e):
            self.change(-1)
            self._restyle()

        @kb.add("right")
        @kb.add("l")
        def _(e):
            self.change(1)
            self._restyle()

        @kb.add("space")
        @kb.add("enter")
        def _(e):
            self.change(1, activate=True)
            if self.application.is_running:
                self._restyle()

        @kb.add("escape")
        @kb.add("q")
        @kb.add("c-c")
        def _(e):
            e.app.exit(result="done")

        control = FormattedTextControl(self.render, focusable=True, show_cursor=False)
        self.application = Application(
            layout=Layout(HSplit([Window(control, height=Dimension(min=8), wrap_lines=True)])),
            key_bindings=kb, style=Style.from_dict(themes.pt_style_dict(self.s.theme)),
            full_screen=False, erase_when_done=True, mouse_support=False)
        self.application.ttimeoutlen = 0.05      # snappy esc without swallowing arrow / shift-tab sequences
        while True:
            self.edit_request = None
            self.soul_request = None
            res = self.application.run()
            if res == "sched":
                kind, jid = self.sched_request
                self.flash = new_job_wizard(self.app) if kind == "new" else job_actions(self.app, jid)
                if hasattr(self.app, "kick_scheduler"):
                    self.app.kick_scheduler()
                continue
            if res == "soul":
                self._handle_soul_request()
                continue
            if res == "skill":
                self.flash = skill_action(self.app, self.skill_request)
                continue
            if res == "server":
                pick = server_prompt(self.app)
                if pick:
                    try:
                        self.flash = self.app.set_server(pick[1], pick[0])[1]
                    except ValueError as e:
                        self.flash = str(e)
                    try:
                        self.models = self.app.backend.list_models()
                    except Exception:
                        self.models = [self.s.model] if self.s.model else []
                continue
            if res == "sysprompt":
                self.flash = edit_system_prompt(self.app)
                continue
            if res == "profile":
                self._handle_prof_request()
                self._restyle()
                continue
            if res == "edit" and self.edit_request is not None:
                it = self.edit_request
                try:
                    from prompt_toolkit import prompt
                    v = prompt(f"  {it.label} [{it.fmt(it.get())}] › ").strip().lower()
                    if v and it.parse:
                        it.set(it.parse(v))
                    elif v:
                        mult = 1
                        if v.endswith("k"):          # "64k" -> 65536
                            v, mult = v[:-1], 1024
                        it.set(int(float(v) * mult))
                except (ValueError, EOFError, KeyboardInterrupt):
                    self.flash = "invalid value"
                continue
            break
        config.save_settings(self.s)

    def _handle_soul_request(self):
        from prompt_toolkit import prompt
        kind = self.soul_request
        try:
            if kind == "create":
                name = prompt("  new soul name › ").strip()
                if not name:
                    self.flash = "cancelled"
                    return
                desc = prompt("  one-line description › ").strip() or "my custom soul"
                name, _ = souls.create(name, desc=desc)
                self.s.soul = name
                self.flash = edit_soul(self.app, name) + f" · soul set to {name}"
            elif kind == "edit":
                if not self.s.soul:
                    self.flash = "no active soul: pick one first"
                    return
                self.flash = edit_soul(self.app, self.s.soul)
        except (EOFError, KeyboardInterrupt):
            self.flash = "cancelled"


def edit_soul(app, name):
    """Open a soul in the user's editor; built-in souls are copied to ~/.finch/souls first.
    Returns a status message."""
    wd = app.tb.workdir
    info = souls.find(name, wd)
    if not info:
        return f"no soul named '{name}'"
    path = info["path"]
    if info["scope"] == "built-in":
        dst_dir = os.path.join(config.FINCH_HOME, "souls")
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, name + ".md")
        if not os.path.exists(dst):
            with open(path, encoding="utf-8") as src, open(dst, "w", encoding="utf-8") as out:
                out.write(src.read())
        path = dst
    return open_in_editor(path)


def open_in_editor(path):
    """Open a file in the user's editor. Returns a status message."""
    ed = souls.editor_cmd()
    if not ed:
        return f"no editor found (set $EDITOR). Edit the file directly: {path}"
    subprocess.call(ed + [path])
    return f"saved {path}"


def _pick_skill(app, title, scopes=("project", "user", "built-in")):
    infos = [i for i in T.skill_infos(app.tb.workdir) if i["scope"] in scopes]
    if not infos:
        return None
    return choose(app, title, [(i["name"], f"{i['name']:<18} {i['scope']:<9} {i['desc'][:60]}") for i in infos]
                  + [(None, "Back")])


def _pick_scope(app):
    return choose(app, "Where should the skill live?",
                  [("user", f"Your skills ({config.SKILLS_DIR_HOME}): every project"),
                   ("project", f"This project ({os.path.join(app.tb.workdir, '.finch', 'skills')})")])


def skill_action(app, kind, name=None):
    """Skills tab: run_skill_action with errors turned into the status message."""
    try:
        return run_skill_action(app, kind, name).replace("\n", " · ")
    except (ValueError, OSError) as e:
        return str(e)


def _edited(done, path):
    if not souls.editor_cmd():
        return f"{done.split(' saved')[0]}: no editor found, set $EDITOR or edit the file\n{path}"
    open_in_editor(path)
    return f"{done}\n{path}"


def run_skill_action(app, kind, name=None):
    """Create / import / edit / delete a skill. Returns "status[\npath]"; raises ValueError/OSError on failure."""
    wd = app.tb.workdir
    try:
        if kind == "create":
            name = name or _ask(app, "Skill name (letters, digits, _ . -)")
            if not name:
                return "cancelled"
            n = T.skill_slug(name)
            if any(i["name"] == n and i["scope"] != "built-in" for i in T.skill_infos(wd)):
                raise ValueError(f"skill '{n}' already exists (/skills edit {n})")
            desc = _ask(app, "One-line description (the model picks skills by it)")
            scope = _pick_scope(app)
            if not scope:
                return "cancelled"
            name, path = T.create_skill(name, desc, wd, project=scope == "project")
            return _edited(f"skill '{name}' added", path)
        if kind == "import":
            src = name or _ask(app, "Path to a .md or .txt file")
            if not src:
                return "cancelled"
            scope = _pick_scope(app)
            if not scope:
                return "cancelled"
            name, path = T.import_skill(src, wd, project=scope == "project")
            return f"skill '{name}' added\n{path}"
        if kind == "edit":
            name = name or _pick_skill(app, "Edit which skill?")
            if not name:
                return "cancelled"
            path = T.editable_skill(name, wd)
            return _edited(f"skill '{name}' saved", path)
        if kind == "delete":
            name = name or _pick_skill(app, "Delete which skill?", ("project", "user"))
            if not name:
                if not any(i["scope"] != "built-in" for i in T.skill_infos(wd)):
                    raise ValueError("no custom skills to delete (built-ins can only be switched off)")
                return "cancelled"
            if choose(app, f"Delete skill '{name}'?", [("no", "Keep it"), ("yes", f"Delete '{name}'")]) != "yes":
                return "kept"
            path, left = T.delete_skill(name, wd)
            return f"deleted skill '{name}'" + (f" (the {left} one is used again)" if left else "") + f"\n{path}"
    except (EOFError, KeyboardInterrupt):
        return "cancelled"
    return ""


def edit_system_prompt(app):
    """Edit the custom system prompt in the user's editor (multiline prompt if none). Returns a status message."""
    from .agent import SYSTEM
    s = app.s
    text = s.system_prompt or (SYSTEM if s.system_prompt_mode == "replace" else "")
    ed = souls.editor_cmd()
    try:
        if ed:
            fd, path = tempfile.mkstemp(prefix="finch-system-", suffix=".md")
            os.close(fd)
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                subprocess.call(ed + [path])
                with open(path, encoding="utf-8") as f:
                    new = f.read()
            finally:
                os.remove(path)
        else:
            from prompt_toolkit import prompt
            print("  no editor found ($EDITOR); type the prompt, esc then enter to finish")
            new = prompt("  › ", default=text, multiline=True)
    except (EOFError, KeyboardInterrupt, OSError) as e:
        return "cancelled" if not isinstance(e, OSError) else f"edit failed: {e}"
    new = new.strip()
    if new == (s.system_prompt or "").strip():
        return "system prompt unchanged"
    s.system_prompt = new
    if not new:
        s.system_prompt_mode = "builtin"
        return "system prompt cleared: using built-in"
    if s.system_prompt_mode == "builtin":
        s.system_prompt_mode = "append"
    return f"system prompt saved ({len(new)} chars, mode: {s.system_prompt_mode})"


def pick_theme(app):
    """/theme with no argument: ↑↓ preview live · enter apply · esc revert. Returns the chosen name or None."""
    names = [n for ns in themes.GROUPS.values() for n in ns]
    original = app.s.theme
    state = {"i": names.index(original) if original in names else 0}

    def render():
        out = [("class:sm.title", " Theme  "), ("class:sm.desc", "↑↓ preview · enter select · esc cancel\n")]
        for i, n in enumerate(names):
            grp = next(g for g, ns in themes.GROUPS.items() if n in ns)
            if themes.GROUPS[grp][0] == n:
                out.append(("class:sm.group", f"\n  {grp}\n"))
            sel = i == state["i"]
            out.append(("class:sm.cursor", " ❯ " if sel else "   "))
            out.append(("class:sm.selected" if sel else "class:sm.label", n.ljust(17)))
            out += [(st, "■ ") for st in themes.swatch(n)]
            out.append(("class:sm.desc", "  " + themes.get(n)["desc"]))
            if n == original:
                out.append(("class:sm.on", "  (current)"))
            out.append(("", "\n"))
        return out

    def preview(event):
        app.apply_theme(names[state["i"]])
        event.app.style = Style.from_dict(themes.pt_style_dict(names[state["i"]]))

    kb = KeyBindings()

    @kb.add("up")
    @kb.add("k")
    def _(e):
        state["i"] = (state["i"] - 1) % len(names)
        preview(e)

    @kb.add("down")
    @kb.add("j")
    def _(e):
        state["i"] = (state["i"] + 1) % len(names)
        preview(e)

    @kb.add("enter")
    @kb.add("space")
    def _(e):
        e.app.exit(result=names[state["i"]])

    @kb.add("escape")
    @kb.add("q")
    @kb.add("c-c")
    def _(e):
        e.app.exit(result=None)

    application = Application(
        layout=Layout(HSplit([Window(FormattedTextControl(render, focusable=True, show_cursor=False),
                                     height=Dimension(min=len(names) + 2 * len(themes.GROUPS) + 2))])),
        key_bindings=kb, style=Style.from_dict(themes.pt_style_dict(original)),
        full_screen=False, erase_when_done=True)
    application.ttimeoutlen = 0.05
    choice = application.run()
    if choice is None:
        app.apply_theme(original)
        return None
    app.apply_theme(choice)
    config.save_settings(app.s)
    return choice


def choose(app, title, options, hint="↑↓ move · enter select · esc cancel"):
    """Small inline picker. options: [(key, label)] -> chosen key or None."""
    state = {"i": 0}

    def render():
        out = [("class:sm.title", f" {title} "), ("", "\n"), ("class:sm.desc", f"  {hint}\n\n")]
        for i, (_, label) in enumerate(options):
            sel = i == state["i"]
            out += [("class:sm.cursor", " ❯ " if sel else "   "),
                    ("class:sm.selected" if sel else "class:sm.label", label), ("", "\n")]
        return out

    kb = KeyBindings()

    @kb.add("up")
    @kb.add("k")
    def _(e):
        state["i"] = (state["i"] - 1) % len(options)

    @kb.add("down")
    @kb.add("j")
    def _(e):
        state["i"] = (state["i"] + 1) % len(options)

    @kb.add("enter")
    @kb.add("space")
    def _(e):
        e.app.exit(result=options[state["i"]][0])

    @kb.add("escape")
    @kb.add("q")
    @kb.add("c-c")
    def _(e):
        e.app.exit(result=None)

    application = Application(
        layout=Layout(HSplit([Window(FormattedTextControl(render, focusable=True, show_cursor=False),
                                     height=Dimension(min=len(options) + 4), wrap_lines=True)])),
        key_bindings=kb, style=Style.from_dict(themes.pt_style_dict(app.s.theme)),
        full_screen=False, erase_when_done=True)
    application.ttimeoutlen = 0.05
    return application.run()


def server_prompt(app):
    """Pick the server type, then type its address. -> (backend, url) or None if cancelled."""
    s = app.s
    backend = choose(app, f"Model server · now {s.backend} @ {config.server_url(s)}", [
        ("ollama", f"Ollama                  {s.host}"),
        ("openai", f"OpenAI-compatible       {s.openai_base_url}   (llama.cpp, LM Studio, vLLM…)")])
    if backend is None:
        return None
    cur = s.openai_base_url if backend == "openai" else s.host
    try:
        return backend, _ask(app, f"{backend} server address", default=cur) or cur
    except (EOFError, KeyboardInterrupt):
        return None


def _ask(app, label, default="", validator=None, toolbar=None):
    """One prompt_toolkit question in the current theme. Raises EOFError/KeyboardInterrupt on cancel."""
    from prompt_toolkit import prompt
    return prompt(f"  {label} › ", default=default, validator=validator, validate_while_typing=False,
                  bottom_toolbar=toolbar, style=Style.from_dict(themes.pt_style_dict(app.s.theme))).strip()


def _when_tools():
    from prompt_toolkit.application.current import get_app
    from prompt_toolkit.validation import ValidationError, Validator

    def preview():
        txt = get_app().current_buffer.text
        if not txt.strip():
            return " e.g. in 10m · tomorrow 9am · friday at 17:00 · every 2h · daily at 9am · weekdays at 8:30 · cron 0 9 * * 1-5"
        try:
            sp = SCH.parse_when(txt)
            return " → " + sp["desc"] + " · next: " + ", ".join(SCH.fmt_time(t) for t in SCH.upcoming(sp))
        except ValueError as e:
            return " ✗ " + str(e)

    class WhenValidator(Validator):
        def validate(self, doc):
            if doc.text.strip():
                try:
                    SCH.parse_when(doc.text)
                except ValueError as e:
                    raise ValidationError(message=str(e))
    return preview, WhenValidator()


def new_job_wizard(app):
    """Guided job creation. Returns a status message."""
    from prompt_toolkit.validation import Validator
    preview, when_v = _when_tools()
    try:
        when = _ask(app, "When? (one-off or recurring)", validator=when_v, toolbar=preview)
        if not when:
            return "cancelled"
        task = _ask(app, "What should Finch do?",
                    toolbar=lambda: " Runs headless like `finch -p`: describe the task and where the result should go "
                                    "(a file, a summary...)")
        if not task:
            return "cancelled"
        isdir = Validator.from_callable(lambda t: os.path.isdir(os.path.expanduser(t.strip() or ".")),
                                        error_message="no such directory")
        wd = _ask(app, "Working directory", default=app.tb.workdir, validator=isdir)
        yes = _ask(app, "Auto-approve risky actions? [y/N]",
                   toolbar=lambda: " No (default): installs, deletes outside the project, etc. are denied, because "
                                   "nobody is there to confirm. The hard safety ring is always on.").lower()
        j = SCH.add_job(when, task, wd or app.tb.workdir, yes=yes.startswith("y"))
    except (EOFError, KeyboardInterrupt):
        return "cancelled"
    except ValueError as e:
        return f"not scheduled: {e}"
    msg = f"⏰ scheduled '{j['name']}' · {j['desc']} · next {SCH.fmt_time(j['next_run'])}"
    if not SCH.daemon_pid():
        msg += " · runs while a Finch window is open (or turn on the background daemon)"
    return msg


def _view_log(path):
    import shutil
    pager = osutil.split_cmd(os.environ.get("PAGER") or ("less" if shutil.which("less") else ""))
    if pager:
        less = os.path.splitext(os.path.basename(pager[0]))[0].lower() == "less"
        subprocess.call(pager + (["+G"] if less else []) + [path])
        return f"log: {path}"
    print(SCH.tail(path, 80))
    try:
        input("  (enter to return) ")
    except (EOFError, KeyboardInterrupt):
        pass
    return f"log: {path}"


def job_actions(app, jid):
    """Enter on a job in the Schedule tab. Returns a status message."""
    j = SCH.find(jid)
    if not j:
        return "job no longer exists"
    opts = [("run", "Run now"),
            ("toggle", "Pause" if j["enabled"] else "Resume"),
            ("log", "View last log" if j.get("last_log") else "View last log (no runs yet)"),
            ("prompt", "Edit task…"),
            ("when", "Change schedule…"),
            ("dir", "Change working directory…"),
            ("yes", f"Auto-approve risky actions: {'on → turn off' if j.get('yes') else 'off → turn on'}"),
            ("delete", "Delete…"),
            ("cancel", "Back")]
    title = f"{j['name']} · {j['desc']} · {SCH.state_text(j)}"
    act = choose(app, title, opts)
    try:
        if act in (None, "cancel"):
            return ""
        if act == "run":
            SCH.request_run(jid)
            return f"'{j['name']}' queued to run now; the result shows in the REPL when it finishes"
        if act == "toggle":
            jj = SCH.set_enabled(jid, not j["enabled"])
            return f"'{jj['name']}' " + ("resumed · " + SCH.state_text(jj) if jj["enabled"] else "paused")
        if act == "log":
            return _view_log(j["last_log"]) if j.get("last_log") else "no runs yet"
        if act == "prompt":
            t = _ask(app, "Task", default=j["prompt"])
            if t:
                SCH.update(jid, prompt=t)
                return "task updated"
            return "unchanged"
        if act == "when":
            preview, when_v = _when_tools()
            w = _ask(app, "When?", default=j["when"], validator=when_v, toolbar=preview)
            if w:
                jj = SCH.reschedule(jid, w)
                return f"'{jj['name']}' · {jj['desc']} · next {SCH.fmt_time(jj['next_run'])}"
            return "unchanged"
        if act == "dir":
            from prompt_toolkit.validation import Validator
            isdir = Validator.from_callable(lambda t: os.path.isdir(os.path.expanduser(t.strip())),
                                            error_message="no such directory")
            d = _ask(app, "Working directory", default=j["workdir"], validator=isdir)
            SCH.update(jid, workdir=os.path.abspath(os.path.expanduser(d)))
            return "working directory updated"
        if act == "yes":
            SCH.update(jid, yes=not j.get("yes"))
            return f"auto-approve {'off' if j.get('yes') else 'on'} for '{j['name']}'"
        if act == "delete":
            if choose(app, f"Delete '{j['name']}'?", [("no", "Keep it"), ("yes", f"Delete '{j['name']}' and its logs")]) == "yes":
                SCH.remove(jid)
                return f"deleted '{j['name']}'"
            return "kept"
    except (EOFError, KeyboardInterrupt):
        return "cancelled"
    except ValueError as e:
        return str(e)
    return ""

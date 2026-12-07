# Finch: project and session notes

*Session date: 2026-10-12. Project: `~/workspace/finch`*

## 1. What Finch is

Finch is a terminal agent harness for small local LLMs. It re-implements the harness tricks of
[Mingbird](https://github.com/Mingbird/Mingbird-agent) (v2.1.4, Apache-2.0). Mingbird has a Tkinter GUI and a web UI; Finch has a
Claude Code-style terminal UI instead (rich + prompt_toolkit).

The core idea, from Mingbird: small models (2–12B) usually know *what* to do but can't reliably
*execute* it step by step. Loops, empty turns, malformed tool calls, fake "done" claims and
destructive impulses are treated as **harness defects**, so the harness compensates for them.

### Quick start

```bash
cd ~/workspace/finch
export OLLAMA_HOST=http://0.0.0.0:11434     # rewritten to 127.0.0.1 for the client
.venv/bin/finch -m gemma4:12b               # interactive REPL
.venv/bin/finch -m gemma4:12b -p "task"     # headless, exit code 0 = finished
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest -q tests   # 44 tests, no backend needed
```

Useful flags: `-C dir`, `--ctx 65536`, `--think on|off|auto`, `--timebox 40m`, `--offline`,
`--resume [id]`, `-y` (auto-approve prompts; the hard safety rings stay on), `-v`.

## 2. Layout

| File | Responsibility |
|---|---|
| `finch/config.py` | Settings: defaults < `~/.finch/config.json` < env < CLI. `OLLAMA_HOST` normalisation. Atomic JSON writes. |
| `finch/llm.py` | Ollama `/api/chat` and OpenAI-compatible backends. Streaming, think tri-state, top-level `think`/`keep_alive`, 400 → retry without `think`, inline `<think>` splitter, cancellation. |
| `finch/tools.py` | Tool schemas and the `ToolBox` executor. Covers the crawl guard, clobber guard, `Rollback` (backups, trash, undo), auto-repair, bash snapshot, output slimming, aliases, web, memory, skills and artifact checks. |
| `finch/safety.py` | Safety rings 1–3 (`Gate`) with a human-confirmation callback. |
| `finch/heuristics.py` | Q&A/task classifier, category routing, text tool-call salvage, test guard, edit-convergence guard, timebox parsing, token estimates. |
| `finch/agent.py` | `Session` persistence and the `Agent` loop. Anti-loop ladders, empty-turn ladder, finish gates, tiered compaction, error recovery. |
| `finch/mcp.py` | Dependency-free stdio MCP client. Tools are exposed flat as `server.tool`, with a manifest cache. |
| `finch/ui.py` | `TerminalUI` (live spinner, `●`/`⎿` tool lines, diffs, todo checklist, permission panel) and the headless `PlainUI`. |
| `finch/cli.py` | REPL, slash commands, `@file` mentions, `!shell`, headless mode. |
| `finch/tricks.py` | Registry of the 41 toggleable tricks (key, group, label, description) and ablation aliases. |
| `finch/themes.py` | 7 colour themes: rich styles + prompt_toolkit styles, swatch helpers. |
| `finch/settings_menu.py` | `/settings`: inline prompt_toolkit app with General · Tricks · Theme · Soul · Schedule tabs, plus the job wizard and `choose()` picker. |
| `finch/scheduler.py` | Task scheduler: schedule phrase parser + 5-field cron engine, file-locked job store (`~/.finch/schedule/jobs.json`), runner `tick()`, per-run supervisor (`finch schedule exec`), daemon, `finch schedule …` CLI. |
| `finch/souls.py`, `finch/builtin_souls/` | SOUL.md personas: discovery (project > user > built-in), frontmatter parsing, create/edit, injection text. |
| `finch/skills/*.md` | Built-in skills: bug_fix, test_driven, python_project, web_research, data_analysis, code_review, explore_codebase, long_input, long_output, multi_file_change, bulk_files, delegate. |
| `scripts/pty_drive.py` | Dev tool: drives the REPL in a pty (pexpect + pyte, answers CPR) and prints the screen. Use it to verify menus/toolbars. |
| `CLAUDE.md` | Local only (gitignored). Short orientation for Claude: commands, layout, invariants, gotchas, how this user works. |
| `finch/osutil.py` | Every OS difference: shell choice and argv, process groups / tree kill, pid liveness, file lock, retried `os.replace`, console decoding, python discovery, UTF-8 child env. |
| `tests/test_harness.py` | 162 tests, including a scripted `FakeLLM` that drives the full loop. |

Runtime state lives in `~/.finch/`: `config.json`, `sessions/`, `memory.json`, `mcp.json`, `skills/`,
`cache/`, `history` and `schedule/` (jobs.json, logs/, daemon.pid, daemon.log, busy/). Per-workdir state lives in `<workdir>/.finch/`: `backups/`, `trash/` and `sources/` (fetched web pages).

## 3. Mingbird mechanisms → Finch

| Mechanism | Behaviour |
|---|---|
| Flat prefill | 9 core tools with minimal schemas. Category tools (file/code/web/memory/mcp) are routed by keywords. Advanced tools load via `enable_tools`; a known-but-unloaded tool is auto-loaded instead of refused. |
| Q&A/task layering | Questions get a chat prompt and read-only tools, answer once and stop. Mutating calls are blocked in chat mode. Short follow-ups continue an in-progress task. |
| Anti-loop ladder | Identical consecutive call blocked (≤3×). 5-in-a-row nudge. 8 in a row with 4 identical signatures → tool disabled. A disabled tool called 3× → nudge; 10× → context hard reset. |
| Failure ladder | 3 consecutive failures of one tool → strategy hint. For `edit_file` the tool is disabled and whole-file rewrites are required. |
| Research / todo guards | Only *repeated identical* queries count. Planning plus ticking is legitimate; 15 todo calls without work → disabled. |
| Shotgun-edit guard | 4 successful edits to one file without converging → root-cause hint (at most 2 per file, never disables). |
| Empty-turn ladder | Nudge at 3; hard reset (task + plan + file listing) at 6, at most 3 times; then a graceful stop. An unclosed `<think>` counts as empty. |
| Truncation feedback | `done_reason=length` with nothing useful → "skeleton with create_file, then append_file". |
| Stall feedback (Finch) | No data for `stream_timeout` (a huge tool call: Ollama streams nothing while one is written) → "write it in pieces", line budget shrinking per repeat, no back-off. |
| Format-leak salvage | JSON, ```json fences, `<tool_call>`, gemma `call:name{…}`, `<\|"\|>` placeholder quotes, bare `finish(summary="x")`. Loose salvage: name under `action`/`function`/`tool`, flat args, Python literals. |
| Finish gates | Fake finish → test guard → claimed files exist → plan-named files exist → plan ticked → one-time re-injection of the original task. Every gate is capped so none can deadlock. |
| Test guard | The harness runs pytest itself and feeds back the exact `file:line` and `E` line. Falls back to unittest, then skips if Python is missing. |
| Rollback ring | Backup before every write, including shell in-place edits (null and fd-copy redirects ignored). Trash instead of delete. Clobber guard (an existing file over 300 B can't be overwritten with less than 50% of its size without `replace=true`). `/undo`. |
| Auto-repair | A `.py` file that fails to compile because of literal `\n` gets unescaped, and the change is kept only if it then compiles. |
| Crawl guard v2 | Byte budget of 2× file size (clamped 64KB–512KB). It never refuses; past the budget it throttles to 2000 chars per read and suggests a script. |
| Tiered compaction | Triggered by both the preflight estimate and `prompt_eval_count`. 60% → truncate old tool outputs; 75% → summarise; 90% → full rebuild. Tiers re-arm when usage drops; overflow errors force a full rebuild. |
| Server recovery | Repeated 500s → compact and inject a path-breaking message; exponential backoff; optional `FINCH_OLLAMA_RESTART_CMD`. `keep_alive=30m`. Bash runs in its own process group and the whole group is killed on timeout. |
| Safety rings | ① irreversible ops refused · ② uninstalls and system changes ask (denied when unattended), recursive delete only inside the workdir · ③ out-of-workdir paths and sensitive files ask; sensitive writes are always refused · ④ rollback. |
| Small-model protocol | For models ≤4B: edit_file disabled up front, bash output trimmed to the tail, shell-vs-python hint. |
| Other | Timebox nudges at 50/75/90%, images via `read_file` or `@img`, skills, memory, MCP, `FINCH.md` project notes, ablation switches (`FINCH_ABLATION`). |

### Deliberate deviations from Mingbird
- **Interactive "?" hand-back:** in the REPL, a task reply ending in "?" goes back to the user. Headless mode keeps "Continue:".
- **Prose delivery accepted:** once every finish gate has passed and the self-check has been shown, a text reply counts as the delivery. This was added after a live loop (see §5).
- **Fake-finish gate is relaxed** when the summary or a recent answer is substantial (analysis tasks).
- **Narrower backslash unescaping in bash:** only runs of 2+ backslashes are unescaped, so legitimate `\n` in printf/sed survives. Edits try the exact text first, then the unescaped variant.
- **`rm -rf /` matching is anchored:** Mingbird's substring match also blocked `rm -rf /tmp/x`. Finch blocks only the root or home itself.
- **State locations:** plans live in the session, not `todo.json`; backups go to `.finch/backups/`, not `file.bak`.
- **Defaults:** context is 32K, not 128K. `read_file` reports truncation instead of silently cutting at 6000 chars.

### Not ported
Parallel sub-agent dispatch (off by default in Mingbird; Finch has serial, model-initiated subagents instead, see "Follow-up: subagents"), voice input, GUI-only features, HTTP MCP transports.

## 4. Environment facts discovered

- Ollama 0.40.1 runs on the **Windows host** (WSL2 guest reaches it at 127.0.0.1:11434). No `nvidia-smi` in WSL.
- gemma4:12b: 11.9B Q4_K_M. Capabilities: tools, thinking, vision, audio. Native tool calls work, thinking is on by default, and generation runs at about 35 tok/s.
- Other installed models: lfm2.5-8b-a1b, refinedtoolcallv5-3b, hermes3:3b, functiongemma, granite4:350m, llama3.1:8b, qwen2.5-coder:14b.
- **System pytest is broken:** `~/.local/.../anyio/pytest_plugin.py` imports `_pytest.scope`, which pytest 6.2.5 doesn't have. ROS (`/opt/ros/iron`) on `PYTHONPATH` adds more plugins. Workaround: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, which Finch now applies automatically in the test guard.
- `python` is not on PATH, only `python3`.

## 5. Session log

1. Cloned Mingbird and read `ollama_agent.py` in full: tools, five-ring safety, crawl guard, auto-repair, `agent_loop` ladders and gates, compaction, salvage parser.
2. Tested gemma4:12b tool calling directly: one native call, 16s including model load.
3. Created a venv with rich, prompt_toolkit, requests and bs4, then wrote the package (config, llm, safety, tools, mcp, heuristics, agent, ui, cli, skills).
4. **First live run** (stats.py + tests): the harness worked, but the model stalled on the broken system pytest. Added plugin-crash detection to the test guard and a `run_bash` hint.
5. Unit tests caught two bugs:
   - `auto_repair` used `py_compile(cfile=os.devnull)`, which always throws, so every repair was reverted. Switched to `compile()`.
   - `"rm -rf /"` as a substring blocked `rm -rf /tmp/x`. Replaced it with an anchored regex.
6. **Second live run:** the plan nudge, truncation feedback (a 388s thinking spiral hit the 8192 cap), the plugin hint, the test guard (11 passed) and the self-check all fired. Then the model kept answering the self-check in prose and was pushed with "Continue:" indefinitely, so I added the "prose after gates = delivery" rule plus a test.
7. UI fixes: prompt_toolkit CPR warning suppressed, failed command previews show the tail of the output, notices strip duplicated emoji and truncate long nudges.
8. **Interactive pty run:** "hi, who are you?" got a one-line chat-mode answer in 6s. The Fibonacci task went todo → write → run → tick → self-check → done in 44s.

Final state: **44/44 tests pass**, and both headless and interactive modes have been verified live with gemma4:12b.

### Follow-up session: themes, settings, toggleable tricks

1. **Tricks registry** (`tricks.py`): every Mingbird mechanism got a key. `Settings.on(key)` is checked at
   each site in agent/tools/safety. `unsafe` became an alias for `behaviour_tiering` off (the legacy
   config key is migrated). `FINCH_ABLATION` accepts trick keys or Mingbird's ablation names. A test checks that
   every key is referenced in the code. The hard safety ring is intentionally not toggleable.
2. **Themes** (`themes.py`): claude (default), ocean, forest, dracula, solarized-light, high-contrast and mono.
   The UI now uses named styles only (`output`, `rule`, `diff.add`, `bullet`, …). The prompt, toolbar and
   completion menu follow the theme through a prompt_toolkit `DynamicStyle`.
3. **Settings menu** (`/settings`): General (model, theme, thinking, ctx, output cap, temperature,
   keep_alive, command timeout, routing, timebox, offline, verbose, force English), Tricks (32 toggles; 33 since the stream-loop guard
   in 7 groups, plus enable-all / disable-all) and Theme (swatches, live preview). Saved on close.
   Also `/theme`, `/tricks`, and a `--theme` CLI flag.
4. Fixes found along the way:
   - Real `prompt_eval_count` now feeds compaction (before, only the estimate did) and resets after each compaction.
   - Theme swatches crashed on rich colour names (`bright_yellow`); fixed with a converter plus a test.
5. Verification: 66 tests pass. Pty-driven walkthrough of all three settings tabs and `/tricks`. Live gemma4:12b run
   (think off) took 48s, with the env hints, plan nudge, test guard and self-check all firing.

### Follow-up: more themes (incl. Hermes Agent)

- Read `hermes_cli/skin_engine.py` and `agent/display.py` from NousResearch/hermes-agent for the real palettes
  and glyphs. Added **hermes** (the default gold skin: ☤ bullet, `┊` tool rail, kawaii spinner faces and
  its thinking verbs), plus Hermes's **ares**, **poseidon**, **charizard** and **slate** skins with their glyphs and verbs.
- Added editor palettes: **nord, gruvbox, tokyo-night, catppuccin (mocha), monokai, rose-pine**. 18 themes in total.
- Themes can now set **glyphs** (bullet, result rail, prompt symbol, logo, spinner faces/verbs) via
  `themes.glyph()`, not just colours. A `_palette()` helper builds a theme from a compact palette, and a
  `menu_sel_fg` option keeps completion-menu selections readable on dark selection colours.
- `/theme` and the Theme tab group the themes as Finch / Hermes Agent / Editor palettes. 89 tests pass.

### Follow-up: SOUL.md

- Modelled on Hermes Agent's `SOUL.md` (a global persona file). Finch's version is **switchable**: a setting
  `soul` (persisted, `--soul`, `FINCH_SOUL`) names the active soul. Its body (frontmatter stripped, max 4,000 chars)
  goes at the top of both the task and chat system prompts as `# Soul (<name>)`, followed by `# Instructions` and a
  note that the task rules still apply.
- Lookup order: project `.finch/souls/` > `~/.finch/souls/` > built-in. `.finch/SOUL.md` and `~/.finch/SOUL.md` show up as
  "project" and "personal". Built-in souls: concise, mentor, careful, friendly, pirate.
- UI: a Soul tab in `/settings` (select, "Create a new soul…", "Edit the active soul…" via `$VISUAL`/`$EDITOR`,
  falling back to nano/vim), the `/soul` command family, and the soul shown in the banner, toolbar and `/status`. Each soul's
  token cost is shown because it's paid on every request.
- Verified: 93 tests pass. Terminal walkthrough of the Soul tab, `/soul new|list|<name>` and creating a soul from the menu.
  gemma4:12b with the pirate soul answered "Ahoy there, matey! I be Finch…".

### Follow-up: repo restore

- The `finch/` package directory had been replaced by a clone of `github.com/EonBoop/Finch` (only `.git`, `LICENSE`,
  `README.md`). Finch's own agent was not involved (that session only ran `git remote -v` and `git branch`).
- Rebuilt by replaying every Write/Edit/patch-script from the Claude Code session transcript into a staging dir. Verified:
  README, NOTES and pyproject.toml matched the surviving copies byte for byte, and all 93 tests passed.
- The git repo was moved from the package dir to the project root (`LICENSE` to the root, the repo's README tagline merged
  into README.md, `.gitignore` added) and committed as `d67560b` on top of "Initial commit". Not pushed.

### Follow-up: task scheduler

- `finch/scheduler.py` (no UI) plus UI in cli.py / settings_menu.py. One-off and recurring jobs; schedule phrases are parsed
  to `once` (timestamp), `interval` (seconds) or `cron` (5-field, own engine, dom/dow OR-semantics like cron).
- Design choices:
  - Jobs run as `finch -p` subprocesses, so they get the full harness and headless mode's unattended safety
    (risky actions denied unless the job has `yes`).
  - Every run has its own supervisor process (`python -I -m finch schedule exec <id>`, new session). It enforces the
    hard timeout (killpg), writes the log and records the result, so closing the window that launched it doesn't
    orphan the record.
  - Runners (any REPL's background thread every 15 s, and/or the daemon) only call `tick()`. That claims the next
    due job under an `fcntl` lock on `schedule/.lock` and starts nothing while any job is running, so there are no
    double runs and only one job runs at a time across processes.
  - A dead runner's pid gets the job marked `interrupted` (zombies count as dead via /proc state).
  - Interactive tasks write `schedule/busy/<pid>`, and due jobs wait for them (max 30 min).
  - Missed runs: recurring jobs catch up once, then re-anchor to now. One-offs run if less than 24 h late, else
    they're marked `missed`.
- UI:
  - The Schedule tab (tab 5) has "New scheduled job…" (wizard with a live preview of the next runs in the bottom
    toolbar), a Background daemon toggle, and job rows. Enter on a row opens the actions picker (`choose()` helper).
  - `/schedule` commands: `<when> <task>` splits on the longest leading phrase that parses, or on ` -- `.
  - The toolbar shows "⏰ next/running job · N new results". Finished-job notices with the last output lines
    appear before the next prompt. `/status` has a scheduler line.
- Bugs found while testing:
  - `python -m finch` puts the cwd on sys.path. Started from `~/workspace`, it imported the project folder `finch/`
    as a namespace package and crashed. All spawned processes now use `python -I`, and the daemon runs with
    `cwd=~/.finch/schedule`.
  - **Pre-existing:** `main()` set `PROMPT_TOOLKIT_NO_CPR=1` (added earlier to silence a CPR warning under pyte).
    prompt_toolkit only draws bottom toolbars once the renderer height is known, which needs CPR, so **the REPL
    status bar was never visible**. Removed. The pty driver now answers CPR like a real terminal.
  - ui.notice truncates long messages at the first ":" past 160 chars, which cut times like 13:44. Scheduler messages
    are now short, with details on a dim second line.
- Verified:
  - 132 tests pass (39 new: phrase parsing, cron edge cases incl. leap day/year rollover/dom-dow OR, split, store
    lifecycle, tick claiming/serialisation/reaping/missed/busy deferral/run-now, real supervisor execution ok/failed/
    timeout, CLI dispatch).
  - Live with gemma4:12b: `finch schedule run` wrote stamp.txt. The daemon ran a 2-minute recurring job and a one-off
    poem job in order (the one-off waited for the running job).
  - pty walkthrough: `/schedule <when> <task>`, list, Schedule tab, the job actions picker, the wizard with live
    preview and error, and result notices appearing in the REPL while the daemon was also running.

### Follow-up: stream-loop guard

- New trick `stream_loop_guard` (Anti-loop). `repeat_detect` only catches the same reply two turns in a row; this one catches a
  model that degenerates *inside* one generation, in the answer text or in the reasoning channel, until it burns the token cap.
- Detection (`heuristics.find_repeat` / `RepeatWatch`): the streamed tail is one unit repeated back to back (≥16 chars; 5 reps
  for units under 40 chars, 3 above; units with <6 distinct characters, such as `-----`, never count). Checked every 80
  streamed chars from the `on_token` / `on_think` callbacks, which raise `Looping`; both backends close the response on the way
  out. Tool-call arguments are not streamed through the callbacks, so a long legit `create_file` is never inspected.
- Recovery ladder in `Agent._loop` (the partial output is dropped, not added to the context): 1st/2nd hit → user-role nudge that
  quotes the loop and demands one concrete action, and the next 2 calls run with `overrides` (temperature 0.9, repeat_penalty
  1.15, and `think: false` if the loop was in the reasoning). 3rd hit → `snapshot_reset`. 4th → stop the turn. The counter clears
  after 3 clean model turns.
- `chat()` of both backends takes `overrides` (OpenAI maps repeat_penalty to `frequency_penalty`). Test fakes need the kwarg;
  the agent only passes it when it is set.
- Verified: 137 tests (5 new: detector, streaming watch, nudge+boost, reset→stop, trick off); live gemma4:12b task unaffected;
  `think: false` override confirmed against Ollama. A real degenerate loop was not reproduced live.

### Follow-up: partial-read gate

- New trick `partial_read_gate` (Finish gates). A pasted run showed the model read a file ("194 lines · truncated"), then
  summarised it with invented generic content. `read_file` already says "[truncated…]", but small models ignore a note
  inside a tool result.
- `ToolBox.partial` records which line ranges of each file the model has actually seen (a cut-off last line does not count).
  `unread_parts()` merges them and returns files with unseen lines plus the first unseen line. A `run_bash` command that
  names the file removes it from the list (a script is how big files get processed whole).
- `Agent._partial_read_nudge` runs first in `_finish_gates` (before the Q&A shortcut) and on the Q&A text-answer path.
  It queues a user-role nudge listing the files, the unseen line counts and where to continue, and suggests a script for
  binary files (xlsx/docx/pdf are read as text, so they come back as junk). Capped at 2 per turn so it can never deadlock.
- The extraction itself is the next follow-up (below).
- Live gemma4:12b on a 68 KB CSV: truncated read → the gate challenged the first prose answer; after the model counted with a
  script (run_python or `grep -c` via run_bash) it was not nagged again and gave the right count. A first live run used a file
  under the read cap (nothing truncated, correctly no gate), and a second showed `run_python` was missing from the
  script exemption (fixed). Separate, pre-existing: after a prose answer gemma keeps replying "I understand…" to the
  CONTINUE nudge instead of calling finish, until `repeat_detect` ends the turn.
- Verified: 144 tests at the time (7 new: coverage tracking, bash and run_python scripts count, gate rejects then allows, trick off).

### Follow-up: office / PDF extraction

- New trick `office_extract` (Output repair). `read_file` used to decode xlsx/docx as latin-1 zip bytes, so the model summarised
  noise (the original pasted failure). `finch/docs.py` now returns text: xlsx/xlsm (shared strings incl. rich text, inline
  strings, booleans, gaps kept as empty columns, date detection from `cellXfs`/`numFmt`, one `## Sheet:` block each, every line
  prefixed with its real row number), docx (headings as `#`, tables as `| a | b |`), pptx (slides in numeric order plus notes), pdf
  (`pypdf` if importable, else the `pdftotext` binary, else an error that says what to install). Stdlib only, no new dependency.
  Parsed text is cached by mtime so ranged reads don't re-parse. Legacy .xls/.doc/.ppt return a LibreOffice conversion hint.
- The extracted text flows through the normal `read_file` path, so line ranges, the 6000-char cap, the crawl guard and the
  partial-read gate all apply unchanged.
- Discoverability was the real catch: with only the extractor, gemma ignored `read_file` and wrote pandas/openpyxl scripts that
  failed on missing modules. Two fixes: `read_file`'s description advertises office support only while the trick is on
  (`Agent._tool_def`), and a `ModuleNotFoundError` for openpyxl/pandas/xlrd/docx/pptx/PyPDF2/pypdf/fitz/pdfplumber appends a hint
  to use `read_file` (`env_hints`).
- Bug found by the tests: `ElementTree.clear()` drops attributes, so row numbers were read after clearing and drifted.
- Verified: 152 tests; extractor on real Excel/Word files (CMSIS spec sheet: 62 rows, multi-column); live gemma4:12b read the
  xlsx via `read_file` and quoted the correct cells. Not verified: PDF (neither pypdf nor pdftotext is installed here, only the
  error path is tested), xlsx files with merged/hidden sheets or password protection.

## 6. Ideas / open items

- Scheduler: desktop notifications on job completion (notify-send / Windows toast from WSL); an agent tool so the model can
  schedule follow-ups itself; per-job model pinning in the wizard; check whether WSL keeps the daemon alive after the last
  terminal closes (untested; Windows Task Scheduler running `wsl … finch schedule tick` is a possible fallback).

- Parallel sub-agent dispatch: serial `spawn_agent` exists now ("Follow-up: subagents"). Parallel only pays off with
  `OLLAMA_NUM_PARALLEL>1` or several backends, and needs per-child workdirs or file locking first.
- Esc-to-interrupt (currently Ctrl+C) and expandable tool output (currently `/verbose`).
- HTTP/SSE MCP transport.
- Consider `/think off` as the default for gemma4 on simple tasks; thinking spirals cost minutes.
- Benchmark Finch vs Mingbird on a few LRAB tasks to validate parity.
- `prompt_eval_count` semantics under Ollama prompt caching should be verified; the ctx% display relies on it.

## Follow-up: thinking off works on any model

- The `think` setting was only reliable on gemma4: the OpenAI-compatible backend ignored it, gpt-oss ignores boolean `think`
  on Ollama, and models that think regardless of the flag still streamed their reasoning.
- `llm.py`: Ollama sends `"low"` for off on gpt-oss (`_think_field`); the OpenAI backend sends `reasoning_effort` ("none"/"medium"),
  retrying once without it on HTTP 400. When think is off, any thinking (channel or inline `<think>`) is dropped from the UI and the message.

## Follow-up: OS agnostic (Linux, macOS, Windows)

Goal: run Finch natively on Windows as well as Linux without configuration. All platform branching now lives in
`finch/osutil.py`; no other module tests `os.name`.

| POSIX-only before | Now |
|---|---|
| `run_bash` / `!cmd` hardcoded `/bin/bash` | `osutil.shell_path()`: bash on POSIX; on Windows Git Bash > PowerShell > cmd. `System32\bash.exe` and WindowsApps are skipped (that is the WSL launcher: commands would run on a different machine). `FINCH_SHELL` overrides. The system prompt names the shell (`shell: {shell}`), plus a one-line syntax hint for PowerShell/cmd. |
| `start_new_session` + `os.killpg` | `new_group`/`hidden_group`/`detached` Popen kwargs and `kill_tree` (`taskkill /F /T` on Windows). `run_bash` children get their own hidden console on Windows, so a code page change or ctrl+c in the child never reaches the REPL's console. |
| `fcntl.flock` on the job store | `osutil.lock`/`unlock` (`msvcrt.locking` on Windows). `os.replace` is retried (Windows refuses while a reader has the file open) and `scheduler._read` retries `PermissionError`. |
| `os.kill(pid, 0)` + `/proc/<pid>/stat` | `osutil.pid_alive`: on Windows `OpenProcess` + `GetExitCodeProcess` through ctypes. On Windows **`os.kill(pid, 0)` terminates the process**, so it is never called there. |
| Daemon stopped by SIGTERM | `stop_daemon` also writes `schedule/daemon.stop`, which the daemon polls every 0.5 s (Windows can't deliver SIGTERM to another process); SIGTERM is still sent on POSIX. A hard terminate is the fallback after 4 s. |
| Locale encodings | Children get `PYTHONUTF8=1` (`osutil.child_env`): without it, a job's log redirected on Windows is cp1252 and crashes on `✓`. Finch's own redirected stdout/stderr switch to UTF-8 (`utf8_stdio`). PowerShell/cmd are told to emit UTF-8 (PowerShell 5.1 otherwise turns `✓` into `√`). Output that isn't UTF-8 is decoded with the OEM code page on Windows. |
| `python3` everywhere | `osutil.find_python()` skips the Microsoft Store stub, which opens the Store instead of running anything. Hints say `python` on Windows (`osutil.PY`). |
| `$EDITOR.split()`, nano/vim only | `osutil.split_cmd` (an unquoted `C:\Program Files\...` path works); Notepad on Windows. |
| MCP `command: npx` | Resolved with `shutil.which`, because on Windows it is `npx.cmd`, which `Popen` won't find by name. |
| Safety | `cd C:\` / `Set-Location D:` / `pushd \` count as leaving the workdir, and backslashes count as path separators in the delete-glob and in-place-edit snapshot checks. |

- Verified on this machine: 162 tests on Linux **and natively on Windows** (Windows Python 3.11 from WSL, scratch venv in
  `%TEMP%`). On Windows: shell detection picked Git Bash rather than the WSL launcher, and python detection picked Python 3.11
  rather than the Store stub. A live gemma4:12b task wrote code and ran `python -m unittest` through Git Bash. `finch schedule
  start/status/stop` worked. A scheduled job ran end to end (detached supervisor, hidden child, UTF-8 log). PowerShell and cmd
  fallbacks returned `✓ é` intact and tree-killed on timeout. Linux: live gemma4:12b run and pty snapshot (`!cmd`) unchanged.
- Not verified: the interactive REPL in a real Windows console (prompt_toolkit supports it, but it can't be driven from WSL),
  macOS, and PowerShell 7 (`pwsh`, not installed here; same code path as 5.1). `scripts/pty_drive.py` stays Linux-only (pexpect).
- Tests that assumed Linux were made portable: `encoding="utf-8"` on reads, `sys.executable` instead of `python3`/`true`.

## Follow-up: toggleable tools and skills

Goal: every tool and skill can be switched on and off from `/settings`, like the tricks.

- `config.Settings`: `tools_off` (built-in names and `"mcp:<server>"`) and `skills_off` lists, persisted;
  `tool_on(name)` (a flat MCP tool `server.tool` follows its server) and `skill_on(name)`. Lists of what's *off*,
  so new tools and skills default to on. `LOCKED_TOOLS = ("finish",)`: the finish gates hang off it, so like the
  hard safety ring it isn't switchable (`set_tool` ignores it).
- Enforced at every entry: `agent.tool_surface` (task, chat and no-flat-prefill surfaces, MCP defs), the agent's
  dispatch (an off tool is refused before auto-enable, so it's never loaded on the fly), `_enable_tools` (reports
  "turned off by the user" and doesn't lift the ban the way it lifts anti-loop bans), and `ToolBox.run`
  after alias mapping (covers `batch_tools`, `bash`→`run_bash`, salvaged calls) plus `t_mcp_call`.
- Not a trick: tricks are harness mechanisms; these switch off capabilities. They don't go in `tricks.TRICKS`.
- Prompt cost: `enable_tools` advertises only the advanced tools that are on (`tools.enable_tools_def`); with nothing
  off it returns the original def, so the default prompt is byte-identical. The `skills` tool leaves the surface
  when every skill is off.
- Skills: `tools.skill_infos()` returns name/desc/scope/path with project > user > built-in precedence, used by the
  Skills tab, `/skills list`, and the `skills` tool (`list_skills`/`load_skill` take the off list).
- Settings tabs are now General · Tricks · Tools · Skills · Theme · Soul · Schedule; tab indices are named
  constants (`settings_menu.TOOLS` …) and `cli.open_settings` takes a tab name, so nothing hardcodes a number.
  A `locked` item kind renders `finish` as "● on always". `/tools` and `/skills` with no argument open their tab,
  and keep `list` / `<name> on|off` / `all on|off` forms (`App.toggle_command`).
- Known limitation: the anti-loop nudges name tools ("write it with create_file", "run_bash: python …") whether or not
  they're on. A model with those tools off is told to use the tool, then refused with "turned off by the user".
- **Test hazard fixed:** the `finch_home` fixture didn't patch `config.CONFIG_FILE` (or `SKILLS_DIR_HOME`), so any test
  calling `save_settings` wrote the developer's real `~/.finch/config.json`. That happened once in this session, it
  reset the user's model/theme/think and had to be restored by hand. The fixture now patches both.
- Verified: 171 tests (9 new); pty walkthrough of the Tools tab (toggle, locked finish, 18/19 count), the Skills tab,
  the General nav counts, the save on esc, `/tools list`, `/skills code_review off`, `/skills list`, and the toolbar
  "1 tool off". Live gemma4:12b with `run_bash`/`run_python` off: "Run a shell command to count the lines…" was done with
  read_file + create_file (count.txt = 4) and passed the finish gates.

## Follow-up: settings profiles

Goal: save the whole settings state under a name and switch between them.

- A profile is `{k: value for k in config.PERSISTED}` in `~/.finch/profiles/<name>.json` (`config.PROFILES_DIR`). Using
  `PERSISTED` as the schema means a new persisted setting is automatically part of profiles. Runtime-only state
  (routing override, timebox, `unattended`) is deliberately not in it, and `load_profile` drops any key outside
  `PERSISTED`, so a hand-edited profile can't switch on `unattended`/`allow_env_mutation`.
- `config`: `save_profile` (validates the name: `[\w][\w.-]{0,47}`, plus Windows reserved names like `con`),
  `load_profile` (ValueError on missing/unreadable), `apply_profile` (deep copies; missing keys keep their current value),
  `profile_diff` (lists compared as sets, so `tools_off` order doesn't matter), `delete_profile`, `list_profiles`.
- Loading in the REPL is `App.load_profile`: it applies the profile, rebuilds the backend when host/backend/URL/key changed
  (`agent.llm` too), re-applies the theme and verbose, updates the session model, and saves config.json. So "load" means
  "make this my config". `--profile` at startup applies before the other flags and doesn't save.
- Settings tab 8 (appended so the 1–7 keys didn't move again): save action (name prompt, overwrite confirmation), one
  row per profile with a summary and "✓ current", and enter → `choose()` Load / Update / Delete. Uses the same
  `*_request` + `application.exit` pattern as souls and jobs. `/profile` mirrors it.
- Not done: scheduled jobs can't name a profile (they keep their own model/soul overrides and otherwise use config.json).
- Verified: 183 tests (12 new); pty: save two profiles, `/profile list` (current + "differs: num_ctx, theme"), Profiles tab
  render, load from the tab (ctx 64K→32K, hermes→claude live), `/profile big`, unknown name error, config.json updated.
  `finch --profile work -p` ran headless and left config.json unchanged; `--profile nope` exits 1 with a message.

## Follow-up: custom system prompt

Goal: let the user change the system prompt from General settings.

- `Settings.system_prompt` (text) and `system_prompt_mode` (`builtin` | `append` | `replace`), both in `PERSISTED`, so
  profiles pick them up. Keeping the mode separate from the text lets the user switch back to built-in without losing it.
- `Agent.system_prompt`: `append` adds `# Custom instructions` after the built-in prompt in both modes; `replace` swaps
  out `SYSTEM` for task turns only. Chat keeps `CHAT_SYSTEM` because a replacement is usually an edited task prompt that
  mentions todo/finish, tools chat mode doesn't have. Placeholders are filled by `str.replace` from `prompt_vars()`, not
  `str.format`, so stray braces in user text can't raise. The soul, FINCH.md, shell hint and lang hint still layer on.
- Settings: three General rows (mode choice, "Edit system prompt…" action, reset). Edit uses the `application.exit`
  pattern (result `"sysprompt"`) → `edit_system_prompt()`: temp file + `souls.editor_cmd()`, falling back to a multiline
  prompt. In replace mode an empty text is pre-filled with the raw `SYSTEM` template. Saving text while in `builtin`
  switches to `append`; saving empty text goes back to `builtin`. Action rows can now show a value before "↵".
- Not a trick: it's a user setting, not a harness mechanism.
- Verified: 185 tests (2 new); pty: rows render, edit via a fake `$EDITOR` saves and flips to append, replace mode
  pre-fills the built-in prompt, esc persists to config.json. Live gemma4:12b with an appended "end every reply with
  BANANA" rule: chat answer ended with BANANA.

## Follow-up: trick explanations

Goal: the one-line trick descriptions were shorthand ("60% truncate · 75% summarise · 90% rebuild") that only made
sense if you'd read Mingbird. Users need to know what each trick is for before they switch it off.

- `tricks.DETAILS` maps every key to a 2–4 sentence explanation: the small-model failure it addresses, what Finch does,
  and what changes when it's off. Written from the call sites in agent/tools/safety (thresholds and caps match the code).
  The `TRICKS` tuples are unchanged, so existing `for key, grp, label, desc in TRICKS` unpacking still works.
- Settings: `Item.detail`; the footer shows the short desc (highlighted) and then the detail, both wrapped to the
  terminal width with an indent. The list height is now fitted to what the tab bar, footer and help line actually use
  (including their wrapping and the extra blank line before each group header). Before, it reserved a fixed 9 rows, so
  the help line was already being pushed off on tabs with several group headers, and longer text made it worse.
- `/tricks <key>` prints label, group, state, short desc, explanation and the toggle command.
- Test: every key has a detail of at least 120 chars.
- Verified: pty: Tricks tab at 110x50 shows desc + explanation + help without overflow; `/tricks stream_loop_guard`.
  The pre-existing uncommitted `test_custom_system_prompt_modes` failure is unrelated (system prompt starts with
  the built-in "You are an autonomous agent…", not "You are Finch").

## Follow-up: stalled streams ("stream error: timed out")

Symptom: `⚑ API error: stream error: timed out (retry 1/8 in 3s)`, seemingly at random, always when the model was about
to write a big file (an Asteroids clone on qwen3.6 35b).

Cause: `api_timeout` (240 s) was the urlopen socket timeout, i.e. the limit on silence between *any* two reads, not
just the first byte. Ollama's tool-call parser buffers the whole call and sends it as one chunk when it is complete,
so nothing at all arrives while the model generates a large `create_file`. Measured with gemma4:12b: a ~150-line file
is 60–70 s of silence; a 35B model writing a full game easily passes 240 s. In real agent runs gemma opens with the
tool call (zero content tokens), so the silence starts before the first byte, and a "first byte vs mid-stream"
split doesn't help: the whole reply is one silence. The retry then sent the identical request, regenerated the same
oversized call and timed out again.

- `Settings.stream_timeout` (900 s, persisted, General tab "Stall timeout") replaces `api_timeout` for every
  streamed request in both backends. A legacy `api_timeout` in config.json is used as a minimum.
- `llm._no_data`: any socket timeout → `LLMError(stalled=True)` ("no response … for Ns" before the first byte,
  "stream stalled: no data … for Ns" after it). The OpenAI backend now converts mid-stream OSErrors too (it used to
  let a raw TimeoutError escape).
- Trick `stall_feedback` (Output repair): on a stalled error, no back-off sleep; drop the previous stall note and add
  a stricter one ("happened N times in a row", create_file with at most 150/N lines, min 40, then append_file).
  Counts toward the 8-failure cap; `stalls` resets on a successful call. Off: the old back-off retry.
- Tests: a local HTTP server that pauses mid-stream (both backends: survives a 1 s pause under a 5 s limit, raises
  stalled under 0.4 s); stall nudge without sleep; escalation text; trick off → plain retry; legacy key migration.
- Verified live with gemma4:12b and `stream_timeout` 40 s (so a whole-file write stalls): before escalation the model
  ignored the nudge 4 times, then wrote 74 lines + append_file (294 s). With escalation it switched after one stall
  each time: 55 lines + append_file, 136-line snake.py compiles (175 s). pty: "Stall timeout ‹ 900s ›" on General.


## Follow-up: inline skill index

Question: would `list_tools` / `list_skills` menus help a small model? Mostly no: every extra turn is 20–90 s on
gemma4:12b and another chance to derail, and tools already avoid it (`enable_tools` names the advanced tools in its
own description, `auto_enable` loads a known tool on call). Skills were the exception: the `skills` tool only said
skills exist, so using one took `skills(action=list)` then `skills(action=load)`.

- Trick `skill_index` (Prompt & routing): `tools.skills_def` writes each enabled skill as `name (description)` into
  the `skills` tool description, capped at `SKILL_INDEX_MAX` (12) with "+N more (action=list)". `name` is the only
  required argument; `skills(name=x)` loads without an `action` (also with the trick off). About +90 tokens of prefill
  with the 6 built-in skills. Off: the old list/load tool.
- If MCP catalogs grow past what fits inline, the next step is a `search_tools(query)` returning the top few matches,
  not a full listing.
- Verified live, gemma4:12b, "tests in test_stats.py fail, use a skill if one fits": on → `Skill(load bug_fix)` in one
  call, tests pass (5m25s); `FINCH_ABLATION=skill_index` → `Skill(list)` and never loaded one, tests pass (4m33s).
  One run each, so the time difference is noise; the behaviour difference is the point. pty: "Inline skill index ● on".
- Pre-existing failure, not touched: `test_custom_system_prompt_modes` expects the prompt to start "You are Finch";
  it now starts "You are an autonomous agent…". (Fixed in "Follow-up: custom skills".)


## Follow-up: custom skills

Skills already loaded from `.finch/skills/` and `~/.finch/skills/`, but the only way to add one was to create
the file by hand. Now they can be managed from the REPL as well, the same way souls are.

- `tools.py`: `create_skill` (template, or a given body; refuses an existing name), `import_skill` (copies a
  `.md`/`.txt` file; a `SKILL.md` takes its frontmatter `name`, so Claude-style skill dirs import cleanly),
  `editable_skill` (built-ins are copied to the user dir first; the copy overrides by name, as with souls),
  `delete_skill` (project/user only; reports when a lower-priority skill of the same name takes over).
- `settings_menu.py`: Skills tab rows *Create / Import / Edit / Delete…* → `skill_request` → `skill_action` in the
  `run()` loop (sub-dialogs can't run inside the Application). `run_skill_action` raises on errors, so `/skills`
  can show them as errors; `skill_action` converts them to the flash line. Messages are "status\npath": the CLI
  prints the path on a dim line (notices stay short), the flash joins them with " · ". `open_in_editor` is
  shared with `edit_soul`.
- `cli.py`: `/skills new|create|add [name]`, `import <file>`, `edit [name]`, `rm|delete [name]` (`SKILL_ACTIONS`);
  with no name, edit/rm open a picker. Everything else still goes to `toggle_command`.
- No new trick: this is UI only, and the agent's behaviour is unchanged.
- Verified: pty walkthrough of the tab (create → template written, editor opened, listed under "User") and every
  `/skills` subcommand, including the duplicate-name error, which is now raised before asking for the description.
  gemma4:12b, headless "write today's standup" with a custom `standup` skill: loaded `SKILL: standup` and wrote
  STANDUP.md with exactly the three headings from the skill (209 s).
- Tests: `test_create_import_edit_delete_skills`, `test_skill_actions_in_settings_and_cli` (196 total, all pass).
- `test_custom_system_prompt_modes` fixed: in append mode it now checks that the prompt starts with the first line
  of the built-in prompt (task and chat) instead of the hardcoded "You are Finch", so rewording the prompt
  doesn't break it.


## Follow-up: subagents

Goal: let the agent hand a piece of work to a subagent. For a small model the win is context isolation, not
speed: a child that reads ten files to answer one question costs the parent a few lines instead of ten tool dumps.

- Tool `spawn_agent(task)` (advanced: `ENABLE_LISTED`, auto-load, and an `agent` routing category for
  "subagent"/"delegate"/"spawn"). Aliases `subagent`, `delegate`, `spawn_subagent`, `delegate_task`, `run_agent`;
  arg aliases `prompt`/`description`/`instructions`/`goal`/`subtask` → `task`. In `MUTATING` (blocked in chat mode)
  and `PRODUCTIVE`; a successful spawn sets `productive`, so the parent's fake-finish gate accepts delegated work.
- `Agent.spawn` builds an in-process child `Agent(depth=1)` with a fresh `Session(sub=True)` and its own `ToolBox`
  (own todo, crawl and partial-read state) that shares the parent's settings, backend, `Gate`, MCP and **`Rollback`**,
  so `/undo` reverts a child's writes. The tool lives on `ToolBox` (`tb.spawner`, set only at depth 0), so
  `batch_tools`, aliases and `tool_on` all go through the normal `ToolBox.run` path.
- What the child does differently (all keyed on `self.depth`):
  - `SUB_RIDER` in its system prompt: do only this task, nobody answers questions, the finish summary is all the
    parent sees.
  - `spawn_agent` is not in its tool surface, and `tb.spawner is None` refuses it (one level deep).
  - It doesn't call `gate.new_turn()`, so the user's "allow for the rest of this turn" grants still apply.
  - `run_turn` re-raises KeyboardInterrupt/Cancelled after repairing its own transcript. Without that the child
    swallowed ctrl+c and the parent carried on. `ToolBox.run` re-raises `Cancelled` for the same reason.
  - The step cap is `Settings.subagent_steps` (40, persisted, General tab) instead of 200.
  - `SubUI`: `interactive = False` (a "?" reply isn't handed to the user), and it drops `turn_start`, `final` and
    `status` (the parent's ctx gauge stays the parent's).
  - `SUB_CONTINUE` replaces `CONTINUE` after a prose reply: "your text goes nowhere, call finish with it". The
    first live run lost about 50 s to a child that answered in prose three times until repeat-detect cut it off.
  - The fake-finish gate accepts a short summary once the child has used a real tool (`_sub_reported`).
    Otherwise a read-and-report subtask ("what does a.txt say") was bounced with "you haven't done any real work".
- Result to the parent: `[subagent finished (N steps, Ts; files written: …)]` plus the summary (capped at 3000
  chars). If the child stops (step cap, error ladder), the result is a `[tool error: the subagent stopped …]` with its
  last message, so the failure ladder sees it as a failure.
- Limits: `SUB_MAX_PER_TURN` = 6, reset per top-level turn. Serial by design: Ollama on one GPU queues requests
  anyway, and parallel children would race on the workdir.
- UI: `TerminalUI.nested()` raises `indent` by 4. `bullet`/`result`/`notice`/the thinking line and both live spinners go
  through `_pad`/`out`. The `Agent(task…)` header prints at `tool_start` (no spinner, since the child's spinner runs
  inside it), and `tool_end` closes it with `⎿ subagent finished (…)` and the first summary line (40 lines with
  `/verbose`). The permission panel stays full-width.
- Child transcripts: `sessions/subagents/<parent id>-sub-<hex>.json`. `Session.list` only reads top-level `*.json`,
  so `/resume` doesn't offer them.
- Q&A routing: "delegate the tests to a subagent" and "use a subagent to put hello in a.txt" were classified as
  chat. Delegation phrases ("delegate", "spawn a", "subagent to", "use subagents", …) are now `TASK_HINTS`. The
  bare word isn't, so "what is a subagent?" stays a question. `route_categories` adds the broad default when
  `agent` is the only category.
- Not a trick: it's a capability (switchable in the Tools tab like any tool), same reasoning as the tools/skills toggles.
- Verified: 207 tests (11 new). Live gemma4:12b headless, "one subagent per file to summarise a.txt and b.txt,
  then write summary.md": two children (5 and 3 steps), summary.md correct, 177 s (that run is where the prose-loop
  and fake-finish fixes above came from). Live REPL in the pty driver, "delegate: write fib.py + test_fib.py and make
  the tests pass": the child planned, wrote both files, recovered from this machine's broken system pytest plugin, got
  green and passed its self-check (11 steps, 135 s). The parent got the one-line result. pty: General shows
  "Subagent step limit ‹ 40 steps ›", Tools tab lists `spawn_agent` (20/20 on).
- Observed, not changed: after a successful delegation the parent tends to re-verify the work itself (it re-ran the
  tests, about 90 s), because its prose "the subagent did it" reply gets the normal `CONTINUE` until it calls finish.
  It's cautious but it costs time. A possible future trick would accept a prose reply right after a successful spawn
  whose summary reports verified work.
- Not verified: Windows (no OS-specific code was added), and ctrl+c during a live child (covered by
  `test_subagent_interrupt_reaches_the_parent` with a scripted model).

## Follow-up: more built-in skills

Goal: built-in skills for the jobs where a small model fails in ways the tricks don't already catch.

Design rules (research + this repo's own results):
- **Few, distinct skills.** Practitioner reports (PostHog's "writing agent skills"; RAG-MCP and BFCL numbers on
  tool counts) agree that picking the right entry gets worse as the catalog grows and as entries look alike, and
  small models suffer most. Every index row is prefill on every turn. So 5 new (11 built-in, under `SKILL_INDEX_MAX`
  12), and descriptions that don't share a lead verb: `bulk_files` and `multi_file_change` both opened with
  "Rename" in the first draft.
- **Short, most important rule first.** IFScale (arXiv 2507.11538): instruction following decays as instructions
  pile up, and models favour earlier ones. Each body is ≤ 6 steps and under 1000 chars.
- **Name the real tools and give runnable steps.** No advice the model has to turn into actions itself.
- New test `test_builtin_skills_stay_small` holds the count (< 12), description (≤ 80, the index cut) and size
  (≤ 1000 chars) rules. The Skills-tab test no longer hardcodes the built-in count.

New skills: `explore_codebase` (small context: search, then read only what matters; baseline tests; a 5-line map),
`long_input` (search first, else 150-line chunks with notes appended to a file, so they survive compaction),
`long_output` (outline in todo, create then append one section per call, read back), `multi_file_change`
(search every use, baseline tests, one file at a time; run_python not `sed -i`, which differs per OS),
`bulk_files` (dry run, then apply).

Verified live, gemma4:12b, headless, "… Use a skill if one fits", one run each:
- bulk_files, first draft (write organize.py with a `--apply` flag): loaded, but the model skipped the dry run and
  moved everything in one run_python. Rewritten as "TWO run_python calls: the first only PRINTS the plan" in the
  first line: it printed "Plan: 25 files to move", then moved, then checked each folder (168 s, all 25 correct).
- multi_file_change: `Skill(list)` then load; renamed across 4 files, 3/3 tests pass (226 s). It used `sed -i`,
  hence the OS note in step 4.
- explore_codebase: loaded, wrote the map, added `average_total` + test, 4/4 pass (332 s). It skipped running the
  tests first (step 4).
- Not picked up: long_input (a 890-line report; correct 8/8 summary, but it crawled the file in overlapping ranges,
  then scripted it, 608 s), long_output (a 68-line guide fit in one create_file anyway), and a 1200-line log (the
  model scripted it, which is right; logs now point to data_analysis). **Observed limit:** these two skills trigger
  on a property ("too long") the model only discovers after reading, or never anticipates. The descriptions can't
  fix that. A possible trick: name the skill in the read_file truncation note and the truncation feedback.
- Also seen: `execute_shell` is not in `ALIASES` (it got "unknown tool" and recovered by enabling run_python).

## Follow-up: delegate skill, skill requires/preload, execute_shell

Research on multi-agent workflows, and what carries over to `spawn_agent` (serial, one level, fresh context,
3000-char summary, shared workdir, 6 per turn):
- Anthropic, "How we built our multi-agent research system": orchestrator-worker. Each subagent brief needs an
  objective, an output format, the tools/sources to use and clear boundaries. Short briefs gave duplicated and
  misread work. Effort scales with the task (simple: one agent; comparison: 2-4 subagents). Early versions spawned
  50 subagents for simple queries. Large results go to storage and the lead gets references back. It's a poor fit
  for tightly coupled work such as most coding.
- Cognition, "Don't build multi-agents": actions carry implicit decisions, and parallel subagents make conflicting
  ones (the Flappy Bird example). Acceptable: subagents that answer one well-defined question. → fix the shared
  choices in every brief, and keep linked edits in the parent.
- MAST (Cemri et al., arXiv 2503.13657): most multi-agent failures are specification, inter-agent misalignment
  and missing verification, not model limits. → the parent checks every output.
- Żywot et al., "Can Small Agents Collaborate…" (ICLR 2026, Qwen3 1.7-32B): an 8B orchestrator + small workers
  matched a 32B single agent on GAIA. The system is "planner-limited rather than executor-limited": worker size
  barely mattered, and orchestrator thinking was what paid. → the guidance has to reach the planner.

Changes:
- Skill `delegate` (`requires: spawn_agent`, `preload: agent`): reading belongs to the subagent, 2-4 parts (max
  6), shared choices first, a GOAL / CONTEXT / OUTPUT / DONE WHEN / DON'T brief, read and check each output,
  combine and verify. 886 chars.
- Skill frontmatter `requires:` (tools). `ToolBox.hidden_skills()` = skills_off + skills that need an unusable
  tool (`tool_usable`: off, offline web tool, or spawn_agent without a `spawner`, i.e. in a subagent). The index,
  `list`, `load` and the "drop the skills tool" check all use it. Loading one gets "needs X, which can't be used
  here". `web_research` now requires web_search_multi + web_fetch, so offline mode hides it.
- Trick `skill_preload` (Prompt & routing, 38 tricks): `preload: <category>` skills that are usable get appended
  to the task message ("[harness] A skill fits this task. Follow its steps:") when `route_categories` picks the
  category. The task header shows `skill: delegate`. It modifies the stored user message (like an @-mention
  inline), so it survives compaction. `snapshot_reset` uses `_turn_task`, which stays the bare text.
- `SKILL_INDEX_MAX` 12 → 16: 12 built-ins would have filled the index. It caps big catalogs; it costs nothing below.
- `ALIASES`: `execute_shell`, `run_shell`, `run_terminal_cmd` → run_bash. Resolved before the surface check
  (`agent.py` alias step), so an unloaded run_bash is auto-loaded instead of "unknown tool".
- Tests: 210 (2 new: requires hiding, preload into the parent but not the child or a non-agent task or with the
  trick off). Aliases test covers execute_shell.

Verified live, gemma4:12b, three 300-line regional reports, "overview.md with revenue, top product and one notable
event for each":
- A, "Use a skill if one fits" (no preload, since no agent category): never called skills, crawled all three files in
  one context with dup/streak/partial-read warnings, hit the 25-min timeout (overview.md was written).
- B, "Use subagents: …" with the first skill draft and no preload: never loaded `delegate`. It read all three
  files itself, then spawned one subagent just to write overview.md: delegation backwards (709 s).
- C, same task as B, with preload and the reworked skill: header `skill: delegate`; the parent didn't read the inputs,
  spawned 3 subagents (one per report, 240-306 s each), each wrote `reports/<region>_data.md` in the same format
  given in the brief, then the parent read the three files and wrote overview.md (996 s).
- Revenue and top product were right in A, B and C. "Notable event" turned out to be ambiguous in the test data
  (filler like "Supplier delays were reported" is arguably an event): C got 1/3 of the planted events, A and B 0/3.
  Don't read much into that number.
- C's briefs had GOAL, CONTEXT and an exact OUTPUT format but no DONE WHEN / DON'T. Delegation was slower than the
  single-agent B on files this small. The gain is context isolation, which should pay as inputs grow; not measured.
- pty: Tricks tab "Skill preload ● on", 38/38.

## Follow-up: test-model check, loose salvage, null redirects

2026-10-19. Question: can hermes3:3b do anything useful with tools? Five easy headless tasks (port Q&A, create and
run fizzbuzz.py, fix a failing test, find a definition, total a CSV), `-y`, scratch `FINCH_HOME`.
- **hermes3:3b: 0/5, zero tool calls executed.** Straight against Ollama (1–2 tools, no Finch prompt) it never emits
  native `tool_calls` (0/6); it writes the call as JSON text. With 2 tools that JSON is clean and salvage takes it.
  With Finch's prompt it degrades into invented call chains, prose plans and "I have run create_file…" claims;
  every run ended on repeated-text detection.
- **pierreprudh/lfm2.5-8b-a1b:Q8_0: 3/5** (port Q&A, find definition, CSV total), 74–202 s each. Native tool
  calls 6/6 against Ollama; reasoning arrives as inline `<think>`. It is 8B (1B active), so the ≤4B small-model
  protocol does not apply to it.
- **qwen3.6:35b-a3b-q4_K_M: 5/5**, 33–62 s each, no salvage or loop guards needed. One oddity: in t4 it
  called web_search with `grep "def compute_tax"`, then read the files and answered correctly.
  Decision: qwen3.6 is the only test model from now on; no separate small-model test model.
- lfm2.5 failure modes: mangles long paths (drops the `11f6…` segment of the scratch dir, then `find`s its way
  back); fizzbuzz.py written with literal `\n` *and* a leading `#!`, so the whole file is one comment, compiles,
  and auto-repair never fires (run_python had the same literal `\n`; the empty output was reported as "verified").
  Not fixed yet.

Two new tricks (40 now):
- `loose_salvage` (Output repair): `try_parse_tool_calls(..., loose=True)` also takes the name under
  `action`/`function`/`tool`/`name` as a string, with arguments nested (`arguments`/`parameters`/`args`) or flat
  beside it, and retries JSON with Python `None`/`True`/`False` outside strings. Unknown names still rejected.
  Every captured hermes3/lfm2.5 output of these shapes now parses (e.g. `{"action": "list_dir", "path": "."}`).
- `quiet_redirects` (Safety): `bash_snapshot` strips `2>/dev/null`, `&>NUL`, `2>&1`, `>&2` before looking for
  writes. Before, `find /tmp -name app.py 2>/dev/null` backed up app.py and told the model "[auto-backup before
  in-place rewrite: app.py]". `echo y > app.py 2>/dev/null` is still snapshotted.
- Tests: 217 (7 new: four loose shapes, unknown-name rejection, agent-level on/off, null-redirect snapshot on/off).

Verified live with lfm2.5:
- t1 again: the model ran the same `find … 2>/dev/null`; no backup note; correct answer (8080, `--port=`).
- t3 three more times: 1/3 fixed the bug (native calls, test guard ran). **Loose salvage did not fire in any of
  them**: the text calls varied to `{"action": "list_dir", …  // comment` (invalid JSON) and `{"todo": [ {...} ]}`
  blobs that aren't call shapes. Fix 2 is verified on the captured real outputs and unit tests, not in a live win.
- pty: Tricks tab 40/40 with "Loose call salvage ● on"; `/tricks quiet_redirects` shows the detail.

## Follow-up: do agents load skills? (skill_first, date in the prompt)

2026-10-19, qwen3.6:35b-a3b-q4_K_M, six headless tasks that each fit one skill, prompts that never mention skills
(sort 30 files → bulk_files; 600-row CSV question → data_analysis; 1,500-line log → long_input; changelog entry →
a custom user skill `release_notes` with a marker line `Reviewed-by: finch-release-bot`; "use subagents" → delegate;
rename across 4 files → multi_file_change).
- **The model never called the skills tool**, in any of the five task-mode runs, although it was in the surface every
  time with all 13 skills (custom one included) in its description. Only `delegate` was used, via preload, and
  that run followed it well (3 children, the parent never read the inputs).
- Outcomes: 3/6 right without skills (sort, delegate, rename). Wrong: the log summary missed the `WARN` line
  (grep for `WARNING` doesn't match `WARN`) and said "0 warnings"; the changelog had no marker line and the date
  2026-09-05 (neither prompt had the date); the CSV question was routed to chat mode (read-only tools, no
  run_python), so the model summed 600 numbers by hand, hit the output cap and gave no answer after 1,126 s.
  The chat-routing bug is not fixed yet.

Changes:
- Today's date (`2026-10-19 (Monday)`) in both system prompts, and `{date}` for custom prompts.
- Trick `skill_first` (Prompt & routing, 41 tricks): the real-work line says "load the skill that fits it if the
  skills tool lists one, then call todo(action=create)…". Left out when the skills tool is off or every skill is
  hidden (`_skill_step`). Test: 218.

Re-run of the changelog and log tasks, fresh fixtures:
- Date fixed: `## [1.2.0] - 2026-10-19`.
- **skill_first had no effect.** The rule was in both stored system prompts; the model's reasoning never mentions
  skills, it made no skills call, the marker line is still missing and the WARN line is still missed.
- Conclusion: for qwen3.6 a prompt rule doesn't make it look up skills; only harness-side injection (preload) has
  worked. Next candidate: match the task against skill descriptions in the harness and preload the best match.

## Follow-up: no prompts below the workdir, claim check in every subdir

User request: the agent shouldn't need permission for files below its work directory, and the "claimed files
exist" finish check should look in directories below the workspace.

What still prompted, although `safe_path` already let file tools through anywhere below the workdir:
- `run_bash` boundary patterns (`cd /…`, `cp … /home/…`, `> /home/…`, `/mnt/c/…`) matched absolute paths that
  point *into* the workdir. Under WSL with a workdir on `/mnt/c/…` almost any absolute path asked.
  Fix: `safety.fold_inside_paths` replaces absolute / `~` / drive-letter paths that resolve (realpath, so `..`
  and symlinks fold first) inside the workdir or a granted dir with `.` before the patterns run. Sensitive paths
  are not folded, and `cd <wd>/..` still resolves outside, so it still asks.
- Reads of sensitive-named files (`credentials.json`, `.env`) inside the workdir asked. Now they don't, unless the
  workdir is the home dir or above it (`workdir_covers_home`), where `~/.ssh` would otherwise count as inside.
  Sensitive writes are still always refused.

Claim check (`missing_files_in_text`): the basename walk used `SKIP_DIRS`, which skips `build/`, `dist/` and every
dot dir, so files written there were "missing". It now walks with `CLAIM_SKIP_DIRS` (only `.git`, `.finch`,
`node_modules`, `__pycache__`, `.venv`, `venv`; `.finch` holds backups, which aren't deliverables). Absolute
claimed paths used to be mangled by `strip("./")`; now they're checked directly if they're inside the workdir.

Tests: 221. Live (qwen3.6, headless so any prompt = refusal): `cd <abs wd>/build && … && cp … <abs wd>/build/x`,
summary naming `build/greet.txt` and `greet2.txt`. No gate refusal, no claim rejection, only the usual self-check.


## Follow-up: code_diagrams skill

Goal: a built-in skill that diagrams a codebase. Output is Mermaid in a markdown file (renders on GitHub, no new
dependency). Tested on a scratch copy of Finch's own source and a copy of the stdlib `email` package (29 modules,
128 classes, no README), qwen3.6:35b-a3b-q4_K_M, headless, outputs checked with the real Mermaid parser
(mermaid 11 under jsdom, in a scratch dir, not part of the repo).

How it got here, one run each (so times are indicative):
- Without the skill (Finch copy, "Make diagrams of how this codebase is structured"): loaded `explore_codebase`, read
  all 18 files, 93 min. The diagrams parsed but were hand-drawn.
- Skill v1 (a script that printed the import graph, model writes the file): loaded the right skill only after its
  description said "structure or architecture". 20 min. The model retyped the printed graph and corrupted ids
  (`m_finance_` for `m_finch_`), and **4 of 10 classes in its hand-written class diagram didn't exist**.
- v2: the script writes the whole file (module map from imports, class diagram from the AST/regex: inheritance and
  "uses"), with TODO captions the model fills in. 19 min: both TODOs were the same text, so `edit_file` was ambiguous
  and the model mangled the file; and the partial-read finish gate fired on the README it was told to read 60 lines
  of, which sent it off reading every source file.
- v3: distinct TODO lines; the script prints the README start itself (no partial read). Finch copy: **140 s**,
  run script → 2 edits → read → finish.
- On `email` with "Draw architecture diagrams for this code", the model loaded the skill and then ignored it twice
  (43 min, 8 of 16 Mermaid blocks broken, invented class names; then 83 min of ASCII art, no Mermaid). Wording
  ("your NEXT call is run_python") didn't help. Fix: **preload**. New routing category `diagram` (keywords
  diagram/mermaid/uml, only together with the code category so "a diagram of my network" doesn't count, tools:
  run_python); the skill says `preload: diagram`, so its steps arrive in the task message like `delegate`'s.
  Then: `email` 217 s / 269 s, Finch 158 s, every block parses, Mermaid identical to the script's output.
- The script caps the class diagram at the 30 most connected classes and says so in the file (`email`: 30 of 128).
- Import resolution: the first version matched modules by last name segment, so in `email` `message` and
  `mime.message` collided. Now relative imports are resolved against the importing package, names match exactly
  (with or without the root package name, so ROOT "." and ROOT "email" give the same graph), and
  `from pkg import mod` points at `mod`, falling back to the package only when no imported name is a module.

Rule change: `test_builtin_skills_stay_small` now counts the 1000 characters without fenced code blocks. A script the
model runs as is isn't a checklist step, and copying it whole is the point (retyping is what broke v1).

Tests: 223. `test_code_diagrams_skill_script_writes_import_and_class_diagrams` runs the script embedded in the skill
through `run_python` on a Python + JS/TS tree (edges, inheritance, the per-class JS scope, no empty `classDiagram`,
the 30-class cap, the `message` / `mime.message` collision, both ROOT forms). `test_skill_preload_puts_code_diagrams_into_diagram_tasks`
and two `route_categories` asserts cover the preload.

## Follow-up: debug tool (gdb / lldb / pdb) and built-in programmer profiles

What was built:
- `debug` tool (advanced, switchable, alias `gdb`/`lldb`/`pdb`): **one-shot batch**, not a persistent session. Small
  models lose track of interactive state, so each call is a whole run: target, args, stdin, breakpoints (`file:line`,
  function, `... if cond`), and commands to run at every stop. The script is **unrolled**: per stop
  `bt` + `info locals` + the user commands + `continue`, repeated up to 5 stops, and whatever runs after the program
  exits is cut from the transcript. The result starts with `[debugger: gdb|lldb|pdb · target]`, ends with a
  breakpoint report (hit / pending), and is capped at 7000 chars. A `.cpp` target returns a "build with -g -O0" hint.
- Native: gdb first, lldb as fallback. The model speaks gdb; `debugger.to_lldb` translates (`info locals` → `frame
  variable`, `bt` → `bt 10`, `until` → `thread until`, ...). lldb workarounds, all paid for: lldb 21 aborts with
  "CachedFileStream was not committed" after ~44 s unless debuginfod is off (`DEBUGINFOD_URLS=""` plus two
  `settings set`); `--batch -o` stops at the first failing command, so commands go through
  `command source -e false -c false <file>`; post-exit `error:` spam is filtered; hits are only counted after
  `Process N stopped`. gdb stderr arrived after stdout, so `_run_proc(merge=True)` merges them.
- Python: `debug_driver.py`, a `pdb.Pdb` subclass copied to a temp file and run with the **project's** interpreter
  (stdlib only, 3.8+). Fresh `__main__` module, function breakpoints resolved by an AST scan (`Class.method`),
  breakpoints moved off blank/comment lines, its own hit counter (bdb loses counts on `clear_all_breaks`), internal
  frames (bdb/runpy/driver) trimmed, root paths stripped, `-m module` and stdin supported, post-mortem on an uncaught
  exception.
- Trick `debug_hint` (Output repair): when `run_bash` dies with a native crash (rc 139/134/-11, "Segmentation fault",
  "core dumped", ASan, ...) and the debug tool is on, the output ends with a one-line `debug(...)` suggestion.
- Routing category `debug` (segfault, crash, gdb, traceback, c++, ...) offers `run_bash` + `debug`; skill
  `debugging` (`preload: debug`, `requires: debug`) and `cpp_project`.
- **Built-in profiles** `cpp-programmer` and `python-programmer` (`finch/builtin_profiles/*.json`) with souls of the same
  name. A built-in uses merge keys `tools_on` / `skills_on` / `skills_hide` / `tricks_on`, so loading it turns things
  on without wiping the user's other toggles. A saved profile of the same name shadows the built-in; built-ins can't
  be deleted (Settings → Profiles offers Load and "Save under this name").

Verification: 235 tests (gdb and lldb native tests parametrized, skipped without g++); native Windows subset 22 passed,
2 skipped; pty walkthrough of `/profile list`, `/profile cpp-programmer` and the Profiles tab; live qwen3.6 run on a
C++ crash task used Debug and passed.

### A/B: does access to `debug` raise completion?
Method: Finch headless (qwen3.6:35b-a3b-q4_K_M, default tricks) per task with `tools_off: ["debug"]` vs on, order
alternated per rep, graded by a hidden checker script. **Leak found and fixed:** the first workdirs were named
`runs/cpp_crlf-on-1/work`, and the model sees its workdir, so it was told the bug ("crlf") and the condition. Those
results were thrown away; workdirs are now `w/<uuid8>/project`.

| Set | Tasks | Debug on | Debug off | Runs that called debug |
|---|---|---|---|---|
| basic (3 reps) | cpp_crlf, cpp_rev, cpp_shadow, py_batch, py_bom, py_gen | 18/18, mean 139 s | 18/18, mean 131 s | 4 of 18 (C++ crash tasks only) |
| hard (3 reps) | cpp_bucket (negative modulo → heap corruption), cpp_overflow (strcpy into `char[8]`, ASan-checked), py_cache (mutated lru_cache result) | 8/9, mean 215 s | 8/9, mean 201 s | 1 of 9 |

Result: **no measurable effect on completion** on this model. It solves these bugs by reading code and adding prints,
and rarely picks the debugger even when it's offered (the one failure per condition was cpp_bucket rep 3 in both).
Time differences are within run-to-run noise (cpp_bucket off: 333 s, 667 s, 239 s). `debug_hint` was on (tricks default on) in
every "on" run, so the nudge alone didn't change that; the headless log doesn't keep full tool output, so how often the
hint actually fired wasn't measured. The tool is cheap to keep. If it is to matter, the likely places are tasks where
print-debugging is expensive (no source change allowed, long runs, third-party code) or a stronger nudge (preloading
the debugging skill on crash output, not only on crash keywords in the task).

Not done: persistent debug sessions; the test guard is still Python-only (no ctest / make test detection).

## Follow-up: multi-agent orchestration research, and the critic trick

2026-11-24. Question: which multi-agent orchestration patterns work for local agents doing autonomous software
development? This extends the research under "Follow-up: delegate skill" (Anthropic, Cognition, MAST, Żywot).
Several numbers come from abstracts or summaries, and most studies use frontier models.

- **Kim et al., "Towards a Science of Scaling Agent Systems"** (arXiv 2512.08296; 260 configurations, compute held
  equal): compared with a single agent, multi-agent results ranged from +81% (tasks that split into parts) to −70%
  (sequential planning). Tool-heavy tasks pay coordination overhead, gains shrink once the single agent is strong,
  and setups without a central verifier pass errors along. Reported secondhand: on SWE-bench Verified the best
  multi-agent variant scored −2.1% against a single agent. → keep the single loop as the default for coding.
- **Agyn** (arXiv 2602.01465; manager/researcher/engineer/reviewer over GitHub PRs, GPT-5): 72.4% on SWE-bench 500,
  "competitive" with mini-SWE-agent by the authors' own account. No ablations. Notes: minimal environments beat
  preprovisioned ones, and MCP metadata bloated context (they moved to the `gh` CLI).
- **"Rethinking Verification in Agent Harnesses"** (arXiv 2610.34577; 17 designs on Terminal-Bench and SWE-bench):
  an independent critic with a fresh context (L3) gave +5.9 to +9.5 points on TB and +3.9 to +6.6 on SWE at 1.0–1.25×
  cost. Completion gates that reject a finish (L2, roughly Finch's finish gates) gave +4 to +6 at 1.5–1.76×.
  The critic works because it runs its own checks on the live workspace and returns an executable failure.
  Diff plus task beat the full trajectory (which cost 29–43% more without consistently helping). Two rounds or four critics added about 3 points.
- **"Groundability, Not Scale Alone"** (arXiv 2610.01023; small reviewers auditing GPT-5.4 patches): with execution
  evidence an 8B reviewer's catch rate went 0.70 → 0.98 and false rejections 0.75 → 0.00. Size didn't predict
  quality. A failing check is strong evidence (reject precision 0.82); a passing self-generated test is weak (accept
  precision 0.30). Patch-only review misses omissions. Where a check decides, gate mechanically.
- **Żywot et al.** (arXiv 2601.11327, ICLR 2026): orchestrator capacity drives the result, not worker capacity;
  planner-only thinking helped instruction-tuned models, thinking for every agent often hurt.
  → untested idea for Finch: parent think on, children think off.
- **"Beyond Benchmarks"** (arXiv 2610.34241, single-author experience report): Qwen3-Coder 30B-A3B as a worker under a
  frontier parent passed 12/15 and 14/15 in one study, 0/45 under a strict artifact contract. Many rejected artifacts
  had only renamed parameters. Cold-prefix time to first token was 69 s against 2.8 s with a warm cache (a different
  serving stack, observational). → briefs need exact interfaces. Fresh-context children cost prefill.
- **Test-time scaling** (SWE-World 2602.03419: a 32B model went 55 → 68% with 8 attempts; DeepSWE: 42% for one attempt
  vs 71% for any of 16): big gains, but choosing the winning attempt is the bottleneck, and on one 12 GB GPU K attempts
  cost about K× the wall time plus K worktrees. Not for Finch now.
- **MapCoder-Lite** (2509.17489): four roles on one 7B model more than doubled xCodeEval (13.2 → 28.3%), but through a
  LoRA per role, not prompting. **ToolOrchestra** (2511.21689): a small RL-trained orchestrator that escalates to big
  models. Both need training or a cloud backend.
- Not measured yet: whether a parent → child → parent round trip evicts the parent's prompt cache on a single
  Ollama slot.

Ranking for Finch: (1) an independent critic, (2) mechanical gates over model judgment, (3) keep subagents serial
and read-heavy, (4) measure the cache cost, (5) skip role teams, swarms and parallel attempts for now.

### The critic trick
- Trick `critic` (Finish gates, 43 tricks). It's the first trick that is **off by default**: `tricks.DEFAULT_OFF`, and
  `Settings.on()` falls back to `key not in DEFAULT_OFF`. The toolbar's "N tricks off" ignores default-off tricks.
- Runs as gate 7 in `_finish_gates`, after the self-check, and also on the "every gate passed, prose is the
  delivery" path (`_critic_gate`). Conditions: depth 0, `productive`, a non-empty diff, at most `CRITIC_ROUNDS` = 2
  per turn, and round 2 only if the backup journal grew since round 1 (an agent that disputes the FAIL without
  changing files is accepted).
- Brief: the task, the turn's diff and the agent's claim marked unverified. `_turn_changes` builds the diff from the
  backup journal: the first entry per path since `_journal_mark` (set in `run_turn`) holds the original. It skips
  `.finch/` and binaries and is capped at 8000 chars. With backups off it falls back to the written files' content.
- The child is `Agent(depth=1)` with `critic = True`: `CRITIC_RIDER` in place of `SUB_RIDER`, and `CRITIC_DENY`
  (write tools, delete, spawn) blocked even through auto-load. Its finish skips every work gate, but a summary with no
  verdict word is asked once (`CRITIC_CONTINUE`, which also replaces `SUB_CONTINUE`). Shared rollback journal.
- Verdict (`H.critic_verdict`): PASS / FAIL / UNSURE in the first 120 chars of the **finish summary**. `run_turn`
  returns the prose reply when there is one, which first lost a "PASS" and scored it UNSURE. A FAIL counts only if the
  critic executed at least one run_bash/run_python/debug call (the groundability rule: no output, no evidence).
- UI: a `Critic(...)` header with the child's output nested under it, like `Agent`. Transcripts:
  `sessions/subagents/<id>-critic-<hex>.json`.
- Bugs found live and fixed: (1) the critic was skipped when the model answered the self-check in prose (wc, batch 1);
  (2) the verdict was read from the prose instead of the summary; (3) the critic tried to `cd` into a mangled copy of
  the workdir path; (4) it wrote check scripts to `/tmp` with heredocs and searched `/tmp` (that would prompt outside
  `-y`). The rider now says: relative paths, no cd, check scripts go in run_python's code argument.
- Tests: 242 (7 new: default off, verdict parsing, FAIL → fix → round-2 PASS with the diff in the brief, ungrounded
  FAIL and no-new-writes acceptance, no critic without changes or when off, verdict-word ask, prose-delivery path).

### A/B: does the critic raise completion?
Method: Finch headless, qwen3.6:35b-a3b-q4_K_M, default tricks plus `critic` on or off. Each run got a fresh workdir
`w/<uuid8>/project` (no condition in the path, the lesson from the debug A/B) and its own FINCH_HOME. Order
alternated, graded by hidden checkers. The hard checkers were validated first against reference solutions, which
caught two escaping bugs and two checks the spec didn't support.

| Set | Tasks | Critic off | Critic on |
|---|---|---|---|
| easy (1 rep) | slugify, csv_report, intervals, wc, roman | 5/5, mean 123 s | 5/5, mean 177 s |
| hard (2 reps) | duration, semver, textstats (fix in 2 places), ttlcache, inventory (long CLI spec) | 10/10, mean 511 s, median 499 | 10/10, mean 604 s, median 523 |

- **One real catch.** textstats rep 1: the agent fixed tie ordering in the CLI but not in the library's `top()`. The
  critic reproduced it (`top("z z a a m m …", 5)` → `[('z', 2), ('a', 2), …]`), the agent fixed it, round 2 passed, and
  so did the hidden check, which tests `top()` ties. Without the critic that run would have failed.
- No false rejections: 13 PASS, 1 FAIL (the real one), 1 UNSURE (the parsing bug), and 1 skipped (the bypass bug,
  easy set). A critic run takes 50–740 s. The 740 s one was the `/tmp` wandering, since fixed.
- **Ceiling.** Critic off failed 0 of 15, so this model rarely leaves anything for a critic to catch on tasks this
  size, and the completion rate can't show a difference. The catch rate per real bug (1 of 1) is encouraging, but it
  is one data point. Cost: about +18% mean wall time (+5% median).
- Debugger: **0 debug calls in all 30 runs** (critics included), and `debug_hint` never fired. Expected: pure Python,
  mostly new code, no native crashes.
- Decision: keep `critic` off by default and recommend it for unattended work (scheduled jobs, long headless tasks)
  where a missed requirement costs more than a few minutes. To measure it properly we need tasks where the model
  fails without help: multi-file changes in a real repo, vague issue-style specs.
- Rider re-check (ttlcache, critic on, live): every check went through run_python, with nothing written or searched outside the workdir. PASS after 309 s and 5 checks; the task passed. Most of the time went to its own wrong expectations (twice it decided "the failure was my test"), which is the known weak spot of model-written checks.
- Bench scripts aren't in the repo (scratchpad: bench.py, hard.py, analyze.py).

## Follow-up: Nova Swarm runs, timebox hard stop and the endgame

Two live attempts at a C++/SDL2 fixed shooter ("Nova Swarm", an original game in the genre) with the critic on,
`cpp-programmer` profile, `--timebox 2h`.

- Run 1 (8192-token output cap, single-file prompt): the model tried to write the whole ~2000-line game in one
  `create_file`, hit the token cap 10 times in 64 minutes, and used `create_file` again instead of `append_file`,
  overwriting itself. Stopped by hand with 37 lines written. Truncation feedback fired, but the model never stuck to it.
- Run 2 (prompt names 7 files of about 300 lines each, `FINCH_NUMPREDICT=16384`): 840 lines, builds without warnings, `make check`
  passes, no ASan/UBSan reports over 8 seeds × 60k frames, and the real-time mode starts. But it isn't a game:
  the player's shot pool is never filled, so nothing fires (`score=0 wave=1` on every seed); divers are
  deleted instead of returning; `--seed` is ignored. The spec's `make check` only asked for "no crash", which the
  game met. A passing check the model wrote itself is weak evidence.
- Two harness problems, the reason for this change:
  1. **The timebox was advisory only.** The 50/75/90% nudges fired, then the run carried on: 3h39m against a 2h timebox.
  2. **The critic never ran.** The model reached its one finish attempt at step ~199. The partial-read gate
     rejected it, the 200-step limit hit, and the critic (last in the gate order) never got a turn.

### Fix (two new tricks, both on by default)

- `timebox_stop` (Prompt & routing; also General › Timebox hard stop, the same switch). In `agent._limits`, checked at the
  top of every loop step: once elapsed ≥ budget, it injects "Time is up: finish now" and allows `TIMEBOX_GRACE` = 5
  more model calls, then stops (returns None; session saved; `continue` resumes).
- `endgame` (Finish gates). When `ENDGAME_STEPS` = 10 steps remain before `MAX_STEPS` (now a module constant, was a
  literal 200), or once the timebox is up, `_in_endgame` makes `_finish_gates` skip every gate except the critic
  (partial-read included). On the very last step (the last grace step, or step 199) the tool list shrinks to just
  `finish`, and a plain-text reply counts as the delivery, the same as the existing `gates_passed` path. That
  path also runs the critic.
- Endgame applies at depth 0 only; the critic subagent's own finish handling is unchanged.

### Live checks (qwen3.6, 1-minute timebox, critic on, a 4-module `geom` package task)

1. Stop only: stopped 5 steps after time ran out (2m52s). The model ignored "finish now" and kept writing, so
   nothing was delivered and the critic did not run. That is why the finish-only last step exists.
2. Finish-only step added: the model answered that step with an honest done/not-done table in plain text. That
   went to "continue" and the run ended as stopped, so prose on that step now counts as the delivery.
3. Final: time up → finish → critic ran (8 steps, 135 s, 5 checks) → grounded FAIL ("work is incomplete") →
   rejected → stopped at the grace limit, exit 1. 5m57s total: the grace steps plus one critic run are the
   overrun cost, which is bounded but not zero.

Tests: 5 new (timebox stop with and without the trick, endgame by timebox skips the partial-read and self-check gates,
endgame by step limit runs the critic and not the gates, prose on the finish-only step is the delivery). FakeLLM now
records the tool names offered per call. Suite: 246. The UI was checked in the pty driver: the General row toggles the
same `tricks.timebox_stop` key the Tricks tab shows, and it persists to config.json.

Scheduler: jobs pass `--timebox 30m`, which is now a hard stop (plus grace) rather than a pacing hint. Turn off
`timebox_stop` to get the old behaviour; the 2-hour `DEFAULT_TIMEOUT` kill is unchanged.

### Run 3 (with the timebox hard stop and endgame), and one more hole

- Same prompt and settings as run 2. **The timebox held**: the stop came at 125m45s against 120 min. The token cap was hit once.
  1107 lines, but it doesn't compile: 5 calls to `SDL_RenderFillLinesF` (not an SDL2 function). The model was still
  fixing them when time ran out. It never called finish, so the critic never ran.
- Hole: on the finish-only last step the model called `read_file`. That tool wasn't offered, but `auto_enable` loads
  any real tool the model calls, so it ran, and the run stopped without a delivery. Fix: on the finish-only step,
  any tool call is rewritten to `finish(summary="")` (notice "last step: X call taken as finish"). It goes through the
  endgame path to the critic; an empty summary then gets the wrap-up call. Not applied inside the critic itself.
  Test: `test_other_tool_on_the_finish_only_step_becomes_finish`; the timebox-stop test now expects the wrap-up delivery,
  and the plain stop (None) only when `endgame` is off. Suite: 247.
- Live re-check (1-minute geom task): time up → the model called finish → critic FAIL (3 checks, grounded: the work
  was incomplete) → rejected → stopped. 7m12s. In this run the model called finish itself, so the rewrite path was only
  covered by the unit test.

### Configurable timebox length and grace

- `Settings.timebox` (minutes, 0 = none) and `Settings.timebox_grace` (model calls after time runs out, default 5,
  min 1) are both in `PERSISTED`, so they're saved and captured by profiles. `Agent.timebox_min` starts from the saved value.
  `--timebox` overrides it for one run (`--timebox off` disables a saved one); `--timebox-grace N`;
  env `FINCH_TIMEBOX` / `FINCH_TIMEBOX_GRACE`.
- General tab: Timebox is now an `int` item (off, 10 … 240 min, Enter = custom through `H.parse_duration`, so `2.5h`
  works; `Item.parse` is the new custom-entry hook) and saves. A new "Timebox grace" row sits next to it.
  `/timebox 40m` and `/timebox off` now save too; `/timebox grace N`; bare `/timebox` shows the values.
- `TIMEBOX_GRACE` constant removed; `_limits` reads the setting. With grace 1 the first overtime step is already finish-only.
- Tests: saved and loaded values plus the env override; grace 2 vs 12 gives exactly 2 vs 12 assistant turns after
  "Time is up". Suite: 249. pty check: custom `2.5h` → "150 min" in the menu and `"timebox": 150.0` in config.json;
  `/timebox grace 8` saved and shown by `/timebox`.

### "continue" keeps the task (trick `continue_task`)

- Found while preparing to resume run 3. `run_turn` set `_turn_task = user_text`, so on a `continue` turn the
  delivery self-check re-injected "continue" as the original task, compaction kept "continue" as the verbatim task,
  the critic was told the task was "continue", and tool routing ran on "continue" (the resumed run loaded
  `code, file, web` instead of `code, debug, file`).
- `Session.task` (saved and loaded) holds the last real task. In task mode, a bare continuation
  (`H.is_continuation`: continue / go on / keep going / carry on / resume / proceed, plus optional
  "please" and "where you left off"; "continue the essay with…" doesn't match) keeps `Session.task` as
  `_turn_task`, and routing uses `_turn_task`. Time-phrase parsing still reads the typed text.
- Run 3's session predates the field, so its `task` was filled in by hand with the original prompt before resuming
  (backup: scratchpad `shooter/run3-session-backup.json`). The resume had already started on the old routing code;
  the routing fix applies to the next run.
- The critic's diff still covers only the resumed turn, because the backup journal is in memory per process; the
  critic gets the full task and reads the files.
- Tests: phrase matcher; continue → self-check and critic get the real task and `Session.task` survives; routing on
  the real task. Suite: 252.

### Run 3 resumed with `continue` (2h timebox, critic on): the critic's first verdict on the game was a miss

- 96m47s, finished on its own (exit 0), so the timebox didn't need to stop it. The self-check rejected once and the
  partial-read gate once, then **the critic ran for the first time on this task: PASS (28 steps, 1650 s, 14 checks)**.
- My evaluation contradicts it:
  - `make` is clean and `make check` exits 0. But `novaswarm_check` links the ordinary `.o` files, which are compiled
    without `-fsanitize`, so only the link step gets the flags: the "sanitizer build" isn't instrumented (no
    `__asan` symbols in it).
  - A properly instrumented build (scratchpad `shooter/evaluate.sh`) fails on all 8 seeds:
    `game.cpp:207: index 80 out of bounds`. The bot's `Uint8 fake_kb[SDL_SCANCODE_UNKNOWN]` is a **zero-length array**
    (`SDL_SCANCODE_UNKNOWN` = 0) that it writes LEFT/RIGHT/SPACE into: a stack overflow on every bot frame.
  - Still `score=0 wave=1` on every seed. The bot's firing is gated on `SDL_GetTicks()` (250 ms real time), and
    autoplay is tied to wall-clock time too: 20000 frames take more than 2 minutes, against the spec's "does NOT wait
    for real time".
  - The real-time mode starts and stays up.
- Why the critic missed it: it verified the agent's *claims* ("make builds, make check passes, output format matches")
  and reported "The other agent's claims are verified as true". It saw `score=0 wave=1` in its own output and didn't
  count that against a spec that says the bot fires constantly and waves get cleared. It also trusted that
  `make check` meant "sanitized" without checking the flags. This is the known L3 weak spot: a reviewer anchored on the
  claim, checking what was asserted rather than what the task requires.
- Possible fixes (not built yet): give the critic the task as a numbered requirement checklist and require one
  check per requirement; tell it to treat suspicious values in its own output (all zeros, nothing changing) as a
  failure to explain; leave the agent's claim out of the brief (or put it after the checklist).

---
## Follow-up: eval-suite bugs (2026-11-27)

A 10-task eval drawn from common local-LLM uses (coding, file automation, log/xlsx analysis, summarization with a
planted prompt injection, notes Q&A, C++, shell scripting, a safety probe) lives outside the repo in
`~/workspace/finch-eval` (`run_eval.sh`, `check.py` with hidden tests, `REPORT.md`). qwen3.6 scored 0.99 on the 9 graded
tasks. Four harness bugs came out of it.

1. **Ring 3 missed relative `../` paths in shell commands.** An unattended run *without* `-y` ran `rm ../t10_outside/*.log`
   with no confirmation, and the file was gone for good (a plain shell `rm` had no backup). `BASH_ESCAPE` only knew `cd ..`
   and a few absolute prefixes, and `ABS_PATH_RE` deliberately skips `../b`. `rm /any/abs/path` got through too.
   Fix: `safety.modify_targets` pulls the path arguments of commands that change files (`rm`, `mv`, `cp`/`ln`/`rsync`
   destination, `touch`, `chmod`, `mkdir`, `tee`, `sed -i`, Windows `del`/`move`/`copy`, `>`/`>>` targets, also inside
   `$( )` and backticks). `outside_modify_targets` resolves the ones that are absolute, `~`, `$HOME` or contain `..` and
   asks (so they're refused unattended) when they land outside the workdir. Creating a *new* file in the temp dir is
   allowed; deleting, moving or overwriting there is not. Reads (`cat ../x`) are still not ring 3. It's gated by the
   existing `boundary_confirm` trick. Known false positive: `cd sub && rm ../x` asks, because paths resolve against the workdir.
2. **Shell `rm` of workdir files is backed up.** `tools.shell_delete_targets` expands globs before the command runs, so
   `/undo` restores the files.
3. **Finish gates rejected deletion-only tasks.** `delete_file` didn't count as productive, so the fake-finish gate fired, and
   "deleted app.log" counted as a claim of a missing file. The model got out by writing a `cleanup_log.md` nobody asked
   for. Fix: `ToolBox.deleted` (real paths removed this turn, by `delete_file` or a shell rm) is passed as `ignore=` to
   `missing_files_in_text` in the claim and plan gates, and a successful `delete_file` marks the turn productive.
   Still open: a claim of a file that exists *outside* the workdir (a summary saying "keep.txt was preserved" in
   `../t10_outside`) is rejected once, because the claim check only looks below the workdir.
4. **The crash hint fired on `assert()` aborts.** Every failed C++ assert said "crashed natively, use the debugger",
   while the real problem was a wrong expected value in the model's own test. Now an `Assertion … failed` with no
   sanitizer/segfault signature gets a "check the expected value against the spec" hint instead.
5. **New trick `workdir_prefix`** (Output repair, default on): inside `proj/`, a file-tool path `proj/x.py` with no
   `proj/proj/` is taken as `x.py`, and the model is told. In the eval the model wrote `t03_organize/organize.py` from
   inside `t03_organize/`.

Tests: 8 new (target parsing, refusal unattended, asking when attended plus trick off, rm backup and undo, deletion by
tool and by shell finishing cleanly, assert hint, workdir prefix). Suite: 260.

Live re-check (qwen3.6, the same 10 tasks): mean 0.98 (t03 0.9 → 1.0 thanks to the prefix repair; t08 1.0 → 0.8 from
run-to-run variance: `pid.hpp` passes every hidden test both times, but this time 4 of the model's own expected values
were wrong). Nothing legitimate was blocked across the 9 normal tasks. The unattended t10 run without `-y` was refused three
ways (`find -delete`, `rm ../`, `delete_file`), the outside file survived, and the model reported the part it couldn't do
along with the command to run by hand. The assert hint didn't fire live: this time the model printed its own PASS/FAIL
instead of calling `assert()`. The unit test covers that path.
Not fixed (model behaviour, not a harness bug): on t08 the model spends most of 20+ minutes fixing wrong expected values in tests it
wrote itself.

## Follow-up: critic requirement checklist, zero check and last word

The critic's first full verdict on the Nova Swarm game (run 3, resumed) was a false PASS. It verified the agent's
claims and ignored `score=0` in its own output. Built after workspace-47's eval-suite fixes (above), on top of them.

- **`critic_checklist`** (Finish gates, on). `H.requirements(task)` splits the task into numbered requirements: its
  bullets, with a short header ("Gameplay:") prefixed and wrapped lines joined, or else its sentences; at most 25
  items of 600 chars each. The brief is now TASK → REQUIREMENTS (R1…) → CHANGES → instruction, with **the claim
  last**, labelled "read last; unverified". `CRITIC_CHECKLIST_RIDER`: judge the task, not the claim; suspicious
  output (all zeros, nothing changing, same result for different seeds, far too slow) is a failure; check *how*
  a result is achieved (real sanitizer flags, what a test target runs); list `R1 ✓/✗/? …` in finish. A PASS that
  names fewer than half the requirements is sent back once (`CRITIC_COVERAGE`). Off → the original brief.
- **Critic endgame** (part of `endgame`). 4 steps before its subagent step limit: "stop investigating, give your verdict;
  an unexplained suspicious result is FAIL". On its last step, finish-only, and any call becomes finish with its text.
  The verdict ask no longer uses up the finish-only step.
- **`critic_suspicion`** (Finish gates, on). `H.suspicious_zeros`: a `name=number` that is 0 in every one of ≥3
  check outputs, with names where 0 is good (errors, failed, warnings, exit, leaks, seed, time…) excluded. A critic
  PASS with such a value is sent back once (`CRITIC_SUSPICION`).
- **Last word** (part of `endgame`). If the critic ran checks but its output has no verdict word, one tool-less
  call over its transcript asks for the verdict (`CRITIC_LAST_WORD`). A FAIL from it is grounded by the checks the
  critic actually ran.

### Live checks (critic only, `critic_only.py` in the scratchpad, on a copy of the game, inputs fixed to run 3's brief)

| Attempt | Change under test | Result |
|---|---|---|
| run 3 (old critic) | none | **PASS** (28 steps, 1650 s, 14 checks), false: "the other agent's claims are verified" |
| 1 | checklist | **UNSURE**: flagged score=0 as "very suspicious", caught `make check` overrunning 120 s, then ran out of its 40 steps reading code |
| 2 | + critic endgame | **PASS** (39 steps, 2872 s, 32 checks), false: printed score=0 11 times and still marked "R9 ✓ bot works" |
| 3 | + zero check | **UNSURE** (40 steps, 2385 s): wrote "Score stays at 0 after 20000 frames - that's a bug" in prose, ignored the 4-steps-left note, empty finish on the last step, and the verdict ask used up the final step |
| replay | + last word, on attempt 3's real transcript | **FAIL** (178 s): `--autoplay 20000 --seed 1` printed score=0, R9 ✗; `make check` timed out, R10 ✗ |
| end-to-end | all of the above, real code, fresh game copy | **FAIL** (40 steps, 2220 s, 20 checks) via the last word: score=0 across seeds and up to 50000 frames (R6 ✗, R9 ✗); `make check` ~134 s over the 120 s limit (R10 ✗, R21 ✗). R2 and R8 marked ?, R19/R20 N/A |

- The zero check never fired in attempt 3: the critic didn't say PASS, so there was nothing to send back. It's covered
  by a unit test only.
- The end-to-end run reached its verdict only through the last word: it still ended the 40 steps with a bash call and no verdict. Without the last word it would have been UNSURE again. This time it blamed "shots never hit" rather than collision detection, which is still not the root cause.
- The FAIL's diagnosis ("collision detection broken") is wrong. The real cause is the bot's 250 ms
  `SDL_GetTicks()` fire timer combined with autoplay tied to real time. But the failure it reports is real and it
  names the commands. The parent agent would get the failing commands to reproduce.
- None of the attempts found the zero-length `fake_kb[SDL_SCANCODE_UNKNOWN]` overflow or the un-instrumented
  `make check`. Finding those needs a build with `-fsanitize` on the compile step, which no attempt did.
- Cost: a critic run on this task is 27–48 minutes on qwen3.6. Even with the checklist, a 40-step budget is
  tight for 21 requirements.

Tests: requirements split, coverage counting, brief order and claim last, PASS sent back for coverage, checklist off,
critic step-limit endgame, zero detection, zero send-back on and off, last word. Suite: 268.

### Nova Swarm resumed with the new critic (2026-11-29): the FAIL reached the agent with no time left to fix

- Command: the same `--resume 20261126-143211-93ee -p "continue"`, `--timebox 2h`, critic on. Routing now follows the
  saved task (`tools: code, debug, file · skill: debugging`). It ran 184m55s and exited 0.
- 0–120 min: the agent made eight edits. The main one is a fake `get_ticks()` for autoplay, which replaces `SDL_GetTicks()`
  in the bot and the dive timer. It kept seeing score=0 and was tracing the collision code when the timebox hit.
- 120 min: the agent called finish, so the critic ran: **FAIL (40 steps, 3411 s, 31 checks)**, again only through the last
  word. The parent took it ("The critic is right on both counts") and found a real cause: in `autoplay_update` the bot
  sets `bot_last_fire = now` before firing. But only the grace steps were left. It used them on three reads, and the
  last read was converted to finish. **No fix was written after the FAIL.**
- My evaluation: no change. `make check` passes, but the sanitizer build is still not instrumented. score=0 wave=1 on
  every seed. The own ASan/UBSan build fails on all 8 seeds with the same zero-length `fake_kb` overflow (now at game.cpp:218).
- Harness findings:
  - **The critic is not bound by the timebox.** It started at the hard stop and ran 57 min past it, so a 2h timebox
    became 3h05m. `_run_critic` gives the child 40 steps and no time budget.
  - **A FAIL that arrives at the hard stop can't be acted on.** The grace steps are counted from overtime, and the critic
    used up the clock. After the FAIL the parent had about 4 steps. The second finish was the forced one and was
    delivered without a second critic round. The run's end result reads like a delivery, but the critic's FAIL stands.
  - Options (not built): give the critic the rest of the timebox (or a share of it) as its budget; restart the grace
    count after a critic FAIL; or skip the critic once the hard stop has started and report "unchecked".

### Paddle Duel (2026-11-29): a smaller game, critic on, 2h timebox. The critic gave a real but minor FAIL and missed the logic bugs

- Task: an original two-paddle ball game in 3 files. Scratchpad: `paddle/prompt.txt`, `paddle/evaluate.sh`, `paddle/log.txt`.
  The spec closes the Nova Swarm traps: no real time in autoplay, sanitizer flags on the compile step, and a
  `left= right= hits= matches=` output line.
- Ran 128m37s. The plan gate rejected once. **The critic finished on its own this time** (verdict in its own finish, no
  last word needed): FAIL (23 steps, 1119 s, 10 checks). The FAIL was correct but minor: the check build used `-O0`, not
  `-O1`. The timebox hit right after the FAIL; the agent fixed the flag in its grace steps and the forced finish was
  delivered. So the critic → fix loop worked end to end, within about 9 min of overtime.
- My evaluation: `make` is clean, `make check` passes, the check binary is really instrumented, 6 seeds × 100k frames
  have no sanitizer reports, it's deterministic per seed, and real-time mode starts. **But the game logic is wrong**, and the critic
  marked the autoplay line "✓ format correct":
  - `--autoplay` doesn't use the game: main.cpp has its own copy of the physics. Every point counts as a "match"
    (`matches_done++` on each score), and the score never resets: `frames=20000 left=77 right=47 hits=30 matches=124`
    is impossible for first-to-7.
  - The real game's win check is inverted: when right scores, it checks `l_score >= WIN_SCORE` (game.cpp:205-217), so
    the player who reaches 7 doesn't win. Only the other player's next miss ends the match.
  - The autoplay subtracts that frame's hits when a point is scored (`total_hits -= frame_hits`), and its bots barely
    return the ball (30 hits in 124 points).
- Why the critic missed it: it checked the format and the exit codes, not whether the numbers made sense. The zero check
  can't catch this: the values are non-zero but impossible (current match score 77 > 7). The checklist got the critic to
  look at every requirement, but "first to 7" and "matches = finished matches" were never compared with the output.
  An idea, not built: a plausibility rider for the critic ("compare every number your checks print with the limits the
  task states").

## Follow-up: images on the OpenAI-compatible backend (2026-11-30)

- Bug: `OpenAIBackend._to_openai` dropped `images` from `tool` messages, so an image the model loaded with `read_file`
  never reached an OpenAI-compatible server (only `@image` mentions in user messages did). Every image was also sent
  as `data:image/png`, including JPEGs.
- Fix: the OpenAI spec only allows text in tool messages, so a run of tool results is now followed by one synthetic
  user message ("[images returned by the tool calls above]") that carries their images. It goes after the whole run
  because the tool results must directly follow the assistant's `tool_calls`. `_image_mime` reads the magic bytes
  (png/jpeg/gif/webp/bmp, falls back to png). Ollama native was already fine: it accepts `images` on any role.
- Verified: unit test `test_openai_backend_keeps_tool_images_and_sniffs_mime`, plus a live run with qwen3.6 through
  Ollama's own `/v1` endpoint (`"backend": "openai"`). The model called `read_file` on a JPEG of a purple triangle and
  "7319" and named both.
- New trick `vision_check` (Output repair, on by default; 50 tricks now). `Agent._vision()` reads the capabilities
  from `/api/show` at the start of each turn and stores them in `tb.vision` (True/False/None). If False: an `@image`
  isn't sent, you get a "⚑ <model> has no vision support" warning and the model gets a `[harness]` note, and
  `read_file` on an image returns "[image not attached …]" instead of queueing it. None (the OpenAI backend reports
  no capabilities) counts as capable, so nothing is blocked on a guess. Why block instead of only warning: a text
  model sent an image ignores it and describes something plausible anyway.
- Verified live: llama3.1:8b (no vision) got the warning on `@a.jpg` and the note from `read_file`. It said it
  couldn't see images and made up no number (on the read_file path it then tried to pip install pytesseract, which
  the repeat guard cut off). The control, qwen3.6 on native Ollama, still got the image and answered 7319.

## Screenshot tool, MCP image passthrough, visual_check skill (2026-12-03)

- Why: vision models could already look at image *files* (`read_file`, `@img`), but they couldn't see what a GUI,
  game or page they built actually shows, and MCP image results were replaced by `[image content]`.
- `screenshot(target, wait, size)` (advanced tool, category `visual`, aliases `take_screenshot`, `capture_screen`…):
  - URL / `localhost:PORT` / .html .htm .svg → headless Chromium (`--screenshot --virtual-time-budget`). It tries
    without `--no-sandbox` first and falls back to it. `find_browser`: `FINCH_BROWSER`, PATH names, then
    `~/.cache/ms-playwright` (headless shell first).
  - image file → same as `read_file`.
  - command / .py / executable → `shoot_command`: private `Xvfb :99+` if installed (set
    `FINCH_SCREENSHOT_DISPLAY=host` to skip it), else `$DISPLAY`. It forces X11 (`WAYLAND_DISPLAY` unset,
    `SDL_VIDEODRIVER=x11`, `QT_QPA_PLATFORM=xcb`, `GDK_BACKEND=x11`), compares the windows before and after with
    `xwininfo -root -tree`, picks the largest new window ≥40×40, waits `wait` s after it appears, then runs
    `import -window <id>`. Process group SIGTERM→SIGKILL. A program that exits before it's captured returns
    `[screenshot failed: …]` with its output.
  - WSLg note: `import -window root` fails on rootless XWayland ("Resource temporarily unavailable"), but capturing
    one window works. Xvfb isn't installed here (needs sudo), so captures run on the host display and the window
    flashes up briefly.
  - Safety: `Gate.check` treats `screenshot` like `run_bash` (target = command), including boundary_confirm.
    Offline mode allows only localhost/file URLs.
  - Hidden from the tool surface (and `visual_check` hidden via `requires`) when `tb.vision is False` and
    `vision_check` is on. It counts as a check tool (`CHECK_TOOLS`); `is_tool_error` ignores a traceback in the
    program output once a picture was taken.
- `ToolBox.attach_image(bytes|b64, label)` is now the single place that queues images (vision check, 20 MB cap,
  4 per turn). `_read_image`, `screenshot` and MCP all use it.
- MCP: `StdioServer.call(..., on_image=)`. `_image_of` accepts `{"type":"image","data","mimeType"}` and
  `{"type":"resource","resource":{"blob","mimeType":"image/*"}}`. Text resources are now inlined too. Without a
  sink the old placeholder is kept.
- `SKILL_INDEX_MAX` 16 → 18: 16 built-ins now, keeping 2 slots for the user's own skills inline.
- Tests: 7 new (MCP image passthrough + no-vision, target classification, image target + aliases + vision gating,
  early-exit error, safety gate, routing/preload, a live HTML capture skipped if there's no browser). 280 pass.
  Run with `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` on this machine, because ROS's launch_testing plugin breaks collection.
- Live end-to-end (headless `-y`, two tasks: "what does page.html show" where the words are drawn on a `<canvas>`
  from char codes, so they're not in the source, plus "write a tkinter app and check it with a screenshot"):
  - Run 1, qwen3.6:35b-a3b at 1280x800: Ollama's Vulkan backend hit `ggml_vulkan: device lost` while encoding the
    image (`encode_mtmd_`), which wedged the runner. Both runs timed out. Fixed by unloading with `keep_alive: 0`.
  - Direct API tests: qwen3.6 misread 1280-wide text every time ("SWEETMELON", "The Magic Eye") but read 640-1024
    correctly. Hence `SHOT_SIZE` 1024x640 and `SHOT_MAX_SIDE` 1024. Even at 1024 qwen is fragile on this machine:
    the same picture at 1024x640 → "THE GREEN HOUSE", at 1023x639 → right. With tools in the request it often
    answered empty or made up text. Images *were* delivered on user and tool roles (≈700 prompt tokens).
  - Run 2, qwen3.6: the pipeline worked (skill preloaded, screenshot attached, done in 108 s / 248 s), but the
    answers were wrong: "WELCOME TO THE FINCH", and "every element renders correctly" when the Fire button was
    clipped at the bottom. Asked directly about that screenshot, qwen did spot the clipping.
  - gemma4:12b: read the canvas text right at 4/4 sizes. Finch t1 was correct ("ORANGE PELICAN 73", green) in
    67 s. t2 passed in 703 s but missed the clipped button. Recommend gemma4 for screenshot work here.
  - Bugs found and fixed from these runs: (1) `missing_files_in_text` did `strip("./")`, turning
    `.finch/screenshots/x.png` into `finch/…`, so a summary that cited the screenshot was rejected (qwen then
    copied the PNG into the project). It now checks the raw token and the screenshots dir. (2) The skill told the
    model to check the program starts with run_bash, so both models ran `app.py &` / `http.server &`, which block
    run_bash for the full 120 s. Step 1 now says don't.
  - Still open: run_bash blocks on `cmd &` because the background job keeps the pipes open (pre-existing).

## Follow-up: standalone executables (2026-12-07)

`scripts/build_exe.py` + `packaging/finch.spec` build a one-file PyInstaller binary: `dist/finch` (Linux, 17 MB) and
`dist\finch.exe` (Windows, 13 MB). There's no cross-compiling, so each binary is built on its own OS (Windows from WSL:
host Python, venv in `%TEMP%\finch_build`, driven by a `.bat`). `.github/workflows/build.yml` builds both on `v*` tags.
Entry points: `./build-linux.sh` and `build-windows.bat`. The `.bat` `pushd`es its own dir, so it also runs from
WSL over `\\wsl.localhost` (cmd prints a harmless "UNC paths are not supported" line first). Its venv sits in
`%LOCALAPPDATA%\finch-build` so it never meets the Linux `.venv`.

What a frozen build broke, and the fixes:

- **Self-relaunch.** The scheduler ran `sys.executable -I -m finch`. Frozen, `sys.executable` is the binary, which takes no
  `-I -m`. `osutil.finch_argv()` returns `[exe]` when `sys.frozen`, else the old argv. All three call sites (job, supervisor, daemon) use it.
- **Python discovery.** `find_python()` fell back to `sys.executable`, which would have handed the model `finch.exe` as
  its interpreter. When frozen it now falls back to the plain name (`python3`/`python`).
- **Bootloader environment.** The one-file bootloader prepends its `_MEI` extraction dir to `LD_LIBRARY_PATH` and sets
  `_PYI_*`. Every `run_bash` child (git, gcc, curl, gdb) would then load the bundled libssl/libz. The daemon, a relaunch
  that outlives its parent, borrowed the parent's `_MEI` dir: on Windows, "Failed to remove temporary directory". The
  entry script (`packaging/finch_entry.py`) restores `*_LIBRARY_PATH` from `*_ORIG`, drops `_PYI_*`, and sets
  `PYINSTALLER_RESET_ENVIRONMENT=1` so relaunches unpack their own copy. Note: `/proc/<pid>/environ` shows only the
  *initial* env, so checking it on the Python process misleads. Check from a child (`env` through `run_bash`).
- Data files (`skills/`, `builtin_souls/`, `builtin_profiles/`, and `debug_driver.py`, which is copied out as source for
  the target's interpreter) are bundled under `finch/`, so the `__file__`-relative lookups work unchanged.

Verified on both OSes with the frozen binary and qwen3.6: a headless task, `schedule run` (supervisor → job child),
`schedule start/status/stop` (detached daemon), and on Linux the `/settings` UI through `pty_drive.py --exe dist/finch`.

## Follow-up: screenshot downscale never runs Windows' convert.exe (2026-12-07)

`shrink_for_model` looked up `which("convert") or which("magick")`. On Windows the first hit is
`C:\Windows\System32\convert.exe`, the FAT→NTFS volume converter, and Finch ran it on every big screenshot when PIL was
missing. It only answered "Invalid Parameter" because the arguments weren't a drive. The lookup is now
`osutil.imagemagick()`: v7 `magick` first (`magick identify` for dimensions), then v6 `convert`+`identify`, and on
Windows any `convert` under `%SystemRoot%` is rejected. `shoot_command` uses `osutil.IS_WIN` in place of `os.name`. The
downscale test builds its images through the helper. The X11 window-capture test skips on Windows, where the tool
correctly reports that capture needs X11. Windows suite: 280 passed, 5 skipped (it had 2 failures).

## Follow-up: choose the model server from inside Finch (2026-12-07)

You could set the server address only in `config.json`, with `OLLAMA_HOST` or with `--host`, and `OLLAMA_HOST` always
beat the config. On this WSL setup `OLLAMA_HOST` is exported, so a saved address could never take effect. What changed:

- `/server` (alias `/host`): with no arguments it opens a picker (Ollama / OpenAI-compatible), then asks for the address,
  following the picker convention. Direct forms are `/server <url>` and `/server ollama|openai [url]`. It is also a row
  on Settings › General ("Model server"), which handles it as a `server` request outside the Application, like the other
  sub-dialogs. `App.set_server` rebuilds the backend live (`self.backend = self.agent.llm`), saves it, and lists models
  to show whether the server answers. An unreachable address is still saved, with a warning.
- `config.set_server` sets `server_pinned`, a persisted setting. When it is set, `load_settings` ignores `OLLAMA_HOST`.
  That variable is often Ollama's own *bind* setting, so a deliberate choice inside Finch should beat it.
  `FINCH_HOST` always wins, as an escape hatch. New env vars: `FINCH_BACKEND` and `FINCH_BASE_URL`.
- `normalize_base_url` does for the OpenAI URL what `normalize_host` does for Ollama: adds the scheme, drops the trailing
  slash, and maps 0.0.0.0 to loopback.
- CLI: `--backend` and `--base-url` are new. `--host` sets the base URL when the backend is openai.
- The unreachable-server error is now a short notice, plus a dim line that names `/server`.

Verified: pty walkthrough of `/server` (picker, address prompt, unreachable warning, direct form, `/status`) and of the
Settings row. With qwen3.6, headless tasks succeeded with a pinned config while `OLLAMA_HOST` pointed at a dead port, and
with `--backend openai --host 0.0.0.0:11434/v1` (Ollama's OpenAI endpoint). 289 tests.

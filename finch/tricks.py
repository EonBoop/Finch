"""Registry of the harness "tricks" (Mingbird's small-model mechanisms). Each one can be
switched off from /settings, in config.json ("tricks": {"key": false}) or with
FINCH_ABLATION=key1,key2 for experiments. Everything defaults to on except DEFAULT_OFF.

The hard safety ring (irreversible ops refused) is deliberately NOT in this list."""

# (key, group, label, description)
TRICKS = [
    # ---- prompt & routing
    ("flat_prefill", "Prompt & routing", "Flat prefill",
     "Only send the tool categories the task needs (smaller prompt). Off = all tools every turn."),
    ("qa_layering", "Prompt & routing", "Q&A / task layering",
     "Questions get a chat prompt + read-only tools and answer once. Off = everything is a task."),
    ("auto_enable", "Prompt & routing", "Auto-load known tools",
     "A real tool that isn't loaded gets loaded on the fly instead of refused."),
    ("skill_index", "Prompt & routing", "Inline skill index",
     "The skills tool lists each skill's name and one line, so one call loads a skill. Off = list first, then load."),
    ("skill_first", "Prompt & routing", "Skill-first rule",
     "The task prompt says to load a fitting skill before planning. Off = skills are only listed in the tool."),
    ("skill_preload", "Prompt & routing", "Skill preload",
     "A skill with `preload: <category>` is put into the task when routing picks that category (delegate for subagents)."),
    ("small_model", "Prompt & routing", "Small-model protocol",
     "For ≤4B models: edit_file off up front, bash output trimmed, shell-vs-python hint."),
    ("timebox_parse", "Prompt & routing", "Timebox from task text",
     "Detect 'timebox 40 minutes' / 'within 1.5 hours' in the task and pace the run."),
    ("continue_task", "Prompt & routing", "Continue keeps the task",
     "A bare 'continue' / 'keep going' carries on the last task: self-check, compaction and the critic see the real task, not 'continue'."),
    ("timebox_stop", "Prompt & routing", "Timebox hard stop",
     "When the timebox runs out: tell the model to finish, allow a few more steps, then stop the run."),
    # ---- output repair
    ("salvage", "Output repair", "Tool-call salvage",
     "Turn tool calls written as text (JSON, fences, call:name{…}, finish(...)) into real calls."),
    ("loose_salvage", "Output repair", "Loose call salvage",
     "Salvage also takes {\"action\": \"list_dir\", \"path\": \".\"}-style calls and Python None/True/False."),
    ("aliases", "Output repair", "Name aliases",
     "Map write_file→create_file, bash→run_bash, file_path→path, … instead of failing."),
    ("auto_repair", "Output repair", "Escape auto-repair",
     "Unescape literal \\n in .py files that fail to compile (kept only if it then compiles)."),
    ("workdir_prefix", "Output repair", "Workdir-prefix repair",
     "A file path that starts with the workdir's own name (proj/app.py inside proj/) is taken relative to the workdir."),
    ("truncation_feedback", "Output repair", "Truncation feedback",
     "When output hits the token cap: 'write a skeleton, then append' instead of a generic nudge."),
    ("stall_feedback", "Output repair", "Stall feedback",
     "A reply that goes silent mid-stream (a huge tool call) → 'write it in pieces' instead of an identical retry."),
    ("office_extract", "Output repair", "Office / PDF extraction",
     "read_file turns xlsx, docx, pptx and pdf into text (rows numbered) instead of returning zip bytes."),
    ("vision_check", "Output repair", "Vision check",
     "If the model doesn't report vision support, images aren't sent: you're warned and the model is told it can't see them."),
    ("env_hints", "Output repair", "Environment hints",
     "Explain exit 127, broken pytest plugins, interactive commands, missing arguments."),
    ("debug_hint", "Output repair", "Crash → debugger hint",
     "A native crash (segfault, abort, sanitizer report) in run_bash output gets a hint to rerun it under debug."),
    # ---- anti-loop
    ("dup_block", "Anti-loop", "Duplicate-call block",
     "Block an exact repeat of the previous call (same tool, same args)."),
    ("streak_guard", "Anti-loop", "Streak guard",
     "Nudge after 5 same-tool calls; disable a tool after 8 (4 identical); refusal ladder → hard reset."),
    ("failure_ladder", "Anti-loop", "Failure ladder",
     "3 consecutive failures of a tool → strategy hint (edit_file → disabled, rewrite instead)."),
    ("research_guard", "Anti-loop", "Research guard",
     "Disable web tools after 6 repeats of an identical query."),
    ("todo_guard", "Anti-loop", "Todo guard",
     "Disable todo after 15 plan calls without real work."),
    ("edit_guard", "Anti-loop", "Shotgun-edit guard",
     "4 successful edits of one file without converging → 'find the root cause first'."),
    ("empty_ladder", "Anti-loop", "Empty-turn ladder",
     "Empty outputs: nudge at 3, context hard reset at 6 (×3), then stop."),
    ("repeat_detect", "Anti-loop", "Repeated-text detection",
     "Same prose twice in a row → end the turn."),
    ("stream_loop_guard", "Anti-loop", "Stream-loop guard",
     "Model repeats itself mid-stream (text or reasoning) → cut it off, nudge, retry hotter / without thinking, hard reset."),
    # ---- finish gates
    ("fake_finish_gate", "Finish gates", "Fake-finish gate",
     "Reject finish when no real work was done."),
    ("test_guard", "Finish gates", "Test guard",
     "Harness runs the tests before accepting finish and feeds back the exact failure."),
    ("artifact_gate", "Finish gates", "Artifact check",
     "Files claimed in the summary or named in the plan must exist."),
    ("plan_sync_gate", "Finish gates", "Plan sync gate",
     "The plan must be ticked before finishing."),
    ("self_check", "Finish gates", "Delivery self-check",
     "Re-inject the original task once before accepting finish."),
    ("partial_read_gate", "Finish gates", "Partial-read gate",
     "Reject an answer built on a file the model only read the start of; make it read the rest or script it."),
    ("plan_nudge", "Finish gates", "Stale-plan nudge",
     "Remind the model to tick the plan after 4 productive steps without an update."),
    ("wrap_up", "Finish gates", "Wrap-up summary",
     "If finish has no summary, ask the model for a short closing message."),
    ("endgame", "Finish gates", "Endgame",
     "In the last 10 steps, or once the timebox is up: skip the other finish gates so a finish isn't lost at the limit (the critic still runs). A critic near its step limit is told to give its verdict."),
    ("critic_suspicion", "Finish gates", "Critic zero check",
     "A critic PASS is sent back once when a value (score=, wave=, count=…) was 0 in every check that printed it."),
    ("critic", "Finish gates", "Independent critic",
     "Before accepting finish, a fresh read-only subagent runs checks on the changes; a grounded FAIL rejects finish. Off by default (costs a run)."),
    ("critic_checklist", "Finish gates", "Critic requirement checklist",
     "The critic gets the task as numbered requirements (R1, R2, …), checks each one, and sees the agent's claim last."),
    # ---- context
    ("compaction", "Context", "Tiered compaction",
     "60% truncate old tool output · 75% summarise · 90% rebuild (with task, plan, file list)."),
    ("crawl_guard", "Context", "Crawl guard",
     "Throttle repeated reads of the same big file (byte budget 2× size); never refuses."),
    ("error_recovery", "Context", "Server-error recovery",
     "On repeated 500s: compact + inject a path-breaking message (+ optional restart hook)."),
    # ---- safety (the hard ring is always on)
    ("backups", "Safety", "Backups & trash",
     "Back up before every write (incl. sed -i / redirects); delete_file goes to trash; /undo."),
    ("quiet_redirects", "Safety", "Ignore null redirects",
     "2>/dev/null, 2>&1 and >&2 don't count as file writes, so `find … 2>/dev/null` isn't reported as a rewrite."),
    ("clobber_guard", "Safety", "Clobber guard",
     "Refuse to overwrite a big file with a much smaller one unless replace=true."),
    ("behaviour_tiering", "Safety", "Behaviour tiering (ring 2)",
     "Uninstalls / system changes need confirmation; recursive delete only inside the workdir."),
    ("boundary_confirm", "Safety", "Boundary confirmation (ring 3)",
     "Paths outside the workdir and sensitive files need confirmation."),
]
# Longer plain-language explanations: the problem each trick solves, what it does, and what turning it off means.
# Shown under the short description in /settings and by `/tricks <key>`.
DETAILS = {
    "endgame":
        "A finish attempt near the end of a run can be rejected by a gate (for example the partial-read gate) "
        "with no steps left to recover, so the run ends with nothing delivered and the critic never gets to "
        "check the work. With this on, when 10 steps are left before the 200-step limit, or once the timebox "
        "is up (with Timebox hard stop on), the model is told to finish now, and the fake-finish, test, "
        "artifact, plan, self-check and partial-read gates stop rejecting. The independent critic, if it is on, "
        "still checks the work. The critic gets its own endgame: 4 steps before its subagent step limit it is told "
        "to stop investigating and give its verdict (an unexplained suspicious result counts as FAIL), and on its "
        "last step any call becomes its finish, with its text as the verdict; if it still gave no verdict word after "
        "running checks, one tool-less call over its transcript asks for the verdict. Without this, a critic that spent "
        "its 40 steps reading code handed back no verdict, which counts as UNSURE and lets the finish through. "
        "Off: every gate keeps applying to the very last step.",
    "critic_checklist":
        "Only matters when the independent critic is on. On a 2-hour C++ game build, the critic checked what the "
        "agent claimed (\"make builds, make check passes\") and said PASS, while its own output showed score=0 on "
        "every run of a game whose bot was supposed to shoot and clear waves, and the \"sanitizer\" build wasn't "
        "instrumented. With this on, the task is split into numbered requirements (its bullet points, or its "
        "sentences), the critic is told to run a check for each one and list R1, R2, … with the result in its "
        "verdict, to treat suspicious output (all zeros, nothing changing, the same result for different inputs or "
        "seeds) as a failure unless the task explains it, and to check how a claim was achieved (build flags, "
        "what a test target really runs). The agent's claim moves to the end of the brief. A PASS that names "
        "fewer than half of the requirements is sent back once for the full list. Off: the original brief.",
    "critic_suspicion":
        "Only matters when the independent critic is on. Telling the critic to treat suspicious output as a failure "
        "was not enough: on the C++ game it printed `score=0` in 11 runs and still marked \"bot works\" as passed. "
        "So the harness looks at the critic's own check outputs. When the critic says PASS and some name=number "
        "value was 0 in every one of 3 or more outputs, its finish is sent back once listing those values and "
        "asking whether the task allows that; if the task expects them to change, it should FAIL. Values where "
        "zero is the good result (errors, failed, warnings, exit status, leaks, …) are ignored. Off: a PASS "
        "goes through as written.",
    "critic":
        "The agent checking its own work at finish time mostly re-reads what it wrote and agrees with itself. "
        "Research on agent harnesses found a separate critic with a fresh context does better: it gets only the "
        "task and the diff, runs its own checks (edge cases, every item the task asks for) and returns a failing "
        "command if it finds one. Finch runs that critic as a read-only subagent once the other finish gates "
        "pass. Its verdict counts only when it ran something: a FAIL with no executed check is treated as "
        "unsure and ignored. At most 2 rounds per turn, and a second round only after the agent changed files. "
        "Off by default because each round is a full subagent run (minutes on a local model).",
    "flat_prefill":
        "Small models get confused by long tool lists, and every tool schema costs context. Finch sends a core "
        "set of tools and adds the file, code, web, memory or MCP groups only when the task's wording calls for "
        "them. Off: every enabled tool is sent on every turn, which uses more context and gives the model more "
        "ways to pick the wrong tool.",
    "qa_layering":
        "A question like \"what does this function do?\" shouldn't start a multi-step task. Finch spots questions, "
        "gives them a chat prompt with read-only tools, and stops after one answer; tools that change files are "
        "blocked in this mode. Short follow-ups to a running task still count as part of the task. Off: every "
        "message is handled as a task, with all the planning and finish checks that go with it.",
    "auto_enable":
        "Because of flat prefill, the model sometimes calls a real tool that wasn't sent this turn. Finch loads "
        "that tool and runs the call instead of returning an error. Off: the call is refused, and the model has "
        "to load the tool with enable_tools first, which small models often fail to do.",
    "skill_preload":
        "Small models rarely look up a skill on their own, even when one fits: asked to use subagents, gemma4:12b "
        "never loaded the delegate skill and delegated backwards (it read every file itself, then had a subagent "
        "write the result). A skill can say `preload: agent` (a routing category: file, code, web, memory, mcp, "
        "agent). When the task routes to that category, the skill's steps are added to the task message, so the "
        "model plans with them from its first step. Off: skills are only loaded when the model asks for one.",
    "skill_first":
        "The skills tool lists every skill, but on its own that wasn't enough: in a six-task test on 2026-10-19 "
        "qwen3.6 never called it once, even when a skill fitted exactly (a custom changelog skill, a long log file). "
        "Nothing in the prompt said to look. With this on, the task prompt's real-work rule starts with \"load the "
        "skill that fits it if the skills tool lists one, then\" make the plan. It is left out when the skills "
        "tool is off or every skill is hidden. Off: the model has to notice the skills tool by itself.",
    "skill_index":
        "Every extra turn costs a small model 20-90 seconds and is another chance to wander off. Finch writes the "
        "name and one-line description of each enabled skill into the skills tool itself, so the model can load "
        "the right one in a single call instead of listing them first. Off: the tool only says skills exist, and "
        "the model has to call skills(action=list) before it can load one.",
    "small_model":
        "Models of 4B parameters or fewer get a lighter protocol: edit_file is off from the start (they rarely "
        "match the exact old text), so they rewrite whole files; long bash output is cut to its tail; and they get "
        "a hint about when to use a shell command and when to write a Python script. Off: tiny models are treated "
        "like large ones. Has no effect on models over 4B.",
    "timebox_parse":
        "If the task says \"timebox 40 minutes\" or \"within 1.5 hours\", Finch uses that as the time budget and "
        "warns the model at 50%, 75% and 90% of it. Off: only the timebox from /settings applies, and time "
        "phrases in the task are ignored.",
    "continue_task":
        "Each session remembers the text of its last real task. When you type just \"continue\" (or \"go on\", "
        "\"keep going\", \"resume\", \"carry on\", \"proceed\"), the turn keeps that task. Otherwise the delivery "
        "self-check would remind the model that the task was \"continue\", compaction would keep \"continue\" as "
        "the verbatim task, and the critic would check the work against the word \"continue\". Off: a "
        "continue turn's task is its own text.",
    "timebox_stop":
        "The timebox used to be advisory: the model was warned at 50%, 75% and 90%, then could carry on for as long "
        "as it liked (one 2-hour run took 3h39m). With this on, when the time is up the model is told to finish now "
        "with what it has, gets a few more model calls (Timebox grace on the General tab, 5 by default), and then the run stops (the session is saved; 'continue' "
        "resumes). With Endgame on, those last finishes skip the usual finish gates. Off: the timebox only "
        "paces the run. Also switchable on the General tab, next to Timebox.",
    "salvage":
        "Small models often write a tool call as text (JSON, a ```json block, <tool_call> tags, gemma's "
        "call:name{…} or a bare finish(summary=\"…\")) instead of making a real call. Finch recognises these and "
        "runs them as real calls. Off: such text is treated as a normal reply, so the action never happens and "
        "the run usually stalls.",
    "loose_salvage":
        "Some models write the call as JSON but put the tool name under \"action\", \"function\" or \"tool\" "
        "with the arguments flat beside it ({\"action\": \"list_dir\", \"path\": \".\"}), or use Python's None, "
        "True and False. lfm2.5-8b and hermes3:3b both do this; plain salvage misses it, so the call never runs "
        "and the model repeats it until the turn ends. Finch accepts these forms too (unknown tool names are still "
        "rejected). Off: only the standard shapes are salvaged.",
    "aliases":
        "Models trained on other agent harnesses use their tool and argument names (write_file, bash, file_path). "
        "Finch maps these onto its own (create_file, run_bash, path). Off: a wrong name fails with an "
        "unknown-tool or missing-argument error, and the model has to correct itself.",
    "auto_repair":
        "A common small-model mistake is writing Python with literal \\n sequences in place of real line breaks, "
        "so the file won't compile. When a .py file fails to compile, Finch unescapes it and keeps the fix only "
        "if the file then compiles. Off: the broken file stays as written.",
    "workdir_prefix":
        "Models sometimes repeat the working directory's name in a path: inside proj/ they write proj/app.py, "
        "which creates proj/proj/app.py. When the first part of a relative file-tool path is the workdir's own "
        "name and no such subdirectory exists, Finch drops it and tells the model. Off: the path is used as written.",
    "truncation_feedback":
        "When a reply hits the output-token cap (usually while writing a big file in one go), the call is lost. "
        "Finch tells the model exactly what to do: create a skeleton with create_file, then add to it with "
        "append_file. Off: the model only gets a generic \"continue\" nudge and tends to retry the same "
        "oversized write.",
    "stall_feedback":
        "Ollama sends nothing while the model writes a tool call, so a reply that writes a whole program in one "
        "create_file can go silent for longer than the stall timeout (General tab) and be cut off. Retrying the "
        "same request just writes the same huge call again. Finch instead tells the model to deliver the file in "
        "pieces: create_file with the first part, then append_file the rest. Off: a plain retry after a back-off.",
    "office_extract":
        "Office files are zip archives, so reading them as text gives the model garbage. read_file turns xlsx "
        "(numbered rows), docx, pptx and pdf into plain text, cached until the file changes. Off: read_file "
        "returns the raw contents and the model has to write its own parser.",
    "vision_check":
        "A model without vision support ignores attached images and often describes one anyway, making it up "
        "from the filename. When Ollama's capabilities for the model don't include vision, an @image mention is "
        "not sent (you get a warning and the model is told it can't see it) and read_file on an image returns "
        "a note saying so instead of attaching it. Unknown capabilities (OpenAI-compatible servers) count as "
        "vision-capable. Off: images are always sent.",
    "env_hints":
        "Raw errors don't tell a small model what to do next. Finch adds a short explanation to common failures: "
        "exit code 127 (command not found), a pytest crash caused by a broken plugin, a command that waits for "
        "keyboard input and hangs, or a tool call missing a required argument (with a correct example). Off: the "
        "model sees only the raw error.",
    "debug_hint":
        "A segfault or abort says nothing about where the program died, and small models tend to guess and "
        "rewrite code. When run_bash output shows a native crash (exit 139/134, \"Segmentation fault\", "
        "\"core dumped\", a sanitizer report), Finch adds a hint with the exact debug call to make: build with "
        "-g -O0 and run it under gdb/lldb to see the crashing line, the backtrace and the variables. Only when "
        "the debug tool is switched on. Off: the model sees only the raw crash.",
    "dup_block":
        "Calling the same tool with exactly the same arguments twice in a row almost always means the model is "
        "stuck. Finch refuses the repeat and tells the model it already has that result. Off: repeats run again, "
        "costing time and context.",
    "streak_guard":
        "Catches loops that dup_block misses because the arguments change slightly. 5 calls in a row to one tool "
        "get a nudge; 8 in a row (4 of them identical) disable that tool. If the model keeps calling the disabled "
        "tool, it gets nudged after 3 tries and its context is reset after 10. Off: nothing stops a long "
        "single-tool loop.",
    "failure_ladder":
        "After 3 failures in a row of the same tool, Finch suggests a different approach. For edit_file "
        "(usually old text that doesn't match) it disables the tool and asks for whole-file rewrites. Off: the "
        "model can keep retrying a failing call indefinitely.",
    "research_guard":
        "Small models can search for the same thing over and over. After 6 identical web queries Finch disables "
        "the web tools for the rest of the task. Different queries never count. Off: there is no limit on "
        "repeated searches.",
    "todo_guard":
        "Some models keep rewriting their plan instead of doing the work. After 15 todo calls with no real work "
        "in between, the todo tool is disabled. Planning and ticking off steps as you go doesn't trigger it. "
        "Off: the plan can be rewritten forever.",
    "edit_guard":
        "4 successful edits to one file without the problem going away usually means guessing. Finch asks the "
        "model to stop and find the root cause, at most twice per file, and never disables anything. Off: "
        "no warning about repeated edits to one file.",
    "empty_ladder":
        "Sometimes a model returns nothing (or only an unfinished <think> block) turn after turn. After 3 empty "
        "turns Finch nudges; after 6 it resets the context to the task, plan and file list (up to 3 times); after "
        "that it stops the run cleanly. Off: empty turns just repeat until the step limit.",
    "repeat_detect":
        "If the model writes the same reply twice in a row, it's going round in circles. Finch ends the turn "
        "rather than letting it write the same thing a third time. Off: repeated replies continue.",
    "stream_loop_guard":
        "Watches the reply as it streams. If the model starts repeating the same phrase (in its answer or its "
        "thinking), Finch cuts it off and discards the partial output, then escalates: a nudge, then a retry with "
        "hotter sampling and thinking switched off, then a context reset, then a stop. Off: a looping reply runs "
        "until it hits the token cap.",
    "fake_finish_gate":
        "Small models often call finish straight away and claim success. Finch rejects a finish when nothing "
        "real has happened (no files changed, no commands run, no answer written). Analysis tasks that answered "
        "by reading are allowed through. At most 2 rejections. Off: an empty finish is accepted.",
    "test_guard":
        "If the working directory has tests, Finch runs them itself before accepting finish. On failure it sends "
        "the model the exact file:line and error and asks for a fix. Allowed through after 3 failed attempts, so "
        "it can't loop forever. Off: the model's own claim that the tests pass is trusted.",
    "artifact_gate":
        "Checks that every file the finish summary claims to have made actually exists somewhere below the "
        "workdir, and that every output "
        "file named in the plan exists too. Missing files mean the finish is rejected (at most twice per check). "
        "Off: the summary can mention files that were never written.",
    "plan_sync_gate":
        "If the model made a todo plan, every item must be ticked before finish is accepted, so the plan matches "
        "what was actually done. At most 2 rejections. Off: finish is accepted with unticked steps.",
    "self_check":
        "On long tasks the model loses track of the details it was asked for. Just before accepting finish, Finch "
        "shows it the original task once more and asks it to check formats, names, ranges and every sub-item. "
        "Only happens once per task. Off: no final re-read.",
    "partial_read_gate":
        "read_file returns large files in pieces. If the model is about to answer about a file it only saw part "
        "of, Finch lists the line ranges it never saw and asks it to read the rest or process the whole file with "
        "a script. At most twice per task. Off: answers can be based on a partial read.",
    "plan_nudge":
        "After 4 productive steps without a todo update, Finch reminds the model to tick off what it has done "
        "(at most twice). This keeps the plan, and the progress shown to you, up to date. Off: no reminder.",
    "wrap_up":
        "If the model finishes without saying anything, Finch asks it for a short plain-text summary of what it "
        "did, so you always get a closing message. Off: the run can end with just \"(done)\".",
    "compaction":
        "Stops the conversation outgrowing the context window. At 60% full, old tool output is shortened; at 75% "
        "older turns are summarised; at 90% the context is rebuilt from the task, plan and file list. Uses the "
        "real token count reported by Ollama. Off: the context keeps growing until the model starts forgetting "
        "or the request fails.",
    "crawl_guard":
        "Stops the model reading the same big file again and again. Each file gets a read budget of twice its "
        "size; after that, reads are limited to 2000 characters and the model is told to use a script instead. "
        "It never blocks a read outright. Off: unlimited re-reads.",
    "error_recovery":
        "When Ollama keeps returning server errors (often a crashed or overloaded runner), Finch backs off, "
        "compacts the context and tells the model to try a different approach. If FINCH_OLLAMA_RESTART_CMD is "
        "set, it also runs that command. Off: repeated errors end the run.",
    "backups":
        "Before any file is written (including shell edits like sed -i and > redirects), Finch saves a copy in "
        ".finch/backups/. delete_file moves files to the trash instead of deleting them. /undo restores the "
        "latest change. Off: writes and deletes are final.",
    "quiet_redirects":
        "The backup check treats any > in a shell command as a possible file write, so `find . -name app.py "
        "2>/dev/null` backed up app.py and told the model it had been rewritten in place, which it then had to "
        "make sense of. Redirects to /dev/null or NUL and file-descriptor copies (2>&1, >&2) write no file, so "
        "Finch ignores them. Off: every > counts, which is harmless (an extra backup) but adds a misleading note.",
    "clobber_guard":
        "Stops an existing file over 300 bytes being replaced by something less than half its size, which "
        "usually means the model rewrote it from a partial memory. The model has to pass replace=true to do it "
        "on purpose. Off: any file can be overwritten with anything.",
    "behaviour_tiering":
        "Commands that uninstall software or change the system ask you first (and are refused when no one is "
        "there to answer, e.g. headless or scheduled runs). Recursive deletes are allowed only inside the working "
        "directory. /unsafe turns this off. The hard ring (irreversible operations) is always on.",
    "boundary_confirm":
        "Using a path outside the working directory, or reading a sensitive file (SSH and cloud keys, .env, "
        "credentials, Finch's own config), asks you first. Off: both are allowed without asking. Writing to a "
        "sensitive file is refused either way.",
}

KEYS = [t[0] for t in TRICKS]
# Tricks that cost a lot of model time stay off until the user (or a profile's tricks_on) turns them on.
DEFAULT_OFF = {"critic"}
BY_KEY = {t[0]: t for t in TRICKS}

# Mingbird's ablation names -> trick keys
ABLATION_ALIASES = {
    "finish_gate": ["fake_finish_gate", "test_guard", "artifact_gate", "plan_sync_gate", "self_check"],
    "finish_gate_text_only": ["fake_finish_gate", "test_guard", "artifact_gate", "plan_sync_gate"],
    "anti_loop": ["dup_block", "streak_guard", "research_guard", "todo_guard"],
    "verify_feedback": [],      # handled specially: test guard without the exact failure text
}


def expand(names):
    out = set()
    for n in names:
        n = n.strip()
        if n in ABLATION_ALIASES:
            out.update(ABLATION_ALIASES[n])
        elif n in BY_KEY:
            out.add(n)
    return out


def groups():
    seen = []
    for t in TRICKS:
        if t[1] not in seen:
            seen.append(t[1])
    return seen

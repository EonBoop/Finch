---
name: debugging
description: Use the debug tool (gdb/lldb/pdb) to find why a program crashes or misbehaves
preload: debug
requires: debug
---
# Debugging with the debug tool
1. Reproduce: find the command and input that shows the bug.
2. C/C++: build with `-g -O0`; the target is the program (`./app`), not the .cpp. Python: `main.py` or `-m pytest tests/test_x.py`.
3. Crash or exception: `debug(target=..., args=..., stdin=...)` with NO breakpoints stops where it dies, with backtrace and locals.
4. Wrong value: break just before it goes wrong: `breakpoints=["calc.py:12"]`, `["parse"]` or `["loop.cpp:30 if i == 7"]`, plus `commands=["p total"]`. `next`/`step`/`finish` move within a stop.
5. Every stop shows `bt` and `info locals`; max 5 stops, so narrow with a condition.
6. Read the values, form ONE hypothesis, fix the root cause, rerun the reproduction.

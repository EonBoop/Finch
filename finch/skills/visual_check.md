---
name: visual_check
description: See what a GUI, game, web page or plot really shows: screenshot, compare, fix
preload: visual
requires: screenshot
---
# Checking how a project looks
1. Never start a GUI or server with run_bash (it blocks); screenshot starts and stops it.
2. ONE screenshot call:
   - page, no server needed: `screenshot(target="index.html")`; a running one: `target="localhost:8000"`
   - window/game: `screenshot(target="python3 game.py", wait=3)`; it is started, captured, stopped.
     Raise wait if the scene needs time. It must not wait for terminal input.
   - plot: `plt.savefig("plot.png")`, then `screenshot(target="plot.png")`
3. Compare with the request: every element there, right colour, size, position, text? Anything cut off,
   overlapping, blank or black? Say concretely what you see.
4. Fix, screenshot again, compare. At most 3 rounds.
5. In finish, say what the last screenshot showed and its path.
No window = the program crashed: fix that first.

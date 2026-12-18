---
name: web-game
description: A small game that runs in the browser as one HTML file (canvas, keyboard or mouse). Use for "make a game…".
---

# Web game

1. Pick a scope that can be finished: one screen, one core mechanic, a score, a game-over and restart.
   Write the controls and the win/lose rule in the plan.
2. Write everything into `index.html` (HTML + CSS + JavaScript in one file, no libraries from the web).
   Use a `<canvas>`, `requestAnimationFrame`, and delta time so speed is the same on every computer.
3. Must have: a start screen with the controls, pause (P or Esc), score shown on screen, restart (R or a
   button), sounds made with the Web Audio API only if they are short and can be muted (M).
4. check_app index.html. Read every error, fix it, check again until it reports none.
5. Read the code once more for: things that can leave the screen, speed that grows without limit, and
   restart not resetting all the state. Fix what you find.
6. finish with index.html and say the controls in the summary.

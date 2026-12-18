# Song tools: how they work and what was measured

ACE-Step 1.5 turbo in ComfyUI v0.49 (8 steps, RTX 2070 8 GB). Tested 2026-12-16 on songs made by the kit.
Without listening, each result was checked with measurements (`ffmpeg` decode, 16 kHz mono, 0.1 s frames):

- **kept** parts are compared with the source (per-frame cosine of 40 log-spaced band energies; 1.0 = identical),
- **new** parts are checked for loudness per 5 s, so a silent result shows up,
- **seams** are checked for a sudden jump (spectral flux at the join vs. the song's own 95th percentile).

| Tool | How | Result |
|---|---|---|
| Continue | source latent (silence at its end trimmed) + empty latent for the new seconds; the kit's `KitAudioMask` node marks the new part (1.5 s soft edge); planner (audio codes) **on** | new part keeps going (loudness 0.15–0.37) and sounds like the source (0.96–0.98); seam within the song's normal range. With the planner **off** the new part faded to silence (0.05 → 0.00). 30–40 s for +15–20 s |
| Continue a long song | only the last 45 s of music go in; the start is joined back on with a 0.3 s crossfade (`audio.splice`) | 4-minute song + 60 s: 84 s instead of 474 s (the planner's time grows with the whole length); the joined-on start is untouched (1.000), the 45 s context comes back at 0.94, new part loud (0.27–0.40) |
| Redo part | source latent, mask on the selected seconds (1.5 s soft edges); planner off | kept parts 0.92–0.99, redone part new and not silent; seams a little above normal (13.7–16 vs 11.5). Planner on: same quality, 3× slower (32 s vs 9 s) |
| Cover | ACE-Step 1.5's own cover mode (`ReferenceTimbreAudio` with the source) starting from the source latent; "how close" sets the denoise (0.7 / 0.85 / 1.0) | follows the source's structure (loudness-shape correlation 0.87–0.98). A plain re-noise without the reference (0.75) came out muffled (most energy near 300 Hz), so it is not used. 7–10 s |
| Keep / Cut / Fade / Louder | ffmpeg on this computer (no model), short fades at the cuts, EBU R128 loudness for Louder | instant; durations exact |

Notes

- With 8 steps, denoise below 1 has coarse steps (ComfyUI runs `int(8 / denoise)` steps and skips the first
  ones), so "how close" offers three settings rather than a slider.
- ACE-Step often ends a 20–30 s song early and leaves silence after it. Continue starts from where the music
  stops (`audio.music_end`), not from the end of the file.
- Not judged by ear: whether a cover really takes on the new style. Try it and keep the "close / freer / free"
  setting that sounds best.
- The mask node lives in `launcher/comfy_nodes/kit_audio.py` and is loaded with `--extra-model-paths-config`
  (`custom_nodes:`), so ComfyUI itself is not changed.

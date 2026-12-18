# AI Kit

Open-source AI that runs entirely on your own Linux PC: an Agent that does whole jobs, plus code, research,
web browsing, pictures, video, music and voices. Nothing is sent to a company, and the internet is off until you
switch it on.

![Switching between the Agent and the tools](docs/img/tour.gif)

| | |
|---|---|
| ![The Agent answering, with a picture open beside it](docs/img/agent.png) | ![Making a picture](docs/img/picture.png) |
| ![Making a song](docs/img/music.png) | **Agent**: a chat that plans and finishes jobs with the tools below<br>**Code**: OpenCode, only in the folder you pick<br>**Research**, **Browse for me**: search with sources, and a browser you can watch that fills in forms and collects lists (you submit)<br>**Picture**, **Video**, **Music**: FLUX.2 klein, Wan 2.2, ACE-Step 1.5<br>**Read aloud**, **Voice cloning**, **Read & hear**: Kokoro, Chatterbox, Whisper, OCR |

## Install

```bash
git clone https://github.com/jinst255/AI-toolkit ~/ai-kit && bash ~/ai-kit/setup.sh
```

It asks for your password once (a few system packages and a sandbox rule), builds everything from pinned,
checksummed official releases (about 45 GB, 30–60 minutes), and adds **AI Kit** to the app menu. From the USB
stick, run `bash setup.sh` on the stick instead. Then open AI Kit and get a chat model in **Downloads**
(★ marks the best one for your PC), or use any other open model with **+ Add a model…**: GGUF chat models from
Hugging Face, and over 160 picture, video and music models.

## Needs

- Ubuntu, Mint, Pop!_OS or Debian, 64-bit. NVIDIA cards: driver 580 or newer.
- **NVIDIA RTX**: everything, fastest. **GTX 9xx/10xx**: everything; pictures and video about 3–4× slower.
  **AMD** (RX 400 and newer): chat, pictures, video and music through Vulkan; voices on the processor.
- **No graphics card, 8–16 GB RAM**: chat (small Gemma 4 models), voices and speech-to-text work; pictures, video
  and music need more memory, and the app says so.
- Several graphics cards: the chat model spreads across them, and pictures, video and music use a free one.
- Video (Wan 2.2 14B) needs about 24 GB of free RAM next to an NVIDIA card (15 GB on AMD), so not on 16 GB PCs.
- Not sure what your PC can do? **Benchmark** (left side of the app) tests every feature and picks the best settings.

## Privacy and safety

Two switches, both off to start: **Internet** and **Run commands**. They change live, even mid-task. Every tool runs
in a bubblewrap sandbox that can only change its own folders, and web pages are read by a separate model with
no tools, so text on a page can't take over the Agent.

A third switch, **Work on my computer**, lets the Agent install things and fix problems on your real system. It is
risky, off at every start, and keeps copies of changed files so you can undo them.

**Auto, Manual, Plan** (Shift+Tab): work alone with a safety check on every change, ask before each one, or show a
plan first.

## Updates and giving it to somebody

**Updates** in the app installs new versions from this page and can go back one. `python3 tools/make_usb.py /media/$USER/STICK`
packs the kit with a chat model, voices and small tools onto a 32 GB USB stick (any format).

Press **F1** in the app for the full guide ([docs/GUIDE.md](docs/GUIDE.md)); measurements are in
[docs/RESULTS.md](docs/RESULTS.md). MIT licence; each model and program it downloads keeps its own open licence.

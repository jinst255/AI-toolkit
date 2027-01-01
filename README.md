# AI Kit

**Your own AI workshop, running entirely on your Linux PC.** Give the Agent a whole job and it plans, researches, writes, draws, composes, codes, checks its
own work and hands you the finished files. Open models only. No account, no subscription, and your work stays on your computer unless you switch
the internet on.

![A tour: a job for the Agent, a picture, a song, an answer from the web](docs/img/tour.gif)

## Give it a job, get the finished thing

| | |
|---|---|
| ![A poster made by the Agent, open beside the chat](docs/img/agent.png) | ![A game made by the Agent, running beside the chat](docs/img/game.png) |
| *"Make a one-page poster for our village flower show as a PDF …"* It painted the picture, set the programme, drew the chart and checked the finished PDF, in 6 minutes. | *"Make a colourful snake game with sounds, a high score and a start screen."* It wrote the game, then played it in a browser to test it. |

- **It finishes what it starts.** Jobs can run for hours. It saves after every step, and goes on after a restart.
- **It checks itself.** Apps are clicked through like a person would, links opened again, sums calculated instead of guessed, formulas worked out twice.
  PDFs and
  charts are looked at. What it could not test, it tells you.
- **You stay in charge.** Type to steer it while it works, rewind to any step, or let it show you a plan first.
- **Point at what you want changed.** Select a part of a song, video or text and say what should be different.
- **It remembers** what you ask it to, learns new skills from jobs that went well, and runs jobs on a schedule.

## Every tool also has its own page

| | |
|---|---|
| ![Making a picture](docs/img/picture.png) | ![Making a song](docs/img/music.png) |
| **Picture** (FLUX.2 klein): from words, or change a picture you have. Make it bigger and sharper, cut out the background. | **Music** (ACE-Step 1.5): songs with your lyrics. Continue one, redo a part, make a cover, split it into voice, drums and bass. |
| ![An answer with its sources](docs/img/research.png) | ![A job done on a website](docs/img/browse.png) |
| **Research**: searches, reads the pages and answers with numbered sources. | **Browse for me**: a browser that looks things up, collects lists and fills in forms while you watch. You press Submit. |
| ![A video made from one sentence](docs/img/video.gif) | ![Reading a scanned page](docs/img/read.png) |
| **Video** (Wan 2.2): short clips from words or from a picture. This is one, unedited. | **Read & hear** (Whisper, OCR): text out of scans and photos, subtitles out of recordings. |

And also **Code** (OpenCode, only in the folder you pick), **Read aloud** (Kokoro) and **Voice cloning** (Chatterbox, with a watermark, for people who said yes). It remembers what you tell it, and can **import what Claude, ChatGPT or Gemini know about you**.
Over 160 more picture, video and music models and any GGUF chat model can be added with a click. The chat memory can be as big as 1M tokens, if your PC has room for it.

![The Downloads window](docs/img/downloads.png)

**Downloads** shows what suits your PC, gets several models at the same time, and goes on by itself after a break in the connection or a restart.

## How fast is it?

Measured on a mid-range PC from years ago (RTX 2070 with 8 GB, Ryzen 5 1600, 31 GB of RAM):

| | |
|---|---|
| Chat with a 35-billion-parameter model (Qwen4 35B-A3B) | 22 tokens a second, about 16 words |
| A 1024 × 1024 picture | 8 seconds |
| A 30-second song with singing | 48 seconds |
| A web question, answered with sources | 1 to 3 minutes |
| 168 entries from a website into a table | 1 minute |
| A 5-second video | 7 minutes |

It is made to be thorough, not instant: a whole job takes 5 to 30 minutes. It is also a smaller model than the big online ones and makes mistakes, so check what matters.
All measurements, failures included: [docs/RESULTS.md](docs/RESULTS.md).

## What you need

64-bit Linux, or Windows 10 or 11 ([experimental](#install)), and 16 GB of RAM. The app works out what fits and marks the best model for your PC with a ★.

| Your PC | What runs |
|---|---|
| **NVIDIA RTX** | Everything, fastest |
| **NVIDIA GTX 9xx / 10xx** | Everything; pictures and video about 3–4× slower |
| **AMD** (RX 400 and newer) | Chat, pictures, video and music through Vulkan; voices on the processor |
| **No graphics card** | Chat, voices, speech-to-text and scans. Pictures, video and music need more memory; the app says so |
| **Two to four cards** | The chat model takes what it needs, the others make pictures, video and music at the same time |

<details>
<summary>Details: drivers, distributions, video</summary>

- NVIDIA driver 580 or newer (580 is the last one for GTX cards).
- Setup knows Ubuntu, Mint, Debian, Fedora, Arch, openSUSE, Void and their relatives; on others it says what to install. Tested on Ubuntu 24.04; on the others
  its setup and programs were tried in containers.
- AMD: pictures and music need Ubuntu 24.04, Debian 13 or newer.
- Several cards were tested with simulated ones, not on a real PC with four.
- Video (Wan 2.2 14B) needs about 24 GB of free RAM next to an NVIDIA card, 15 GB on AMD.
- **Benchmark**, on the left side of the app, tries every feature on your PC and picks the best settings.

</details>

## Install

Get one file from the **[newest release](https://github.com/jinst255/AI-toolkit/releases/latest)**:

| | |
|---|---|
| **Linux** | `AI-Kit-Setup-…-Linux.run`. Open a terminal in the folder you saved it in and type `bash AI-Kit-Setup-*.run` |
| **Windows** 10 and 11 (experimental) | `AI-Kit-Setup-….exe`. Open it |

Then open **AI Kit** from the app menu, get the chat model marked ★ in **Downloads**, and give it a first job. Updates come by themselves.

- **Linux**: it asks for your password once (a few system packages and a sandbox rule) and gets everything from pinned, checksummed official releases (25 to 35 GB on
  your disk, 10 to 60 minutes). Stopped halfway? Run the file again: it goes on. From a USB stick, run `bash setup.sh` on the stick instead.
- **Windows**: it needs no administrator rights. The first start asks which program parts you want and gets them (up to about 25 GB with everything). The installer
  has no paid certificate, so Windows warns once: More info, Run anyway.
- **From the source**, on Linux: `git clone https://github.com/jinst255/AI-toolkit ~/ai-kit && bash ~/ai-kit/setup.sh`

> **The Windows version is experimental.** Strata, the fast engine that runs Qwen4 on NVIDIA RTX cards, has not really been tested on Windows yet: the PC it was made on
> has a processor that is too old for it. Qwen4 was tested there with llama.cpp instead, and that works. What is tested on Windows and what is not:
> [docs/WINDOWS-STATUS.md](docs/WINDOWS-STATUS.md).

Press **F1** for the built-in help: every feature explained, with examples to click ([the same guide here](docs/GUIDE.md)).

## Private and safe by design

- **Internet** and **Run commands** are switches, both off to start. They work at once, even in the middle of a job.
- **Every tool is locked in** a sandbox (bubblewrap; on Windows AppContainer) that can change only its own folders.
- **Web pages can't give it orders**: a separate model without any tools reads them.
- **It never types passwords, pays, or presses Submit without asking.** Its browser starts empty, without your logins.
- **Updates are signed.** The app installs only versions signed with the maker's key, checks every file, and never goes back to an older one by itself.
- **Work on my computer** lets the Agent install things and fix problems on your real system. That is risky, so it is off at every start, a safety check looks at each change,
  and changed files are kept so you can undo them.

## Updates and sharing

The app looks for a new version on this page when it starts, shows a short list of what changed, and installs it only when you say so. It can go back one, and one
switch turns the looking off. To give the kit to somebody, `python3 tools/make_usb.py /media/$USER/STICK` packs it with its
models onto a USB stick (32 GB: Gemma 4 26B; 64 GB: Qwen4 35B and pictures).

## Disclaimer

**You use AI Kit at your own risk.** It comes "as is", without any warranty. As far as the law allows, its authors and contributors are not liable for any
damage or loss from using it: files, data, hardware, money, accounts or anything else. AI makes mistakes, so check what matters and keep backups.
In full: [DISCLAIMER.md](DISCLAIMER.md).

---

MIT licence; each model and program it downloads keeps its own open licence. Icons: Lucide (ISC). Typeface: Inter (OFL). Everything shown on this page was
made with the kit.

# AI Kit guide

## Overview
Local AI on this PC; nothing goes online unless the Internet permission is on. Left side bar: the Agent (with
the tools it may use), Single tools (each tool on its own page), Permissions. Top: Downloads, My files, Help,
Dark mode. Each page has a settings card (model, version, where it runs, whether it fits) above the tool.
Performance (side bar, under the tools): a small window showing what is being made right now (the newest words
a model writes, the latest preview frame of a picture or video, a moving waveform for music and speech), model
speed now/average with a 1-minute graph, each card's VRAM, load and temperature, RAM and CPU. Click a VRAM or
RAM bar for what uses it (the chat model, ComfyUI, voices, browser, this window, other programs, free).
While the model reads a long conversation, file or page before answering, the speed says **reading…** with
how far it has got: the card is at full load then, but no words come out yet.
Help → Take the tour points at each part.

## Agent
Chat that can use every tool. Questions get answers; jobs ("make a picture book about…", "research … and write a
report") are planned, done step by step, checked, and reported, even over hours. Saves after every step; Stop
pauses, Resume continues (also after a restart). Type while it works to steer it. Results open in tabs on the
right. Chips: select part of a song, video or text and press "Ask to change the selection" or "Add to chat":
the Agent gets the file and exact seconds or lines. ✕ removes a chip, Ctrl+Z restores it. 📎 Attach adds files.
⋯ menu: copy, retry, save, standing instructions, keep model loaded, open task folder. History: past chats.
You can open another chat or start a new one while one is being worked on: the work goes on, and a bar above the chat
says how it is doing and leads back. A message sent in another chat meanwhile goes out by itself when that work is done.
Charts, pictures, diagrams and web pages an answer made are drawn in the chat; click one to open it. "Show the steps"
lists what was done: click a line for the whole request and its result.
Closing the window is immediate; the model is unloaded behind it (opened again meanwhile, the kit waits for that).
Ring next to Send: how full the model's memory (context) is; click it for what fills it (instructions, tool
descriptions, your messages, attached files, replies, tool calls, tool results, condensed steps), what is free,
and the prompt cache (how much of each request the model could reuse instead of reading again; a low share means
slow steps). "Condense now" (or type /compact) shortens the earlier steps or messages into a summary to make room.
Reloading the model with other settings (e.g. more Memory) while a task works: it pauses and carries on by itself
once the model is back. Messages you send while it works appear where you sent them; several sent in a row are read
together as one. Name a folder in a message ("put it in ~/Desktop/tuner/") and the task may write there (hidden
folders, your home folder itself and system folders never). share_on_wifi: the Agent can serve the task folder to your
phone on the same Wi-Fi (an https link with a QR code; read-only, a secret link). It runs until the kit closes or
you press Stop under the switches, and a folder always keeps the same link, so a QR code you saved keeps working
(after a restart, ask the Agent to share it again). The phone warns about the certificate once: Advanced → Continue.
To install a shared web app on the phone, the phone must trust this computer once: click "Install on a phone" in
the sidebar and scan the code (the kit's certificate can only vouch for home-network addresses, never a real
website). "Open here" opens it on this computer, where it installs without that.
Feedback (top right) turns a problem or an idea into a GitHub issue: you see all of it in your browser before it is
sent, and it can be saved or copied instead.
Task files: outputs/tasks/<date>-<name>/ with a README.md.
Sharing the card: pictures, video and music need a graphics card too. With a second card they go there and nothing waits; with one card the chat model is unloaded for the tool and loaded again after (a minute or two), so a task makes all its pictures together, then the songs. Before unloading, the model saves the conversation it holds to home/slots/ and puts it back after the reload, so it does not read the whole task again (deleted once put back). ⋯ → Keep the model loaded skips that when there is enough RAM. Reading aloud runs on the CPU. If the disk gets nearly full (under 3 GB) a task pauses instead of filling it; free some room and press Resume.

Earlier work: a new chat can carry on with anything made before. Say "the tip calculator from last week" or "that song":
the Agent finds the project and works in its folder (Memory: off for a chat also hides earlier work from it).
Testing before "done": an app or game counts as finished only after the Agent has used it like a person (clicked, typed,
uploaded a sample picture, checked what appears). What it could not test (a phone's camera, a login) is named under
"Not tested" in its report, so you know what to try yourself.
Links are opened once more before it finishes: a removed listing, closed job or missing page is replaced, or named in the report.
Web jobs: it can do the same thing for many items (each gets a browser job of its own), save long lists as a table, fill in a form with
files you gave it (Submit is yours), and use your Sign-ins (see Browse for me) after asking. It also reads Excel, PowerPoint and
Jupyter files, changes words in a Word file without touching its look, and makes PDF, Word and Excel files to hand in. It looks at the charts
and PDF pages it made, and a PDF whose text runs off the page is made again before it says it is done. A plain request gets two
full web searches and up to four quick ones; ask for a "thorough" answer or a "report" for more.
Sums in its answers are calculated and checked, not guessed.

## Rewind and edit
Every step of a task is a checkpoint. Show the steps and press ↶ on one: the task goes back to just
before it (its conversation and its files; files made after are moved to the task's rewound/ folder, nothing is
deleted). Then type what to do differently, or press Resume. "✎ Edit" on any of your messages (also ones sent
while a task works): its text goes in the box; change it and press Send. A message the task has not read yet is
just replaced; otherwise the work after it is undone (after asking) and done again with the new words. Esc or
"cancel" keeps it as it was. Checkpoints are kept two weeks.

## Memory
The AI keeps short facts about you between chats (who you are, what you like, how you want things, projects),
on this computer (home/memory). It saves what it learns by itself (each shows under the chat with Undo) or only
when asked (Manage memory). 🧠 Memory button: click to not use memory in this chat (it reads and saves none);
right-click or ⋯ → Memory to manage: search, add, edit, pin (always given), switch off, delete with Undo,
export, delete all. Typed commands: /remember …, /forget …, /memory, /nomemory.

## Skills
Ready-made know-how for common jobs, as SKILL.md files (the format other AI tools use): picture-book, web-game,
research-report, web-jobs, data-notebook, song-with-cover, study-guide, make-a-skill, fix-my-computer, minecraft-mods. The Agent picks one when a job fits; type /name
(e.g. /web-game a snake game) to use one on purpose, /skills to manage. Say "make this a skill" after a job went
well. Your skills: home/skills; tick or untick to switch them on or off.

## Scheduled jobs
Ask: "check X every 30 minutes and tell me if it changes", "at 18:00 make…", "when I'm done gaming, make 10
wallpapers". They run while the AI Kit is open, one at a time, never during another task; "when free" waits until
no game runs and the graphics card is not busy for 2 minutes. ⏰ button (next to Memory) or ⋯ → Scheduled jobs:
run now, pause, cancel. A desktop notice shows results (only changes, unless asked for every result). A time
that passed less than 15 minutes ago means now; an earlier one means tomorrow, and the Agent says so.

## Tools the Agent may use
Ticked list under the Agent; All / None buttons (None = plain chat). Unticking applies mid-task. ⛔ = blocked by
a permission. Pictures, video and music run on an NVIDIA card: RTX, or GTX 9xx/10xx (slower: the kit starts
them with its PyTorch build for older cards, envs/comfy-gtx); on AMD cards they run through Vulkan (stable-diffusion.cpp for pictures, video and making pictures bigger; acestep.cpp for songs, which needs “ACE-Step 1.5 for AMD cards” from Downloads; Continue needs an NVIDIA card; video is about 4× slower than on NVIDIA), and voices use the processor. The language
model runs on any card (AMD through Vulkan) or the CPU. Files and apps: write files, copy files into folders, try web apps/games in a browser (check_app: errors,
missing files, blocked internet), pack ZIPs, change part of a file (fast fixes in code), search the files,
combine media with ffmpeg (music over a video, join clips or sounds, slideshow from pictures with music, trim,
convert to MP3/MP4/GIF). Read text and speech: text in scans, photos of pages and PDFs, on the CPU (RapidOCR);
"careful" uses GLM-OCR (Downloads, 1.4 GB) for tables and layout, on the graphics card when 2.5 GB is free, else
the CPU (about a minute a page); and what is said or sung in a recording or video (Whisper: a timed transcript and
.srt subtitles; about 10 s per minute of speech). Pictures also: make bigger and sharper (Real-ESRGAN, 2× or
4×, seconds on the card) and cut out the background (BiRefNet, a see-through PNG, about 16 s on the CPU). Music
also: split a song into vocals, drums, bass and the rest, or a karaoke version (Demucs, on the CPU, about 45 s per
minute of music). Looking at pictures (with See pictures ticked): the Agent compares pictures, checks what it made,
watches a few frames of a video and looks at screenshots of the apps it builds. When a choice is really yours
(which of two designs, a name), it asks with a ❓ bubble and buttons; click one or type. If it gave a default it
waits that long, then goes on with the default and says so; otherwise it waits for you.

## Apps, games and other artifacts
Ask for an app, game, web page, diagram, table or document: the Agent makes it in the task folder and it shows
in the results panel. Apps and games are a folder with index.html; the Agent puts its pictures, music and sounds
in that folder, tests it in a browser and fixes errors. Ask "make it into a ZIP" to take it elsewhere (or ⋯ →
Export as ZIP). The preview has no internet and only sees the app's folder; Open ↗ shows it in your browser.

## Permissions
Internet: off blocks all web access (Research, Browse, web search for the Agent, Strata updates). Run commands:
off blocks running programs (Agent's command tool, OpenCode's commands). Both start off and
apply at once. Downloads in the Downloads window ignore Internet (you press Get yourself). Tools run in a
bubblewrap sandbox that can write only its own folders. If bubblewrap can't start, a note under the switches says
so: the fallback (Landlock) is weaker, so keep Run commands off there unless you trust the job; setup.sh fixes it.

## Auto, Manual and Plan
The button at the left under the typing box (Shift+Tab in the box changes it, also while it works):
- **⚡ Auto** (default): works alone until it is done; nothing to click. In its own task folder it is closed off anyway. On your
  real computer (next section) a safety check looks at every change first and stops the risky ones; the Agent then finds a
  safer way, or leaves it and tells you the command. Only after three stopped changes in a row does it ask you.
- **✋ Manual**: asks before each command, each website job and each change outside its task folder. Allow, Allow all like this
  (e.g. every "flatpak install"), Allow all in this task, or Don't. You can also type what you want instead.
- **📋 Plan**: only looks, reads and researches, then shows a plan. "Do it" goes on in Auto, "Do it, but ask me before each
  change" in Manual, "Keep planning" looks further; or type what to change.

The Code page has the same button: OpenCode then works without asking, asks before edits and commands, or starts in its
Plan agent. Scheduled jobs always run in Auto.

## Work on my computer
The third switch lets the Agent work on your real system: "I have Prism Launcher, install the Photon and BSL shaders",
"my left mouse button stopped working, find out why and fix it", "my desktop keeps crashing". **It is risky: a small model
makes mistakes, and a wrong change can break a program or stop the desktop from starting.** So it is off at every start,
asks you to confirm the warning, and never applies to scheduled jobs.
Looking (logs, hardware, settings, folders) is free. Who decides about changes depends on the mode above. In Auto it is the
safety check: the same model in a separate conversation, which sees your words, the command and the files it touches, but not
the web pages and logs the Agent read, so text in those cannot talk it round. It is an AI too and can miss something (measured
with Qwen4 35B: 27 of 27 test commands judged right; Gemma 4 26B: none let through, one stopped needlessly; the small E2B let
2 through). Never done in any mode: wiping drives or whole folders, reading saved passwords and keys, running a script in the
same step it is downloaded, changing the kit's own safety.
Administrator commands need your password once, typed in your system's own window; the kit never sees it. Tick "Ask for my
password now" when you switch it on, and it can also do those while you are away. The rights end when you switch it off or
close the AI Kit. When it needs the password later, a notification says so and it waits 10 minutes, then goes on without.
Before a file is changed a copy is kept for 60 days (home/system-backups): say "undo that". What was done is listed in
computer-changes.md in the task folder, with the lines that changed in each file. Commands that download or install also need the Internet switch.

## Benchmark
The Benchmark button is next to Performance on the left. It uses each feature for real, checks that the result is right
(words are heard back, answers are correct, pictures are not blank), and times it. **Quick** (about 6 minutes): the
chat model (loading, writing, reading long texts, right answers, using tools, seeing), voices, scans, app testing, pictures,
a song, web search. **Full** (about 20 minutes with an 8 GB card): also each other downloaded chat model, each graphics card by
itself, video, voice copying, song splitting, a small real Agent job, a web question and the browser agent. The report says
what this PC is good at, what slows it down (heat, a slow slot, RAM or drive, other programs) and which model and cards to
use, with a button that sets them, and what changed since last time. Its times and memory then replace the kit's estimates.
Reports and samples: outputs/benchmarks. Nothing is sent anywhere.

## Updates
"Updates" at the top: which version you have, what is new, Look for updates. While Internet is allowed the kit looks by
itself once a day and the button turns blue when there is something; nothing is installed without you. An update replaces
only the kit's own programs, never your models, chats, files or settings. If the new version does not open, the old one is
put back at the next start; "Go back a version" does it by hand. In a terminal: python3 launcher/aikit/update.py
check, apply or rollback.

## Model settings
Shared by Agent, Code, Research, Browse for me (one model; switching between them reloads nothing). Model, Version
(★ = best for this PC; quality % = agreement with the full model; size in GB), Memory (context: 32K/64K/128K tokens,
each with measured extra GB), Think before answering (better on hard tasks, slower, no extra memory), Run on
(tick cards; CPU + RAM lets what does not fit live in RAM), See pictures (the model can look at pictures; needs
its picture reader, which comes with the model; "Get it" shows when it is missing; measured: +0.3 GB RAM with Strata, +1.7 GB with llama.cpp, a little
slower writing). Badge: Fits / some in RAM / slow / does not
fit. Advanced: engine (Strata = fastest on RTX, experimental on GTX, not on AMD; llama.cpp = any card and the CPU),
expert layers in RAM (llama.cpp; Automatic recommended). Load model / Unload; it also loads by itself when used.
"Reload with these settings" appears when a setting changed. **+ Add a model…**: any open model in the GGUF
format. Paste a Hugging Face link (a model page, one file, or a folder in it) and pick a build (a 4-bit one is
suggested, with how it would run on this PC), or choose a .gguf file on this computer. Downloads are checked
against Hugging Face's checksums and go in models/llm/custom/; split files and a picture reader (mmproj) come
along. Your models run with llama.cpp and are marked "(yours)"; remove them in the same window. A second tool group (pictures/video/music, or
voices) loads beside the model when memory allows, else the kit asks before unloading.

## Code
OpenCode in a terminal window, limited to the project folder you choose. The button beside Open sets how it works: Auto, Manual or Plan. Use 64K–128K
Memory for big projects. /help inside OpenCode lists its commands.

## Research
Question → answer with numbered sources. Depth: Quick (1 round, ~4 pages), Standard (≤3 rounds, ~14 pages), Deep
(≤6 rounds, 32 pages, 10+ min). Each round a planner checks what is still missing and searches again. Pages are read
one by one by a separate model with no tools (pages cannot give it orders); pages that try are ignored and listed.
Page list: ✅ used, ▫️ nothing useful, 🚫 blocked, ⚠️ ignored; double-click opens one. "Stop and answer" writes
the answer from what was read. Needs Internet.
It first splits the question into the things it asks, searches for each, and picks the most promising results of all
searches. Long pages are read around the parts about your question, PDFs too; sites that refuse simple readers are
tried with a hidden, sandboxed browser. At the end the numbers in the answer are looked up in what was read: one that
is not there is corrected or marked ⚠️. Good for facts, specs, news and comparisons; for the live offers of one shop
use Browse for me.
Then ask on: "and which of those is the quietest?" keeps the notes and pages it has, and searches only for what is missing. **＋ New**
starts another subject. A listing or job that the page itself calls gone or closed is not reported as available. Of a YouTube
page it reads the title and description, not the video.

## Browse for me
The kit's own browser agent, built like a browser side panel: a Chromium window with a chat panel in it (**Alt+K**
opens the panel). Type the job there or on this page. It works in the tab you are looking at (or opens one),
clicks, types, scrolls, hovers, presses keys, opens and switches tabs, searches (through the kit's SearXNG), reads
pages and downloads files (into the task folder). While it works the page has a blue border and the element it is
about to use is marked. It keeps notes of what it found (📝 in its list), so it does not go back for them, and it sees
a shop's products as one list with price, details and address.
- **👁 Window / 🙈 Hidden** (also "Browse hidden (headless)" in the Agent's list): watch the browser, or let it work without a window. It can
  be changed in the middle of a job; the browser then starts again where it was. Shown is the default, and better: many sites
  (Indeed, Glassdoor, Reddit, Newegg, eBay) refuse a hidden browser and open in a window, so for such a site the window appears by itself
  until the job is done.
- **Robot checks**: many let the browser in after a few seconds, so it waits for that. For the others it asks you to pass the check in the
  window, and never tries to get around one. No hurry: the tab stays open, the job goes on with other sites, and when you have passed the
  check it comes back to that site by itself. What is still waiting at the end is named; pass it and say "go on". "Let me pass robot checks"
  (under 👁 Window) off: such sites are skipped without asking. Some sites (Zillow, Apartments.com) refuse more often than others.
- **Games**: it can hold keys, make a whole series of timed moves and then look at the picture. The game's clock stands still while it
  thinks, so a slow model can play a fast game. Needs a model that sees pictures.
- A pop-up in the way is closed with its own button. An address in an answer that was on no page it read is sent back or marked.
- **Ask before acting** (default): it first shows a short plan; Allow to start. **Act without asking** skips that.
- Either way it asks before anything that buys, signs in, sends, posts, deletes or confirms, and never types into
  password boxes. Questions appear in the panel and on this page; answer in either.
- **Pause · take over**: it stops after the current step; do things yourself, then **Resume** (it looks at the
  page again first). **Stop** (Esc in the panel) works even while it is thinking. **New** starts a new conversation.
- Models that see pictures also look at a screenshot when the page text is not enough.
- **Checked before you see it**: addresses, prices and sums in its answer, and statements about a page (a job's requirements, an
  offer's terms) against what that page really says. What does not hold goes back once with the page's own words; what still does
  not hold is marked ⚠️. It is a word check, not a proof: read a posting yourself before you apply.
- **Long lists** (100 employers, all listings under $900): it saves them to a table (CSV) as it goes, page after page. It writes the
  first two rows itself; the rest of the list is read from the page the same way. When it stops at its
  step limit, send "go on".
- **Forms**: it reads each field with its label, fills in what you gave it and leaves the rest empty. Submit is yours: the page stays
  open, filled in. **📎 Files**: a file it may attach (a resume); it asks before each one, and besides these can only use what it downloaded in the
  same conversation ("download my last submission and attach it to the final essay").
- **🔑 Sign-ins**: for jobs behind your own login (course pages, a job site). Sign in to a site… opens a second browser where you
  sign in yourself; the kit never sees the password. That browser remembers you, and while a job runs it can open only the
  sites on your list, whatever a page says. Forget all my sign-ins deletes everything. The folder (home/browser-accounts) is hidden from the kit's
  other tools, is never copied to a USB stick or an update, and holds your sessions unencrypted: anyone who can read your files
  could use them. It needs the full sandbox (bubblewrap).
- **⚪ My Chrome** (also in the Agent's list): lets jobs use the Chrome, Brave, Edge, Chromium or Vivaldi you have open, for sites that
  refuse any other browser (Zillow, Apartments.com) or where you are signed in. No extension. Off until you connect it: once, tick
  "Allow remote debugging for this browser instance" on chrome://inspect/#remote-debugging; then Connect here and Allow in Chrome, each time.
  - What it may do is all in that window and counts at once: which sites (or every site but some), typing, attaching files, pressing Submit
    or Send (it asks each time), which of your open tabs, and whether the Agent has to ask you for each task. All of it starts off.
  - Chrome gives a connected program full control. The kit does not hand that to the AI: a gatekeeper outside the AI's sandbox passes on only its own
    tabs and the ones you ticked, only on the allowed sites, and nothing about cookies, saved passwords, settings or downloads.
  - What it cannot protect: on an allowed site where you are signed in, the AI sees what you see. Allow your mail or your bank only for a good
    reason. Some sites' terms forbid programs, also in your own browser.
  - It ends with Disconnect, when the Internet permission goes off, when the kit or Chrome closes, or after half an hour without use. Only the
    lists of sites are remembered. "Everything off" clears those too. It needs the full sandbox (bubblewrap).
- **Mouse and keyboard only** (under Sign-ins): it reads the page like a screen reader and only clicks and types; nothing of the kit
  runs in the page. Slower; also for pages where its normal clicks do nothing.
- For web developers: ask it to check CSS selectors on a page; it counts the matches and tests replacements.
Without Sign-ins it is a throwaway profile: no logins, no saved passwords. Needs the Internet permission. Page text is treated as
untrusted (it cannot give the AI orders). Measured: 20-70 s and 1-10 steps for a lookup or a download, up to about 3 minutes to compare several pages,
1-2 minutes for a form, 6 minutes for a list of 168. Whole Agent jobs on real sites (5 internships or 5 homes that fit): 20-30 minutes.

## Read & hear
Drop a picture, scan, PDF, recording or video (or Open a file…). Read the text: OCR on the CPU; Careful = GLM-OCR
for tables and forms (Downloads). Recordings and videos: Write down what is said: Whisper, with times; Careful =
the bigger Whisper model (music, accents, noise; about 3× slower). Save subtitles (.srt) puts them in My files →
read. 👁 Describe (pictures and videos): the model describes it or answers your question; needs the model loaded
with See pictures ticked. Copy, Save as file, Continue with the Agent → (translate, summarise, make notes…).

## Picture
FLUX.2 klein 4B. Describe the picture, pick Quality, Make it (Ctrl+Enter). Start from a picture to edit it
(describe the change). Seed: same words + same seed = same picture (empty = random). Reuse prompt & seed puts a
result's settings back. Double-click the preview to see it big. Runs on NVIDIA (RTX fastest) and AMD cards.

## Video
Wan 2.2 14B with its 4-step speed-up (lightx2v LoRAs). Quick: 2 s at 480p, to try an idea. Best: 5 s at
480p, about 7 min on an RTX 2070. Sharp: 5 s at 960×544, about 11 min (720p does not fit on an 8 GB card).
Animate a picture makes the picture the first frame; it needs its own download, "Wan 2.2 14B from a picture"
(about 30 GB more). Get "Wan 2.2 14B" in Downloads (about 37 GB); a preset whose model is missing says
"(not downloaded)" and offers Downloads. Clips play on the page: Space plays, ←/→ skip 5 s, speed and volume controls, drag on the bar to select. Edit: Keep selected part (saves a
new clip), Ask the Agent to change it (the clip or part goes to the Agent as a chip). Runs on NVIDIA (RTX fastest) and AMD cards (about 4× slower); needs about 25 GB of RAM on NVIDIA, 15 GB on AMD.

## Music
ACE-Step 1.5. Style + lyrics ([verse], [chorus] buttons), length, tempo, key, language → Make a new song.
Waveform: click to jump, drag to select a part, double-click to play from there. Continue (adds to the end), Redo
part (selected part again), Cover (new style, same melody), quick edits (Keep part, Cut part, Fade out, Louder).
Use my own audio brings in a recording. Every result is a new file. Making a real recording longer (e.g. "make
this song 8 minutes"): the Agent plays a section of the real recording a second time, joined at seamless points,
and has ACE-Step play that second time anew (same tune, chords and sound, different playing, matched to the
recording's tone and loudness), so it is the same song but not a copy; the song's own ending stays. Ask for it
"closer to the original" or "more different" to change how freely it is played. Say "repeat it exactly" for a plain replay (no graphics card
needed). "Continue" instead writes new AI music after the end (same sound, not the same tune), in 75-second rounds.
Results that are quiet show "🔉 Quiet · Make louder" (a louder copy; the original stays).

## New models for pictures, video and music
**+ Add a model…** on those pages opens a list of open models that ComfyUI's makers keep ready (over 160: Qwen Image, Z-Image,
Wan, LTX, Hunyuan, Stable Audio…), with their size and whether they should fit this PC. "Look for newer ones" gets the latest list
(Internet on). Add and download: the model then appears under Model on its page, and the Agent uses the one chosen there.
A model that is not in the list: get its ComfyUI workflow from its page (a .json, or a picture made with it) and choose "Use a
workflow file…". The kit reads what it needs, downloads it from Hugging Face with checksums, and finds the prompt, size,
length and seed by itself. Quality then offers "As its makers set it" and lighter ones.
Limits: they run on NVIDIA cards (AMD uses the kit's own models). Not taken: workflows that need a video, a recording, a mask or
several pictures, add-ons made by others, files in the old formats that can hold programs, and talking faces of people. A model
newer than the kit's ComfyUI says it needs an update. Editing songs works with ACE-Step only. New voice models need an update of
the kit; chat models are added on the Agent page.

## Read aloud
Kokoro. Text (or Open a text file…), voice, speed 0.5–2×, Speak. Runs fine on the CPU. Speech is levelled to
normal loudness (-16 LUFS).

## Voice cloning
Chatterbox speaks text in the voice of a 10–20 s recording. New voice: type a name, then ● Record or Use an audio
file. Every clip has an inaudible Perth watermark. Only clone voices with the person's permission.

## Players
Space play/pause, ←/→ 5 s, speed (keeps pitch), volume, drag to select, ✕ clears the selection, double-click
plays from that point. Add to chat / Ask to change the selection send the part as a chip to the Agent.

## Results panel
Right side of the Agent. Tabs (Ctrl+Tab / Ctrl+Shift+Tab, Ctrl+W closes; drag to reorder). Open… (Ctrl+O): pick
any file of this chat, newest first; caches, libraries and hidden folders show only when you search or tick the
box; "Another file on this computer…" for the rest. Shown in the app: web pages and apps (running; Preview /
Source, ↻ Restart or F5, problems listed with "Ask the Agent to fix these"), Mermaid diagrams (.mmd), 3D models
(GLB/GLTF), PDFs, pictures (PNG, JPG, WebP, GIF, TIFF, SVG…; scroll to zoom, double-click to fit), songs, speech
and videos, tables (CSV, TSV, Excel; click a heading to sort), JSON as a tree, Word documents, ZIP contents
(Unpack to a folder), code with colours. Text, code, web pages and diagrams: Edit, then Save. Read text: OCR for
pictures and PDFs (Copy, Add to chat, Read carefully). Open ↗: the computer's own app. ⋯: show in file manager,
Export as ZIP, copy path. "Edit in Picture →" etc. opens the tool's page with the file. ✨ Improve: one-click jobs
for the Agent (pictures: bigger and sharper, cut out the background; songs: split into parts, karaoke, write down
the words; videos: subtitles). The original file stays. The buttons wrap to two lines when the panel is narrow.

## Downloads
More models, their sizes and free space. Pause/resume; continues next start. A model's picture reader comes along
with it. What was not on the USB stick (Qwen4 35B, pictures, songs, video) is downloaded here.

## Layout
Drag dividers (line with a grip) to resize; double-click resets. Ctrl+B hides the side bar, Ctrl+Shift+S folds the
settings card, Ctrl+Shift+F hides the top bar (⌃ button bottom right). Sizes are remembered.

## Shortcuts
Everything works from the keyboard. **Ctrl+K** finds any page, action or setting by name (type, ↑/↓, Enter).
**F6** / Shift+F6 jumps between the side bar, the page and the results panel; Tab / Shift+Tab moves within
them (an outline shows where you are), Space or Enter presses, Esc closes a window or stops.

Ctrl+Shift+I Internet switch · Ctrl+Shift+C Run commands switch · Ctrl+Shift+L load / unload this page's model or tool ·
Ctrl+Shift+D downloads · Ctrl+Shift+J scheduled jobs · Ctrl+Shift+M memory · Alt+I ✨ Improve the open result ·
F1 help · Ctrl+/ shortcuts · Ctrl+1…9 pages (1 = Agent) · Alt+←/→ or mouse side buttons: back/forward ·
Ctrl+Tab / Ctrl+Shift+Tab: next/previous result tab (else page) · Ctrl+W close tab · Ctrl+O open a file in
the results panel · F5 restart a web app · Ctrl+N new chat · Ctrl+H
history · Ctrl+L focus the message box · Shift+Tab in it: Auto, Manual, Plan · Ctrl+R results panel · Enter send (Shift+Enter new line) · ↑ last message
· Ctrl+Enter make it · Esc stop · Ctrl+Z / Ctrl+Y undo / redo in text boxes (Ctrl+Z also restores a removed chip)
· Ctrl+B side bar · Ctrl+Shift+S settings card · Ctrl+Shift+F top bar · Space play/pause · ←/→ seek · Ctrl+Q quit.

Typed in the chat: /compact (condense), /remember …, /forget …, /memory, /nomemory, /skills, /<skill name>.

## Files
outputs/ (My files): media/ (pictures, videos), music/, speech/, research/, chats/, tasks/, benchmarks/. Models in models/.
Logs in home/logs/. Voice typing (Vocalinux) is a separate app: extras/voice-typing.sh installs it.
To remove the kit: delete its folder (~/ai-kit), ~/.local/share/applications/ai-kit.desktop and /etc/apparmor.d/ai-kit.

## Troubleshooting
The window or a tool closed by itself and the status line says the computer ran out of RAM: pick a smaller version (or shorter chat memory), unload other tools, or close other programs. On PCs with 8–16 GB and no graphics card, use Gemma 4 small (E2B for 8 GB, E4B for 16 GB) from Downloads; the first answer takes a minute or two while it reads its instructions.
"Not enough graphics memory free": another program (or another kit tool) uses the card; unload it, tick another
card, or allow CPU + RAM. Slow answers: pick a smaller Version, or less Memory. Model "stopped by itself":
see home/logs, try llama.cpp. Research finds nothing: the message says why (search engines refusing for a while, or no match); try again later, other wording, or Browse for me. Browse gives no
answer: name the website, make the task smaller, press Send again to let it continue.
An AMD card is not listed (or shows "(AMD)" but stays unused): it needs the amdgpu driver and Mesa's Vulkan driver (setup.sh installs mesa-vulkan-drivers). Radeon HD 7000 / R9 200-300 cards start with the older "radeon" driver: add `amdgpu.si_support=1 radeon.si_support=0 amdgpu.cik_support=1 radeon.cik_support=0` to the kernel options (GRUB) and restart.
If the AI Kit closes unexpectedly, start it again: it stops the model and tools the last session left
running (so their memory is free) and offers to resume an unfinished task.

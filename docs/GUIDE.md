# Start

## Start here
AI that runs on this computer. Nothing goes online unless you allow Internet.

1. **Get a chat model.** Downloads (top) → Get the one marked ★ best for this PC. From a USB stick, one is there already and loads by itself the
   first time.
2. **Load it.** Press **Load model**. It takes a minute or two and then stays ready.
3. **Ask.** On the Agent page, type a question or a whole job, and press Enter.
4. **Give it what it needs.** The switches are at the bottom left: **Internet** for anything on the web, **Run commands** for code.
5. **Try Benchmark** (left side). In a few minutes it tests every feature on this PC and picks the best settings.

The Agent's empty page shows six examples; click one to put it in the box. **What it can do** (next section) has more. Or drop in a PDF and ask
what you have to do, and by when.

Point at any button for a moment to see what it does. **Help → Take the tour** walks you around the window.

## What it can do
In the app, click an example to put it in the Agent's box; change it as you like, then press Enter.

**Make something**
- "Make a colourful snake game with sounds, a high score and a start screen."
- "Make a 4-page picture book about a robot who learns to paint, and read it aloud."
- "Make a 30-second lo-fi beat for studying, and a matching square cover picture."
- "Make a one-page fact sheet about lighthouses as a PDF, with a watercolour picture and a chart."

**Find something out** (needs Internet)
- "Compare heat pumps and gas boilers: efficiency, lifetime and running cost, with sources."
- "Collect every book in the travel section of books.toscrape.com in a table: title, price, stars."

**Work with your files** (Attach, or drop them in)
- "Summarise this in 10 points and list anything I need to act on."
- "Clean up this table, tell me what was wrong with it, and make a notebook with charts."
- "Write down what is said in this recording, with times."

**Write programs** (needs Run commands)
- "Write a Python script that renames the photos in a folder by the date they were taken. Test it on a few made-up ones."

**How long it takes**, on a PC with an 8 GB RTX 2070: a picture 8 seconds, a 30-second song 48 seconds, a quick answer from the web 1 to 3 minutes, a long list from
a website 1 to 5 minutes, a 5-second video 7 minutes. A whole job with several steps takes 5 to 30 minutes. **Benchmark** measures yours.

## The window
- **Left side**: the Agent and the tools it may use, Single tools (each on a page of its own), Performance, Permissions. Each tool has its own icon and
  colour everywhere. A green dot means its model is loaded and ready.
- **Top**: Downloads, My files, Help, Feedback, Updates, Dark mode. The button at the far left hides the side bar.
- **Settings card** above each tool: the model, its version, where it runs and whether it fits. Click its line to fold it.
- **Performance**: what is being made right now (the newest words, the latest picture frame, a waveform), speed now and on average,
  and each card's memory, load and temperature. Click a VRAM or RAM bar to see what uses it.
- While the model reads a long conversation or file, the speed says **reading…** with how far it is. The card is fully busy then, but
  no words come out yet.
- **Feedback** turns a problem or idea into a GitHub issue. You see all of it in your browser before it is sent.

## What it can't do
Good to know before you hand it something:
- **It makes mistakes.** It is a smaller model than the big online ones. Check facts, prices and postings that matter before you act on them.
- **Long jobs are slow.** Finding five good internships or homes takes 20 to 30 minutes. You can leave it alone meanwhile.
- **It never types passwords, pays, or passes robot checks.** You sign in yourself, press Submit yourself, and pass a check when it asks.
- **Some websites refuse it.** Allow its window, or connect My Chrome. Some sites' own rules forbid programs altogether.
- **No talking faces of real people**, and voices only with the person's permission.
- **Fine mouse work** (drawing, action games) is weak. It can play simple web games.
- **It cannot watch YouTube.** It reads the title and description. For a video file on your computer it does write down what is said.
- **Small models** (Gemma 4 E2B, E4B) are fine for chat and short texts, but not for long jobs.

# The Agent

## Agent
A chat that can use every tool. Questions get answers. Jobs are planned, done step by step, checked and reported, even over hours.
- **While it works**: type to steer it. Stop pauses, Resume goes on, also after a restart. It saves after every step.
- **Results** open in tabs on the right. Charts, pictures, diagrams and web pages are also drawn in the chat; click one to open it.
- **Change part of something**: select part of a song, video or text, then "Ask to change the selection" or "Add to chat". The Agent gets the
  file and the exact seconds or lines as a chip. ✕ removes a chip, Ctrl+Z brings it back. **Attach** adds files.
- **Several chats**: open another one while a job runs. The job goes on, and a bar above the chat leads back. A message you send
  elsewhere meanwhile goes out by itself when that job is done.
- **Show the steps** lists what was done. Click a line for the whole request and its result.
- **⋯ menu**: copy, retry, save, standing instructions, keep the model loaded, open the task folder. **History**: past chats.
- **Earlier work**: say "the tip calculator from last week" or "that song". A new chat finds it and works in its folder.
- **Your own folders**: name one ("put it in ~/Desktop/tuner/") and the task may write there. Never hidden folders, system folders or your
  whole home folder.
- **Files**: every task has a folder, outputs/tasks/<date>-<name>/, with a README.md.

**What it checks before it says "done"**
- An app or game was used like a person would: clicked, typed, looked at. What it could not test is named under "Not tested".
- Links are opened once more. A removed listing or a missing page is replaced, or named in the report.
- Sums are calculated, not guessed. With a graphics card, formulas and units it used from memory are worked out a second time.
- A new PDF is looked at before the job ends, and chart bars that came out invisible are found. A PDF whose text runs off the page is made again, and one with more pages than you asked for is printed smaller.
- A second look compares the result with your request and sends it back when something is missing.

**How much it searches**: a plain request gets two full web searches and up to four quick ones. Ask for a "thorough" answer or a "report" for more.

**Documents**: it reads Word, Excel, PowerPoint, PDF and Jupyter files, changes words in a Word file without touching its look, and makes PDF, Word
and Excel files to hand in.

## The memory ring
The ring shows how full the model's memory (context) is. Click it to see what fills it, what is free, and how much of each request
it could reuse instead of reading again (a low share means slow steps).
- **Condense now** (or /compact) shortens earlier steps into a summary to make room.
- You can reload the model with more Memory while a task works. The task pauses and goes on by itself.
- **One graphics card**: the chat model steps aside for pictures, video or music and comes back after (a minute or two), so a task makes all its
  pictures together. It saves the conversation first and puts it back, so nothing is read twice. ⋯ → Keep the model loaded skips this when there is
  enough RAM. With a second card, nothing waits.
- If the disk is nearly full (under 3 GB), a task pauses instead of filling it.

## Auto, Manual and Plan
How much it asks. The button left under the typing box, or **Shift+Tab** (also while it works):
- **Auto** (default): works alone until it is done. In its task folder it is closed off anyway. On your real computer a safety
  check looks at each change first and stops the risky ones. The Agent then finds a safer way, or leaves it and tells you the command. After three
  stops in a row it asks you.
- **Manual**: asks before each command, website job and change outside its task folder. Allow, Allow all like this (every "flatpak
  install"), Allow all in this task, or Don't. You can also type what you want instead.
- **Plan**: only looks and researches, then shows a plan. Do it, Do it but ask me before each change, or Keep planning.

**Ask me questions first**, in the same menu, goes with any of the three: up to three short questions before a big job.

With a small model (under 9 GB), Auto asks you before it changes your real computer: tests showed that small models are not a good enough check.
The Code page has the same button. Scheduled jobs always run in Auto, and never on your real computer.

## Tools the Agent may use
The ticked list under the Agent. **All** / **None** (None = a plain chat). Unticking works in the middle of a job. A small red lock means a permission blocks it.
Without a graphics card and with less than 24 GB of memory, pictures, video and music start unticked: they would not run, and fewer tools make answers start sooner.
- **Pictures, Video, Music**: on NVIDIA cards (RTX, or GTX 9xx/10xx: slower) and on AMD cards through Vulkan (video is about 4× slower there; songs need
  "ACE-Step 1.5 for AMD cards" from Downloads; Continue for songs needs NVIDIA).
- **Pictures also**: bigger and sharper (2× or 4×, seconds), and cutting out the background (about 16 s).
- **Music also**: split a song into vocals, drums, bass and the rest, or make a karaoke version (about 45 s per minute of music).
- **Read aloud, Read text and speech**: on the processor. Text from scans, photos and PDFs; what is said or sung, with times and subtitles.
- **Files and apps**: write and search files, try web apps in a browser, make ZIPs, join and convert media (ffmpeg).
- **Looking at pictures** (with See pictures ticked): it compares pictures, checks what it made, watches frames of a video, looks at screenshots.
- **Voice cloning**: attach a recording and say "read this in that voice". It asks once whether you have the person's permission, and keeps the voice for next time.
- **Questions**: with "Ask me questions first" (in the Auto menu) it asks up to three short ones before a big job. Otherwise it only asks when a choice is really yours, with
  a ❓ and buttons. If it names a default, it waits that long and goes on with it.
- **Window / Hidden** and **My Chrome**, under the typing box: how it uses websites; see Browse for me.

## Apps, games and phones
Ask for an app, game, web page, diagram, table or document. It shows in the results panel, and apps are tested in a browser first.
- "Make it into a ZIP" (or ⋯ → Export as ZIP) takes it elsewhere. The preview has no internet and sees only the app's folder. Open ↗ shows it in
  your browser.
- **On your phone**: ask "share it with my phone". You get a QR code for the same Wi-Fi, read-only, until the kit closes or you press Stop under
  the switches. The same folder keeps the same link. The phone warns about the certificate once: Advanced → Continue.
- **Install a web app on the phone**: click "Install on a phone" under the switches and scan the code, once. The kit's certificate can only vouch
  for home-network addresses, never a real website. "Open here" opens it on this computer.

## Programs and small boards
The Agent writes programs in most languages, builds them and tests them before it says they work. What failed to build is named in its answer.
- **Building** needs Run commands, and Internet for libraries. A tool that is not installed it gets by itself, without your password, on any Linux
  (ready-made builds from conda-forge). What it gets stays in home/toolchains, so the next job is faster.
- **ESP32, Arduino, Raspberry Pi Pico and similar** (PlatformIO): it builds the firmware and tests its logic here. To put it on a board, plug the board in;
  it asks once per job before it uses the USB port. No port found? Often the cable only charges.
- **Linux drivers and kernel modules** are tried in a small virtual machine with your kernel (needs qemu), never first on your real system.

## Rewind and edit
Every step is a checkpoint, kept for two weeks.
- **↶ on a step**: the task goes back to just before it, conversation and files. Newer files move to the task's rewound/ folder; nothing is
  deleted. Then type what to do differently, or press Resume.
- **✎ Edit on a message**: change it and press Send. If the task has already read it, the work after it is undone (it asks first) and done again.
  Esc keeps it as it was.

## Memory
The AI keeps short facts about you between chats, only on this computer (home/memory). Each new one shows under the chat with Undo.
- **Memory** button: click to use no memory in this chat (it then also ignores earlier work). Right-click to manage: search, add, edit, pin,
  switch off, delete, or save only when you ask.
- **Import…** (in that window) brings over what Claude, ChatGPT, Gemini or another AI knows about you: copy the question, paste the answer, tick what to keep.
  It also reads Claude's memory export (.zip) and .md, .txt or .json files.
- **Export**: copy it all in the layout Claude and Gemini import, or save it as a file.
- Typed: /remember …, /forget …, /memory, /nomemory.

## Skills
Ready-made know-how for common jobs, as SKILL.md files (the format other AI tools use): picture-book, web-game, research-report, web-jobs,
data-notebook, song-with-cover, study-guide, make-a-skill, fix-my-computer, minecraft-mods, resume, trip-plan, event-plan, money-plan, compare-and-buy,
hardware-check, switch-linux, microcontrollers, linux-drivers.
- The Agent looks for a fitting one before it starts a job (📘 in its steps). Type /name (/web-game a snake game) to use one on purpose, /skills to manage them.
- Say "make this a skill" after a job went well. Your own are in home/skills.

## Scheduled jobs
Ask: "check X every 30 minutes and tell me if it changes", "at 18:00 make…", "when I'm done gaming, make 10 wallpapers".
- They run while the AI Kit is open, one at a time, never during another task. "When I'm done" waits until no game runs and the card is quiet for
  2 minutes.
- **⏰** next to Memory: run now, pause, cancel. A desktop notice shows results (only changes, unless you want every result).
- A time that passed less than 15 minutes ago means now; an earlier one means tomorrow.

## Results panel
The right side of the Agent. Tabs: Ctrl+Tab, Ctrl+W closes, drag to reorder. **Open…** (Ctrl+O) picks any file of this chat.
- **Shows**: web pages and apps (Preview / Source, ↻ Restart, problems with "Ask the Agent to fix these"), diagrams (.mmd), 3D models (GLB/GLTF),
  PDFs, pictures, songs, videos, tables, JSON, Word files, ZIP contents, code.
- **Edit**, then Save: text, code, web pages, diagrams. **Read text**: OCR for pictures and PDFs. **Open ↗**: your computer's own app.
- **Improve**: one-click jobs. Pictures: bigger and sharper, cut out the background. Songs: split into parts, karaoke, write down the words.
  Videos: subtitles. The original stays.

# Safety

## Permissions
Three switches, bottom left. They work at once, also in the middle of a job.
- **Internet** (starts blocked): research, websites, downloads by tools, engine updates. Off cuts open connections. The Downloads window ignores it, because you
  press Get yourself.
- **Run commands** (starts blocked): the Agent's and OpenCode's programs, closed off in their own folder.
- **Work on my computer** (off at every start): see the next section.

Tools run in a sandbox (bubblewrap) that can write only its own folders. If it can't start, a note under the switches says so. The fallback is
weaker, so keep Run commands off there; setup.sh fixes it.

## Work on my computer
Lets the Agent work on your real system: "Install the Photon shader in Prism Launcher", "my left mouse button stopped working, fix it", "my
desktop keeps crashing". **It is risky: a wrong change can break a program or stop the desktop from starting.** So it is off at every
start and shows a warning first.
- **Looking is free** (logs, hardware, settings). Changes go by the mode: Auto, Manual or Plan.
- **The safety check in Auto** is the same model in a separate conversation. It sees your words, the command and the files, but not the web pages and logs
  the Agent read, so text in those cannot talk it round. A few kinds of harm (firewall or updates off, opening the computer to the
  internet, unsigned programs) are stopped by fixed rules, unless you asked for them. It can still miss something: docs/RESULTS.md has the measurements.
- **Never, in any mode**: wiping drives or whole folders, reading saved passwords and keys, running a script in the step that downloads it,
  changing the kit's own safety.
- **Your password** is asked once, in your system's own window; the kit never sees it. "Ask for my password now" lets it do administrator jobs
  while you are away. The rights end when you switch it off or close the kit.
- **↩ Changes it made** (under the switch) lists everything it changed, with the lines that differ. **Undo** puts the files back as they were; what is there
  now is kept too. Copies stay for 60 days. For an administrator's change it gives you the command that reverses it. "Undo that" in the chat works as well.

## Privacy
- Models, chats, memory and files stay in the kit's folder. There is no account and no tracking.
- At the start the kit asks GitHub for the newest version. You can switch that off under Updates.
- With Internet allowed, web research sends your search words to search engines, and Browse visits the sites you ask for.
- Pages are read by a separate model that has no tools, so text on a page cannot give the Agent orders.
- Sign-ins and My Chrome are explained in their own sections.

# Web

## Research
A question → an answer with numbered sources. Needs Internet.
- **Depth**: Quick (1 round, about 4 pages), Standard (up to 3 rounds, 14 pages), Deep (up to 6 rounds, 32 pages, 10 minutes or more).
- **How**: it splits the question, searches for each part, reads the best pages one by one, and checks what is still missing. PDFs too.
- **Checked**: numbers in the answer are looked up in what was read. One that is not there is corrected or marked ⚠️. A listing the page itself calls
  closed is not reported as open.
- **Pages**: ✅ used, ▫️ nothing useful, 🚫 blocked, ⚠️ tried to give orders and was ignored. Double-click opens one.
- **Stop and answer** writes the answer from what was read so far. Then ask on: it keeps its notes. **New** starts another subject.

Good for facts, specs, news and comparisons. For the live offers of one shop, use Browse for me.

## Browse for me
A browser that does the job while you watch: looks up, compares, fills in forms, collects lists, downloads files. Type the job here or in its chat
panel beside the page (**Alt+K**). Needs Internet.
- **Asking**: it shows a short plan first (**Act without asking** skips that). It always asks before it buys, sends, posts, deletes or
  signs in, and never types passwords.
- **Pause · take over**: do something yourself, then Resume. **Stop**: Esc in the panel. **New** starts a new conversation.
- **Window / Hidden**: watch it, or work without a window. You can switch in the middle of a job. Shown is better: many sites (Indeed, Glassdoor,
  Reddit, Newegg, eBay) refuse a hidden browser, so for those the window appears by itself.
- **Robot checks**: it waits, since many pass by themselves. Otherwise it asks you to pass it in the window, works on other sites
  meanwhile, and comes back. "Let me pass robot checks" off: such sites are skipped.
- **Forms**: it fills in what you gave it and leaves the rest empty. Submit is yours.
- **Files**: what it may attach, such as a resume. It asks before each one.
- **Long lists** (100 employers, all rentals under $900) are saved to a table as it goes. If it stops at its limit, send "go on".
- **Games**: the game's clock stands still while it thinks. Needs a model that sees pictures.
- **Checked before you see it**: addresses, prices, sums and requirements, against what the pages really say. What does not hold is marked ⚠️.
  Still read a posting yourself before you apply.
- For web developers: ask it to test CSS selectors on a page.

Its browser starts empty every time: no logins, no saved passwords. Typical times: a lookup 20–70 s, a form 1–2 minutes, a list of 168 rows 1 minute, five
internships or homes that fit 20–30 minutes.

## Sign-ins
For jobs behind your own login, such as course pages. On the Browse page: **Sign-ins** → Sign in to a site…
- A second browser opens and you sign in yourself. The kit never sees the password, but that browser stays signed in.
- While a job runs it can open only the sites on your list.
- **Forget all my sign-ins** deletes everything. The folder (home/browser-accounts) is hidden from the other tools and never copied to a USB stick,
  but it is not encrypted: anyone who can read your files could use it.
- **Mouse and keyboard only**: nothing of the kit runs in the page. Slower; for pages where normal clicks do nothing.
- It needs the full sandbox.

## My Chrome
Lets jobs use the Chrome, Brave, Edge, Chromium or Vivaldi you have open, for sites that refuse every other browser (Zillow, Apartments.com) or where you
are signed in. No extension. **Off until you connect it.**
1. Press **My Chrome** (Browse page, or the Agent's list).
2. First time only: open chrome://inspect/#remote-debugging and tick "Allow remote debugging for this browser instance".
3. **Connect**, then **Allow** in Chrome. Chrome asks every time.

- **You choose**, and it counts at once: which sites (or every site but some), typing, attaching files, pressing Submit or Send (it asks each time), which
  open tabs, and whether the Agent asks you for each task. All of it starts off.
- **What protects you**: Chrome gives a connected program full control, so the AI never gets that connection. A gatekeeper passes on only its own tabs and the
  ones you ticked, only on allowed sites, and nothing about cookies, saved passwords, settings or downloads.
- **What it cannot protect**: on an allowed site where you are signed in, the AI sees what you see. Leave your bank and mail off the list. Some sites
  forbid programs, also in your own browser.
- **It ends** with Disconnect, when Internet is blocked, when the kit or Chrome closes, or after half an hour without use. Only the lists of sites are
  remembered. **Everything off** clears those too. It needs the full sandbox.

# Making things

## Picture
FLUX.2 klein 4B. Describe the picture, pick Quality, Make it (Ctrl+Enter).
- **Start from a picture** edits one: describe the change.
- **Seed**: the same words and seed give the same picture. Empty = random. **Reuse prompt & seed** brings a result's settings back.
- Double-click the preview to see it big. NVIDIA (RTX is fastest) and AMD cards.

## Video
Wan 2.2 14B with a 4-step speed-up. Get it in Downloads (about 37 GB). Needs about 25 GB of RAM on NVIDIA, 15 GB on AMD (about 4× slower there).
- **Quick**: 2 s at 480p, to try an idea. **Best**: 5 s at 480p, about 7 minutes on an RTX 2070. **Sharp**: 5 s at 960×544, about 11 minutes.
- **Animate a picture** makes it the first frame. It needs its own download, "Wan 2.2 14B from a picture" (about 30 GB more).
- **Keep selected part** saves a new clip. **Ask the Agent to change it** sends the clip or part to the Agent.

## Music
ACE-Step 1.5. Style, lyrics ([verse], [chorus] buttons), length, tempo, key, language → Make a new song. Every result is a new file.
- **Waveform**: click to jump, drag to select a part, double-click to play from there.
- **Continue** adds to the end. **Redo part** makes the selected part again. **Cover**: a new style, the same melody.
- **Quick edits**: Keep part, Cut part, Fade out, Louder. A quiet result offers "Make louder".
- **Use my own audio** brings in a recording.
- **Make a real recording longer** ("make this song 8 minutes"): the Agent plays a section a second time, newly played by ACE-Step in the same
  tune and sound, joined without a seam. Say "closer to the original", "more different", or "repeat it exactly" (that one needs no graphics card).

## Read aloud
Kokoro. Text (or Open a text file…), voice, speed 0.5–2×, Speak. Runs fine without a graphics card.

## Voice cloning
Chatterbox speaks text in the voice of a 10–20 s recording. Type a name, then ● Record or Use an audio file.
Every clip has an inaudible watermark. Only clone a voice with the person's permission.

## Read & hear
Drop in a picture, scan, PDF, recording or video.
- **Read the text**: on the processor. **Careful** uses GLM-OCR for tables and forms (Downloads, 1.4 GB; about a minute a page without a
  graphics card).
- **Write down what is said**: Whisper, with times. **Careful** uses its bigger model for music, accents and noise (about 3× slower). Save subtitles
  (.srt) puts them in My files → read.
- **Describe**: the model describes a picture or video, or answers your question about it.
- **Continue with the Agent →** to translate, summarise or make notes.

## Players
Space plays, ←/→ skip 5 s, speed keeps the pitch, drag to select, ✕ clears, double-click plays from there. Add to chat / Ask to change the
selection send that part to the Agent.

## Code
OpenCode in a terminal window, limited to the folder you choose. The button beside Open sets Auto, Manual or Plan. Use 64K Memory or more for big projects.
/help inside OpenCode lists its commands.

# Models and this PC

## Model settings
One chat model serves the Agent, Code, Research and Browse, so switching between them reloads nothing.
- **Version**: ★ = best for this PC. The % says how closely it follows the full model.
- **Memory**: how much it can hold at once, from 32K tokens (about 50 pages) up to what the model was made for, each with its extra GB: Qwen4 1M, Gemma 4 26B
  and Qwen3.8 256K, the small Gemma 4 128K. "Too big for this PC" says when it does not fit. Long conversations need a GGUF version of Qwen4 (llama.cpp) on cards under about 16 GB; if you have
  one, the kit switches to it by itself. A very big Memory is slow: on an 8 GB card, 167,000 tokens took 11 minutes to read, and answers then came at 2 tokens a
  second. 32K or 64K is right for most jobs.
- **Think before answering**: better on hard tasks, slower.
- **See pictures**: it can look at pictures. A little slower writing, up to 1.7 GB more RAM.
- **Run on**: tick cards. CPU + RAM lets what does not fit live in RAM.
- **Several cards**: the chat model gets the ones it needs, and a card stays free for pictures, songs and video, so both work at once. Several pictures are
  made at the same time, one on each free NVIDIA card. Tick other cards on a page and it stays that way.
- **Badge**: Fits, some in RAM, slow, or does not fit.
- **Advanced**: the engine (Strata is fastest on RTX, experimental on GTX, not on AMD, and needs a processor with AVX2,
  about 2013 or newer; llama.cpp runs on any card and the processor), and expert layers in RAM
  (leave on Automatic).

**+ Add a model…** takes any open model in GGUF format: paste a Hugging Face link and pick a build (one is suggested), or choose a file on this
computer. Downloads are checked. Yours are marked "(yours)" and removed in the same window.

## Other media models
**+ Add a model…** on those pages lists over 160 open models (Qwen Image, Z-Image, Wan, LTX, Hunyuan, Stable Audio…) with their size and whether
they should fit. "Look for newer ones" gets the latest list.
- **Not in the list?** Get its ComfyUI workflow from its page (a .json, or a picture made with it) and choose "Use a workflow file…". The kit downloads
  what it needs and finds the settings by itself.
- **Limits**: NVIDIA cards only. No workflows that need a video, recording, mask or several pictures, no add-ons made by others, no old file
  formats that can hold programs, no talking faces of people. Song editing works with ACE-Step only.

## Downloads
Every model with its size, what it is for, and whether it suits this PC (★ = best). **Get them all** fetches the set that is good for this PC.
- **Several at the same time**: press Get on as many as you like; three files load at once (change it at the top right). What is running stands on top, with its
  speed and the time left.
- **Pause, close, quit**: they go on in the background, and at the next start. A broken connection goes on where it stopped.
- Files come from the makers' own pages and are checked before use. **Delete** frees the space again, also of parts nothing else needs.

## Benchmark
Next to Performance. It uses each feature for real, checks the result and times it.
- **Quick** (about 6 minutes): the chat model, voices, scans, app testing, pictures, a song, web search.
- **Full** (about 20 minutes with an 8 GB card): also each other chat model and card, video, voice cloning, song splitting, a small Agent job, the browser.
- **The report** says what this PC is good at, what slows it down, and which settings to use, with a button that sets them. The kit's estimates become real
  ones. Reports: outputs/benchmarks. Nothing is sent anywhere.

## Updates
The kit looks for a new version when it starts. When there is one, it shows a short list of what is new, better and fixed; **Install** or **Later** is up to you.
After Later the blue button at the top keeps it ready.
- **Look for updates when the AI Kit starts**, in the Updates window, switches that off. You can still press Look for updates yourself.
- Looking asks GitHub which version is the newest, also while the Internet switch is off (that one is for the AI). Nothing about you or your work is sent.
- **Signed**: the kit installs only versions its maker signed, and compares every file with the signed list first. A changed, incomplete or older version is
  refused, even when it comes from the right page.
- An update replaces only the kit's programs, never your models, chats, files or settings.
- If the new version does not open, the old one comes back at the next start. "Go back a version" does it by hand.
- In a terminal: python3 launcher/aikit/update.py check, apply or rollback.

# Reference

## Shortcuts
Everything works from the keyboard. **Ctrl+K** finds any page, action or setting by name.
**F6** / Shift+F6 jumps between the side bar, the page and the results panel. Tab moves within them, Space or Enter presses, Esc closes or stops.

F1 help · Ctrl+/ shortcuts · Ctrl+1…9 pages (1 = Agent) · Alt+←/→ or mouse side buttons: back/forward · Ctrl+Q quit

Ctrl+N new chat · Ctrl+H history · Ctrl+L message box · Enter send (Shift+Enter new line) · ↑ last message · Shift+Tab in the box: Auto, Manual, Plan · Esc stop

Ctrl+R results panel · Ctrl+Tab / Ctrl+Shift+Tab next/previous result tab (else page) · Ctrl+W close tab · Ctrl+O open a file · F5 restart a web app · Alt+I Improve

Ctrl+Shift+I Internet switch · Ctrl+Shift+C Run commands switch · Ctrl+Shift+L load / unload this page's model or tool · Ctrl+Shift+D downloads · Ctrl+Shift+J scheduled jobs · Ctrl+Shift+M memory

Ctrl+Enter make it · Space play/pause · ←/→ seek · Ctrl+Z / Ctrl+Y undo / redo (Ctrl+Z also restores a removed chip)

Ctrl+B side bar · Ctrl+Shift+S settings card · Ctrl+Shift+F top bar

Typed in the chat: /compact (condense), /remember …, /forget …, /memory, /nomemory, /skills, /<skill name>.

## Layout
Drag a divider (the short grey bar) to resize; double-click resets it. Ctrl+B hides the side bar, Ctrl+Shift+S folds the settings card,
Ctrl+Shift+F (or the arrows in the top bar) hides the top bar. Sizes are remembered.

## Files
- **outputs/** (My files): media, music, speech, research, chats, tasks, benchmarks. **models/**: the models. **home/logs/**: logs.
- **Voice typing** (talk, and the words are typed in any program) is a separate app, Vocalinux: `bash extras/voice-typing.sh` installs it.
- **To remove the kit**: delete its folder (~/ai-kit), ~/.local/share/applications/ai-kit.desktop and /etc/apparmor.d/ai-kit.

## On Windows
The same AI Kit, with these differences:
- **One folder**, as on Linux: AI-Kit in your user folder (C:\Users\you\AI-Kit), or the one you chose in the installer. The program, models/, home/ and outputs/
  are in it. **My files** in the app and "AI Kit - My files" in the Start menu open outputs/. Removing the program leaves your files and models there.
- **Program parts** (Downloads window) gets what setup.sh gets on Linux: the engines, the browser, voices, pictures. You choose which.
- **The first start** may show a blue SmartScreen window, because the installer has no paid certificate: More info, then Run anyway.
- **The sandbox** is Windows' own AppContainer. If it cannot start, the Agent's commands and file tools stay off.
- **Work on my computer** uses PowerShell, winget, services, the registry and the event log. Undo puts registry values back too. For administrator jobs Windows asks
  you once, in its own window.
- **Commands** the Agent runs in its sandbox are the usual Unix ones (a small shell comes along), not PowerShell.
- **Boards** (ESP32, Arduino, Pico): the Agent writes the program and tests its logic, but Windows does not let the boards' compilers run in the sandbox. You
  build and upload with one command it gives you. Reading a board's messages works through its COM port; close other programs that use it, like the Arduino IDE.
- **Strata** needs a processor with AVX2 (from about 2013 on), as on Linux. Without it Qwen4 runs with llama.cpp.
- **Voice typing** is part of Windows: Win+H.
- **To remove the kit**: Settings, Apps, AI Kit, Uninstall. Then delete the AI-Kit folder if you do not want to keep your models and files.

## Troubleshooting
- **It closed by itself, or says it ran out of RAM**: pick a smaller version or less Memory, unload other tools, close other programs. With 8–16 GB and no
  graphics card use Gemma 4 small (E2B for 8 GB, E4B for 16 GB); the very first answer takes about five minutes (it reads its
  instructions once, and once more when you switch on Internet or another tool); after that it starts within seconds.
- **"Not enough graphics memory free"**: another program uses the card. Unload it, tick another card, or allow CPU + RAM.
- **Slow answers**: a smaller Version, or less Memory.
- **"Strata needs to download a part"**: allow Internet once and press Load model again.
- **A model stopped by itself**: see home/logs, or try the llama.cpp engine under Advanced.
- **Research finds nothing**: the message says why. Try other words, later, or Browse for me.
- **Browse gives no answer**: name the website, make the task smaller, or send "go on".
- **A website refuses it**: use Window instead of Hidden, or My Chrome.
- **An AMD card is missing**: it needs the amdgpu driver and Mesa's Vulkan driver (setup.sh installs it). Radeon HD 7000 and R9 200–300 cards start with
  the older "radeon" driver: add `amdgpu.si_support=1 radeon.si_support=0 amdgpu.cik_support=1 radeon.cik_support=0` to the kernel options (GRUB) and restart.
- **An NVIDIA card is missing**: it needs NVIDIA's driver, 580 or newer. 580 is the last one for GTX 9xx and 10xx cards, so with one of those next to a
  newer card stay on 580. Older cards (GTX 6xx, 7xx) and Intel Arc run chat models through Vulkan when their driver offers it.
- **Pictures or music do not start on an AMD card** on Ubuntu 22.04 or Debian 12: those programs need a newer system (Ubuntu 24.04, Debian 13).
- **After a crash**, start the AI Kit again. It stops what the last session left running and offers to resume an unfinished task.
- **Still stuck?** Press Feedback (top).

## Disclaimer
You use the AI Kit at your own risk. It comes "as is", without any warranty. As far as the law allows, its authors and contributors are not liable for any
damage or loss from using it: files, data, hardware, money, accounts or anything else.
- **AI makes mistakes** and can sound sure when it is wrong. Check what matters; it does not replace a professional.
- **It can change things** when you switch on Run commands, Work on my computer or My Chrome. Keep backups of what you can't afford to lose.
- **You are responsible for what you do with it**: the law, the rules of websites, copyright, and people's permission for their voice or picture.
- The full text is in DISCLAIMER.md in the kit's folder.

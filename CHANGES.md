# What's new

## 1.4 (31 Dec 2026)
### New
- **Windows 10 and 11 (experimental)**: the same AI Kit with an installer, without WSL or a virtual machine. What is tested and what is not: docs/WINDOWS-STATUS.md.
- On Windows, Program parts in the Downloads window gets the engines and tools you choose.

## 1.3.1 (25 Dec 2026)
### Fixed
- The buttons under the typing box no longer cut each other off or overlap in a smaller window or during a job.
- "Read & hear" in the side bar shows its whole name when it is selected.

## 1.3 (24 Dec 2026)
### New
- **Memory up to 1M tokens**: 256K, 512K and 1M, as far as the model was made for and your PC has room. The list says what is too big.
### Better
- Choosing a big Memory switches to a version of the model that can hold it, and back again later.
### Fixed
- llama.cpp crashed on a long text with a very big Memory.
- The memory needed by Qwen3.8 27B was shown almost twice too high.

## 1.2.1 (24 Dec 2026)
### Fixed
- Looking for updates no longer gives up when GitHub is busy for a moment.

## 1.2 (24 Dec 2026)
### New
- **Updates by themselves**: the kit looks for a new version when it starts, shows what changed and asks before installing. One switch turns it off.
- **Signed updates**: only versions signed by the kit's maker are installed, and every file is checked first.
- **Downloads** window: several at a time, badges for what suits this PC, and they go on after a restart.
- **Voice cloning** in the Agent: attach a recording and have anything read in that voice. It asks for the person's permission first.
- **Memory import and export**, for Claude, ChatGPT, Gemini and others.
- **Internet, Run commands and Work on my computer** each explain themselves the first time you use them.
- **A disclaimer** in plain words, also in the README, Help and setup.
### Better
- **One arrow** for the model settings. Asking first, the browser window and My Chrome moved under the typing box.
- Pictures, video and music have their own lines in the memory view.
- A new PDF is looked at before the job ends.
### Fixed
- The speed shown for llama.cpp models was far too high on average.
- The browser missed star ratings that a page only draws.
- An update now says when it needs new system packages.

## 1.1 (23 Dec 2026)
- **A new look**: colours from the logo, one set of line icons with a colour for each tool, rounded chats, tables and code, a start page with
  examples, and the same typeface on every Linux. Every button is where it was.
- **My Chrome** (off until you connect it): the AI can work in your own Chrome, only on the sites you list. You choose
  whether it may type, attach files or press Submit, and one button turns everything off.
- **A window you can watch**: the kit's browser is visible by default, or hidden with one switch, also for the Agent. A
  visible window opens many sites that turn a hidden one away.
- **Robot checks** are handed to you, and the job goes on by itself afterwards.
- **Browser and research jobs** run far longer, fill in forms (and ask before sending), and say plainly what is not finished.
- The Agent makes and checks Word, Excel and PDF files, and checks its own sums.
- The browser can play simple web games.
- **More Linux systems**: setup now also knows Fedora, Arch, openSUSE and Void, installs only what is missing, and opens the kit at the end.
- **The first start** picks the chat model that suits the PC and loads it.
- **Several graphics cards** are shared out: chat on some, pictures and music on the others, several pictures at once. Cards without CUDA work through Vulkan.
- **Programs have to build** before the Agent calls them finished. It builds firmware for small boards and runs it in an emulator, and tries kernel modules in a virtual machine.
  Missing build tools it gets by itself, without root, on any distribution.
- **Long jobs hold up better**: it thinks first when it goes in circles, keeps its know-how and findings after condensing, makes proper patches of what it changed, and
  no longer waits for a command that hangs.
- **Formulas and units** it used from memory are worked out a second time before it finishes, and a “one-page” PDF really has one page.
- **Without a graphics card** the first answer comes much sooner: the instructions are read once and then kept.
- **Resumes and letters** hold only what you told it: it checks each skill and number against your own notes.
- **Changes it made**: a list of what the Agent changed on your computer, each with Undo.
- The USB stick can hold a set for 64 GB sticks (3-bit Qwen4, Gemma 4 E4B, pictures).
- Nine new skills, and the right one is picked before a job starts.
- The Help window is shorter, sorted and searchable; the tour covers more.

## 1.0 (22 Dec 2026)
- **Work on my computer**: a switch (off at every start, with a warning) that lets the Agent install things and find
  and fix problems on your real system. It keeps copies of changed files, to undo, and needs your password only once.
- **Auto, Manual and Plan** (Shift+Tab): it works alone and a safety check stops risky changes; or it asks you before each
  one; or it shows a plan first. Also for Code.
- **New picture, video and music models**: "+ Add a model…" on those pages lists over 160 open models, ready to download, and
  takes any ComfyUI workflow.
- The kit fits on a 32 GB USB stick.
- **Benchmark**: tests every feature on this PC, says how fast each one is and which settings suit it.
- **Updates**: the kit updates itself from its GitHub page, and can go back one version.
- The Agent has to show that an app works before it says so, and names what it could not test.
- Chat models come with their picture reader, so all of them can look at pictures.
- A new chat can find and carry on with anything made in an earlier one.

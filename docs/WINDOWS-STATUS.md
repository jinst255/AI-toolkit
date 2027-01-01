# AI Kit on Windows: what works, and what is not proven

As of 31 December 2026, branch `windows-port`. Tried on one PC: Windows 11 Pro (26100), RTX 3050 8 GB, Xeon E5-1680 v2
(8 cores, **no AVX2**), 48 GB of RAM, without administrator rights. The plan and the reasons are in [WINDOWS.md](WINDOWS.md).

## In short

- Every test of the Full benchmark works here: chat, the Agent, web, browser, pictures, video, songs, voices, speech to text, scans.
  What does not work or is not proven is listed below.
- The installer was built from committed code and installed outside the development folder. That copy opened its window, fetched its own
  engines, and answered a question with its sandbox on.
- The installed kit is one folder with everything in it, as on Linux (`AI-Kit` in the user's folder: the program, `models`, `home`, `outputs`).
  A test makes such a folder and tries to reach the chats and keys in it from inside the sandbox: it cannot.
- The installed one-folder kit was tried with the real models on 31 December: chat (Qwen4, llama.cpp), a job of the Agent, search, research, browsing, pictures, a song and its parts,
  a video, voices, speech to text, a scan, and the Code tool. All worked. Browsing did not at first (the browser did not start there); that is repaired and has a test.
- **Strata's engine does not run on this PC** (its processor is too old, on Linux as well). Qwen4 was tested with llama.cpp.
- **"Work on my computer" is switched on** since all of its tests passed on GitHub's Windows machine (31 December). As on Linux it is off at every start and warns first.

## Measured (Full benchmark, 19 minutes, in the visible window)

| What | Result |
|---|---|
| Qwen4 35B-A3B, UD-IQ4_XS, llama.cpp | loads in 68 s, writes 19 tokens/s, reads 665 tokens/s; 30 of 32 questions right |
| Seeing pictures / using tools | 3 of 3 / right |
| Gemma 4 E4B | 54 tokens/s, 11 of 12 right |
| Web question with sources / browser errand | 1 min 48 s, right / 48 s, right |
| Picture, 1024 × 1024 | first 27 s, then 11 s each; 2× bigger 18 s; background cut out 15 s |
| 30-second song / split into parts | 35 s / 55 s |
| 2-second 480p video | 2 min 45 s |
| Reading aloud / copied voice | 2× / 0.4× as fast as speech; all words understood |
| Speech to text, reading a scan | all words right |

Web search and web research failed in that run and were measured again after the repair.

### Without CUDA, as on an AMD card (the same RTX 3050, only through Vulkan)

| What | Result |
|---|---|
| Gemma 4 E4B | 52 tokens/s |
| Picture, 1024 × 1024 / changed / 2× bigger | 76 s / 35 s / 58 s (while a compiler used the processor) |
| 30-second song / a part made again | 71 s / 11 s |
| 2-second video | 5 min 46 s |

### Without any card

Gemma 4 E4B 11 tokens/s; a 512 × 512 picture 7 min 18 s.

## Automatic tests

`<data folder>\envs\launcher\python.exe -X utf8 tests\auto\run_windows.py`

The sandbox test (86 checks) tries to break out: the internet by six ways, this PC's own ports, other folders and other jobs, saved
passwords, starting programs outside (WMI, scheduled tasks, services, Explorer), the clipboard and the screen, and commands while they are switched off. Windows has tests of its own for the sandbox, the PowerShell rules,
work on the computer, and sharing, boards and folder rights.

Not run on Windows: `test_system.py` and `test_modes.py` (Linux commands; `test_system_windows.py` takes their place), `test_vmtest.py`
(Linux kernel modules), and the part of `test_builds.py` about `/sys`.

### Work on my computer

- The rules (19 groups of checks: dangerous commands are refused, harmless ones are not) and the way it works (asking, copies, undo of files, the switch, the safety check).
- On GitHub's machine (Windows Server 2025, `AIKIT_TEST_REAL=1`), without the sandbox around it: undo in the registry (values, a whole key), and the administrator helper: its time
  limit, being switched off during a command, a no to the question, a system file.
- On this PC: a person answered Windows' real question once; the helper got the rights, wrote one file in a scratch folder, and ended without leaving any.
- Not tried: a long real job on a real PC (installing a program with winget, repairing a driver).

## Not proven

| What | Why | What would prove it |
|---|---|---|
| Strata on Windows | Its engine for Qwen4 stops with "illegal instruction" without AVX2. Up to there it was tried: the download, its signature check, preparing the model, the settings | an RTX card with a processor from about 2013 on |
| GTX 9xx and 10xx | no such card. PyTorch for them computes on the RTX 3050 | such a card |
| AMD and Intel Arc | no such card. The programs run through Vulkan on the RTX 3050; finding the card and reading its memory is untested | such a card |
| Several cards | only simulated | a PC with two |
| USB boards | the bridge into the sandbox passes bytes both ways; no board was here | an ESP32 or Arduino |
| Windows 10 | only Windows 11 was here | a PC with it |
| Sharing on the Wi-Fi with another device | certificates and page are tested on this PC; Windows' firewall may ask once | a phone in the same Wi-Fi |
| The tests on GitHub | they work (31 December). Linux: 31 of 31 test files fine (5 of them are only for Windows and skip there). Windows: 31 of 31, with the parts that are only tried there. What it found on the way: a sandbox there may not open the null device (`/dev/null`), so builds with a reader that leaves never ended; the signed-in browser's guard got no time on a slow machine; and a game in a frame needs up to half a second to draw again after it stood still, so a short key press was lost. The Windows job also builds the installer, installs it, opens the window, closes it and takes it off again: all fine. Only the last part, the draft release for a tag, has never run | the tag `v1.4` |

## Not there yet

- **Firmware for boards cannot be built in the sandbox.** Tried with ESP32, Arduino Uno and Raspberry Pi Pico: the makers' compilers are built for one fixed
  address in memory, and Windows moves every program in an AppContainer (error 623). Changing the flag in the file only makes them crash. So the ESP32 simulator
  has nothing to run either. What works: writing the project, testing its logic on the PC (`pio test -e native`), and C and C++ programs for Windows itself.
- **On Windows Server 2025** (GitHub's machine) a sandbox may not open the null device. The Agent's commands get files of their own instead of `/dev/null`; programs that open it
  by themselves still fail there. On this Windows 11 it is open. Windows 10 is not known.
- **CMake with `-G Ninja`** does not link in the sandbox (`cmd.exe` may not look at the folders above). The kit sets CMake to use make, which works.
- **git** cannot make or change repositories in the sandbox, for the same reason. The Agent is told to use dulwich, a git written in Python. (Outside the
  sandbox nothing changes.)
- **Virtual machines for kernel modules** (`vmtest`) are for Linux only.
- **The installer has no paid certificate**, so SmartScreen warns.

## Checked on Linux

31 December 2026, on a real Linux PC: Ubuntu 24.04, RTX 2070 8 GB, Ryzen 5 1600, 32 GB of RAM. About 45 files of the launcher are shared and changed, most of them only in how they ask for
the system (`plat`). Changed on purpose for both systems: stopping the chat model without Strata installed. Two waits in
the browser (`fence` in `kit_browser.py`, `awake` in `games.py`) are for Windows only.

| What | Result |
|---|---|
| Automatic tests | 31 of 31 files (5 are only for Windows and skip) |
| `tests/sandbox_check.py` | 14 of 14 |
| Qwen4 with Strata: load, chat, stop, load again; then with llama.cpp | works |
| Agent job with commands and files; results, Task folder, My files | works |
| Picture, song, 2-second video, read aloud, speech to text, reading a scan | work |
| Research, a browser job, the Code tool in a terminal | work |
| Work on my computer: a settings file changed and put back | the change works; "Undo that change" is not reliable, see below |
| A small browser game, made and tested by the Agent | works |
| Update from the real 1.3.1, its rollback at a failed start and by hand, signed with a test key by `tools/release.py` | works for an installed copy and for a git clone |
| Sharing (certificate and page), `hw.py`, `get-tools` | work |

Found and changed: kits up to 1.3.1 renew their program parts when anything in `docs/env-versions` changes, so the lists for Windows are now in `docs/env-versions-windows`.

Not from this branch (the instructions, the tools and their Linux code are the same in 1.3.1): asked to undo a change to a settings file, the 3-bit Qwen4 often wrote the file again from
memory instead of using the undo tool, and lines were lost in some tries. The kit keeps a copy of the file from before each change.

Not tried on Linux: the password window of "Work on my computer", a second device on the Wi-Fi, GTX and AMD cards, several cards.

## Good to know for the next change

- **What Windows says to a change** is seen by pushing to `windows-port`: the pull request runs both jobs (Linux about 3 minutes, Windows about 21). A new push stops the run before it.
  The installer it built is in that run's artifacts (`windows-installer`).
- `run.sh` starts every test at once. On a machine with few cores a check that waits only a moment can fail; the window's layout did once. Run that file alone before looking for a fault.
- Tests stand in for the data folder with `DATA`, no longer with `KIT` (`test_update.py`, `test_workflows.py`). Whoever patches only `KIT` works on the real folder.
- Tests count parts as installed that the machine may not have (GTX build, PDF reader, llama.cpp): a green run says nothing about those parts themselves.
- The part `busybox` has a second address (`also` in `tools/windows-parts.json`), because its own site refuses GitHub's machines. The checksum is the same for both.

## Releasing 1.4

`dist\AI-Kit-Setup-1.4.exe` is for trying it now. The one to publish is built after the merge, because the signed list of files has to be in it:

1. Push `windows-port`, and let the tests on GitHub finish.
2. Merge into `main`.
3. On the PC that has the signing key (`home/keys/release-key`; it is not on the Windows PC), on `main`: `python3 tools/release.py`, then `git push`.
   From then on, installed kits offer 1.4 to their users, on Linux and on Windows. (The Windows PC has 1.4 from before the signature. The signed one has a higher number in
   `catalog/release.json`, so it should be offered there too: the first real update on Windows. Until now that was only tried with a pretend GitHub, `test_update.py`.)
4. `git tag v1.4`, then `git push origin v1.4`. GitHub builds and tests the installer again and prepares a **draft** release with it, the setup file for Linux
   (`tools/make_linux_installer.py`) and a text that says which file is for whom (`tools/release_page.py`). Publishing is a click there.

# AI Kit on Windows: the plan

Native Windows 10/11, 64-bit. No WSL, no virtual machine, no emulation. One code base for both systems: what differs
sits in `launcher/aikit/plat/` (`linux.py`, `windows.py`, later `mac.py`), each with the same functions. Linux keeps
behaving as it does today.

**The goal is the Linux version, on Windows**: every feature, and every kind of PC it runs on, not only the one it is built on.

## The PC this is built and tested on

| | |
|---|---|
| Graphics card | RTX 3050, 8 GB (driver 621.47, CUDA 13.5) |
| Processor | Xeon E5-1680 v2, 8 cores, **no AVX2** |
| RAM / disk | 48 GB / about 205 GB free on C: |
| Windows | 11 Pro, build 26100, normal (not administrator) rights |

This is only the PC for testing. What it cannot try (below) is built all the same, and marked untested until somebody runs it.

## Where things live

| | Linux (unchanged) | Windows |
|---|---|---|
| Everything: code, models, settings, chats, results (`outputs`), program parts | the kit folder (`~/ai-kit`) | the kit folder (`AI-Kit` in your user folder, or the one chosen in the installer) |
| A copy of the code for developers (git) | the same, inside the copy | `AI-Kit` in your user folder, or `AIKIT_DATA`: the copy can be deleted |

Removing or replacing the program touches only its own subfolders, never `models`, `home` and `outputs`. The sandbox may read the program's subfolders and
`outputs`, not `home` (chats, keys, settings). (`data-folder.txt` says where the data is; "." is the kit folder itself.)

## Each Linux dependency and its replacement

| Linux | Used for | Windows |
|---|---|---|
| `env.sh`, `start.sh`, `setup.sh` (bash) | environment, start, setup | `plat/windows.py`, `AI Kit.exe`, the installer |
| `tools/build.sh` | pinned, checksummed parts | `tools/build_windows.py` with its own pins (`tools/windows-parts.json`) |
| Python environments `envs/*/bin/python` | each tool's Python | a complete, movable Python per environment, `envs\*\python.exe`; hashed lists in `docs/env-versions/windows/` |
| llama.cpp Linux builds | chat | the official Windows builds of the same version: CUDA 13.5 (RTX), CUDA 12.4 (GTX), Vulkan, CPU |
| Strata | fast chat on RTX | its official Windows build |
| ComfyUI + PyTorch CUDA 13 | pictures, music, video | the same versions, Windows wheels |
| ffmpeg from the system | sound and video | a pinned Windows build among the kit's parts |
| `ssh-keygen` | update signatures | the one Windows brings along (OpenSSH client) |
| bubblewrap, Landlock | the sandbox | AppContainer + job object, see below |
| Unix sockets into the sandbox | model server, internet proxy | named pipes only that sandbox may open |
| `gate.py` in place of the shells | "Can't run commands" | job object limits and a per-sandbox deny, see below |
| `os.killpg`, sessions, `/proc` | stopping and watching programs | job objects, psutil |
| `/proc/cpuinfo`, `/sys/class/drm`, NVML | what this PC has | registry, NVML, llama.cpp's Vulkan list |
| `fcntl.flock` | one download at a time | `msvcrt.locking` |
| symbolic links between model files | shared word table | hard links (symbolic links need extra rights) |
| `xdg-open`, D-Bus, `notify-send` | open files, notifications | `os.startfile`, `explorer /select`, a tray message |
| PipeWire / ALSA recording | your voice | Qt's own recorder |
| `systemd-inhibit` | keep awake during a job | `SetThreadExecutionState` |
| systemd scope (out of memory) | the window outlives a killed model | not needed: Windows refuses memory instead of killing programs |
| `journalctl` | "ran out of RAM" | exit code and log of the engine |
| AppArmor and udev rules | sandbox and USB boards | not needed |
| bash for the Agent's commands | "Run commands" | a native shell with the same commands (busybox-w32, a normal Windows program) |
| `.desktop` file | app menu | Start menu entry from the installer |

## The sandbox

Three ways were compared:

| | Blocks the internet | Folder limits | Can't run commands | Needs an administrator |
|---|---|---|---|---|
| **AppContainer** | yes, in the kernel's firewall layer; also blocks this PC's own ports | yes: nothing of the user's can be read or written unless it is allowed | with a job object | no |
| Restricted token + job object | **no** | partly (reading stays open where "Everyone" may read) | with a job object | no |
| A separate low-rights user | only with firewall rules | yes, with file permissions | with a job object | **yes**, to make the user and the rules |

**Choice: AppContainer with a job object.** It is the only one that blocks the network without an administrator, and it
starts from "nothing allowed", like bubblewrap. Until it passes tests that try to break out (`tests/auto/test_sandbox_windows.py`),
the Agent's command and file tools stay off on Windows.

## Every kind of PC

| | Windows parts | Tried here |
|---|---|---|
| NVIDIA RTX | llama.cpp CUDA 13.5, Strata, PyTorch CUDA 13 | yes, except Strata's engine (this processor has no AVX2) |
| NVIDIA GTX 9xx / 10xx | llama.cpp CUDA 12.4, PyTorch CUDA 12.6 | only that this PyTorch computes (on the RTX 3050) |
| AMD, Intel Arc | llama.cpp, stable-diffusion.cpp and acestep.cpp through Vulkan | every step through Vulkan, on the RTX 3050; the cards no |
| Several cards | the same as on Linux | no (only with simulated ones) |
| No graphics card | llama.cpp and ComfyUI on the processor | yes, with the card left out |

## Harder than the rest

How far each of these is: [WINDOWS-STATUS.md](WINDOWS-STATUS.md).

- **"Work on my computer"** speaks Linux (apt, systemctl, journalctl, sudo), and so does the safety check in front of it. It
  needs Windows commands (winget, PowerShell, services, event log), its own list of what is dangerous, and Windows' own
  administrator question. It was off until all of its tests had passed (31 December 2026, on GitHub's machine).
- **USB boards** through Windows' serial ports (COM3…), which the sandbox has to let in one at a time.
- **Songs on AMD cards**: acestep.cpp has no official Windows build. `tools/build_acestep_windows.py` builds the pinned source, and the installer brings the result along.
- **The Agent's commands** are written for bash. busybox-w32 covers the usual ones; the model is told what is different.
- **Firmware for boards**: tried, and not possible in the sandbox. Windows refuses programs with a fixed address in memory in an AppContainer, and the boards'
  compilers are built that way.

If one of these turns out to have no equivalent on Windows, it is written here with the reason.

## Known differences

- **The exe is not signed** with a paid certificate, so SmartScreen warns at the first start.
- **Voice typing** (`extras/voice-typing.sh`) is a Linux extra. Windows has its own (Win+H).

## Order of work

1. This plan.
2. `plat/`, Windows paths, the build script.
3. The window opens and chat works on the RTX 3050.
4. The sandbox, with tests that try to break out.
5. Pictures, speech, OCR, music, browser, research, then video if it fits.
6. The other kinds of PC: Strata, GTX, AMD and Intel, several cards, no card.
7. "Work on my computer" and USB boards.
8. The installer, tried outside this folder.
9. Updates per system, and a GitHub Actions draft for both.

What was measured and tested is written down in [WINDOWS-STATUS.md](WINDOWS-STATUS.md) as it happens.

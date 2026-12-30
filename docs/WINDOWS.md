# AI Kit on Windows: the plan

Native Windows 10/11, 64-bit. No WSL, no virtual machine, no emulation. One code base for both systems: what differs
sits in `launcher/aikit/plat/` (`linux.py`, `windows.py`, later `mac.py`), each with the same functions. Linux keeps
behaving as it does today.

## The PC this is built and tested on

| | |
|---|---|
| Graphics card | RTX 3050, 8 GB (driver 621.47, CUDA 13.5) |
| Processor | Xeon E5-1680 v2, 8 cores, **no AVX2** |
| RAM / disk | 48 GB / about 205 GB free on C: |
| Windows | 11 Pro, build 26100, normal (not administrator) rights |

No AVX2 means Strata's ready-made engine cannot run here. Chat uses llama.cpp; Strata on Windows stays **untested**.

## Where things live

| | Linux (unchanged) | Windows |
|---|---|---|
| The kit's code | the kit folder | the program folder (`%LOCALAPPDATA%\Programs\AI Kit`) |
| Models, settings, chats, results, program parts | the kit folder | a data folder outside it (`%LOCALAPPDATA%\AI Kit`, or `AIKIT_DATA`) |

Removing or replacing the program never touches the data folder.

## Each Linux dependency and its replacement

| Linux | Used for | Windows |
|---|---|---|
| `env.sh`, `start.sh`, `setup.sh` (bash) | environment, start, setup | `plat/windows.py`, `AI Kit.exe`, the installer |
| `tools/build.sh` | pinned, checksummed parts | `tools/build_windows.py` with its own pins (`tools/windows-parts.json`) |
| Python environments `envs/*/bin/python` | each tool's Python | a complete, movable Python per environment, `envs\*\python.exe`; hashed lists in `docs/env-versions/windows/` |
| llama.cpp Linux builds | chat | the official Windows builds of the same version: CUDA 13.5 (RTX), CUDA 12.4 (GTX), Vulkan, CPU |
| Strata | fast chat on RTX | its official Windows build, on processors with AVX2 (untested) |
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

## What cannot be matched

- **"Work on my computer"** speaks Linux (apt, systemctl, journalctl, sudo). Its safety check knows Linux commands only, so on
  Windows it stays off instead of running commands nobody has checked. A Windows version is a project of its own.
- **Bash is not all of bash.** busybox-w32 covers the usual commands; scripts that need Linux programs do not run.
- **Virtual machines and the ESP32 simulator** (`tools/hardware/`) are Linux programs. USB boards need Windows' own serial ports.
- **Voice typing** (`extras/voice-typing.sh`) is Linux only. Windows has its own (Win+H).
- **AMD songs** need acestep.cpp built from source; there is no official Windows build. Other AMD features have one, untested here.
- **GTX and AMD cards, several cards, Windows 10**: no hardware here to try them on.
- **The USB stick packer** stays Linux only.
- **The exe is not signed** with a paid certificate, so SmartScreen warns at the first start.

## Order of work

1. This plan.
2. `plat/`, Windows paths, the build script.
3. The window opens and chat works on the RTX 3050.
4. The sandbox, with tests that try to break out.
5. Pictures, speech, OCR, music, browser, research, then video if it fits.
6. The installer, tried outside this folder.
7. Updates per system, and a GitHub Actions draft for both.

What was measured and tested is written down in [WINDOWS-STATUS.md](WINDOWS-STATUS.md) as it happens.

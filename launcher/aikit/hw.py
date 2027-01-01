"""What this PC has (GPUs, RAM, CPU) and live use, read with NVML and psutil."""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field

import psutil

from . import DATA, plat

try:
    import pynvml
    pynvml.nvmlInit()
    _NVML = True
except Exception:  # no NVIDIA driver, or no nvidia-ml-py
    _NVML = False

GB = 1024 ** 3


@dataclass
class Gpu:
    index: int
    name: str
    total_gb: float
    free_gb: float
    used_gb: float
    util: int  # percent
    cc: tuple[int, int]  # CUDA compute capability, e.g. (7, 5)
    temp: int = 0
    mem_gbps: float = 0.0  # graphics-memory bandwidth (bus width x memory clock)
    vendor: str = "nvidia"  # "nvidia" (CUDA), "amd" (Vulkan) or "other" (Vulkan: Intel Arc, NVIDIA with the open driver)
    vk: str = ""            # vendor "other": its name in ggml's Vulkan list ("Vulkan1")

    @property
    def is_rtx(self) -> bool:
        """NVIDIA Turing (7.5) or newer: tensor cores; what Strata wants and the media tools are fastest on."""
        return self.vendor == "nvidia" and self.cc >= (7, 5)

    @property
    def is_amd(self) -> bool:
        """Not NVIDIA's own driver: everything goes through Vulkan (AMD, and with the same programs Intel Arc and others)."""
        return self.vendor != "nvidia"

    @property
    def no_cuda(self) -> bool:
        """NVIDIA cards before Maxwell (Kepler, Fermi): today's CUDA programs do not know them, but Vulkan may."""
        return self.vendor == "nvidia" and self.cc < (5, 0)

    @property
    def kind(self) -> str:
        """How the kit uses it: "rtx", "gtx" (NVIDIA without tensor cores: PyTorch for CUDA 12.6) or "amd"
        (Vulkan programs)."""
        return "amd" if self.is_amd else "rtx" if self.is_rtx else "gtx"

    @property
    def label(self) -> str:
        return f"GPU {self.index}: {self.name.replace('NVIDIA GeForce ', '')} · {self.total_gb:.0f} GB"


@dataclass
class Machine:
    gpus: list[Gpu] = field(default_factory=list)
    ram_total_gb: float = 0.0
    ram_free_gb: float = 0.0
    cpu_name: str = ""
    cpu_threads: int = 0
    cpu_percent: float = 0.0
    ram_gbps: float = 0.0   # measured once per PC (ram_speed())
    avx2: bool = True       # processors before about 2013 have none: Strata's ready-made engine needs it


def gpus() -> list[Gpu]:
    out = nvidia_gpus() + amd_gpus(start=len(_nv_count()))
    return out + other_gpus(len(out))


_others: list[tuple[str, str, float]] | None = None


def other_gpus(start: int) -> list[Gpu]:
    """Cards that only Vulkan sees: Intel Arc, and NVIDIA cards that run on the open driver (nouveau with NVK) instead of NVIDIA's. Looked up once, and
    only when the PC has such a card. Their free memory is not known; built-in graphics are left out (slower than the processor for this)."""
    global _others
    if _others is None:
        _others = []
        vendors = plat.gpu_vendors()
        if "0x8086" in vendors or "0x10de" in vendors and not _nv_count():
            for name, desc in vulkan_devices():
                if re.search(r"Arc.* [AB]\d{2,3}|NVK|nouveau", desc, re.I) or "nvidia" in desc.lower() and not _nv_count():
                    _others.append((name, desc, _vk_mem.get(name, 4.0)))
    return [Gpu(start + i, d, gb, max(0.0, gb - 0.5), 0.5, 0, (0, 0), 0, 0.0, "other", n) for i, (n, d, gb) in enumerate(_others) if gb >= 1.5]


def _nv_count() -> list:
    return list(range(pynvml.nvmlDeviceGetCount())) if _NVML else []


def amd_gpus(start: int = 0) -> list[Gpu]:
    """AMD cards that Vulkan can use. Their index comes after the NVIDIA cards'."""
    cards = [c for c in plat.amd_cards(vulkan_devices) if c["total"] / GB >= 1.5]      # (less: a processor's built-in graphics, no use for models)
    return [Gpu(start + i, c["name"], c["total"] / GB, max(0.0, (c["total"] - c["used"]) / GB), c["used"] / GB, c["util"], (0, 0), c["temp"],
                0.0, "amd") for i, c in enumerate(cards)]


_vk: list[tuple[str, str]] | None = None
_vk_mem: dict[str, float] = {}          # "Vulkan0" -> its memory in GB


def vulkan_devices() -> list[tuple[str, str]]:
    """The cards Vulkan programs (llama.cpp, stable-diffusion.cpp, acestep.cpp: all built on ggml) use, as
    ggml names them: [("Vulkan0", "AMD Radeon RX 580 Series (RADV POLARIS10)"), …]. Asked once per run."""
    global _vk
    if _vk is None:
        _vk = []
        exe = plat.program(DATA / "engines" / "llama.cpp" / "vulkan" / "llama-server")
        try:
            out = subprocess.run([str(exe), "--list-devices"], capture_output=True, text=True, timeout=60).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        for ln in out.splitlines():
            ln = ln.strip()
            if ln.startswith("Vulkan") and ":" in ln:
                name, desc = ln.split(":", 1)
                if mib := re.search(r"\((\d+) MiB", desc):
                    _vk_mem[name.strip()] = int(mib[1]) / 1024
                _vk.append((name.strip(), desc.split("(")[0].strip() if "MiB" in desc.split("(")[-1] and
                            desc.count("(") == 1 else desc.rsplit(" (", 1)[0].strip()))
    return _vk


def vulkan_names(cards: list[Gpu]) -> list[str]:
    """ggml's Vulkan device names for these cards. NVIDIA cards match by name; AMD cards in order (the kernel
    and Vulkan both list them by their slot)."""
    devs = vulkan_devices()
    nv = [d for d in devs if "nvidia" in d[1].lower()]
    other = [d for d in devs if "nvidia" not in d[1].lower()]
    amd_order = [g.index for g in amd_gpus(start=len(_nv_count()))]
    out = []
    for g in cards:
        if g.vk:
            out.append(g.vk)
        elif g.is_amd:
            k = amd_order.index(g.index) if g.index in amd_order else -1
            if 0 <= k < len(other):
                out.append(other[k][0])
        else:
            short = g.name.replace("NVIDIA ", "").lower()
            hit = [d for d in nv if short in d[1].lower() and d[0] not in out]
            if hit:
                out.append(hit[0][0])
    return out


def nvidia_gpus() -> list[Gpu]:
    out: list[Gpu] = []
    if not _NVML:
        return out
    for i in range(pynvml.nvmlDeviceGetCount()):
        h = pynvml.nvmlDeviceGetHandleByIndex(i)
        mem = pynvml.nvmlDeviceGetMemoryInfo(h)
        name = pynvml.nvmlDeviceGetName(h)
        name = name.decode() if isinstance(name, bytes) else name
        try:
            util = pynvml.nvmlDeviceGetUtilizationRates(h).gpu
            temp = pynvml.nvmlDeviceGetTemperature(h, pynvml.NVML_TEMPERATURE_GPU)
        except Exception:
            util, temp = 0, 0
        cc = pynvml.nvmlDeviceGetCudaComputeCapability(h)
        out.append(Gpu(i, name, mem.total / GB, mem.free / GB, mem.used / GB, util, tuple(cc), temp, _bw.get(i) or _gpu_bw(h, i)))
    return out


_bw: dict[int, float] = {}


def _gpu_bw(h, i: int) -> float:
    try:
        bus = pynvml.nvmlDeviceGetMemoryBusWidth(h)
        clk = pynvml.nvmlDeviceGetMaxClockInfo(h, pynvml.NVML_CLOCK_MEM)
        _bw[i] = bus / 8 * clk * 2 / 1000          # GDDR: 2 transfers per reported clock
    except Exception:
        _bw[i] = 300.0
    return _bw[i]


SPEED_FILE = DATA / "home" / "machine-speed.json"


def ram_speed() -> float:
    """RAM read speed in GB/s, measured once per PC (about a second) and remembered. Copies a
    256 MB buffer a few times; the same test ran on the PC where the kit was calibrated."""
    import json
    import time
    key = f"{plat.cpu_name()}|{round(psutil.virtual_memory().total / GB)}"
    try:
        d = json.loads(SPEED_FILE.read_text())
        if d.get("key") == key:
            return d["ram_gbps"]
    except (OSError, ValueError, KeyError):
        pass
    src = bytearray(256 * 2**20)
    dst = bytearray(len(src))
    mv_s, mv_d = memoryview(src), memoryview(dst)
    best = 0.0
    for _ in range(6):
        t = time.perf_counter()
        mv_d[:] = mv_s
        dt = time.perf_counter() - t
        best = max(best, 2 * len(src) / dt / 1e9)   # read + write
    SPEED_FILE.parent.mkdir(parents=True, exist_ok=True)
    SPEED_FILE.write_text(json.dumps({"key": key, "ram_gbps": round(best, 1)}))
    return round(best, 1)


def machine() -> Machine:
    vm = psutil.virtual_memory()
    return Machine(gpus(), vm.total / GB, vm.available / GB, plat.cpu_name(), os.cpu_count() or 1,
                   psutil.cpu_percent(interval=None), ram_speed(), plat.has_avx2())


ran_out_of_ram = plat.here.ran_out_of_ram


def process_tree_rss_gb(pid: int) -> float:
    """RAM held by a tool and its children (what the launcher shows as 'RAM used by this tool')."""
    try:
        p = psutil.Process(pid)
        procs = [p] + p.children(recursive=True)
        return sum(x.memory_info().rss for x in procs if x.is_running()) / GB
    except psutil.Error:
        return 0.0


def rss_gb(pids: set[int]) -> float:
    """RAM held by these processes, each counted once (pids already holds the children)."""
    total = 0
    for pid in set(pids):
        try:
            total += psutil.Process(pid).memory_info().rss
        except psutil.Error:
            pass
    return total / GB


def gpu_used_by_pids(pids: set[int]) -> dict[int, float]:
    """GPU memory (GB) used by the given processes, per GPU index."""
    res: dict[int, float] = {}
    if not _NVML:
        return res
    windows = plat.card_memory()                  # (only Windows itself knows it there)
    for g in range(pynvml.nvmlDeviceGetCount()):
        h = pynvml.nvmlDeviceGetHandleByIndex(g)
        if windows is not None:
            bus = pynvml.nvmlDeviceGetPciInfo(h).bus
            if used := sum(n for (pid, b), n in windows.items() if pid in pids and b == bus):
                res[g] = used / GB
            continue
        try:
            for pr in pynvml.nvmlDeviceGetComputeRunningProcesses(h):
                if pr.pid in pids and pr.usedGpuMemory:
                    res[g] = res.get(g, 0.0) + pr.usedGpuMemory / GB
        except Exception:
            pass
    return res


def nvidia_driver() -> str:
    if not _NVML:
        return ""
    v = pynvml.nvmlSystemGetDriverVersion()
    return v.decode() if isinstance(v, bytes) else v


def has_landlock_net() -> int:
    """Landlock ABI version (4+ can limit TCP connections without root). 0 = unavailable."""
    import ctypes
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        # landlock_create_ruleset(NULL, 0, LANDLOCK_CREATE_RULESET_VERSION)
        return max(0, libc.syscall(444, None, 0, 1))
    except Exception:
        return 0


def bwrap_works() -> bool:
    try:
        r = subprocess.run(["bwrap", "--ro-bind", "/", "/", "--unshare-net", "true"],
                           capture_output=True, timeout=10)
        return r.returncode == 0
    except Exception:
        return False

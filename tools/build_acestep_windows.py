"""Build acestep.cpp (songs on AMD and Intel cards, through Vulkan) for Windows, for the kit's makers: it has no releases of its own.

    python -X utf8 tools/build_acestep_windows.py [--work FOLDER] [--out FOLDER]

The same commit as tools/build.sh, compiled with a portable compiler: nothing is installed on this computer. The result works on every processor
(ggml picks the right code when it starts) and goes into the installer (tools/make_windows_installer.py), so that nobody else needs a compiler.
The work folder needs a short name: Windows allows 260 letters for a path, and the compiler's own ones are long."""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_windows as B  # noqa: E402

GH = "https://github.com"
SOURCE = f"{GH}/ServeurpersoCom/acestep.cpp.git", B.ACESTEP
SPIRV = f"{GH}/KhronosGroup/SPIRV-Headers.git", "ce4f29cd5a7b810166292fcf2bb0f7fb9918c60e"
VULKAN = f"{GH}/KhronosGroup/Vulkan-Headers.git", "8864cdc896bbc2a9b6eb36b3218fc9ef57908d77"      # v1.4.350
GLSLC = ["shaderc=2026.5=hbf7fae3_0", "libvulkan-loader=1.4.370.0=h18f690b_0"]                     # conda-forge (it checks their SHA-256 itself)
PROGRAMS = ("ace-lm", "ace-synth", "ace-understand")                 # (not ace-server: the kit does not use it)
CPUS = ("x64", "sse42", "sandybridge", "ivybridge", "piledriver", "haswell", "skylakex", "cannonlake", "cascadelake", "cooperlake", "icelake", "alderlake",
        "zen4", "sapphirerapids")


def run(cmd: list, env: dict | None = None, cwd: Path | None = None) -> None:
    r = subprocess.run([str(c) for c in cmd], env=env, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise B.BuildError(f"{Path(str(cmd[0])).name} stopped:\n{(r.stdout + r.stderr)[-3500:]}")


def clone(what: tuple[str, str], to: Path) -> Path:
    if not (to / ".git").is_dir():
        run(["git", "clone", "-q", "--filter=blob:none", what[0], to])
    run(["git", "-C", to, "checkout", "-q", what[1]])
    return to


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", type=Path, default=B.data_folder() / "home" / "ab")
    ap.add_argument("--out", type=Path, default=B.KIT / "dist" / "acestep.cpp")
    a = ap.parse_args()
    build(a.work, a.out)


def build(work: Path, out: Path) -> None:
    work, out = work.resolve(), out.resolve()
    work.mkdir(parents=True, exist_ok=True)
    dl = work / "dl"
    B.say("== compiler and tools")
    for name, strip in (("llvm-mingw", 1), ("cmake", 1), ("ninja", 0)):
        mark = work / name / "kit-version"
        if not mark.is_file() or mark.read_text() != B.FILES[name]["version"]:
            B.unpack(B.fetch(name, dl), work / name, strip)
            mark.write_text(B.FILES[name]["version"])
    glslc = work / "t" / "Library" / "bin" / "glslc.exe"
    if not glslc.is_file():
        mamba = B.fetch("micromamba", dl)
        run([mamba, "create", "-y", "-q", "--no-rc", "-p", work / "t", "-c", "conda-forge", "--override-channels", *GLSLC], {**os.environ, "MAMBA_ROOT_PREFIX": str(work / "m")})
    B.say("== source")
    src, spv, vk = clone(SOURCE, work / "src"), clone(SPIRV, work / "spv"), clone(VULKAN, work / "vk")
    run(["git", "-C", src, "submodule", "update", "--init", "-q"])
    env = {**os.environ, "PATH": os.pathsep.join([str(work / "llvm-mingw" / "bin"), str(work / "cmake" / "bin"), str(work / "ninja"), str(glslc.parent), os.environ["PATH"]])}
    cmake, common = work / "cmake" / "bin" / "cmake.exe", ["-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_C_COMPILER=clang", "-DCMAKE_CXX_COMPILER=clang++"]
    run([cmake, "-S", spv, "-B", work / "spv-build", f"-DCMAKE_INSTALL_PREFIX={work / 'deps'}", "-DSPIRV_HEADERS_ENABLE_TESTS=OFF", *common], env)
    run([cmake, "--install", work / "spv-build"], env)
    B.say("== building (some minutes)")
    made = work / "build"
    shutil.rmtree(made, ignore_errors=True)
    run([cmake, "-S", src, "-B", made, *common, "-DBUILD_SHARED_LIBS=ON", "-DGGML_VULKAN=ON", "-DGGML_NATIVE=OFF", "-DGGML_BACKEND_DL=ON", "-DGGML_CPU_ALL_VARIANTS=ON", "-DGGML_OPENMP=OFF",
         f"-DCMAKE_PREFIX_PATH={(work / 'deps').as_posix()}", f"-DVulkan_INCLUDE_DIR={(vk / 'include').as_posix()}",
         f"-DVulkan_LIBRARY={(work / 't/Library/lib/vulkan-1.lib').as_posix()}", f"-DVulkan_GLSLC_EXECUTABLE={glslc.as_posix()}",
         "-DCMAKE_EXE_LINKER_FLAGS=-static", "-DCMAKE_SHARED_LINKER_FLAGS=-static", "-DCMAKE_MODULE_LINKER_FLAGS=-static"], env)
    run([cmake, "--build", made, "--target", *PROGRAMS, "ggml-vulkan", *(f"ggml-cpu-{c}" for c in CPUS), "-j", str(os.cpu_count() or 4)], env)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    strip = work / "llvm-mingw" / "bin" / "llvm-strip.exe"
    for f in [made / f"{p}.exe" for p in PROGRAMS] + sorted(made.glob("*.dll")):
        shutil.copy2(f, out / f.name)
        run([strip, "--strip-unneeded", out / f.name])
    shutil.copy2(src / "LICENSE", out / "LICENSE.txt")
    (out / "VERSION").write_text(SOURCE[1] + "\n")
    B.say(f"{out}: {len(list(out.iterdir()))} files, {sum(f.stat().st_size for f in out.iterdir()) / 2**20:.0f} MB")


if __name__ == "__main__":
    try:
        main()
    except B.BuildError as e:
        sys.exit(str(e))

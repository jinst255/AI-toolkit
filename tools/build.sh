#!/usr/bin/env bash
# Build the kit from official sources, for a copy cloned from GitHub (the USB stick has all of this ready-made).
# Every download is a pinned version, checked against its SHA-256 or git commit.      bash tools/build.sh
# About 45 GB and 30-60 minutes on a fast line. Safe to run again: finished parts are skipped.
#   --update: after an update of the kit's code, renew only the parts that are here and whose pinned version changed.
set -euo pipefail
UPDATE=0; [[ "${1:-}" == --update ]] && UPDATE=1
KIT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
source "$KIT/env.sh"
cd "$KIT"
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
fetch() {  # url sha256 file
  [[ -f "$3" ]] && echo "$2  $3" | sha256sum -c --quiet 2>/dev/null && return
  mkdir -p "$(dirname "$3")"; curl -fL --retry 3 --progress-bar -o "$3.part" "$1"
  echo "$2  $3.part" | sha256sum -c --quiet || { echo "Checksum mismatch: $1"; rm -f "$3.part"; return 1; }
  mv "$3.part" "$3"
}
GH=https://github.com
NVIDIA=$(command -v nvidia-smi >/dev/null && nvidia-smi -L >/dev/null 2>&1 && echo 1 || echo 0)
# compute capability of each NVIDIA card: 7.5+ is RTX (Strata, the CUDA 13 picture tools), below is GTX
CAPS=$( ((NVIDIA)) && nvidia-smi --query-gpu=compute_cap --format=csv,noheader | tr '\n' ' ' || true)

has() { [[ "$(cat "$1" 2>/dev/null)" == "$2" ]]; }      # has FILE VERSION: this version is installed
if ((UPDATE)); then NEW=0; else NEW=1; fi

say "uv (Python package manager) 0.12.3"
if [[ "$(bin/uv --version 2>/dev/null)" != "uv 0.12.3"* ]]; then
fetch $GH/astral-sh/uv/releases/download/0.12.3/uv-x86_64-unknown-linux-gnu.tar.gz \
  600cf9a742aca00d292673b16b5acffaa7b8c269a364ad0c2e79498dcb1fe101 home/dl/uv.tar.gz
mkdir -p bin && tar xzf home/dl/uv.tar.gz -C bin --strip-components=1 uv-x86_64-unknown-linux-gnu/uv
fi
uv python install 3.12.13

say "Apps: ComfyUI and SearXNG (pinned commits)"
clone() {  # url commit dir
  [[ -d "$3/.git" ]] || git clone -q --filter=blob:none "$1" "$3"
  git -C "$3" checkout -q "$2"
}
clone $GH/Comfy-Org/ComfyUI.git 81ede5430d11d1b4020e8bf0d84fbf990896696e apps/ComfyUI
clone $GH/searxng/searxng.git 24d2ed53d4df3d2693700beae5c2db3a610e67e3 apps/searxng

say "Python environments (exact versions from docs/env-versions)"
ENVS=(launcher ocr listen browser voice searxng comfy)
for c in $CAPS; do [[ "${c%%.*}" -lt 7 || "$c" == 7.0 ]] && { ENVS+=(comfy-gtx); break; }; done   # a GTX/Volta card
((UPDATE)) && { ENVS=(); for d in envs/*/bin/python; do e="$(basename "$(dirname "$(dirname "$d")")")"
  [[ -f "docs/env-versions/$e.txt" && "$e" != vocalinux ]] && ENVS+=("$e"); done; }
mkdir -p home/dl
for e in "${ENVS[@]}"; do
  want="$(sha256sum < "docs/env-versions/$e.txt" | cut -c1-16)"
  has "envs/$e/.built" "$want" && continue
  # made before versions were noted here: it was built from the list it came with
  if ((!UPDATE)) && [[ -f "envs/$e/.built" && ! -s "envs/$e/.built" ]]; then echo "$want" > "envs/$e/.built"; continue; fi
  echo "-- $e"
  extra=(); case $e in comfy) extra=(--index-strategy unsafe-best-match --extra-index-url https://download.pytorch.org/whl/cu130);;
                       comfy-gtx) extra=(--index-strategy unsafe-best-match --extra-index-url https://download.pytorch.org/whl/cu126);; esac
  [[ -x "envs/$e/bin/python" ]] || uv venv -q --clear --python 3.12.13 "envs/$e"
  # the pinned packages first; then a local app installed in place (-e, SearXNG), which needs them to build
  sed "s#<KIT>#$KIT#g" "docs/env-versions/$e.txt" | grep -v '^-e ' > "home/dl/$e.txt" || true
  uv pip install -q --python "envs/$e/bin/python" "${extra[@]}" -r "home/dl/$e.txt"
  sed -n "s#^-e file://<KIT>/#$KIT/#p" "docs/env-versions/$e.txt" | while read -r app; do
    uv pip install -q --python "envs/$e/bin/python" --no-build-isolation --no-deps -e "$app"; done
  echo "$want" > "envs/$e/.built"
done
envs/browser/bin/python -m playwright install chromium    # the kit's own throwaway browser (Playwright's build)

say "llama.cpp b12977 (CPU, NVIDIA CUDA, Vulkan for AMD)"
LL=$GH/ggml-org/llama.cpp/releases/download/b12977
unpack() { mkdir -p "$2"; tar xzf "$1" -C "$2" --strip-components=1; }
if ! has engines/llama.cpp/VERSION b12977; then
fetch $LL/llama-b12977-bin-ubuntu-x64.tar.gz 59087e9af2e630a53bc41949c297b69a34d8c2b5aa6b60e1aa1fe11804d0a76b home/dl/ll-cpu.tgz
fetch $LL/llama-b12977-bin-ubuntu-vulkan-x64.tar.gz 0c594d3959fc30b3bec61f7a6a488552bc78d97f3793ebd9e96400a4c168381a home/dl/ll-vk.tgz
rm -rf engines/llama.cpp/{cpu,vulkan}      # (only now: the new ones are here and checked)
unpack home/dl/ll-cpu.tgz engines/llama.cpp/cpu; unpack home/dl/ll-vk.tgz engines/llama.cpp/vulkan
if ((NVIDIA)); then
  fetch $LL/llama-b12977-bin-ubuntu-cuda-12.8-x64.tar.gz 894a5a682bf6dd95782b2f3225da8eb042ec99dc1d934b0d6d8ac1088a2b9ef9 home/dl/ll-cuda.tgz
  fetch $LL/cudart-llama-b12977-bin-ubuntu-cuda-12.8-x64.tar.gz 55bdcd57443b431f9397a7256dc9d292ceb9b001e452405be0d72662bc948964 home/dl/ll-cudart.tgz
  rm -rf engines/llama.cpp/cuda; unpack home/dl/ll-cuda.tgz engines/llama.cpp/cuda; unpack home/dl/ll-cudart.tgz engines/llama.cpp/cuda
fi
echo b12977 > engines/llama.cpp/VERSION
fi

say "OpenCode 2.5.1 (the Code tool)"
if ! has apps/opencode/VERSION 2.5.1; then
fetch $GH/anomalyco/opencode/releases/download/v2.5.1/opencode-linux-x64.tar.gz \
  44fb9fb3de611c98ea42a1f5b5fc016952044f69afafd392b86f867b64291def home/dl/opencode.tgz
mkdir -p apps/opencode && tar xzf home/dl/opencode.tgz -C apps/opencode && ln -sfn ../apps/opencode/opencode bin/opencode
echo 2.5.1 > apps/opencode/VERSION
fi

if ((NEW)) && [[ ! -x bin/strata && " $CAPS " =~ \ ([7-9]\.5|[89]\.[0-9]|1[0-9]\.[0-9])\  ]]; then
  say "Strata 0.2.41 (fast engine for RTX cards)"
  # its official installer from one fixed release (the newest one changes every day), read before it was pinned here. It checks its
  # own downloads and the release's signature. Then the newest engine for this card, so
  # that the first start needs no Internet switch.
  ST=$GH/Niko1221/Strata/releases/download/v0.2.41
  fetch $ST/install.sh 78dcd25f3263436f9af8b0cd19734859097610f586d0557b7b489f56e74a61dc engines/installer/install.sh
  STRATA_FEED="$ST" STRATA_DATA_DIR="$KIT/engines/strata" STRATA_BIN_DIR="$KIT/bin" sh engines/installer/install.sh
  bin/strata update --yes --want-engine --feed $GH/Niko1221/Strata/releases/latest/download ||      # (signed; it follows this one from now on)
    echo "The engine did not come along: switch Internet on in AI Kit the first time you load a Qwen4 model."
fi

if ((NEW)) && ls /sys/class/drm/card*/device/vendor 2>/dev/null | xargs -r grep -lq 0x1002; then
  say "AMD card: pictures, video and music through Vulkan"
  # stable-diffusion.cpp (official Linux Vulkan build; same model files as ComfyUI)
  fetch $GH/leejet/stable-diffusion.cpp/releases/download/master-1257-9496c7b/sd-master-9496c7b-bin-Linux-Ubuntu-24.04-x86_64-vulkan.zip \
    7530cc427e7e65862d0681a57bdaa75b56bb89ed7ad11ac8eb53495ddea42f59 home/dl/sd.zip
  mkdir -p engines/sd.cpp/vulkan && python3 -m zipfile -e home/dl/sd.zip engines/sd.cpp/vulkan && chmod +x engines/sd.cpp/vulkan/sd-*
  echo master-1257-9496c7b > engines/sd.cpp/VERSION
  # acestep.cpp has no releases: built from a pinned commit, with Khronos' SPIRV headers in a local folder
  clone $GH/ServeurpersoCom/acestep.cpp.git dea01b490beb0a58dfd6d4b8d37bfb8392236176 apps/acestep.cpp
  git -C apps/acestep.cpp submodule update --init -q
  clone $GH/KhronosGroup/SPIRV-Headers.git ce4f29cd5a7b810166292fcf2bb0f7fb9918c60e apps/acestep.cpp/deps-src/SPIRV-Headers
  (cd apps/acestep.cpp && cmake -S deps-src/SPIRV-Headers -B deps-src/spv-build -DCMAKE_INSTALL_PREFIX="$PWD/deps" \
     -DSPIRV_HEADERS_ENABLE_TESTS=OFF >/dev/null && cmake --install deps-src/spv-build >/dev/null &&
   cmake -S . -B build -DGGML_VULKAN=ON -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$PWD/deps" >/dev/null &&
   cmake --build build -j "$(nproc)" >/dev/null)
  mkdir -p engines/acestep.cpp/vulkan
  cp -a apps/acestep.cpp/build/{ace-lm,ace-synth,ace-server,ace-understand} apps/acestep.cpp/build/*.so* engines/acestep.cpp/vulkan/
  git -C apps/acestep.cpp rev-parse HEAD > engines/acestep.cpp/VERSION
  (cd launcher && ../envs/launcher/bin/python -m aikit.downloads get ace-step-15-gguf)
fi

if ((UPDATE)); then echo "Program parts are up to date."; rm -rf home/dl; exit 0; fi
say "Small models the tools need (voices, speech to text, picture helpers)"
(cd launcher && ../envs/launcher/bin/python -m aikit.downloads get \
  kokoro chatterbox whisper-base whisper-small realesrgan-x4 birefnet-lite demucs-htdemucs)
rm -rf home/dl
echo "Built. Get a chat model in AI Kit → Downloads (★ marks the best one for this PC)."

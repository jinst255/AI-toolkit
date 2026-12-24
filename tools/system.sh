# For setup.sh: what this Linux is, what the kit needs from it, and how to get that. Nothing is installed that is there already.
# Try it alone:  bash tools/system.sh   (only says what is missing)

as_root() {
  if [[ $EUID == 0 ]]; then "$@"
  elif command -v sudo >/dev/null; then sudo "$@"
  elif command -v doas >/dev/null; then doas "$@"
  elif command -v run0 >/dev/null; then run0 "$@"
  else echo "Your root password, please:" >&2; su -c "$(printf '%q ' "$@")"; fi
}

PM=""; for x in apt-get dnf pacman zypper xbps-install; do command -v $x >/dev/null && { PM=$x; break; }; done
[[ -e /run/ostree-booted ]] && PM=ostree           # Silverblue, Kinoite, Bazzite…: the system itself is read-only
DISTRO="$(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-Linux}")"

check_system() {
  echo "$DISTRO"
  [[ "$(uname -m)" == x86_64 ]] || { echo "The kit needs a 64-bit PC (x86_64); this is $(uname -m)."; exit 1; }
  if [[ ! -e /lib64/ld-linux-x86-64.so.2 ]]; then
    echo "The kit's programs need the usual Linux C library (glibc) in its usual place."
    if [[ -e /etc/NIXOS ]]; then echo "On NixOS: enable programs.nix-ld, or run this inside steam-run."
    else echo "Alpine and other musl systems: run it in a container (distrobox create -i ubuntu:24.04)."; fi; exit 1
  fi
  local v; v="$(/lib64/ld-linux-x86-64.so.2 --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+' | head -1)"
  if [[ -n "$v" && "$(printf '%s\n2.34\n' "$v" | sort -V | head -1)" != 2.34 ]]; then
    echo "This system is too old for the kit's programs (glibc $v; 2.34 or newer is needed: Ubuntu 22.04, Debian 12, Fedora 35, Rocky 9…)."; exit 1
  fi
  local ram=$(( $(awk '/MemTotal/{print $2}' /proc/meminfo) / 1000**2 ))
  ((ram >= 15)) || echo "This PC has $ram GB of RAM. 16 GB or more is recommended: with less, only the smallest chat model fits."
  grep -qm1 avx2 /proc/cpuinfo || echo "This processor has no AVX2: everything runs, and chat uses the llama.cpp engine (slower than Strata)."
}

# program : package on  apt | dnf | pacman | zypper | xbps
NEED_CMD="bwrap:bubblewrap|bubblewrap|bubblewrap|bubblewrap|bubblewrap
zstd:zstd|zstd|zstd|zstd|zstd
rsync:rsync|rsync|rsync|rsync|rsync
tar:tar|tar|tar|tar|tar
xz:xz-utils|xz|xz|xz|xz
curl:curl|curl|curl|curl|curl
git:git|git|git|git|git
ssh-keygen:openssh-client|openssh|openssh|openssh-clients|openssh
python3:python3|python3|python|python3|python3
ps:procps|procps-ng|procps-ng|procps|procps-ng
lspci:pciutils|pciutils|pciutils|pciutils|pciutils
ffmpeg:ffmpeg|ffmpeg-free|ffmpeg|ffmpeg|ffmpeg
pw-record:pipewire-bin|pipewire-utils|pipewire-audio|pipewire-tools|pipewire
gcc:build-essential|gcc|base-devel|gcc|base-devel
g++:build-essential|gcc-c++|base-devel|gcc-c++|base-devel
make:build-essential|make|base-devel|make|base-devel"
# library : the same (dnf and zypper can install a library by its own name, so they need no column)
NEED_LIB="libEGL.so.1:libegl1|libglvnd|libglvnd
libGL.so.1:libgl1|libglvnd|libglvnd
libvulkan.so.1:libvulkan1|vulkan-icd-loader|vulkan-loader
libxcb-cursor.so.0:libxcb-cursor0|xcb-util-cursor|xcb-util-cursor
libxkbcommon-x11.so.0:libxkbcommon-x11-0|libxkbcommon-x11|libxkbcommon-x11
libxkbcommon.so.0:libxkbcommon0|libxkbcommon|libxkbcommon
libxcb-icccm.so.4:libxcb-icccm4|xcb-util-wm|xcb-util-wm
libxcb-image.so.0:libxcb-image0|xcb-util-image|xcb-util-image
libxcb-keysyms.so.1:libxcb-keysyms1|xcb-util-keysyms|xcb-util-keysyms
libxcb-render-util.so.0:libxcb-render-util0|xcb-util-renderutil|xcb-util-renderutil
libxcb-util.so.1:libxcb-util1|xcb-util|xcb-util
libxcb-xkb.so.1:libxcb-xkb1|libxcb|libxcb
libxcb-randr.so.0:libxcb-randr0|libxcb|libxcb
libxcb-shape.so.0:libxcb-shape0|libxcb|libxcb
libxcb-xfixes.so.0:libxcb-xfixes0|libxcb|libxcb
libxcb-sync.so.1:libxcb-sync1|libxcb|libxcb
libxcb-dri3.so.0:libxcb-dri3-0|libxcb|libxcb
libX11-xcb.so.1:libx11-xcb1|libx11|libX11
libnss3.so:libnss3|nss|nss
libasound.so.2:libasound2t64 libasound2|alsa-lib|alsa-lib
libgbm.so.1:libgbm1|mesa|libgbm
libXcomposite.so.1:libxcomposite1|libxcomposite|libXcomposite
libXdamage.so.1:libxdamage1|libxdamage|libXdamage
libXrandr.so.2:libxrandr2|libxrandr|libXrandr
libXtst.so.6:libxtst6|libxtst|libXtst
libxkbfile.so.1:libxkbfile1|libxkbfile|libxkbfile
libatk-bridge-2.0.so.0:libatk-bridge2.0-0t64 libatk-bridge2.0-0|at-spi2-core|at-spi2-atk
libatk-1.0.so.0:libatk1.0-0t64 libatk1.0-0|at-spi2-core|atk
libatspi.so.0:libatspi2.0-0t64 libatspi2.0-0|at-spi2-core|at-spi2-core
libcups.so.2:libcups2t64 libcups2|libcups|libcups
libpango-1.0.so.0:libpango-1.0-0|pango|pango
libcairo.so.2:libcairo2|cairo|cairo
libdbus-1.so.3:libdbus-1-3|dbus|dbus-libs
libfontconfig.so.1:libfontconfig1|fontconfig|fontconfig
libpulse.so.0:libpulse0|libpulse|libpulseaudio
libgomp.so.1:libgomp1|gcc-libs|libgomp
libglib-2.0.so.0:libglib2.0-0t64 libglib2.0-0|glib2|glib
libgthread-2.0.so.0:libglib2.0-0t64 libglib2.0-0|glib2|glib
libexpat.so.1:libexpat1|expat|expat
libstdc++.so.6:libstdc++6|gcc-libs|libstdc++"

have_lib() { grep -qF "$1 (" <<<"$LIBS"; }
missing() {                          # fills MISS (packages) and WHAT (what they are for)
  local PATH="$PATH:/usr/sbin:/sbin" line key names col lcol p x
  LIBS="$(ldconfig -p 2>/dev/null | grep -F 'x86-64')"; MISS=(); WHAT=()
  case $PM in apt-get) col=1 lcol=1;; dnf) col=2 lcol=0;; pacman) col=3 lcol=2;; zypper) col=4 lcol=0;; xbps-install) col=5 lcol=3;; *) col=0 lcol=0;; esac
  while IFS= read -r line; do
    key="${line%%:*}"; command -v "$key" >/dev/null && continue
    WHAT+=("$key"); ((col)) && MISS+=("$(cut -d'|' -f$col <<<"${line#*:}")")
  done <<<"$NEED_CMD"
  while IFS= read -r line; do
    key="${line%%:*}"; have_lib "$key" && continue
    WHAT+=("$key")
    case $PM in dnf|zypper) MISS+=("$key()(64bit)"); continue;; esac
    ((lcol)) || continue
    names="$(cut -d'|' -f$lcol <<<"${line#*:}")"; p="${names%% *}"
    for x in $names; do                      # (Ubuntu 24.04 and Debian 13 renamed some packages: the first that exists)
      [[ $PM != apt-get ]] || apt-cache show "$x" >/dev/null 2>&1 && { p=$x; break; }; done
    MISS+=("$p")
  done <<<"$NEED_LIB"
  if ! compgen -G '/usr/share/vulkan/icd.d/*.json' >/dev/null && ! compgen -G '/etc/vulkan/icd.d/*.json' >/dev/null; then       # a graphics card's Vulkan driver
    WHAT+=("a Vulkan driver")
    case $PM in apt-get|dnf) MISS+=(mesa-vulkan-drivers);; pacman) MISS+=(vulkan-radeon vulkan-intel);; zypper) MISS+=(libvulkan_radeon libvulkan_intel);;
      xbps-install) MISS+=(mesa-vulkan-radeon mesa-vulkan-intel);; esac
  fi
  if [[ -z "$(find -L /usr/share/fonts /usr/local/share/fonts ~/.local/share/fonts -name '*.[to]t[fc]' -print -quit 2>/dev/null)" ]]; then              # the kit's browser does not start without any font
    WHAT+=("a font")
    case $PM in apt-get) MISS+=(fonts-dejavu-core);; dnf) MISS+=(dejavu-sans-fonts);; pacman) MISS+=(ttf-dejavu);; zypper) MISS+=(dejavu-fonts);; xbps-install) MISS+=(dejavu-fonts-ttf);; esac
  fi
  if [[ -n "${NEED_AMD_BUILD:-}" ]]; then
    case $PM in apt-get) MISS+=(cmake glslc libvulkan-dev);; dnf) MISS+=(cmake glslc vulkan-loader-devel);; pacman) MISS+=(cmake shaderc vulkan-headers);;
      zypper) MISS+=(cmake shaderc vulkan-devel);; xbps-install) MISS+=(cmake shaderc vulkan-loader-devel);; esac
  fi
  mapfile -t MISS < <(printf '%s\n' "${MISS[@]}" | sed '/^$/d' | sort -u)
}

install_missing() {
  [[ $PM == apt-get ]] && ! ls /var/lib/apt/lists/*Packages* >/dev/null 2>&1 && as_root apt-get update -qq
  missing
  ((${#WHAT[@]})) || [[ -n "${NEED_AMD_BUILD:-}" ]] || { echo "All there."; return; }
  echo "Missing: ${WHAT[*]}"
  case $PM in
    "") echo "This system's package manager is not known to the kit. Install what is missing yourself, then run this again."
        [[ " ${WHAT[*]} " == *" bwrap "* || " ${WHAT[*]} " == *.so* ]] && exit 1; return;;
    ostree) echo "Your system is an image that packages are layered onto. Type this, restart, and run setup.sh again:"
        echo "  rpm-ostree install$(printf " '%s'" "${WHAT[@]}" | sed "s/\(lib[^']*\)'/\1()(64bit)'/g; s/'bwrap'/bubblewrap/; s/'ffmpeg'/ffmpeg-free/; s/'pw-record'/pipewire-utils/; s/'g++'/gcc-c++/; s/'ssh-keygen'/openssh/; s/'a Vulkan driver'/mesa-vulkan-drivers/")"
        exit 1;;
  esac
  echo "Installing: ${MISS[*]}"
  local ok=1
  case $PM in
    apt-get) as_root apt-get update -qq || true; missing       # (the names again, from fresh lists)
      as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y "${MISS[@]}" ||
        for x in "${MISS[@]}"; do as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y "$x" || ok=0; done;;     # one bad name must not stop the rest
    dnf) as_root dnf install -y --skip-unavailable "${MISS[@]}" || as_root dnf install -y --skip-broken "${MISS[@]}" || ok=0;;
    pacman) as_root pacman -S --needed --noconfirm "${MISS[@]}" || as_root pacman -Syu --needed --noconfirm "${MISS[@]}" || ok=0;;
    zypper) as_root zypper --non-interactive install --no-recommends "${MISS[@]}" || ok=0;;
    xbps-install) as_root xbps-install -Sy "${MISS[@]}" || ok=0;;
  esac
  hash -r; missing
  ((${#WHAT[@]})) || return 0
  echo "Still missing: ${WHAT[*]}"
  if ! command -v bwrap >/dev/null || [[ " ${WHAT[*]} " == *.so* ]]; then
    echo "The window or the sandbox needs these. Install them with your package manager, then run this again."; exit 1
  fi
  echo "The kit works without them; what uses them says so."
}

driver_advice() {                     # an NVIDIA card without a (fitting) driver: say what to do, change nothing
  local ids old=0 v how
  command -v lspci >/dev/null || return 0
  ids="$(lspci -n 2>/dev/null | awk '$2 ~ /^03/ && $3 ~ /^10de:/ {print substr($3,6)}')"; [[ -n "$ids" ]] || return 0
  while read -r id; do n=$((16#$id)); ((n >= 0x1340 && n < 0x1e00 || n == 0x1140)) && old=1; ((n < 0x1340)) && old=2; done <<<"$ids"   # Maxwell…Volta; older
  v="$(cat /sys/module/nvidia/version 2>/dev/null || true)"; v="${v%%.*}"
  case $PM in
    apt-get) how="sudo ubuntu-drivers install nvidia:580   (Ubuntu, Mint, Pop!_OS), or on Debian: https://wiki.debian.org/NvidiaGraphicsDrivers";;
    dnf|ostree) how="RPM Fusion's akmod-nvidia-580xx and xorg-x11-drv-nvidia-580xx-cuda: https://rpmfusion.org/Howto/NVIDIA";;
    pacman) how="nvidia-580xx-dkms and nvidia-580xx-utils from the AUR";;
    zypper) how="the 580 (G06) packages of NVIDIA's repository: https://en.opensuse.org/SDB:NVIDIA_drivers";;
    xbps-install) how="the package nvidia580 or nvidia from the nonfree repository";;
    *) how="https://www.nvidia.com/en-us/drivers/unix/";;
  esac
  if [[ -z "$v" ]]; then
    echo "An NVIDIA card is here, but its own driver is not running, so the kit cannot use it yet. Get driver 580: $how"
  elif ((v < 580)); then echo "Your NVIDIA driver is $v. The kit's graphics programs want 580: $how"; fi
  ((old == 1)) && { [[ -z "$v" ]] || ((v != 580)); } && echo "One of your cards is a GTX 9xx/10xx (or its time). Driver 580 is the last one for it, and newer cards run on 580 too: stay on 580."
  ((old == 2)) && echo "One of your NVIDIA cards is older than the GTX 9xx line; driver 580 does not know it. The kit can only use it through Vulkan (driver 470 or nouveau), if at all."
  return 0
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then check_system; driver_advice; missing; echo "Package manager: ${PM:-unknown}. Missing: ${WHAT[*]:-nothing}"; echo "Packages: ${MISS[*]:-}"; fi

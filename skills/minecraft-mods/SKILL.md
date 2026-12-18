---
name: minecraft-mods
description: Install Minecraft mods, shaders, resource packs or modpacks into Prism Launcher (or another launcher) on this computer. Needs "Work on my computer" and Internet.
---

# Minecraft mods and shaders

1. Find the launcher's folder with one computer_command (looking is free):
   `ls -d ~/.local/share/PrismLauncher/instances/* ~/.var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher/instances/* ~/.minecraft ~/.var/app/com.mojang.Minecraft/.minecraft 2>/dev/null`
   Each folder in `instances` is one game setup. The game's files are in its `minecraft` or `.minecraft` sub-folder
   (Prism makes it the first time that instance is started).
2. For each instance read `mmc-pack.json`: `net.minecraft` is the game version; the loader is
   `net.fabricmc.fabric-loader` (fabric), `net.neoforged` (neoforge), `net.minecraftforge` (forge) or
   `org.quiltmc.quilt-loader` (quilt). None of them = plain Minecraft, which cannot load mods.
   List its `mods` and `shaderpacks` folders too.
3. Several instances and the user did not say which: ask_user, with the instance names as choices.
4. Get files from Modrinth's own API, one GET per project, filtered to this game version and loader:
   `curl -sG https://api.modrinth.com/v2/project/SLUG/version --data-urlencode 'game_versions=["1.21.4"]' --data-urlencode 'loaders=["fabric"]' | jq '.[0] | {version_number, dependencies, files: [.files[] | {filename, url, sha512: .hashes.sha512}]}'`
   Do not know the slug: `curl -s 'https://api.modrinth.com/v2/search?query=WORDS&limit=5' | jq '.hits[] | {slug, title, downloads}'`
   An empty list means there is no build for that version: say so, never install one for another version.
5. **Shaders** (slugs: `photon-shader`, `bsl-shaders`, `complementary-reimagined`) use `loaders=["iris"]`, go as the .zip
   (not unpacked) into `shaderpacks`, and need a mod that can show them:
   - fabric, quilt or neoforge: `iris`, which needs `sodium` (same game version and loader)
   - forge: `oculus`, which needs `embeddium`; plain Minecraft: tell the user to press Install Fabric in Prism
     (Edit → Version → Install Loader) first, then ask again. Do not edit mmc-pack.json yourself.
   Leave out what is already in `mods`.
6. Install in one command: `mkdir -p` the folder, then `curl -fL -o` each file (quote the paths). Then check every file:
   `sha512sum "FOLDER"/*` and compare with the sha512 values from step 4 (the long numbers themselves). One that differs:
   delete it, download it again. Required dependencies from the API go in too.
7. Check: list the folders again. Close the game first if it runs (`pgrep -fa 'java.*minecraft'`): tell the user.
8. Finish: what went into which instance, and how to switch it on: in the game, Options → Video Settings →
   Shader Packs, pick one, Apply. Shaders are heavy: name the lighter one (BSL is lighter than Photon).

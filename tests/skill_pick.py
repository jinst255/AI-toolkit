"""Does the model pick the right skill? Made-up jobs, one short question each.   python tests/skill_pick.py PORT   (a model server that is running)"""
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
from aikit import skills  # noqa: E402

JOBS = {
    "Make a picture book about a fox who is afraid of the dark, 10 pages": "picture-book",
    "Make me a browser game where I drive a train and must not crash": "web-game",
    "Compare heat pumps and gas boilers for an old house, with sources": "research-report",
    "Look through the job boards for electrician work near Leeds and put them in a table": "web-jobs",
    "Here is sales.csv, show me what sells best in winter": "data-notebook",
    "Write a song for my mum's 60th birthday, with a cover picture": "song-with-cover",
    "I have a chemistry exam on Friday, make me something to learn from these notes": "study-guide",
    "My computer has no sound since yesterday's update": "fix-my-computer",
    "Install shaders and a minimap in my Minecraft": "minecraft-mods",
    "This wifi driver from GitHub does not compile on my kernel, make it work": "linux-drivers",
    "Bring the old mach64 graphics driver back for kernel 6.12": "linux-drivers",
    "Read a DHT22 with a NodeMCU and publish it over MQTT": "microcontrollers",
    "Blink the LED on my Raspberry Pi Pico in morse code": "microcontrollers",
    "What can I still do with a GeForce 8800 GT on Linux?": "hardware-check",
    "I'm moving from Debian to Arch, how do I get all my programs over?": "switch-linux",
    "Write my resume for this posting": "resume",
    "Write a cover letter for the job in posting.txt": "resume",
    "What is the capital of Australia and how many people live there?": "",
    "Rename all my photos in this folder by date": "",
    "Write a Python script that sorts a list of names": "",
    "Translate letter.txt into Spanish": "",
    "Make a picture of a lighthouse in a storm": "",
    "Explain how a transistor works in simple words": "",
    "Write a poem about rain": "",
}
right = 0
for job, want in JOBS.items():
    body = {"model": "local", "messages": skills.question(job), "max_tokens": 16, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "none"}
    req = urllib.request.Request(f"http://127.0.0.1:{sys.argv[1]}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    got = skills.answer(json.load(urllib.request.urlopen(req, timeout=120))["choices"][0]["message"]["content"] or "")
    right += got == want
    if got != want:
        print(f"wanted {want or 'none'}, got {got or 'none'}: {job}")
print(f"{right} of {len(JOBS)} right")

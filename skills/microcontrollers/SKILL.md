---
name: microcontrollers
description: Programs for microcontroller boards (ESP32, ESP8266, Arduino, Raspberry Pi Pico, STM32…) - write, build, test, put on the board, read its serial messages, wiring. Use for firmware, sensors, "my board…".
think: yes
---

# Microcontroller projects

1. **Ask yourself what is fixed**: the exact board, the voltage of each part (ESP32, Pico, STM32 are 3.3 V: a 5 V signal damages them; use a divider or level shifter),
   what powers it. Not said and it matters for the wiring: ask once; else take the most common board and say so.
2. **Project** with PlatformIO, unless there is one already: `pip install platformio` (kept for the task; compilers are shared between tasks in $TOOLCHAINS). A folder with
   `platformio.ini`: `platform` and `lib_deps` with fixed versions (`pio pkg search NAME` shows them), `monitor_speed = 115200`. Secrets (Wi-Fi) in `include/secrets.h`, with
   `secrets.example.h` beside it and the real one in `.gitignore`.
   ESP-IDF projects: `framework = espidf`. First build of a new platform: 5-15 minutes, so timeout 3600.
3. **Pins**: ESP32: 6-11 belong to the flash; 34-39 are inputs only, without pull-ups; 0, 2, 5, 12, 15 decide how it starts (12 high at power-on: it does not
   start); ADC2 does not work while Wi-Fi is on; I2C is 21/22 by habit. S3 and C3 have other numbers: look them up. Arduino Uno: 0/1 are the serial port.
4. **Write it so that it survives**: no `delay()` in the main loop (compare `millis()`, with unsigned subtraction so that the overflow after 49 days does not matter); every
   sensor and Wi-Fi may be missing: say so on the serial port and go on, try again later; no `String` building in a loop for weeks; watchdog for things that run
   for months. Battery: deep sleep, and count the milliamps. Arduino's `random(a, b)` takes signed numbers: `random(1, 0xFFFFFFFF)` is always 1 (seed with `random(1, 2147483647)`
   after `randomSeed(analogRead(A0))`, on an ESP32 with `esp_random()`). A sensor can also vanish later: check every reading (NaN), not only the start.
5. **Test in this order**, and say which ones you did:
   - `pio run`: it builds without warnings of your own code; note RAM and flash use.
   - Logic (parsing, averages, state machines) without Arduino calls in `lib/NAME/NAME.cpp` and `.h`: PlatformIO builds that folder for the board and for the tests.
     Tests in `test/test_NAME/test_NAME.cpp` (Unity: `#include <unity.h>`, a `main` with UNITY_BEGIN/END), an `[env:native]` with `platform = native` and nothing else, then
     `pio test -e native`. Files in `src/` are not built for tests ("undefined reference").
   - ESP32, S3, C3: **`esp32sim PROJECT --time 20 --expect 'TEXT'`** runs the firmware in an emulator. It has no sensors (the program must say so and
     go on) and no radio: starting Wi-Fi stops the emulator, not your fault. So make a variant without it: `[env:emulator]` with `extends = env:esp32dev` and
     `build_flags = ${env:esp32dev.build_flags} -D EMULATOR` (without the first part when it has none), `#ifndef EMULATOR` around the Wi-Fi start, `pio run -e emulator`, `esp32sim PROJECT --env emulator …`.
   - A real board: run_command with `port: "auto"`; the port is in `$BOARD_PORT`. `pio run -t upload --upload-port $BOARD_PORT`, then read what it says:
     `timeout 20 pio device monitor -p $BOARD_PORT -b 115200 --quiet` (or pyserial). No board plugged in: give the user these commands.
   **On Windows** (the kit's data folder has a drive letter) `pio run` and `esp32sim` cannot work: Windows does not let the boards' compilers start in the sandbox ("cannot
   execute the specified program"). Do not look for a way around it. Write the project, test its logic with `pio test -e native`, and tell the user that the firmware itself
   was not compiled, with the command for their own terminal: `pip install platformio`, then `pio run -t upload` in the project's folder.
6. **It does not upload**: a cable that only charges; hold BOOT while it connects; another program holds the port; `ls -l $BOARD_PORT`.
   **It restarts again and again**: read the line `rst:` and the backtrace (`pio device monitor -f esp32_exception_decoder`): brownout = weak power supply or cable; a watchdog
   = a loop that never pauses; LoadProhibited = a bad pointer.
7. **Hand over**: the project, a wiring table (part pin → board pin, voltage), how to build and flash, what was tested how, and what only the real parts can show.

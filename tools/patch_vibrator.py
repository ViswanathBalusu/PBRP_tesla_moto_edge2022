#!/usr/bin/env python3
"""Make PBRP's vibrate() work with Motorola's aw86715 driver.

    patch_vibrator.py <bootable/recovery/minuitwrp/events.cpp>

The driver has aw_duration/aw_activate instead of duration/activate, and it
ignores the duration: once started it runs until 0 is written. So every pulse
gets its own "off". Stops with an error if the source has changed.
"""
import sys

EDITS = [
    ('#include <fstream>\n', '#include <atomic>\n#include <fstream>\n#include <thread>\n'),
    ('"/sys/class/leds/vibrator/duration"', '"/sys/class/leds/vibrator/aw_duration"'),
    ('"/sys/class/leds/vibrator/activate"', '"/sys/class/leds/vibrator/aw_activate"'),
    ('''        write_to_file(LEDS_HAPTICS_ACTIVATE_FILE, "1");
    } else
''', '''        static std::atomic<int> pulses(0);
        pulses++;
        write_to_file(LEDS_HAPTICS_ACTIVATE_FILE, "1");
        std::thread([timeout_ms] {
            usleep(timeout_ms * 1000);
            if (--pulses == 0) write_to_file(LEDS_HAPTICS_ACTIVATE_FILE, "0");
        }).detach();
    } else
'''),
]
path = sys.argv[1]
s = open(path).read()
for old, new in EDITS:
    if s.count(old) != 1:
        sys.exit(f"{path}: expected exactly one match for {old!r}")
    s = s.replace(old, new)
open(path, "w").write(s)

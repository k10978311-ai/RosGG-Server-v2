# External client frame times

The Python server cannot see APK FPS. Frame times come from the device, not this process.

Reset gfxinfo, play the screen you care about, then capture framestats:

    adb shell dumpsys gfxinfo <package> reset
    adb shell dumpsys gfxinfo <package> framestats > dump.txt

Parse the saved text. Do not treat a missing dump as a frame rate:

    python frame_times.py --text dump.txt

python frame_times.py --adb <package> runs that dumpsys only when adb is on PATH and a device answers.
16.67 ms is 1000/60, the 60 FPS budget as arithmetic only, not a measurement from a device.

# AutoPlay Phigros Script
```bash
Warning AI slop (yes i use ai)
```


A modernized, security-audited rewrite of [Wlenk/Phigros-Autoplay-Script](https://github.com/Wlenk/Phigros-Autoplay-Script) (originally based on Phisap [https://github.com/kvarenzn/phisap]) for **Python 3.10+**, **scrcpy v2/v3/v4/v5** (with legacy v1.x fallback), and modern **Phigros 4.x** APKs.

It basically just updated version to fit my own device. More like Phigros Autoplay Script V2.0

## What's New in v2.0

- **Security fix**: Removed the unsafe `exec(requests.get(...))` remote-code-execution update check.
- **Modern `scrcpy` v2–v5 support**: Launches `scrcpy-server` in control-only mode (`video=false audio=false control=true`) with the 32-byte `INJECT_TOUCH_EVENT` protocol—no H.264 video encoding overhead on your phone. Still auto-detects legacy `scrcpy-server-v1.x` if present.
- **Modern APK & folder import**: Uses `UnityPy` + Addressables `catalog.json` parsing for Phigros 3.x APKs (including `.apks`/`.xapk` bundles), or lets you import an existing chart JSON directly.
- **Bug fixes**:
  - Fixed **Mirror Mode** (`self.mirror.get()` instead of `self.mirror == True`).
  - Fixed **`algo2` flick timing** (spreads flick `MOVE` events across time instead of firing all 100 at one millisecond) and added final `UP` events so pointers don't stay held down.
  - Replaced `time.time()` with monotonic `time.perf_counter()` for drift-free playback.
  - Replaced `ctypes` thread killing with clean `threading.Event` shutdown and `scrcpy-server` process termination.
  - Added binary search (`bisect`) in `JudgeLine` for fast planning on dense 1,500+ note AT charts.

## Prerequisites

1. **Python 3.10+**
2. **ADB** (`adb` on your `PATH`) with USB Debugging enabled on your Android device.
   - *Xiaomi/MIUI/HyperOS users*: Also enable **USB debugging (Security settings)** in Developer Options and reboot.
3. **`scrcpy-server`**: Download the latest `scrcpy-server-vX.Y` jar from [Genymobile/scrcpy Releases](https://github.com/Genymobile/scrcpy/releases) and place it in this folder (keep its `scrcpy-server-vX.Y` filename so the script auto-detects the version).

## Installation

```bash
pip install -r requirements.txt
```

## Usage

```bash
python main.py
```

1. **Load charts**: Click **Extract APK** to unpack a Phigros `.apk`/`.xapk`/`.apks` file into `./Assets/Tracks`, or click **Import Chart JSON** to load any `formatVersion` 1 or 3 Phigros chart directly.
2. **Connect device**: Connect your phone via USB (or `adb connect`), click **Refresh Devices** if needed, and pick a song, difficulty, and planning algorithm (`algo1` or `algo2`).
3. **Sync & play**:
   - **Manual Sync (Recommended)**: Start the song on your phone, click **Start**, then press **Space** (or click **Trigger Now**) right as the first note reaches the judgment line.
   - **Delay Sync**: Start the song, pause it, click **Start** (the script taps screen center to unpause and waits `Delay` seconds).
   - While playing, use the spinbox (or `Up`/`Down` arrow keys) to nudge timing live in `±10 ms` increments.

Note: You can use https://swordalt.github.io/phigros-chart-downloader/ to download json chart. I've try it but, dyor. And its not always works, sometimes it just threw out. 

## Running Tests

```bash
python -m unittest discover -s tests -v
```

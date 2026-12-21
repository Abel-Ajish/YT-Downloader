# YouTube Audio/Video Downloader

[![Build Status](https://img.shields.io/badge/build-passing-brightgreen)](https://github.com/Abel-Ajish/YT-Downloader)
[![Version](https://img.shields.io/badge/version-2.0.0-blue)](https://github.com/Abel-Ajish/YT-Downloader/releases)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A production-ready, high-performance YouTube downloader with a modern guided UI, built with Python, CustomTkinter, and yt-dlp.

> **Educational purposes only.** This project is provided for learning and personal educational use. Only download content you own or have the rights holder's permission to download, and respect YouTube's Terms of Service and applicable copyright law. You are solely responsible for how you use it. This project is not affiliated with YouTube or Google.

---

## ✨ What's New in v2.0.0

- **Guided 3-Step Wizard Flow**: Seamless step-by-step experience from URL entry to format selection and live download progress.
- **Smart Clipboard Auto-Detection**: Automatically detects copied YouTube links and prefills the URL field.
- **Advanced Theme System**: Choose from 6 professionally crafted accent color presets (**Indigo**, **Teal**, **Amber**, **Rose**, **Emerald**, **Slate**) alongside native Light and Dark mode support.
- **Headless CLI Support**: Full-featured command-line interface (`cli.py`) for automated downloads, audio-only extraction, and thumbnail fetching.
- **Updater & Installer**: Staged downloads with SHA-256 checksum integrity verification, atomic executable replacement via a standalone helper, and a clean uninstaller with Start Menu cleanup.
- **Dependency Manager**: Startup/installer checks for Python, yt-dlp, FFmpeg/FFprobe and pip packages, with automated installation (pip / winget / Homebrew / apt / dnf / pacman) and graceful Safe Mode fallback.

---

## 📸 UI Tour

### Step 1: Paste Link & Auto-Detect
![Step 1: Paste Link](docs/images/step1-paste-link.png)
*Paste a YouTube link manually or let clipboard auto-detection capture it instantly with live metadata preview.*

### Step 2: Choose Options
![Step 2: Choose Options](docs/images/step2-options.png)
*Select output formats, video quality, subtitles, playlists, and post-download actions in a clean card layout.*

---

## 🚀 Key Features

### 📥 Formats & Quality
- **Video**: Supports up to 4K resolution (H.264, H.265, VP9 codecs) with MP4/MKV packaging.
- **Audio Only**: Extract high-bitrate MP3 or M4A (320kbps, 192kbps, 128kbps).
- **Thumbnail Only**: Download maximum-resolution JPG/WEBP thumbnails.
- **Playlists & Subtitles**: Full playlist downloading and automated English subtitle embedding.

### ⚡ Performance & Safety
- **Background Worker Pool**: Keeps the UI 100% responsive during heavy network operations.
- **Hardened Retries & Fallback**: Automatic safe-mode fallback and request snapshot replay on failure.
- **Disk Space Check**: Validates free space before starting downloads.
- **Mid-Flight Cancellation**: Stop future download work; partial .part files may remain and can be reused or cleaned up manually.

### 🛠️ Automation & Post-Actions
- Automatically open files, open folders, or **shutdown your PC** when downloads complete.
- Persistent user settings, download history log, and metrics tracking.

---

## 🚀 Quick Start (Windows Installer)

1. Go to the [Releases](https://github.com/Abel-Ajish/YT-Downloader/releases) page.
2. Download **`Setup-YTDownloader.exe`**.
3. Run the installer. It will set up the application directory in `%LOCALAPPDATA%\YTDownloader` and create Desktop & Start Menu shortcuts.

### Dependencies (FFmpeg & yt-dlp)

- **yt-dlp** is bundled inside `YT-Downloader.exe`; from source it is checked at startup and offered a `pip install` if missing.
- **FFmpeg/FFprobe** are checked by the installer and at app startup. If missing, you are offered an automated install (winget on Windows, Homebrew on macOS, apt/dnf/pacman on Linux) — declining continues in Safe Mode with limited formats.
- Check anytime without launching the app: `python -m dependency_manager --check` (add `--install-missing` to install, `--json` for machine-readable output). The CLI accepts the same via `--install-deps`.

---

## 📦 Manual Installation & Running from Source

1. **Clone the repository**:
   ```bash
   git clone https://github.com/Abel-Ajish/YT-Downloader.git
   cd YT-Downloader
   ```
2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
3. **Run the GUI application**:
   ```bash
   python download.pyw
   ```
4. **Run the Headless CLI**:
   ```bash
   python cli.py "https://www.youtube.com/watch?v=..." --audio -o ~/Downloads
   ```

---

## 🏗️ Build Instructions

To build standalone Windows executables using PyInstaller, first generate the Tcl/Tk assets the specs bundle (`build-assets/` is gitignored; `python build.py` runs this step for you):

```bash
python scripts/prepare_build_assets.py

# Build standalone app
pyinstaller YT-Downloader.spec

# Build bootstrap installer
pyinstaller Setup.spec
```

---

## 🗑️ Uninstallation

- Run the `Uninstall YT-Downloader` shortcut from your Start Menu, or run `uninstaller.exe` from the application directory. The uninstaller fully cleans up shortcuts, application files, and optionally your configuration logs.

---

## 📄 License

YT-Downloader itself is distributed under the **MIT License** (see [`LICENSE`](LICENSE), Copyright © 2026 Abel Ajish).

Third-party dependencies are **not** covered by this project's MIT License; each retains its own license:

| Component | License | Role |
| --- | --- | --- |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | [Unlicense](https://unlicense.org/) | Core download engine (bundled in the app) |
| [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) | MIT | Modern UI framework |
| [Pillow](https://github.com/python-pillow/Pillow) | MIT-CMU | Thumbnail image handling |
| [Requests](https://github.com/psf/requests) | Apache-2.0 | HTTP downloads and update checks |
| [winshell](https://github.com/SkyboundIO/winshell) | MIT | Windows shortcuts (installer only) |
| [pywin32](https://github.com/mhammond/pywin32) | PSF License | Windows integration (installer only) |
| [Python](https://www.python.org/) | PSF License Agreement | Runtime |
| [PyInstaller](https://pyinstaller.org/) | GPLv2-or-later, with bootloader exception | Build tool only (not a runtime dependency) |
| [FFmpeg](https://ffmpeg.org/) | LGPL-2.1-or-later upstream; the optional automated install uses the Gyan.FFmpeg winget build, which is built `--enable-gpl` (GPLv3) | Stream merging and audio conversion — **not bundled**; installed separately under FFmpeg's own terms |

### Educational use & legal notice

This software is for **educational purposes only**. It is a learning project demonstrating GUI development, media downloading, and packaging; it is not intended to infringe anyone's rights. Download only content you created, own, or are expressly permitted to download (e.g. Creative Commons or public-domain videos), and comply with YouTube's Terms of Service and the copyright laws of your jurisdiction. The authors accept no responsibility for misuse. All trademarks belong to their respective owners; this project is not affiliated with YouTube or Google.

## 🙌 Credits

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — Core download engine.
- [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) — Modern UI framework.
- [FFmpeg](https://ffmpeg.org/) — Multimedia processing and stream assembly.

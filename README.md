# YouTube Audio/Video Downloader

[![Build Status](https://img.shields.io/badge/build-passing-brightgreen)](https://github.com/Abel-Ajish/YT-Downloader)
[![Version](https://img.shields.io/badge/version-1.2.0-blue)](https://github.com/Abel-Ajish/YT-Downloader/releases)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A production-ready, high-performance YouTube downloader with a modern guided UI, built with Python, CustomTkinter, and yt-dlp.

---

## ✨ What's New in v1.2.0

- **Guided 3-Step Wizard Flow**: Seamless step-by-step experience from URL entry to format selection and live download progress.
- **Smart Clipboard Auto-Detection**: Automatically detects copied YouTube links and prefills the URL field.
- **Advanced Theme System**: Choose from 6 professionally crafted accent color presets (**Indigo**, **Teal**, **Amber**, **Rose**, **Emerald**, **Slate**) alongside native Light and Dark mode support.
- **Headless CLI Support**: Full-featured command-line interface (`cli.py`) for automated downloads, audio-only extraction, and thumbnail fetching.
- **Enterprise-Grade Updater & Installer**: Staged downloads with SHA-256 checksum integrity verification, atomic executable replacement via a standalone helper, and a clean uninstaller with Start Menu cleanup.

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
- **Mid-Flight Cancellation**: Abort active downloads instantly; yt-dlp reuses any partial .part data, leaving no waste.

### 🛠️ Automation & Post-Actions
- Automatically open files, open folders, or **shutdown your PC** when downloads complete.
- Persistent user settings, download history log, and metrics tracking.

---

## 🚀 Quick Start (Windows Installer)

1. Go to the [Releases](https://github.com/Abel-Ajish/YT-Downloader/releases) page.
2. Download **`Setup-YTDownloader.exe`**.
3. Run the installer. It will set up the application directory in `%LOCALAPPDATA%\YTDownloader` and create Desktop & Start Menu shortcuts.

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

To build standalone Windows executables using PyInstaller:

```bash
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

Distributed under the MIT License. See `LICENSE` for more information.

## 🙌 Credits

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — Core download engine.
- [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) — Modern UI framework.
- [FFmpeg](https://ffmpeg.org/) — Multimedia processing and stream assembly.

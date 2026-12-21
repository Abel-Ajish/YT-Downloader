import json
import os
import logging
import tempfile
import threading
from pathlib import Path

logger = logging.getLogger("yt_downloader")


class SettingsManager:
    def __init__(self):
        self._save_lock = threading.Lock()
        self.settings_dir = Path.home() / ".yt_downloader"
        self.settings_dir.mkdir(parents=True, exist_ok=True)
        self.settings_file = self.settings_dir / "settings.json"
        self.defaults = {
            "appearance_mode": "System",
            "save_dir": str(Path.home() / "Downloads"),
            "window_geometry": "680x680+100+100",
            "last_quality": "Best Available",
            "last_type": "Video (.MP4/.MKV)",
            "playlist_enabled": False,
            "subtitles_enabled": False,
            "no_ffmpeg_enabled": False,
            "download_retry_count": 2,
            #  - "stable": pick the latest non-prerelease release
            #  - "beta": pick the latest prerelease
            "update_channel": "stable",
            # The app must not collect telemetry by default per user request
            "telemetry_opt_in": False,
            # Auto-fill the URL field when a YouTube link is copied
            "auto_clipboard_detect": True
        }
        self.settings = self.load_settings()

    def load_settings(self):
        if self.settings_file.exists():
            try:
                with open(self.settings_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    # Merge defaults with loaded settings to ensure all keys exist
                    merged = {**self.defaults, **loaded}
                    return merged
            except Exception as exc:
                logger.error(f"Failed to load settings: {exc}")
                return self.defaults
        return self.defaults

    def save_settings(self, settings):
        # Serialize the whole read-merge-write-replace so concurrent saves
        # cannot write from stale snapshots or clobber newer updates.
        with self._save_lock:
            new_settings = {**self.settings, **settings}
            temp_path = None
            try:
                fd, temp_path = tempfile.mkstemp(
                    dir=str(self.settings_dir), prefix=".settings-", suffix=".tmp"
                )
                with os.fdopen(fd, 'w', encoding='utf-8') as f:
                    json.dump(new_settings, f, indent=4, ensure_ascii=False)
                    f.flush()
                    os.fsync(f.fileno())
                # Only replace the live file once the temp write succeeded;
                # never fall back to truncating the existing settings file.
                os.replace(temp_path, str(self.settings_file))
                temp_path = None
                # Only update in-memory after successful persist
                self.settings = new_settings
            except Exception as exc:
                logger.error(f"Failed to save settings: {exc}")
                if temp_path:
                    try:
                        os.unlink(temp_path)
                    except OSError:
                        pass

    def get(self, key, default=None):
        return self.settings.get(key, default if default is not None else self.defaults.get(key))

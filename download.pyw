import errno
import random
import customtkinter as ctk
try:
    import yt_dlp
except ImportError:
    # Missing in a source run: startup dependency checks below offer a
    # pip install and re-import, instead of crashing before any UI.
    yt_dlp = None
import os
import subprocess
import platform
import threading
import time
import logging
import traceback
import requests
import tempfile
import hashlib
import sys
from urllib.parse import urlparse
try:
    import idna
    HAS_IDNA = True
except ImportError:
    HAS_IDNA = False
from PIL import Image
from io import BytesIO
from pathlib import Path
from tkinter import filedialog, messagebox

# Local imports
from logger_config import setup_logging
from dependency_manager import collect_report, install_missing, load_yt_dlp
from settings_manager import SettingsManager
from utils import sanitize_filename, extract_youtube_url, yt_dlp_js_opts, normalize_youtube_url
from theme_manager import ThemeManager, auto_load_saved_theme

# Initialize logging
logger = setup_logging()


class DownloadCancelledError(Exception):
    """Raised by the progress hook when the user cancels a download."""


def is_valid_youtube_url(url: str) -> bool:
    """Validate that *url* has an exact allow-listed YouTube hostname."""
    try:
        if not url or not isinstance(url, str):
            return False
        url = url.strip()
        if not url:
            return False

        url = normalize_youtube_url(url)

        parsed = urlparse(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname:
            return False

        if HAS_IDNA:
            hostname = idna.encode(parsed.hostname).decode('ascii').lower()
        else:
            hostname = parsed.hostname.lower()

        return hostname in {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be'}
    except Exception:
        return False

class MetricsCollector:
    def __init__(self):
        self.download_attempts = 0
        self.download_successes = 0
        self.download_failures = 0
        self.update_checks = 0
        self.update_successes = 0
        self.update_failures = 0
        self.start_time = time.time()

    def record_download_attempt(self, success: bool):
        self.download_attempts += 1
        if success:
            self.download_successes += 1
        else:
            self.download_failures += 1

    def record_update_check(self, success: bool):
        self.update_checks += 1
        if success:
            self.update_successes += 1
        else:
            self.update_failures += 1

    def get_stats(self) -> dict:
        uptime = time.time() - self.start_time
        return {
            "uptime_seconds": uptime,
            "download_attempts": self.download_attempts,
            "download_success_rate": (
                self.download_successes / max(1, self.download_attempts)
            ),
            "update_checks": self.update_checks,
            "update_success_rate": (
                self.update_successes / max(1, self.update_checks)
            )
        }

# Global metrics instance
metrics = MetricsCollector()

# Constants
GITHUB_REPO = "Abel-Ajish/YT-Downloader"
VERSION = "v2.0.0"

class MegaDownloader(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Load Settings
        self.settings_mgr = SettingsManager()

        # Initialize ThemeManager and load saved theme (must happen before UI build)
        self.theme_mgr = ThemeManager(self.settings_mgr)
        auto_load_saved_theme(self.settings_mgr)

        # Window Setup
        self.title("Youtube Audio/Video Downloader")

        # Calculate Half Screen Size
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        half_width = screen_width // 2

        # Load Settings or Default to Half Screen
        geometry = self.settings_mgr.get("window_geometry", f"{half_width}x{screen_height}+0+0")
        self.geometry(geometry)
        self.minsize(700, 750)
        self.resizable(True, True)

        # Force Fullscreen on first launch if not already set
        if not self.settings_mgr.get("has_launched_before", False):
            self.after(100, lambda: self.state('zoomed'))
            self.settings_mgr.save_settings({"has_launched_before": True})

        # Apply appearance mode (light/dark)
        self.appearance_mode = self.settings_mgr.get("appearance_mode")
        ctk.set_appearance_mode(self.appearance_mode)

        # Variables
        self.save_dir = self.settings_mgr.get("save_dir")
        self.start_time = 0
        self.current_metadata_url = ""
        self.thumbnail_image = None
        self._pending_ui_events = set()
        self._ui_closed = False
        self._cancel_event = threading.Event()
        self._last_clipboard_url = ""
        self._current_step = 1
        self._download_in_progress = False
        self._adv_expanded = False

        # --- UI LAYOUT ---
        self._build_ui()
        
        # --- BINDINGS ---
        self.bind("<Control-s>", lambda e: not getattr(self, '_download_in_progress', False) and self.trigger_download())
        self.bind("<Control-o>", lambda e: self.choose_folder())
        self.bind("<Escape>", lambda e: not getattr(self, '_download_in_progress', False) and self._set_step(1))
        
        # --- INITIAL CHECKS ---
        self.after(100, self._initial_checks)
        self.after(2500, self._poll_clipboard)
        self.after(50, self.url_entry.focus_set)

    def _initial_checks(self):
        """Check dependencies off the UI thread, then prompt on it."""
        threading.Thread(target=self._check_dependencies_bg, daemon=True).start()

    def _check_dependencies_bg(self):
        try:
            report = collect_report()
        except Exception:
            logger.exception("Dependency check failed")
            return
        if self._ui_closed:
            return
        try:
            self.after(0, lambda: self._handle_dependency_report(report))
        except Exception:
            pass  # window destroyed during shutdown

    def _handle_dependency_report(self, report):
        """Main-thread half of the startup dependency check."""
        if self._ui_closed or report.all_ok:
            return
        python_status = report.get("python")
        if python_status is not None and not python_status.installed:
            self.status_label.configure(text="Python version too old - see dialog.", text_color="#c92a2a")
            messagebox.showerror("Python Too Old",
                                 f"{python_status.error}\n\nPlease install a newer Python and relaunch.",
                                 parent=self)
            self.download_btn.configure(state="disabled")
            return

        if report.critical_missing:
            names = ", ".join(s.name for s in report.critical_missing)
            if messagebox.askyesno("Missing Dependencies",
                                   f"The following required components are missing: {names}.\n\n"
                                   "Would you like to attempt an automated installation?",
                                   parent=self):
                self.status_label.configure(text="Installing missing dependencies...", text_color="#e8590c")
                threading.Thread(target=self._install_dependencies_bg,
                                 args=(report,), daemon=True).start()
            else:
                self.status_label.configure(text=f"Required components missing: {names}", text_color="#c92a2a")
                messagebox.showerror("Missing Dependencies",
                                     f"YT-Downloader cannot run without: {names}\n\n"
                                     "Install them (e.g. `pip install -r requirements.txt`) and relaunch.",
                                     parent=self)
                self.download_btn.configure(state="disabled")
            return

        # Only optional deps (ffmpeg/ffprobe) missing: Safe Mode can proceed.
        names = ", ".join(s.name for s in report.optional_missing)
        if messagebox.askyesno("Missing Dependency",
                               f"{names} is missing, which is required for high-quality video "
                               "merging and audio conversion.\n\n"
                               "Would you like to attempt an automated installation?",
                               parent=self):
            self.status_label.configure(text="Installing FFmpeg...", text_color="#e8590c")
            threading.Thread(target=self._install_dependencies_bg,
                             args=(report,), daemon=True).start()
        else:
            try:
                self.compat_switch.select()  # Safe Mode: avoid ffmpeg postprocessors
            except Exception:
                pass
            self.status_label.configure(
                text="FFmpeg not found - running in Safe Mode (limited formats).",
                text_color="#e8590c")
            logger.warning("FFmpeg missing; user declined install, Safe Mode enabled.")

    def _install_dependencies_bg(self, report):
        global yt_dlp
        try:
            results = install_missing(report, log=lambda m: logger.info(m))
        except Exception:
            logger.exception("Dependency installation failed unexpectedly")
            results = {}
        if yt_dlp is None:
            module = load_yt_dlp()
            if module is not None:
                yt_dlp = module
        if self._ui_closed:
            return
        try:
            self.after(0, lambda: self._dependency_install_done(results))
        except Exception:
            pass

    def _dependency_install_done(self, results):
        if self._ui_closed:
            return
        failed = [name for name, result in results.items() if not result.success]
        if failed:
            logger.warning("Dependency installation incomplete: %s", ", ".join(failed))
            if any(name in ("ffmpeg", "ffprobe") for name in failed):
                # Same Safe Mode fallback as declining the FFmpeg install,
                # regardless of the yt-dlp branch below.
                try:
                    self.compat_switch.select()
                except Exception:
                    pass
            if yt_dlp is None:
                self.status_label.configure(text="yt-dlp is still missing - downloads disabled.", text_color="#c92a2a")
                self.download_btn.configure(state="disabled")
                messagebox.showerror("Installation Failed",
                                     "Could not install yt-dlp. Downloads are disabled.\n\n"
                                     "Try: pip install -r requirements.txt",
                                     parent=self)
            else:
                if any(name in ("ffmpeg", "ffprobe") for name in failed):
                    self.status_label.configure(text="FFmpeg install failed - Safe Mode enabled. See logs.", text_color="#e8590c")
                else:
                    self.status_label.configure(text="Some dependencies failed to install - see logs.", text_color="#e8590c")
            return
        self.status_label.configure(text="Dependencies installed successfully.", text_color="#2b8a3e")
        if yt_dlp is not None:
            self.download_btn.configure(state="normal")

    def check_disk_space(self, path, required_bytes):
        """Check if sufficient disk space is available at the given path.

        Args:
            path: Path to check disk space for
            required_bytes: Minimum required bytes of free space

        Returns:
            bool: True if sufficient space is available, False otherwise
        """
        try:
            import shutil
            stat = shutil.disk_usage(path)
            return stat.free >= required_bytes
        except OSError as e:
            logger.warning(f"Could not check disk space: {e}")
            # Fail open - if we can't check, allow the operation to proceed
            return True

    def _build_ui(self):
        # --- Main Container (Non-Scrollable for Full Screen Density) ---
        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.pack(fill="both", expand=True, padx=5, pady=5)

        # Header & Theme Toggle
        self.header_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.header_frame.pack(pady=(10, 2), fill="x", padx=40)

        self.title_lbl = ctk.CTkLabel(self.header_frame, text="Youtube Audio/Video Downloader", font=("Arial", 21, "bold"))
        self.title_lbl.pack(side="left")

        # Theme controls: light/dark switch + palette picker
        self.theme_switch = ctk.CTkSwitch(self.header_frame, text="Dark Mode", command=self.toggle_theme)
        if self.appearance_mode == "Dark":
            self.theme_switch.select()
        else:
            self.theme_switch.deselect()
        self.theme_switch.pack(side="right", padx=(10, 0))

        self.palette_btn = ctk.CTkButton(self.header_frame, text="🎨", width=32, height=28,
                                         command=self.open_theme_picker, font=("Arial", 14))
        self.palette_btn.pack(side="right", padx=(0, 0))

        # --- Top Info Bar ---
        self.top_info_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.top_info_frame.pack(pady=(0, 5), fill="x", padx=40)
        
        self.version_lbl = ctk.CTkLabel(self.top_info_frame, text=VERSION, font=("Arial", 10), text_color="gray")
        self.version_lbl.pack(side="left")
        
        self.update_btn = ctk.CTkButton(self.top_info_frame, text="Check for Updates", width=120, height=24, font=("Arial", 10, "bold"), command=self.check_updates)
        self.update_btn.pack(side="right")

        self.step_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.step_frame.pack(pady=(2, 6))
        self._step_pills = []
        for _txt in ("1    Paste a link", "2    Choose options", "3    Download"):
            _pill = ctk.CTkLabel(self.step_frame, text=_txt, font=("Arial", 11, "bold"),
                                 corner_radius=12, fg_color=("gray85", "gray25"),
                                 text_color=("gray45", "gray65"), padx=14, pady=5)
            _pill.pack(side="left", padx=4)
            self._step_pills.append(_pill)

        # 1. URL Input Section
        self.url_label = ctk.CTkLabel(self.main_container, text="YouTube URL Link:", font=("Arial", 11, "bold"))
        self.url_label.pack(anchor="w", padx=40, pady=(5, 0))
        
        self.url_entry = ctk.CTkEntry(self.main_container, placeholder_text="https://www.youtube.com/watch?v=...", height=40, font=("Arial", 13), corner_radius=8)
        self.url_entry.pack(pady=2, padx=40, fill="x")
        self.url_entry.bind("<KeyRelease>", self.on_url_change)
        self.url_entry.bind("<<Paste>>", lambda e: self.after(10, self.on_url_change))
        self.url_entry.bind("<Return>", lambda e: self._go_to_step2())

        # 1.5 Metadata Preview Section
        self.preview_frame = ctk.CTkFrame(self.main_container, fg_color="transparent", height=60)
        self.preview_frame.pack(pady=2, padx=40, fill="x")
        self.preview_frame.pack_forget() 

        self.thumb_label = ctk.CTkLabel(self.preview_frame, text="", width=100, height=56)
        self.thumb_label.pack(side="left", padx=(0, 10))

        self.info_frame = ctk.CTkFrame(self.preview_frame, fg_color="transparent")
        self.info_frame.pack(side="left", fill="both", expand=True)

        self.video_title_lbl = ctk.CTkLabel(self.info_frame, text="Video Title", font=("Arial", 11, "bold"), anchor="w", wraplength=500)
        self.video_title_lbl.pack(fill="x")

        self.video_duration_lbl = ctk.CTkLabel(self.info_frame, text="Duration: 00:00", font=("Arial", 10), text_color="gray", anchor="w")
        self.video_duration_lbl.pack(fill="x")

        # 2. Storage Directory Configuration
        self.loc_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.loc_frame.pack(pady=5, fill="x", padx=40)
        
        display_path = self.save_dir
        if len(display_path) > 50:
            display_path = f"...{display_path[-50:]}"
            
        self.loc_label = ctk.CTkLabel(self.loc_frame, text=f"Save Folder: {display_path}", text_color="gray", font=("Arial", 10))
        self.loc_label.pack(side="left", fill="x", expand=True, anchor="w")
        
        self.open_folder_btn = ctk.CTkButton(self.loc_frame, text="📂 Folder", width=90, height=28, fg_color="#495057", hover_color="#343a40", command=self.quick_open_folder)
        self.open_folder_btn.pack(side="right", padx=(0, 10))
        
        self.loc_btn = ctk.CTkButton(self.loc_frame, text="Change", width=90, height=28, command=self.choose_folder)
        self.loc_btn.pack(side="right")

        self.nav_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.nav_frame.pack(pady=(4, 2), padx=40, fill="x")

        self.continue_btn = ctk.CTkButton(self.nav_frame, text="Continue to options \u2192", height=44, font=("Arial", 13, "bold"), corner_radius=8, command=self._go_to_step2)
        self.continue_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.back_btn = ctk.CTkButton(self.nav_frame, text="\u2190 Back to link", height=44, width=160, corner_radius=8, fg_color=("gray85", "gray25"), text_color=("black", "white"), command=lambda: self._set_step(1))
        # Hidden until step 2 (managed by _set_step)

        # 3. Features & Settings Dashboard
        self.settings_frame = ctk.CTkFrame(self.main_container, fg_color=("gray90", "gray18"), corner_radius=12, border_width=1, border_color=("gray76", "gray30"))
        self.settings_frame.pack(pady=5, padx=40, fill="x")

        self.left_frame = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        self.left_frame.pack(side="left", fill="both", expand=True, padx=10, pady=10)

        self.type_label = ctk.CTkLabel(self.left_frame, text="Output Type:", font=("Arial", 11, "bold"))
        self.type_label.pack(anchor="w")
        self.type_menu = ctk.CTkOptionMenu(self.left_frame, values=["Video (.MP4/.MKV)", "Audio Only (.MP3/.M4A)", "Thumbnail Only (.JPG)"], command=self.toggle_type, height=26)
        self.type_menu.set(self.settings_mgr.get("last_type"))
        self.type_menu.pack(fill="x", pady=(0, 10))

        self.quality_label = ctk.CTkLabel(self.left_frame, text="Quality:", font=("Arial", 11, "bold"))
        self.quality_label.pack(anchor="w")
        self.quality_menu = ctk.CTkOptionMenu(self.left_frame, values=["Best Available", "1080p (FHD)", "720p (HD)", "480p", "360p"], height=26)
        self.quality_menu.set(self.settings_mgr.get("last_quality"))
        self.quality_menu.pack(fill="x")

        self.right_frame = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        self.right_frame.pack(side="right", fill="both", expand=True, padx=10, pady=10)

        self.post_action_label = ctk.CTkLabel(self.right_frame, text="After Download:", font=("Arial", 10, "bold"))
        self.post_action_label.pack(anchor="w")
        self.post_action_menu = ctk.CTkOptionMenu(self.right_frame, values=["Do Nothing", "Open File", "Open Folder", "Shutdown PC"], height=26)
        self.post_action_menu.set(self.settings_mgr.get("post_action", "Do Nothing"))
        self.post_action_menu.pack(fill="x")

        # 3.5 Advanced Settings Section (Collapsible)
        self.adv_header = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.adv_header.pack(pady=5, padx=40, fill="x")
        
        self.adv_toggle_btn = ctk.CTkButton(self.adv_header, text="▶ Show Advanced Settings", width=200, height=24, font=("Arial", 10, "bold"), fg_color=("gray85", "gray25"), text_color=("black", "white"), hover_color=("gray75", "gray35"), border_width=1, command=self.toggle_advanced)
        self.adv_toggle_btn.pack(anchor="center")

        self.adv_frame = ctk.CTkFrame(self.main_container, fg_color=("gray90", "gray18"), corner_radius=12, border_width=1, border_color=("gray76", "gray30"))
        # self.adv_frame is NOT packed by default
        
        self.adv_content = ctk.CTkFrame(self.adv_frame, fg_color="transparent")
        self.adv_content.pack(fill="x", padx=10, pady=10)

        self.adv_left = ctk.CTkFrame(self.adv_content, fg_color="transparent")
        self.adv_left.pack(side="left", fill="both", expand=True)

        self.codec_label = ctk.CTkLabel(self.adv_left, text="Codec:", font=("Arial", 9, "bold"))
        self.codec_label.pack(anchor="w")
        self.codec_menu = ctk.CTkOptionMenu(self.adv_left, values=["H.264 (Most Compatible)", "H.265 (High Efficiency)", "VP9 (Best for YouTube)"], height=24, font=("Arial", 10))
        self.codec_menu.set(self.settings_mgr.get("preferred_codec", "H.264 (Most Compatible)"))
        self.codec_menu.pack(fill="x")

        # Update channel selector (stable | beta)
        self.update_channel_label = ctk.CTkLabel(self.adv_left, text="Update Channel:", font=("Arial", 9, "bold"))
        self.update_channel_label.pack(anchor="w", pady=(8, 0))
        self.update_channel_menu = ctk.CTkOptionMenu(self.adv_left, values=["stable", "beta"], height=22, command=lambda v: self.settings_mgr.save_settings({"update_channel": v}))
        self.update_channel_menu.set(self.settings_mgr.get("update_channel", "stable"))
        self.update_channel_menu.pack(fill="x", pady=(0, 6))

        self.adv_right = ctk.CTkFrame(self.adv_content, fg_color="transparent")
        self.adv_right.pack(side="right", fill="both", expand=True, padx=(10, 0))

        self.playlist_switch = ctk.CTkSwitch(self.adv_right, text="Playlist", font=("Arial", 9))
        if self.settings_mgr.get("playlist_enabled"): self.playlist_switch.select()
        self.playlist_switch.pack(anchor="w")

        self.sub_switch = ctk.CTkSwitch(self.adv_right, text="Subtitles", font=("Arial", 9))
        if self.settings_mgr.get("subtitles_enabled"): self.sub_switch.select()
        self.sub_switch.pack(anchor="w")

        self.compat_switch = ctk.CTkSwitch(self.adv_right, text="Safe Mode", font=("Arial", 9))
        if self.settings_mgr.get("no_ffmpeg_enabled"): self.compat_switch.select()
        self.compat_switch.pack(anchor="w")

        # Telemetry opt-in (disabled by default per user policy)
        self.telemetry_switch = ctk.CTkSwitch(self.adv_right, text="Telemetry Opt-in", font=("Arial", 9))
        if self.settings_mgr.get("telemetry_opt_in"):
            self.telemetry_switch.select()
        else:
            self.telemetry_switch.deselect()
        self.telemetry_switch.pack(anchor="w", pady=(6, 0))

        self.clipboard_switch = ctk.CTkSwitch(self.adv_right, text="Auto-detect copied link", font=("Arial", 9))
        if self.settings_mgr.get("auto_clipboard_detect", True):
            self.clipboard_switch.select()
        else:
            self.clipboard_switch.deselect()
        self.clipboard_switch.pack(anchor="w", pady=(2, 0))

        # 4. Progress Statistics Tracking Panel
        self.stats_frame = ctk.CTkFrame(self.main_container, height=40, fg_color="transparent")
        self.stats_frame.pack(fill="x", padx=40, pady=2)
        
        self.speed_lbl = ctk.CTkLabel(self.stats_frame, text="Speed: --", font=("Arial", 10), text_color="gray")
        self.speed_lbl.pack(side="left", padx=10)
        
        self.eta_lbl = ctk.CTkLabel(self.stats_frame, text="ETA: --", font=("Arial", 10), text_color="gray")
        self.eta_lbl.pack(side="right", padx=10)

        # 5. Core Execution Action Controls
        # Use theme-aware colors for the primary download button
        btn_fg = ctk.ThemeManager.theme.get("CTkButton", {}).get("fg_color", ["#2b8a3e"])[0]
        btn_hover = ctk.ThemeManager.theme.get("CTkButton", {}).get("hover_color", ["#237032"])[0]
        self.download_btn = ctk.CTkButton(self.main_container, text="⚡ EXECUTE DOWNLOAD TASK", font=("Arial", 14, "bold"), height=48, corner_radius=10,
                                          fg_color=btn_fg, hover_color=btn_hover, command=self.trigger_download)
        self.download_btn.pack(pady=2, padx=40, fill="x")

        self.cancel_btn = ctk.CTkButton(self.main_container, text="\u2716 Cancel Download", height=38, font=("Arial", 12, "bold"), corner_radius=8, fg_color="#c92a2a", hover_color="#a61e1e", command=self.cancel_download)
        self.cancel_btn.pack(pady=2, padx=40, fill="x")
        self.cancel_btn.pack_forget()

        self.progress_bar = ctk.CTkProgressBar(self.main_container, height=16, corner_radius=8)
        self.progress_bar.pack(pady=5, padx=40, fill="x")
        self.progress_bar.set(0)

        self.status_label = ctk.CTkLabel(self.main_container, text="System Standby - Ready", text_color="#1c7ed6", font=("Arial", 11, "bold"))
        self.status_label.pack(pady=2)

        # 5.5 Download History Button
        self.history_btn = ctk.CTkButton(self.main_container, text="📜 View Download History", height=28, fg_color=("gray85", "gray25"), text_color=("black", "white"), hover_color=("gray75", "gray35"), border_width=1, command=self.show_history, font=("Arial", 10))
        self.history_btn.pack(pady=(0, 10))

        self._set_step(1)

    def _set_step(self, step):
        """Step wizard: 1 = link, 2 = options, 3 = downloading."""
        if getattr(self, "_download_in_progress", False) and step != 3:
            return
        self._current_step = step
        for _i, _pill in enumerate(self._step_pills, start=1):
            if _i == step:
                _pill.configure(fg_color=("gray20", "gray85"), text_color=("white", "black"))
            elif _i < step:
                _pill.configure(fg_color=("gray70", "gray35"), text_color=("black", "white"))
            else:
                _pill.configure(fg_color=("gray85", "gray25"), text_color=("gray45", "gray65"))
        if self.state() != 'zoomed':
            try:
                _parts = self.geometry().split('+')
                _w = self.winfo_width() or 900
                _x = _parts[1] if len(_parts) > 1 else 100
                _y = _parts[2] if len(_parts) > 2 else 100
                self.geometry(f"{_w}x{560 if step == 1 else 780}+{_x}+{_y}")
            except Exception:
                pass
        if step == 1:
            for w in (self.settings_frame, self.adv_header, self.adv_frame,
                      self.stats_frame, self.download_btn, self.progress_bar,
                      self.cancel_btn):
                w.pack_forget()
            self.back_btn.pack_forget()
            self.continue_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))
        else:
            self.settings_frame.pack(pady=5, padx=40, fill="x", after=self.loc_frame)
            self.adv_header.pack(pady=5, padx=40, fill="x", after=self.settings_frame)
            if self._adv_expanded:
                self.adv_frame.pack(pady=5, padx=40, fill="x", after=self.adv_header)
                _after = self.adv_frame
            else:
                _after = self.adv_header
            self.download_btn.pack(pady=2, padx=40, fill="x", after=_after)
            self.continue_btn.pack_forget()
            self.back_btn.pack(side="right", padx=(6, 0))
        if step == 1:
            self.url_entry.focus_set()
        elif step == 2:
            try:
                self.type_menu.focus_set()
            except Exception:
                pass

    def _go_to_step2(self):
        """Validate the pasted link, then advance to the options step."""
        url = self.url_entry.get().strip()
        if not is_valid_youtube_url(url):
            self.status_label.configure(
                text="Paste a valid YouTube link first (watch / shorts / playlist).",
                text_color="#c92a2a")
            self.url_entry.focus_set()
            return
        self.on_url_change()  # ensure metadata fetch is running
        self._set_step(2)

    def _show_download_widgets(self):
        """Step 3: reveal progress/stats/cancel while downloading."""
        self._set_step(3)
        self.stats_frame.pack(fill="x", padx=40, pady=2, after=self.download_btn)
        self.progress_bar.pack(pady=5, padx=40, fill="x", after=self.stats_frame)
        self.cancel_btn.pack(pady=2, padx=40, fill="x", after=self.progress_bar)


    def cancel_download(self):
        self._cancel_event.set()
        self.status_label.configure(text="Cancelling\u2026", text_color="#e8590c")

    def _cancel_if_requested(self):
        """Update the UI once if cancellation was requested and return True."""
        if self._cancel_event.is_set():
            if not self._ui_closed:
                try:
                    self.after(0, lambda: self.status_label.configure(text="Download cancelled.", text_color="#e8590c"))
                except Exception:
                    pass  # widget destroyed during shutdown; still cancelled
            return True
        return False

    def _finish_download_terminal_state(self):
        """Restore controls and clear the busy flag after no worker remains."""
        self.after(0, lambda: self.speed_lbl.configure(text="Speed: --"))
        self.after(0, lambda: self.eta_lbl.configure(text="Time Left: --"))
        self.after(0, lambda: self.download_btn.configure(state="normal"))
        self.after(0, lambda: self.cancel_btn.pack_forget())
        self._download_in_progress = False
        self.save_current_settings()

    def _dispatch_retry(self, retry_with_fallback, attempt, request):
        """Dispatch a queued retry only if cancellation is not active."""
        if self._cancel_event.is_set():
            self._cancel_if_requested()
            self._finish_download_terminal_state()
            return
        threading.Thread(
            target=self.run_download,
            kwargs={'retry_with_fallback': retry_with_fallback, 'attempt': attempt, 'request': request},
            daemon=True,
        ).start()

    def _poll_clipboard(self):
        """Auto-detect a copied YouTube link and fill the URL field."""
        if self._ui_closed:
            return
        self.after(2500, self._poll_clipboard)
        if getattr(self, "_download_in_progress", False) or self._current_step != 1:
            return
        try:
            if self.clipboard_switch.get() != 1:
                return
            text = self.clipboard_get()
        except Exception:
            return
        url = extract_youtube_url(text)
        if not url or url == self._last_clipboard_url:
            return
        self._last_clipboard_url = url
        if url == self.url_entry.get().strip():
            return
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, url)
        self.on_url_change()
        self.status_label.configure(
            text="Link detected from clipboard \u2014 review, then Continue",
            text_color="#1c7ed6")

    def on_url_change(self, event=None):
        url = self.url_entry.get().strip()
        if url == self.current_metadata_url:
            return

        if not is_valid_youtube_url(url):
            self._hide_preview()
            return

        # Show a "Loading" state immediately if it looks like a full link
        if len(url) > 15:
            self.video_title_lbl.configure(text="Fetching video details...")
            self.video_duration_lbl.configure(text="Please wait...")
            self.thumb_label.configure(image=None, text="⌛")
            self._show_preview()

        self.current_metadata_url = url
        # Debounce to avoid too many requests while typing - reduced to 300ms for "immediate" feel
        if hasattr(self, '_metadata_job'):
            self.after_cancel(self._metadata_job)
        self._metadata_job = self.after(300, lambda: threading.Thread(target=self.fetch_metadata, args=(url,), daemon=True).start())

    def _show_preview(self):
        """Show the preview frame - called from main thread only."""
        self.preview_frame.pack(pady=5, padx=40, fill="x", after=self.url_entry)

    def _hide_preview(self):
        """Hide the preview frame - called from main thread only."""
        self.preview_frame.pack_forget()

    def fetch_metadata(self, url):
        if yt_dlp is None:
            logger.warning("Metadata fetch skipped: yt_dlp is not installed.")
            return
        try:
            ydl_opts = {
                'quiet': True,
                'no_warnings': True,
                'extract_flat': True,
                'skip_download': True,
                **yt_dlp_js_opts(),
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                
                title = info.get('title', 'Unknown Title')
                duration_sec = info.get('duration', 0)
                thumbnail_url = info.get('thumbnail')
                
                # Format duration
                minutes, seconds = divmod(duration_sec, 60)
                hours, minutes = divmod(minutes, 60)
                if hours > 0:
                    duration_str = f"Duration: {hours:02d}:{minutes:02d}:{seconds:02d}"
                else:
                    duration_str = f"Duration: {minutes:02d}:{seconds:02d}"
                
                # Load thumbnail as PIL Image (Thread-safe)
                pil_image = None
                if thumbnail_url:
                    try:
                        response = requests.get(thumbnail_url, timeout=5)
                        response.raise_for_status()
                        pil_image = Image.open(BytesIO(response.content))
                        # Pre-resize to maintain aspect ratio
                        pil_image.thumbnail((120, 68))
                    except requests.exceptions.RequestException as re:
                        logger.error(f"Thumbnail network error: {re}")
                    except Exception as ie:
                        logger.error(f"Thumbnail processing error: {ie}")

                # Update UI in main thread - Pass the PIL image, not CTkImage
                self.after(0, lambda: self.update_preview(title, duration_str, pil_image))
                
        except yt_dlp.utils.DownloadError as de:
            logger.error(f"Metadata extraction error: {de}")
            try:
                self.after(0, lambda: self.preview_frame.pack_forget())
            except Exception:
                pass  # window may already be destroyed during shutdown
        except Exception as e:
            logger.error(f"General metadata error: {e}")
            try:
                self.after(0, lambda: self.preview_frame.pack_forget())
            except Exception:
                pass  # window may already be destroyed during shutdown

    def update_preview(self, title, duration, pil_image):
        self.video_title_lbl.configure(text=title)
        self.video_duration_lbl.configure(text=duration)
        
        if pil_image:
            # Create CTkImage in the main thread to avoid TclError
            ctk_image = ctk.CTkImage(light_image=pil_image, dark_image=pil_image, size=(120, 68))
            self.thumb_label.configure(image=ctk_image, text="")
            # Keep a reference to prevent garbage collection
            self.thumbnail_image = ctk_image
        else:
            self.thumb_label.configure(image=None, text="No Preview")
        
        # Insert preview after URL section
        self.preview_frame.pack(pady=5, padx=40, fill="x", after=self.url_entry)

    def show_history(self):
        history_window = ctk.CTkToplevel(self)
        history_window.title("Download History")
        history_window.geometry("500x450")
        history_window.attributes("-topmost", True)

        history = self.settings_mgr.get("download_history", [])
        
        label = ctk.CTkLabel(history_window, text="Recent Downloads", font=("Arial", 16, "bold"))
        label.pack(pady=10)

        # Explicit colors: the theme's CTkScrollbar fg_color is "transparent",
        # which Tk's canvas rejects ('unknown color name "transparent"') when
        # CTkScrollableFrame builds its internal scrollbar.
        scroll_frame = ctk.CTkScrollableFrame(
            history_window, width=450, height=300,
            fg_color=("gray95", "gray17"),
            scrollbar_fg_color=("gray95", "gray17"),
            scrollbar_button_color=("gray60", "gray41"),
            scrollbar_button_hover_color=("gray45", "gray53"))
        scroll_frame.pack(padx=20, pady=10, fill="both", expand=True)

        if not history:
            ctk.CTkLabel(scroll_frame, text="No history yet.").pack(pady=20)
        else:
            for item in reversed(history):
                item_frame = ctk.CTkFrame(scroll_frame)
                item_frame.pack(fill="x", pady=5, padx=5)
                
                title = item.get("title", "Unknown")
                date = item.get("date", "")
                
                ctk.CTkLabel(item_frame, text=title, font=("Arial", 11, "bold"), anchor="w").pack(side="left", padx=10, fill="x", expand=True)
                ctk.CTkLabel(item_frame, text=date, font=("Arial", 10), text_color="gray").pack(side="right", padx=10)

        def clear_and_refresh():
            if messagebox.askyesno("Clear History", "Are you sure you want to delete all download history?", parent=history_window):
                self.settings_mgr.save_settings({"download_history": []})
                history_window.destroy()
                self.show_history()

        clear_btn = ctk.CTkButton(history_window, text="🗑️ Clear Download History", fg_color="#c92a2a", hover_color="#a52828", 
                                 height=32, font=("Arial", 12, "bold"), command=clear_and_refresh)
        clear_btn.pack(pady=15)

    def clear_history_direct(self):
        if messagebox.askyesno("Clear History", "Are you sure you want to delete all download history?"):
            self.settings_mgr.save_settings({"download_history": []})
            messagebox.showinfo("Success", "Download history has been cleared.")

    def save_to_history(self, title, url=None):
        history = self.settings_mgr.get("download_history", [])
        history.append({
            "title": title,
            "date": time.strftime("%Y-%m-%d %H:%M"),
            "url": url if url else self.url_entry.get()
        })
        # Keep only last 50 items
        if len(history) > 50:
            history = history[-50:]
        self.settings_mgr.save_settings({"download_history": history})

    def toggle_advanced(self):
        if self.adv_frame.winfo_viewable():
            self._adv_expanded = False
            self.adv_frame.pack_forget()
            self.adv_toggle_btn.configure(text="▶ Show Advanced Settings")
        else:
            # Insert after the header button
            self._adv_expanded = True
            self.adv_frame.pack(pady=5, padx=40, fill="x", after=self.adv_header)
            self.adv_toggle_btn.configure(text="▼ Hide Advanced Settings")

    def toggle_theme(self):
        if self.theme_switch.get() == 1:
            self.appearance_mode = "Dark"
        else:
            self.appearance_mode = "Light"
        ctk.set_appearance_mode(self.appearance_mode)
        # Re-apply theme for new light/dark mode
        current_theme = self.settings_mgr.get("theme_id", "indigo")
        self.theme_mgr.apply_theme(current_theme)
        self.save_current_settings()

    def open_theme_picker(self):
        """Open a small modal to pick from preset themes."""
        picker = ctk.CTkToplevel(self)
        picker.title("Choose Theme")
        picker.geometry("320x320")
        picker.resizable(False, False)
        picker.attributes("-topmost", True)
        picker.grab_set()

        ctk.CTkLabel(picker, text="Preset Themes", font=("Arial", 16, "bold")).pack(pady=(15, 10))

        current_theme = self.settings_mgr.get("theme_id", "indigo")

        def pick_theme(theme_id):
            if self.theme_mgr.apply_theme(theme_id):
                self.settings_mgr.save_settings({"theme_id": theme_id})
                # Update UI to reflect new theme
                self.after(50, picker.destroy)
            else:
                messagebox.showerror("Error", f"Failed to apply theme: {theme_id}", parent=picker)

        for tid in self.theme_mgr.available_themes():
            btn = ctk.CTkButton(picker, text=tid.capitalize(), width=200, height=32,
                                command=lambda t=tid: pick_theme(t),
                                fg_color=("gray85", "gray25") if tid != current_theme else None,
                                text_color=("black", "white"))
            btn.pack(pady=4)

        ctk.CTkButton(picker, text="Close", width=200, height=28,
                      command=picker.destroy, fg_color=("gray70", "gray30")).pack(pady=(15, 15))

    def choose_folder(self):
        folder = filedialog.askdirectory(initialdir=self.save_dir)
        if folder:
            self.save_dir = folder
            display_path = f"...{folder[-45:]}" if len(folder) > 45 else folder
            self.loc_label.configure(text=f"Save Folder: {display_path}")
            self.save_current_settings()

    def quick_open_folder(self):
        self.open_media(self.save_dir, is_folder=True)

    def toggle_type(self, choice):
        if "Audio Only" in choice:
            self.quality_menu.configure(values=["Best Audio Quality", "320kbps (HQ MP3)", "192kbps (MQ MP3)", "128kbps (M4A)"])
            self.quality_menu.set("Best Audio Quality")
            self.sub_switch.configure(state="disabled")
        elif "Thumbnail Only" in choice:
            self.quality_menu.configure(values=["Maximum Resolution Image"])
            self.quality_menu.set("Maximum Resolution Image")
            self.sub_switch.configure(state="disabled")
        else:
            self.quality_menu.configure(values=["Best Available", "1080p (FHD)", "720p (HD)", "480p", "360p"])
            self.quality_menu.set("Best Available")
            self.sub_switch.configure(state="normal")
        self.save_current_settings()

    def yt_dlp_hook(self, d):
        if self._cancel_event.is_set():
            raise DownloadCancelledError("Download cancelled by user")
        if d['status'] == 'downloading':
            try:
                total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
                downloaded = d.get('downloaded_bytes', 0)

                speed = d.get('_speed_str', 'Uncalculating')
                eta = d.get('_eta_str', '--:--')
                percent_str = d.get('_percent_str', '0.0%')

                def _update_progress():
                    try:
                        if total > 0:
                            percent = downloaded / total
                            self.progress_bar.set(percent)
                        self.speed_lbl.configure(text=f"Speed: {speed.strip()}")
                        self.eta_lbl.configure(text=f"Time Left: {eta.strip()}")
                        self.status_label.configure(text=f"Downloading Components... {percent_str.strip()}", text_color="#1c7ed6")
                    except Exception:
                        logger.debug("UI update failed in progress hook")

                self.after(0, _update_progress)
            except Exception as e:
                logger.debug(f"Hook error: {e}")
        elif d['status'] == 'finished':
            def _update_finished():
                try:
                    self.progress_bar.set(1.0)
                    self.status_label.configure(text="Assembling streams & applying modifications...", text_color="orange")
                except Exception:
                    logger.debug("UI update failed on finished hook")

            self.after(0, _update_finished)

    def _capture_download_request(self):
        """Snapshot per-request UI values (main thread) once, so retries
        replay the original request instead of rereading mutable widgets."""
        return {
            "url": normalize_youtube_url(self.url_entry.get().strip()),
            "media_type": self.type_menu.get(),
            "quality": self.quality_menu.get(),
            "codec": self.codec_menu.get(),
            "get_playlist": self.playlist_switch.get(),
            "get_subs": self.sub_switch.get(),
            "no_ffmpeg": self.compat_switch.get(),
            "save_dir": self.save_dir,
            "post_action": self.post_action_menu.get(),
        }

    def trigger_download(self):
        if self._current_step == 1:
            self._go_to_step2()
            return
        # --- Active-job guard: reject new start before clearing previous job ---
        if self._download_in_progress:
            self.status_label.configure(
                text="A download is already in progress. Wait for it to complete or cancel it first.",
                text_color="#c92a2a")
            return
        # --- Preflight checks (URL validity + disk space) before showing UI ---
        url = self.url_entry.get().strip()
        if not url:
            self.after(0, lambda: self.status_label.configure(text="URL Entry box is empty!", text_color="#c92a2a"))
            return
        if not is_valid_youtube_url(url):
            self.after(0, lambda: self.status_label.configure(text="Paste a valid YouTube link first (watch / shorts / playlist).", text_color="#c92a2a"))
            self.url_entry.focus_set()
            return
        if not self.check_disk_space(self.save_dir, 500*1024*1024):  # 500MB minimum
            self.after(0, lambda: self.status_label.configure(text="Not enough disk space. Free at least 500 MB.", text_color="#c92a2a"))
            return
        # --- All preflight passed: clear event, show widgets, dispatch worker ---
        self._download_in_progress = True
        self._cancel_event.clear()
        self._show_download_widgets()
        # Capture on main thread, then dispatch to a runtime thread.
        request = self._capture_download_request()
        threading.Thread(target=self.run_download, kwargs={'request': request}, daemon=True).start()

    def run_download(self, retry_with_fallback=False, attempt=1, request=None):
        if request is None:
            request = self._capture_download_request()
        if self._cancel_event.is_set():
            self._cancel_if_requested()
            self._finish_download_terminal_state()
            return
        url = normalize_youtube_url(request["url"])
        save_dir = request["save_dir"]
        retry_scheduled = False
        if yt_dlp is None:
            self.after(0, lambda: self.status_label.configure(
                text="yt-dlp is not installed. Install dependencies and restart.", text_color="#c92a2a"))
            self._finish_download_terminal_state()
            return
        if not url:
            self.after(0, lambda: self.status_label.configure(text="Operation Cancelled: URL Entry box is empty!", text_color="#c92a2a"))
            self._finish_download_terminal_state()
            return

        # Check disk space before starting download
        if not self.check_disk_space(save_dir, 500*1024*1024):  # 500MB minimum
            self.after(0, lambda: self.status_label.configure(text="Insufficient disk space. Please free up space and try again.", text_color="#c92a2a"))
            self.after(0, lambda: messagebox.showwarning("Insufficient Disk Space",
                "Please ensure you have at least 500MB of free space available for downloads."))
            self._finish_download_terminal_state()
            return

        self.after(0, lambda: self.download_btn.configure(state="disabled"))
        
        retry_limit = self.settings_mgr.get('download_retry_count', 2)
        if retry_with_fallback:
            # Use main-thread-safe update
            self.after(0, lambda: self.status_label.configure(text="Primary method failed. Attempting Safe Fallback...", text_color="orange"))
            logger.warning(f"Retrying download with fallback for URL: {url} (attempt {attempt})")
        else:
            self.after(0, lambda: self.status_label.configure(text="Connecting to streaming servers...", text_color="orange"))
            self.after(0, lambda: self.progress_bar.set(0.0))
            self.start_time = time.time()

        media_type = request["media_type"]
        quality = request["quality"]
        no_ffmpeg = request["no_ffmpeg"] or retry_with_fallback # Auto-enable fallback
        get_playlist = request["get_playlist"]
        get_subs = request["get_subs"] and not retry_with_fallback # Disable subs on fallback to reduce complexity

        ydl_opts = {
            'outtmpl': os.path.join(save_dir, '%(title)s.%(ext)s'),
            'progress_hooks': [self.yt_dlp_hook],
            'noplaylist': not get_playlist,
            'logger': logger,
            'ignoreerrors': True, # Don't crash on individual playlist item errors
            **yt_dlp_js_opts(),
        }

        # Subtitle Embedder Processing Engine
        if get_subs and "Video" in media_type:
            ydl_opts.update({
                'writesubtitles': True,
                'subtitleslangs': ['en'],
                'postprocessors': [{
                    'key': 'FFmpegEmbedSubtitle',
                    'already_have_subtitle': False,
                }]
            })

        # Thumbnail Extraction Configuration
        if "Thumbnail" in media_type:
            ydl_opts.update({
                'skip_download': True,
                'writethumbnail': True,
                'outtmpl': os.path.join(save_dir, '%(title)s.%(ext)s'),
            })
            if not no_ffmpeg:
                ydl_opts['postprocessors'] = [{
                    'key': 'FFmpegThumbnailsConvertor',
                    'format': 'jpg',
                    'when': 'before_dl'
                }]
        
        # Audio/Video Standard & Compatibility Configuration Matrix
        elif no_ffmpeg:
            # SAFE FALLBACK MODE: Focus on compatibility over quality
            if "Audio" in media_type:
                # Force M4A for widest compatibility without FFmpeg
                ydl_opts['format'] = 'bestaudio[ext=m4a]/bestaudio/best'
            else:
                # Force standard MP4 compatibility
                ydl_opts['format'] = 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best'
        else:
            if "Audio" in media_type:
                codec = 'mp3' if 'MP3' in quality else 'm4a'
                bitrate = '320' if '320' in quality else ('192' if '192' in quality else '0')
                ydl_opts.update({
                    'format': 'bestaudio/best',
                    'postprocessors': [{
                        'key': 'FFmpegExtractAudio',
                        'preferredcodec': codec,
                        'preferredquality': bitrate,
                    }],
                })
            else:
                codec_choice = request["codec"]
                if "H.264" in codec_choice:
                    vcodec = "h264"
                elif "H.265" in codec_choice:
                    vcodec = "h265"
                else:
                    vcodec = "vp9"

                if "1080p" in quality: res_str = f"bestvideo[height<=1080][vcodec^={vcodec}][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
                elif "720p" in quality: res_str = f"bestvideo[height<=720][vcodec^={vcodec}][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
                elif "480p" in quality: res_str = f"bestvideo[height<=480][vcodec^={vcodec}][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
                elif "360p" in quality: res_str = f"bestvideo[height<=360][vcodec^={vcodec}][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
                else: res_str = f"bestvideo[vcodec^={vcodec}][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
                ydl_opts['format'] = res_str

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                # Add validation for URL format before attempting download
                if not url.startswith(('http://', 'https://', 'www.')):
                    raise ValueError("Invalid URL format. Please provide a valid YouTube link.")

                info = ydl.extract_info(url, download=True)

                if self._cancel_if_requested():
                    return

                if info is None:
                    raise yt_dlp.utils.DownloadError("Failed to extract video information.")

                if 'entries' in info:
                    if self._cancel_if_requested():
                        return
                    self.after(0, lambda: self.status_label.configure(text="Playlist Download Successful!", text_color="#2b8a3e"))
                    self.save_to_history(info.get('title', f"Playlist: {url[:20]}..."), url=url)
                    self.perform_post_action(save_dir, action=request["post_action"])
                else:
                    original_title = info.get('title', 'Unknown')

                    # Prefer the actual output filename used by yt-dlp (available after download=True)
                    file_path = info.get('_filename') or ydl.prepare_filename(info)
                    # Sanitize title for history/UI only
                    safe_title = sanitize_filename(original_title)
                    info['title'] = safe_title
                    
                    if "Thumbnail" in media_type:
                        # Find the actual thumbnail file as it could be .webp, .jpg, .png
                        base_name = os.path.splitext(file_path)[0]
                        possible_extensions = ['.jpg', '.webp', '.png', '.jpeg']
                        found = False
                        for ext in possible_extensions:
                            if os.path.exists(base_name + ext):
                                file_path = base_name + ext
                                found = True
                                break
                        if not found:
                            # Try fuzzy search in the directory - only recent files (last 5 seconds) to avoid collision
                            # NOTE: do not `import time` here - a local import makes
                            # `time` local to run_download and breaks time.time() above.
                            now = time.time()
                            possible_files = []
                            for f in os.listdir(save_dir):
                                if f.startswith(os.path.basename(base_name)):
                                    try:
                                        fp = os.path.join(save_dir, f)
                                        if os.path.getmtime(fp) > now - 5:  # modified within last 5 seconds
                                            possible_files.append(f)
                                    except OSError:
                                        pass
                            if possible_files:
                                # Sort by modification time, newest first
                                possible_files.sort(key=lambda f: os.path.getmtime(os.path.join(save_dir, f)), reverse=True)
                                file_path = os.path.join(save_dir, possible_files[0])

                    elif "Audio" in media_type:
                        if not no_ffmpeg:
                            file_path = os.path.splitext(file_path)[0] + f".{codec}"
                        else:
                            # Without ffmpeg, the extension is whatever was downloaded
                            if not os.path.exists(file_path):
                                base_name = os.path.splitext(file_path)[0]
                                possible_files = [f for f in os.listdir(save_dir) if f.startswith(os.path.basename(base_name))]
                                if possible_files:
                                    file_path = os.path.join(save_dir, possible_files[0])
                    
                    if not os.path.exists(file_path):
                        # Final fuzzy fallback
                        base_path = os.path.splitext(file_path)[0]
                        possible_files = [f for f in os.listdir(save_dir) if f.startswith(os.path.basename(base_path))]
                        if possible_files:
                            file_path = os.path.join(save_dir, possible_files[0])
                        else:
                            raise FileNotFoundError(f"The download produced no file ({os.path.basename(file_path)}). This usually means a network or format restriction (e.g. YouTube HTTP 403) - check your connection and try a different quality.")
                    # Verify file integrity (basic check: non-zero size)
                    try:
                        size = os.path.getsize(file_path)
                        if size == 0:
                            raise IOError("Downloaded file has zero size")
                    except Exception as fexc:
                        if self._cancel_if_requested():
                            return
                        logger.warning(f"Download verification failed for {file_path}: {fexc}")
                        raise

                    # Success
                    if self._cancel_if_requested():
                        return
                    self.after(0, lambda: self.status_label.configure(text="Finished! Task Complete.", text_color="#2b8a3e"))
                    # Use the original (unsanitized) title in history for readability
                    self.save_to_history(original_title, url=url)
                    self.perform_post_action(file_path, action=request["post_action"])
                    # Record successful download attempt
                    metrics.record_download_attempt(True)
                    
        except yt_dlp.utils.DownloadError as de:
            if self._cancel_if_requested():
                return
            # Handle specific download errors with user guidance
            error_msg = str(de)
            if "HTTP Error 429" in error_msg:
                user_msg = "YouTube rate limit exceeded. Please wait before trying again."
            elif "Video unavailable" in error_msg:
                user_msg = "This video is not available in your region or has been removed."
            elif "HTTP Error 404" in error_msg:
                user_msg = "Video not found. Please check the URL."
            elif "Unable to download webpage" in error_msg:
                user_msg = "Failed to connect to YouTube. Please check your internet connection."
            elif "Video not found" in error_msg:
                user_msg = "Video not found. It may have been removed or made private."
            else:
                user_msg = f"Download failed: {error_msg.split(';')[0]}"

            logger.error(f"Download error: {error_msg}")
            self.after(0, lambda: self.status_label.configure(text=user_msg, text_color="#c92a2a"))
            self.after(0, lambda m=user_msg: messagebox.showerror("Download Error", f"YouTube-DLP encountered an error after {attempt} attempt(s):\n\n{m}"))
            # Record failed download attempt
            metrics.record_download_attempt(False)

            # If we haven't exhausted attempts, retry. Apply fallback on next attempt if not already using it.
            if attempt < retry_limit:
                if self._cancel_if_requested():
                    return
                logger.info(f"Retrying download (attempt {attempt + 1}/{retry_limit})...")
                # Schedule next attempt in a short delay to avoid tight loops
                next_fallback = retry_with_fallback or (attempt + 1 > 1)
                retry_scheduled = True
                self.after(500, lambda fb=next_fallback, att=attempt + 1, req=request: self._dispatch_retry(fb, att, req))
                return

        except requests.exceptions.RequestException as re:
            if self._cancel_if_requested():
                return
            # Handle network-specific errors
            if isinstance(re, requests.exceptions.Timeout):
                user_msg = "Network timeout. Please check your connection and try again."
            elif isinstance(re, requests.exceptions.ConnectionError):
                user_msg = "Connection failed. Please check your internet connection."
            elif isinstance(re, requests.exceptions.HTTPError):
                if hasattr(re, 'response') and re.response is not None:
                    if re.response.status_code == 429:
                        user_msg = "Rate limit exceeded. Please wait before trying again."
                    elif re.response.status_code >= 500:
                        user_msg = "Server error. Please try again later."
                    else:
                        user_msg = f"HTTP error {re.response.status_code}. Please check the URL and try again."
                else:
                    user_msg = f"HTTP error: {str(re)}"
            else:
                user_msg = f"Network error: {str(re)}"

            logger.error(f"Network error: {str(re)}")
            self.after(0, lambda: self.status_label.configure(text=user_msg, text_color="#c92a2a"))
            self.after(0, lambda m=user_msg: messagebox.showerror("Network Error", f"Network error after {attempt} attempt(s):\n\n{m}"))
            # Record failed download attempt
            metrics.record_download_attempt(False)

            # If we haven't exhausted attempts, retry. Apply fallback on next attempt if not already using it.
            if attempt < retry_limit:
                if self._cancel_if_requested():
                    return
                logger.info(f"Retrying download (attempt {attempt + 1}/{retry_limit})...")
                # Schedule next attempt in a short delay to avoid tight loops
                next_fallback = retry_with_fallback or (attempt + 1 > 1)
                retry_scheduled = True
                self.after(500, lambda fb=next_fallback, att=attempt + 1, req=request: self._dispatch_retry(fb, att, req))
                return

        except OSError as ose:
            if self._cancel_if_requested():
                return
            # Handle file system errors
            if ose.errno == errno.ENOSPC:
                user_msg = "Insufficient disk space. Please free up space and try again."
            elif ose.errno == errno.EACCES:
                user_msg = "Permission denied. Please check folder permissions."
            elif ose.errno == errno.EEXIST:
                user_msg = "File already exists. Please choose a different location or filename."
            else:
                user_msg = f"File system error: {str(ose)}"

            logger.error(f"File system error: {str(ose)}")
            self.after(0, lambda: self.status_label.configure(text=user_msg, text_color="#c92a2a"))
            self.after(0, lambda m=user_msg: messagebox.showerror("File System Error", f"File system error after {attempt} attempt(s):\n\n{m}"))
            # Record failed download attempt
            metrics.record_download_attempt(False)

        except ValueError as ve:
            if self._cancel_if_requested():
                return
            # Handle value errors (invalid input, etc.)
            user_msg = f"Invalid input: {str(ve)}"

            logger.error(f"Value error: {str(ve)}")
            self.after(0, lambda: self.status_label.configure(text=user_msg, text_color="#c92a2a"))
            self.after(0, lambda m=user_msg: messagebox.showwarning("Input Error", f"Input error after {attempt} attempt(s):\n\n{m}"))
            # Record failed download attempt
            metrics.record_download_attempt(False)

            # If we haven't exhausted attempts, retry. Apply fallback on next attempt if not already using it.
            if attempt < retry_limit:
                if self._cancel_if_requested():
                    return
                logger.info(f"Retrying download (attempt {attempt + 1}/{retry_limit})...")
                # Schedule next attempt in a short delay to avoid tight loops
                next_fallback = retry_with_fallback or (attempt + 1 > 1)
                retry_scheduled = True
                self.after(500, lambda fb=next_fallback, att=attempt + 1, req=request: self._dispatch_retry(fb, att, req))
                return

        except Exception as e:
            if self._cancel_if_requested():
                return
            # Handle any other unexpected exceptions
            logger.error(f"Unexpected error: {str(e)}")
            logger.error(traceback.format_exc())
            self.after(0, lambda: self.status_label.configure(text="Unexpected error occurred. Check logs for details.", text_color="#c92a2a"))
            self.after(0, lambda m=(f"An unexpected error occurred after {attempt} attempt(s):\n\n{str(e)}\n\nPlease check the logs for more details."): messagebox.showerror("Unexpected Error", m))
            # Record failed download attempt
            metrics.record_download_attempt(False)

            # If we haven't exhausted attempts, retry. Apply fallback on next attempt if not already using it.
            if attempt < retry_limit:
                if self._cancel_if_requested():
                    return
                logger.info(f"Retrying download (attempt {attempt + 1}/{retry_limit})...")
                # Schedule next attempt in a short delay to avoid tight loops
                next_fallback = retry_with_fallback or (attempt + 1 > 1)
                retry_scheduled = True
                self.after(500, lambda fb=next_fallback, att=attempt + 1, req=request: self._dispatch_retry(fb, att, req))
                return

        # Exhausted retries: final cleanup handled in finally block
        finally:
            if not retry_scheduled:
                self._finish_download_terminal_state()

    def open_media(self, path, is_folder=False):
        try:
            current_os = platform.system()
            # Resolve to absolute path
            target = os.path.abspath(path)
            
            if not os.path.exists(target):
                logger.error(f"Target path does not exist: {target}")
                return

            if current_os == "Windows":
                os.startfile(target)
            elif current_os == "Darwin":
                subprocess.call(["open", target])
            else:
                subprocess.call(["xdg-open", target])
            logger.info(f"Opened {'folder' if is_folder else 'file'}: {target}")
        except Exception as e:
            logger.error(f"Error opening media: {e}")
            messagebox.showerror("Error", f"Could not open the {'folder' if is_folder else 'file'}.\n{str(e)}")

    def perform_post_action(self, file_path, action=None):
        if self._cancel_event.is_set():
            return
        if action is None:
            action = self.post_action_menu.get()
        if action == "Open File":
            self.open_media(file_path)
        elif action == "Open Folder":
            target = file_path if os.path.isdir(file_path) else os.path.dirname(file_path)
            self.open_media(target, is_folder=True)
        elif action == "Shutdown PC":
            current_os = platform.system()
            if current_os == "Windows":
                os.system("shutdown /s /t 60")
                messagebox.showinfo("Shutdown", "PC will shutdown in 60 seconds. Save your work!")
            else:
                logger.warning("Shutdown not supported on this OS via this app.")

    def _run_in_main_thread(self, fn, *args, **kwargs):
        """Run a blocking function (like messagebox.askyesno) on the main thread and return its result."""
        if self._ui_closed:
            return None  # shutting down: cancelled (falsy -> callers stop)
        ev = threading.Event()
        result = {'value': None, 'cancelled': False}
        self._pending_ui_events.add(ev)

        def _call():
            try:
                if not self._ui_closed:
                    result['value'] = fn(*args, **kwargs)
                else:
                    result['cancelled'] = True
            finally:
                self._pending_ui_events.discard(ev)
                ev.set()

        # Schedule on main thread
        try:
            self.after(0, _call)
        except Exception:
            self._pending_ui_events.discard(ev)
            return None
        ev.wait()
        return None if result['cancelled'] else result['value']

    def check_updates(self):
        # Read channel on main thread (runs here) so a just-changed menu
        # selection is used; persist before the background check starts.
        try:
            _channel = self.update_channel_menu.get()
        except Exception:
            _channel = self.settings_mgr.get("update_channel", "stable")
        self.settings_mgr.save_settings({"update_channel": _channel})
        channel_snapshot = _channel

        def run_check():
            try:
                self.after(0, lambda: self.update_btn.configure(state="disabled", text="Checking..."))

                api_url = f"https://api.github.com/repos/{GITHUB_REPO}/releases"
                # Improved retry loop with exponential backoff and jitter
                releases = None
                max_attempts = 3
                base_delay = 1  # Start with 1 second
                for attempt in range(max_attempts):
                    try:
                        response = requests.get(api_url, timeout=12)
                        response.raise_for_status()
                        releases = response.json()
                        break
                    except requests.exceptions.RequestException as re:
                        if attempt == max_attempts - 1:  # Last attempt
                            raise  # Re-raise the exception to be caught by outer handler
                        # Calculate delay with exponential backoff and jitter
                        delay = base_delay * (2 ** attempt) + random.uniform(0, 1)
                        logger.warning(f"Update check attempt {attempt + 1} failed: {re}. Retrying in {delay:.1f}s...")
                        time.sleep(delay)
                if releases is None:
                    # This shouldn't happen due to the exception handling above, but just in case
                    logger.error("Update check failed after retries")
                    self.after(0, lambda: self.status_label.configure(text="Update check failed - could not retrieve release information", text_color="#c92a2a"))
                    self.after(0, lambda: messagebox.showerror("Update Error", "Could not check for updates. Please check your internet connection and try again."))
                    return

                channel = channel_snapshot
                chosen = None
                if channel == "stable":
                    for r in releases:
                        if not r.get('prerelease'):
                            chosen = r
                            break
                else:
                    for r in releases:
                        if r.get('prerelease'):
                            chosen = r
                            break

                if not chosen:
                    # Handle the case where user has no stable releases yet but does have prereleases
                    if channel == 'stable':
                        prereleases = [r for r in releases if r.get('prerelease')]
                        if prereleases:
                            use_pr = self._run_in_main_thread(messagebox.askyesno, "No Stable Release Found", "No stable releases were found for this repository — your releases page currently contains only prereleases.\n\nWould you like to inspect/install the latest prerelease instead?")
                            if use_pr:
                                chosen = prereleases[0]
                            else:
                                return
                        else:
                            self._run_in_main_thread(messagebox.showinfo, "Update Check", f"No release found for channel: {channel}")
                            return
                    else:
                        self._run_in_main_thread(messagebox.showinfo, "Update Check", f"No release found for channel: {channel}")
                        return

                latest_version = chosen.get('tag_name', VERSION)
                if latest_version == VERSION:
                    self._run_in_main_thread(messagebox.showinfo, "Update Check", f"You are running the latest version ({VERSION}) for channel '{channel}'.")
                    # Record successful update check
                    metrics.record_update_check(True)
                    return

                # Find an .exe asset to download (prefer Setup- or YT-Downloader)
                asset = None
                for a in chosen.get('assets', []):
                    name = a.get('name', '').lower()
                    if name.endswith('.exe') and ('setup' in name or 'yt-downloader' in name or 'yt_downloader' in name):
                        asset = a
                        break
                if not asset:
                    # fallback: first .exe
                    for a in chosen.get('assets', []):
                        if a.get('name', '').lower().endswith('.exe'):
                            asset = a
                            break

                if not asset:
                    self._run_in_main_thread(messagebox.showerror, "Update Error", "No installer asset (.exe) found in the selected release.")
                    return

                download_url = asset.get('browser_download_url')

                # GitHub release assets do not provide built-in digest fields; try to locate a checksum asset.
                expected_hash = None
                checksum_asset = next(
                    (a for a in chosen.get('assets', [])
                     if a.get('name', '') == f"{asset.get('name', '')}.sha256"),
                    None,
                )
                if checksum_asset and checksum_asset.get('browser_download_url'):
                    try:
                        txt = requests.get(checksum_asset['browser_download_url'], timeout=10).text
                        expected_hash = txt.strip().split()[0]
                    except Exception as exc:
                        logger.warning(f"Failed to fetch checksum asset: {exc}")
                # Ask user for consent to download and install
                proceed = self._run_in_main_thread(messagebox.askyesno, "Update Available", f"Version {latest_version} is available on channel '{channel}'.\n\nDo you want to download and install it now?")
                if not proceed:
                    # User cancelled - this is not a failure, just a choice
                    return

                # Download to temp file (same dir as target exe for atomic replace)
                current_exe = Path(sys.executable) if getattr(sys, 'frozen', False) else None
                tmp_dir = os.path.dirname(str(current_exe)) if current_exe else None
                tmp = tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(asset.get('name', 'installer.exe'))[1], dir=tmp_dir)
                tmp_path = tmp.name
                try:
                    with requests.get(download_url, stream=True, timeout=30) as r:
                        r.raise_for_status()
                        for chunk in r.iter_content(chunk_size=8192):
                            if chunk:
                                tmp.write(chunk)
                    tmp.close()

                    # Verify checksum if available
                    if expected_hash:
                        h = hashlib.sha256()
                        with open(tmp_path, 'rb') as f:
                            for cb in iter(lambda: f.read(65536), b''):
                                h.update(cb)
                        if h.hexdigest().lower() != expected_hash.lower():
                            os.remove(tmp_path)
                            self._run_in_main_thread(messagebox.showerror, "Update Error", "Checksum mismatch for downloaded installer. Aborting.")
                            return
                    else:
                        # Warn user when no checksum is available
                        warn = self._run_in_main_thread(messagebox.askyesno, "No Checksum", "No checksum available for this asset. Proceed with installation? (Not recommended)")
                        if not warn:
                            try:
                                os.remove(tmp_path)
                            except Exception:
                                pass
                            return

                    # Decide how to run the downloaded exe:
                    # - If it's a Setup installer, launch it (installer will handle replacement/elevation)
                    # - If it's a standalone YT-Downloader.exe and we're running a frozen executable,
                    #   try to launch updater.py to perform atomic replacement of the running exe.
                    asset_name = asset.get('name', '').lower()

                    def _try_launch_updater(new_path, target_exe_path):
                        """Try to invoke updater.py to atomically replace target_exe_path with new_path.
                        Returns True if the updater process was started, False otherwise."""
                        updater_script = Path(__file__).resolve().parent / 'updater.py'
                        if not updater_script.exists():
                            return False

                        # Try a few common Python launchers. On Windows 'py' is usually available.
                        candidates = []
                        if sys.platform.startswith('win'):
                            candidates = ['py', 'python']
                        else:
                            # Prefer the current interpreter if it's a real Python (not a bundled exe)
                            if not getattr(sys, 'frozen', False):
                                candidates = [sys.executable]
                            candidates += ['python3', 'python']

                        for launcher in candidates:
                            try:
                                subprocess.Popen([launcher, str(updater_script), '--new', str(new_path), '--target', str(target_exe_path), '--wait-pid', str(os.getpid()), '--launch'], close_fds=True)
                                return True
                            except Exception:
                                continue
                        return False

                    launched = False
                    try:
                        if 'setup' in asset_name or 'setup-yt' in asset_name:
                            # Installer: launch it normally
                            if sys.platform.startswith('win'):
                                os.startfile(tmp_path)
                            elif sys.platform == 'darwin':
                                subprocess.Popen(['open', tmp_path])
                            else:
                                subprocess.Popen([tmp_path])
                            launched = True
                        else:
                            # Standalone exe. If running as a frozen exe, attempt atomic replacement via updater.
                            if current_exe and current_exe.exists():
                                # Attempt to run updater.py to replace the running exe
                                ok = _try_launch_updater(tmp_path, current_exe)
                                if ok:
                                    self._run_in_main_thread(messagebox.showinfo, "Updater Started", "Updater started to replace the application. The app will now exit to allow the update.")
                                    # Let the updater wait for our PID to exit, then we exit
                                    self.after(200, lambda: self.quit())
                                    launched = True
                                else:
                                    # Fallback: show error dialog telling user to run manually
                                    self._run_in_main_thread(messagebox.showerror, "Update Error", "Could not start the updater. Please run the downloaded installer manually.\n\nFile saved at: " + tmp_path)
                            else:
                                # Not running a frozen exe (e.g., running from source). Launch the downloaded exe as best-effort.
                                if sys.platform.startswith('win'):
                                    os.startfile(tmp_path)
                                else:
                                    subprocess.Popen([tmp_path])
                                launched = True
                    except Exception as exc:
                        logger.exception(f"Failed to launch installer/updater: {exc}")
                        # As a last resort, try to launch the file directly
                        try:
                            if sys.platform.startswith('win'):
                                os.startfile(tmp_path)
                            else:
                                subprocess.Popen([tmp_path])
                            launched = True
                        except Exception:
                            launched = False

                    if launched:
                        # Inform and exit so installer can update application files
                        self._run_in_main_thread(messagebox.showinfo, "Installer Launched", "The installer was launched. The application will now exit to allow installation.")
                        # Record successful update check
                        metrics.record_update_check(True)
                        self.after(100, lambda: self.quit())
                    else:
                        self._run_in_main_thread(messagebox.showerror, "Update Error", "Failed to launch updater or installer. Please run the downloaded installer manually.")
                        # Record failed update check
                        metrics.record_update_check(False)

                except Exception as dexc:
                    logger.exception(f"Update download/install failed: {dexc}")
                    self._run_in_main_thread(messagebox.showerror, "Update Error", f"Failed to download or launch installer: {dexc}")
                    # Close temp handle on every exit before removal
                    # (an open handle blocks os.remove on Windows).
                    try:
                        if not tmp.closed:
                            tmp.close()
                    except Exception:
                        pass
                    try:
                        if os.path.exists(tmp_path):
                            os.remove(tmp_path)
                    except Exception:
                        pass
                    # Record failed update check
                    metrics.record_update_check(False)

            except Exception as e:
                logger.error(f"Update check failed: {e}")
                self._run_in_main_thread(messagebox.showerror, "Update Error", "Could not check for updates. Please check your internet connection.")
                # Record failed update check
                metrics.record_update_check(False)
            finally:
                self.after(0, lambda: self.update_btn.configure(state="normal", text="Check for Updates"))

        threading.Thread(target=run_check, daemon=True).start()

    def save_current_settings(self):
        settings = {
            "appearance_mode": self.appearance_mode,
            "save_dir": self.save_dir,
            "window_geometry": self.geometry(),
            "last_quality": self.quality_menu.get(),
            "last_type": self.type_menu.get(),
            "preferred_codec": self.codec_menu.get(),
            "post_action": self.post_action_menu.get(),
            "playlist_enabled": self.playlist_switch.get() == 1,
            "subtitles_enabled": self.sub_switch.get() == 1,
            "no_ffmpeg_enabled": self.compat_switch.get() == 1,
            "theme_id": self.settings_mgr.get("theme_id", "indigo"),
            "theme_mode": self.appearance_mode.lower()
        }
        # Advanced settings persisted
        try:
            settings["update_channel"] = self.update_channel_menu.get()
        except Exception:
            settings["update_channel"] = self.settings_mgr.get("update_channel", "stable")
        try:
            settings["telemetry_opt_in"] = self.telemetry_switch.get() == 1
        except Exception:
            settings["telemetry_opt_in"] = self.settings_mgr.get("telemetry_opt_in", False)
        try:
            settings["auto_clipboard_detect"] = self.clipboard_switch.get() == 1
        except Exception:
            settings["auto_clipboard_detect"] = self.settings_mgr.get("auto_clipboard_detect", True)
        self.settings_mgr.save_settings(settings)

    def _show_metrics(self):
        """Show current metrics for debugging purposes"""
        stats = metrics.get_stats()
        msg = (
            f"Application Metrics:\n"
            f"Uptime: {stats['uptime_seconds']:.1f} seconds\n"
            f"Download attempts: {stats['download_attempts']} "
            f"(Success rate: {stats['download_success_rate']:.1%})\n"
            f"Update checks: {stats['update_checks']} "
            f"(Success rate: {stats['update_success_rate']:.1%})"
        )
        logger.info(f"Metrics: {msg}")
        messagebox.showinfo("Application Metrics", msg)

    def on_closing(self):
        self._ui_closed = True
        for _ev in list(self._pending_ui_events):
            _ev.set()
        self._pending_ui_events.clear()
        self.save_current_settings()
        self.destroy()

if __name__ == "__main__":
    try:
        app = MegaDownloader()
        app.protocol("WM_DELETE_WINDOW", app.on_closing)
        app.mainloop()
    except Exception as e:
        logger.critical(f"Unhandled exception: {e}")
        logger.critical(traceback.format_exc())
# Added by AI assistant to verify edit
# Added by AI assistant to verify edit
# Added by AI assistant to verify edit
# Added by AI assistant to verify edit
# Added by AI assistant to verify edit
import os
import sys
import shutil
import platform
import subprocess
import requests
import threading
import time
import customtkinter as ctk
from tkinter import messagebox
from pathlib import Path
import hashlib

from dependency_manager import collect_report, install_ffmpeg

# Constants
GITHUB_REPO = "Abel-Ajish/YT-Downloader"
APP_NAME = "YT-Downloader"
# Pinned release version (keep in sync with VERSION in download.pyw).
# NOTE: never use releases/latest - GitHub excludes prereleases from "latest".
APP_VERSION = "v1.2.0"
INSTALL_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "YTDownloader"
APP_EXE_URL = f"https://github.com/{GITHUB_REPO}/releases/download/{APP_VERSION}/YT-Downloader.exe"
UNINSTALLER_EXE_URL = f"https://github.com/{GITHUB_REPO}/releases/download/{APP_VERSION}/uninstaller.exe"

class AppInstaller(ctk.CTk):
    def __init__(self):
        super().__init__()
        
        self.title(f"{APP_NAME} Setup {APP_VERSION}")
        self.geometry("550x450")
        self.resizable(False, False)
        
        # Ensure we look like a native app
        self.attributes("-topmost", True)
        self.after(500, lambda: self.attributes("-topmost", False))
        
        self._pending_ui_events = set()
        self._closed = False
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

        self.grid_columnconfigure(0, weight=1)
        
        self.label = ctk.CTkLabel(self, text=f"Welcome to {APP_NAME} Setup", font=("Arial", 22, "bold"))
        self.label.pack(pady=(20, 10))
        
        self.status_label = ctk.CTkLabel(self, text="Status: Ready to install", font=("Arial", 13))
        self.status_label.pack(pady=5)
        
        self.progress_bar = ctk.CTkProgressBar(self, width=450)
        self.progress_bar.pack(pady=15)
        self.progress_bar.set(0)
        
        self.log_box = ctk.CTkTextbox(self, width=450, height=180, font=("Consolas", 11))
        self.log_box.pack(pady=10)
        
        self.install_btn = ctk.CTkButton(self, text="🚀 START INSTALLATION", height=45, font=("Arial", 14, "bold"), command=self.start_installation)
        self.install_btn.pack(pady=15)
        
    def _log_append(self, message):
        self.log_box.insert("end", message + "\n")
        self.log_box.see("end")

    def log(self, message):
        """Thread-safe log: Tk widgets may only be touched from the main thread."""
        if threading.current_thread() is threading.main_thread():
            self._log_append(message)
        else:
            try:
                self.after(0, self._log_append, message)
            except Exception:
                pass  # window already destroyed during shutdown

    def _set_progress(self, fraction):
        if threading.current_thread() is threading.main_thread():
            self.progress_bar.set(fraction)
        else:
            try:
                self.after(0, self.progress_bar.set, fraction)
            except Exception:
                pass
        
    def download_app_files(self):
        self.log(f"Creating installation directory at {INSTALL_DIR}")
        try:
            INSTALL_DIR.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            self.log(f"Failed to create directory: {e}")
            raise e

        # Remove staged leftovers from any previously interrupted install.
        _AGE_CUTOFF = time.time() - 600
        for _stale in INSTALL_DIR.glob(".dl-*.tmp"):
            try:
                if _stale.stat().st_mtime < _AGE_CUTOFF:
                    _stale.unlink()
            except OSError:
                pass
        
        def _compute_sha256(path):
            h = hashlib.sha256()
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(8192), b''):
                    h.update(chunk)
            return h.hexdigest()

        def _fetch_expected_hash(url):
            # Common convention: a .sha256 file beside the release asset
            try:
                r = requests.get(url + '.sha256', timeout=10)
                if r.status_code == 200:
                    return r.text.strip().split()[0]
            except Exception:
                return None
            return None

        # Download + validate EVERYTHING to temp files in INSTALL_DIR first,
        # and only replace the installed executables once all downloads and
        # checksum checks succeed. A failure therefore preserves any working
        # existing installation (deleting the targets directly would not).
        import tempfile

        staged = []  # (temp_path, final_path)

        def _download_to_temp(url, label, progress_lo, progress_span):
            self.log(f"Downloading {label}...")
            r = requests.get(url, stream=True, timeout=30)
            if r.status_code != 200:
                self.log(f"Server returned status {r.status_code} for {label}")
                raise requests.exceptions.HTTPError(f"Status {r.status_code} for {label}")
            total_size = int(r.headers.get('content-length', 0))
            downloaded = 0
            fd, tmp_name = tempfile.mkstemp(dir=str(INSTALL_DIR), prefix=".dl-", suffix=".tmp")
            tmp_path = Path(tmp_name)
            staged.append((tmp_path, None))  # tracked for cleanup on failure
            with os.fdopen(fd, 'wb') as f:
                for chunk in r.iter_content(chunk_size=8192):
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total_size > 0:
                        self._set_progress(progress_lo + (downloaded / total_size) * progress_span)
            expected = _fetch_expected_hash(url)
            if expected:
                actual = _compute_sha256(tmp_path)
                if actual.lower() != expected.lower():
                    self.log(f"Checksum mismatch for {label}: expected {expected}, got {actual}")
                    raise IOError(f"Downloaded {label} failed integrity check")
            return tmp_path

        def _cleanup_staged():
            for tmp_path, _final in staged:
                try:
                    if tmp_path.exists():
                        tmp_path.unlink()
                except Exception as e:
                    self.log(f"Warning: failed to clean up {tmp_path}: {e}")
            staged.clear()

        try:
            main_tmp = _download_to_temp(APP_EXE_URL, "Main Application", 0.3, 0.5)
            staged[-1] = (main_tmp, INSTALL_DIR / "YT-Downloader.exe")

            uninstaller_tmp = None
            try:
                uninstaller_tmp = _download_to_temp(UNINSTALLER_EXE_URL, "Uninstaller", 0.8, 0.1)
                staged[-1] = (uninstaller_tmp, INSTALL_DIR / "uninstaller.exe")
            except Exception as e:
                # Uninstaller is optional: keep any existing one untouched.
                self.log(f"Warning: could not download uninstaller: {e}")

            # All downloads validated -> atomically replace installed files.
            for tmp_path, final_path in list(staged):
                if final_path is not None:
                    os.replace(str(tmp_path), str(final_path))
            staged.clear()

            self._set_progress(0.9)
            self.log("All components downloaded successfully.")
        except Exception as e:
            self.log(f"Download error: {e} - existing installation left unchanged.")
            _cleanup_staged()
            raise

    def ensure_dependencies(self):
        """Check system dependencies; offer to install FFmpeg if missing.

        Runs on the install worker thread, so pip/winget subprocesses never
        block the UI (dialogs go through _run_in_main_thread). Never aborts
        the install: without FFmpeg the app runs in Safe Mode and says so.
        yt-dlp needs no check here -- it is bundled inside the downloaded
        YT-Downloader.exe and verified at app startup.
        """
        self.log("Checking dependencies (FFmpeg, FFprobe)...")
        try:
            report = collect_report(include_python_packages=False, include_yt_dlp=False)
        except Exception as e:
            self.log(f"Warning: dependency check failed: {e}")
            return
        for status in report.statuses:
            state = "OK" if status.installed else "MISSING"
            self.log(f"  {state} {status.name}: {status.detail}")
        self.log("  yt-dlp: bundled inside YT-Downloader.exe (checked at app startup)")

        missing = [s for s in report.statuses
                   if s.name in ("ffmpeg", "ffprobe") and not s.installed]
        if not missing:
            return
        names = ", ".join(s.name for s in missing)
        if not self._run_in_main_thread(
                messagebox.askyesno, "FFmpeg Missing",
                f"{names} was not found. FFmpeg is needed to merge video/audio "
                "streams and for MP3 conversion.\n\n"
                "Would you like to attempt an automated installation?"):
            self.log(f"Warning: {names} not installed; YT-Downloader will run "
                     "in Safe Mode for affected formats.")
            return
        self.log("Installing FFmpeg (this can take a few minutes)...")
        ok, message = install_ffmpeg()
        self.log(message)
        if ok:
            try:
                report = collect_report(include_python_packages=False, include_yt_dlp=False)
                for status in report.statuses:
                    if status.name in ("ffmpeg", "ffprobe"):
                        state = "OK" if status.installed else "MISSING"
                        self.log(f"  {state} {status.name}: {status.detail}")
            except Exception as e:
                self.log(f"Warning: could not re-check FFmpeg after install: {e}")
        else:
            self.log("Warning: FFmpeg automated install failed; YT-Downloader "
                     "will run in Safe Mode for affected formats.")

    def create_shortcuts(self):
        if platform.system() == "Windows":
            try:
                import winshell
                from win32com.client import Dispatch
                
                shell = Dispatch('WScript.Shell')
                target = INSTALL_DIR / "YT-Downloader.exe"
                wDir = str(INSTALL_DIR)
                icon = str(INSTALL_DIR / "YT-Downloader.exe")

                # 1. Desktop Shortcut
                self.log("Creating desktop shortcut...")
                desktop = Path(winshell.desktop())
                desktop_link = desktop / f"{APP_NAME}.lnk"
                
                shortcut = shell.CreateShortCut(str(desktop_link))
                shortcut.Targetpath = str(target)
                shortcut.WorkingDirectory = wDir
                shortcut.IconLocation = icon
                shortcut.save()

                # 2. Start Menu Shortcut
                self.log("Creating Start Menu shortcut...")
                start_menu = Path(winshell.programs())
                app_programs_folder = start_menu / APP_NAME
                app_programs_folder.mkdir(parents=True, exist_ok=True)
                
                start_menu_link = app_programs_folder / f"{APP_NAME}.lnk"
                shortcut = shell.CreateShortCut(str(start_menu_link))
                shortcut.Targetpath = str(target)
                shortcut.WorkingDirectory = wDir
                shortcut.IconLocation = icon
                shortcut.save()

                # 3. Uninstaller in Start Menu
                uninstaller_link = app_programs_folder / "Uninstall YT-Downloader.lnk"
                uninstaller_target = INSTALL_DIR / "uninstaller.exe"
                shortcut = shell.CreateShortCut(str(uninstaller_link))
                shortcut.Targetpath = str(uninstaller_target)
                shortcut.WorkingDirectory = wDir
                shortcut.save()

                self.log("Shortcuts created successfully.")
            except Exception as e:
                self.log(f"Failed to create shortcuts: {e}")

    def start_installation(self):
        # Per-user install (LOCALAPPDATA + user shortcuts): no admin needed.
        self.install_btn.configure(state="disabled", text="INSTALLING...")
        threading.Thread(target=self.run_install_process, daemon=True).start()

    def _run_in_main_thread(self, fn, *args, **kwargs):
        """Run a blocking function (like messagebox) on the main thread and wait for the result."""
        if getattr(self, "_closed", False):
            return None  # window closing: cancelled (falsy -> callers stop)
        ev = threading.Event()
        result = {'value': None}
        self._pending_ui_events.add(ev)

        def _call():
            try:
                if not self._closed:
                    result['value'] = fn(*args, **kwargs)
            finally:
                self._pending_ui_events.discard(ev)
                ev.set()

        try:
            self.after(0, _call)
        except Exception:
            self._pending_ui_events.discard(ev)
            return None
        ev.wait()
        return result['value']

    def on_closing(self):
        self._closed = True
        for _ev in list(self._pending_ui_events):
            _ev.set()
        self._pending_ui_events.clear()
        self.destroy()

    def run_install_process(self):
        try:
            # 0. Check if already installed and ask to upgrade/reinstall
            if (INSTALL_DIR / "YT-Downloader.exe").exists():
                self.log("Existing installation detected.")
                if not self._run_in_main_thread(messagebox.askyesno, "Already Installed", f"{APP_NAME} is already installed. Do you want to upgrade/reinstall it?"):
                    self.log("Installation cancelled by user.")
                    self.after(0, lambda: self.install_btn.configure(state="normal", text="Start Installation"))
                    return
                self.log("Proceeding with upgrade/reinstall...")

            self.download_app_files()

            # Ensure updater helper (updater.py) is bundled into the install dir so
            # the application can perform atomic updates for standalone exe installs.
            try:
                src_updater = Path(__file__).resolve().parent / 'updater.py'
                if src_updater.exists():
                    dst = INSTALL_DIR / 'updater.py'
                    shutil.copy2(str(src_updater), str(dst))
                    # On POSIX make executable; on Windows it's fine as-is
                    try:
                        dst.chmod(0o755)
                    except Exception:
                        pass
                    self.log(f"Bundled updater helper to: {dst}")
                else:
                    self.log("No updater.py found beside installer; skipping bundling of updater helper.")
            except Exception as e:
                self.log(f"Failed to bundle updater helper: {e}")

            try:
                self.ensure_dependencies()
            except Exception as e:
                self.log(f"Warning: dependency check/install failed: {e}")

            self.create_shortcuts()
            
            self.log("Installation Complete!")
            self.after(0, lambda: self.status_label.configure(text="Success!", text_color="green"))
            
            if self._run_in_main_thread(messagebox.askyesno, "Finish", "Installation successful! Would you like to launch YT-Downloader now for initialization?"):
                self.launch_app()
                
            self.after(0, self.destroy)
            
        except Exception as e:
            self.log(f"CRITICAL ERROR: {e}")
            self._run_in_main_thread(lambda: messagebox.showerror("Installation Error", f"A critical error occurred: {e}"))
            self.after(0, lambda: self.install_btn.configure(state="normal"))

    def launch_app(self):
        # Placeholder for launching the app
        app_path = INSTALL_DIR / "YT-Downloader.exe"
        if app_path.exists():
            subprocess.Popen([str(app_path)])
        else:
            self.log("Could not find installed executable to launch.")

if __name__ == "__main__":
    app = AppInstaller()
    app.mainloop()

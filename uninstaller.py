import os
import shutil
import platform
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox
from pathlib import Path

APP_NAME = "YT-Downloader"


def install_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "YTDownloader"


def shortcuts_to_remove():
    """All shortcut locations created by the installer (Desktop + Start Menu)."""
    if platform.system() != "Windows":
        return []
    try:
        import winshell
        programs = Path(winshell.programs())
    except Exception:
        programs = Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    app_folder = programs / APP_NAME
    return [
        Path.home() / "Desktop" / f"{APP_NAME}.lnk",
        app_folder / f"{APP_NAME}.lnk",
        app_folder / f"Uninstall {APP_NAME}.lnk",
    ]


def remove_shortcuts():
    """Remove desktop/start-menu shortcuts and the (then empty) Start Menu folder."""
    removed = []
    for path in shortcuts_to_remove():
        try:
            if path.exists():
                path.unlink()
                removed.append(path)
        except OSError:
            pass
    folder = path.parent if shortcuts_to_remove() else None
    if folder is not None:
        try:
            folder.rmdir()  # only succeeds when empty
        except OSError:
            pass
    return removed


def stop_running_app():
    """Stop a running YT-Downloader so its files are not locked during removal."""
    if platform.system() != "Windows":
        return
    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", f"{APP_NAME}.exe"],
            capture_output=True, timeout=15,
        )
    except Exception:
        pass  # not running (or already gone) is fine


def schedule_self_delete(directory: Path):
    """Delete *directory* shortly after this process exits.

    Needed because this uninstaller usually runs from inside the install
    directory, so its own exe is locked while it is running.
    """
    if platform.system() != "Windows":
        return False
    try:
        # Pass install path via env var; wait for uninstaller.exe to exit before deleting directory
        import subprocess, os, time as _time
        env = dict(os.environ)
        env["_uninstall_dir"] = str(directory)
        # First, try to wait for uninstaller.exe to exit with bounded retry
        uninstaller_path = directory / "uninstaller.exe"
        proc = subprocess.Popen(
            ["cmd", "/c", "timeout /t 2 /nobreak >nul & rmdir /s /q %_uninstall_dir%"],
            creationflags=0x00000008,  # DETACHED_PROCESS
            close_fds=True,
            env=env,
        )
        # Retry deletion of directory for up to 10 seconds after process starts
        _deadline = _time.time() + 10
        while _time.time() < _deadline:
            try:
                # Check if uninstaller.exe is still running
                running = False
                try:
                    subprocess.run(
                        ["tasklist", "/FI", "IMAGE eq uninstaller.exe", "/FO", "LIST"],
                        capture_output=True, timeout=3,
                    )
                    running = True
                except Exception:
                    pass
                if not running:
                    # Give a moment for file locks to release
                    _time.sleep(0.5)
                    # Try to remove the directory
                    try:
                        directory.rmdir()
                        break
                    except OSError:
                        pass
                else:
                    # Wait a bit and retry
                    _time.sleep(1)
            except Exception:
                pass
        # Final attempt to remove the directory
        try:
            directory.rmdir()
        except OSError:
            pass
    except Exception:
        # Last resort: just try rmdir
        try:
            directory.rmdir()
        except OSError:
            pass


def run_uninstaller():
    root = tk.Tk()
    root.withdraw()

    confirm = messagebox.askyesno(
        "Confirm Uninstall",
        "Are you sure you want to completely remove YT-Downloader and all its components?",
    )
    if not confirm:
        root.destroy()
        return

    try:
        # 1. Stop the app so none of its files are locked.
        stop_running_app()

        # 2. Shortcuts (desktop + start menu).
        remove_shortcuts()

        # 3. Install directory.
        directory = install_dir()
        scheduled = False
        if directory.exists():
            shutil.rmtree(directory, ignore_errors=True)
            if directory.exists():
                # Our own exe is running from inside it; finish after exit.
                scheduled = schedule_self_delete(directory)

        # 4. Optional user data (settings, themes, logs).
        settings_dir = Path.home() / ".yt_downloader"
        remove_settings = messagebox.askyesno(
            "Remove Data", "Do you also want to remove your settings and logs?"
        )
        if remove_settings and settings_dir.exists():
            shutil.rmtree(settings_dir, ignore_errors=True)

        if directory.exists() and not scheduled:
            messagebox.showwarning(
                "Remove the rest manually",
                f"Removed most of YT-Downloader, but could not delete:\n{directory}\n"
                "Close any running YT-Downloader windows and delete the folder manually.",
            )
        else:
            messagebox.showinfo(
                "Success", "YT-Downloader has been successfully removed from your computer."
            )

    except Exception as e:
        messagebox.showerror("Error", f"An error occurred during uninstallation: {e}")

    root.destroy()


if __name__ == "__main__":
    run_uninstaller()

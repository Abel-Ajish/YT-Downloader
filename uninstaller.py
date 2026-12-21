import os
import shutil
import platform
import subprocess
import sys
import tempfile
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
    shortcuts = shortcuts_to_remove()
    for path in shortcuts:
        try:
            if path.exists():
                path.unlink()
                removed.append(path)
        except OSError:
            pass
    if len(shortcuts) > 1:
        folder = shortcuts[1].parent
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
    bat_path = None
    pid_path = None
    try:
        env = dict(os.environ)
        env["_uninstall_dir"] = str(directory)
        env["_uninstaller_pid"] = str(os.getpid())
        pid_fd, pid_name = tempfile.mkstemp(prefix="yt-downloader-pid-", suffix=".txt")
        os.close(pid_fd)
        pid_path = Path(pid_name)
        env["_pid_check_file"] = pid_name
        # A real batch file: an inline `cmd /c` string cannot reliably use
        # goto/labels, and pipes hang in a detached (no-console) process --
        # verified empirically -- so tasklist/findstr go through a file and
        # ping provides the sleep (timeout needs a console stdin). Bounded
        # wait (60 tries) for this process to exit, then delete the
        # directory and the helper script itself.
        script = "\r\n".join([
            "@echo off",
            "set /a tries=0",
            ":wait",
            'tasklist /FI "PID eq %_uninstaller_pid%" > "%_pid_check_file%" 2>nul',
            'findstr /I "%_uninstaller_pid%" "%_pid_check_file%" >nul',
            "if errorlevel 1 goto :del",
            "set /a tries+=1",
            "if %tries% GEQ 60 goto :del",
            "ping -n 2 127.0.0.1 >nul",
            "goto :wait",
            ":del",
            'rmdir /s /q "%_uninstall_dir%"',
            'del "%_pid_check_file%"',
            'del "%~f0"',
        ]) + "\r\n"
        fd, bat_name = tempfile.mkstemp(
            prefix="yt-downloader-uninstall-", suffix=".bat")
        bat_path = Path(bat_name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(script)
        subprocess.Popen(
            [os.environ.get("COMSPEC", "cmd.exe"), "/c", str(bat_path)],
            # Run outside the directory being deleted so we don't lock it.
            cwd=str(Path(directory).parent),
            creationflags=0x00000008 | 0x00000200,  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
            close_fds=True,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        for temp_path in (bat_path, pid_path):
            if temp_path is not None:
                try:
                    temp_path.unlink()
                except OSError:
                    pass
        return False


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

        # 3. Optional user data (settings, themes, logs). Ask BEFORE
        # scheduling deletion: this prompt blocks indefinitely, and the
        # helper's bounded wait could otherwise fire while we are still
        # alive (leaving a locked exe behind a false "Success").
        settings_dir = Path.home() / ".yt_downloader"
        remove_settings = messagebox.askyesno(
            "Remove Data", "Do you also want to remove your settings and logs?"
        )
        if remove_settings and settings_dir.exists():
            shutil.rmtree(settings_dir, ignore_errors=True)

        # 4. Install directory.
        directory = install_dir()
        scheduled = False
        if directory.exists():
            shutil.rmtree(directory, ignore_errors=True)
            if directory.exists():
                # Our own exe is running from inside it; finish after exit.
                scheduled = schedule_self_delete(directory)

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

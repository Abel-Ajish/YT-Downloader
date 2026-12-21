"""Runtime dependency checking and installation for YT-Downloader.

Stdlib-only at import time (tkinter is imported lazily, and only for the
interactive helpers) so this module can act as a preflight check
(``python -m dependency_manager``) even when yt_dlp / the GUI stack are
not installed yet.

Dependencies covered:
  * ``python``     -- interpreter >= MIN_PYTHON (critical, cannot auto-fix)
  * ``yt_dlp``     -- the download engine (critical; pip-installed from
                      source runs, bundled inside the frozen app)
  * ``ffmpeg``     -- merging / audio conversion / thumbnails (optional:
                      the app degrades to Safe Mode without it)
  * ``ffprobe``    -- ships with ffmpeg (optional, same degradation)
  * pip packages required to run from source (customtkinter, Pillow,
    requests) when ``include_python_packages`` is requested.

All install helpers run subprocesses as argument lists (never
``shell=True``), with timeouts, and convert every failure mode
(missing installer binary, timeout, permission error, non-zero exit,
network/pip failure) into an ``InstallResult`` instead of raising.
"""
from __future__ import annotations

import argparse
import importlib
import json
import logging
import os
import platform
import shutil
import site
import subprocess
import sys
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

MIN_PYTHON = (3, 10)

# import name -> pip distribution name
PIP_PACKAGE_MAP = {
    "customtkinter": "customtkinter",
    "PIL": "pillow",
    "requests": "requests",
    "yt_dlp": "yt-dlp",
}

FFMPEG_DOWNLOAD_URL = "https://ffmpeg.org/download.html"

DEFAULT_INSTALL_TIMEOUT = 600   # ffmpeg via winget/apt can be slow
DEFAULT_PIP_TIMEOUT = 300
_PROBE_TIMEOUT = 10


# --------------------------------------------------------------------------
# Result types
# --------------------------------------------------------------------------

@dataclass
class DependencyStatus:
    name: str
    installed: bool
    required: bool = True          # False -> app can degrade and continue
    version: str | None = None
    detail: str = ""
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "installed": self.installed,
            "required": self.required,
            "version": self.version,
            "detail": self.detail,
            "error": self.error,
        }


@dataclass
class InstallResult:
    success: bool
    message: str
    command: list[str] | None = None

    def to_dict(self) -> dict:
        return {"success": self.success, "message": self.message,
                "command": self.command}


@dataclass
class DependencyReport:
    statuses: list[DependencyStatus] = field(default_factory=list)

    @property
    def critical_missing(self) -> list[DependencyStatus]:
        return [s for s in self.statuses if s.required and not s.installed]

    @property
    def optional_missing(self) -> list[DependencyStatus]:
        return [s for s in self.statuses if not s.required and not s.installed]

    @property
    def critical_ok(self) -> bool:
        return not self.critical_missing

    @property
    def all_ok(self) -> bool:
        return self.critical_ok and not self.optional_missing

    def get(self, name: str) -> DependencyStatus | None:
        for status in self.statuses:
            if status.name == name:
                return status
        return None

    def to_dict(self) -> dict:
        return {
            "ok": self.all_ok,
            "critical_ok": self.critical_ok,
            "critical_missing": [s.name for s in self.critical_missing],
            "optional_missing": [s.name for s in self.optional_missing],
            "dependencies": [s.to_dict() for s in self.statuses],
        }


# --------------------------------------------------------------------------
# Small pure helpers (unit-testable without touching the system)
# --------------------------------------------------------------------------

def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _merge_paths(existing: str, extra: str) -> str:
    """Merge two PATH-style strings, de-duplicated, order preserved."""
    seen: list[str] = []
    for part in f"{existing or ''}{os.pathsep}{extra or ''}".split(os.pathsep):
        part = part.strip()
        if part and part not in seen:
            seen.append(part)
    return os.pathsep.join(seen)


def _first_version_token(line: str) -> str | None:
    for token in line.split():
        if token and token[0].isdigit():
            return token
    return None


def _tail(text: str | None, limit: int = 800) -> str:
    text = (text or "").strip()
    return text[-limit:] if len(text) > limit else text


def _import_module(name: str):
    return importlib.import_module(name)


def _refresh_windows_path() -> None:
    """Re-read the system/user PATH from the registry (Windows only).

    winget installs into a directory that is not on the current
    process PATH, so a freshly installed ffmpeg would otherwise stay
    invisible until the app is restarted. Best-effort: never raises.
    """
    if platform.system() != "Windows":
        return
    try:
        import winreg
    except Exception:
        return
    merged = os.environ.get("PATH", "")
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
                                if hive == winreg.HKEY_LOCAL_MACHINE else r"Environment") as key:
                value, _ = winreg.QueryValueEx(key, "Path")
                merged = _merge_paths(merged, str(value))
        except Exception:
            continue
    if merged:
        os.environ["PATH"] = merged


def _probe_version(command: list[str]) -> tuple[str | None, str | None]:
    """Run ``<command> -version``-style probe; return (version, error)."""
    try:
        proc = subprocess.run(command, capture_output=True, text=True,
                              timeout=_PROBE_TIMEOUT)
    except FileNotFoundError:
        return None, f"not executable: {command[0]}"
    except subprocess.TimeoutExpired:
        return None, f"timed out probing {command[0]}"
    except OSError as exc:
        return None, str(exc)
    first_line = ""
    for candidate in (proc.stdout or "", proc.stderr or ""):
        lines = candidate.splitlines()
        if lines:
            first_line = lines[0].strip()
            break
    return _first_version_token(first_line) or (first_line[:80] or None), None


# --------------------------------------------------------------------------
# Checks (never raise)
# --------------------------------------------------------------------------

def check_python(version_info=None) -> DependencyStatus:
    version_info = version_info if version_info is not None else sys.version_info
    installed = tuple(version_info[:2]) >= MIN_PYTHON
    version = ".".join(str(p) for p in version_info[:3])
    required = f".".join(str(p) for p in MIN_PYTHON)
    return DependencyStatus(
        name="python", installed=installed, required=True, version=version,
        detail=f"Python {version}" + ("" if installed else f" (needs >= {required})"),
        error=None if installed else f"Python >= {required} is required, found {version}",
    )


def _check_binary(name: str, required: bool, probe_args=("-version",)) -> DependencyStatus:
    path = shutil.which(name)
    if not path:
        return DependencyStatus(
            name=name, installed=False, required=required,
            detail=f"{name} not found on PATH",
            error=f"{name} is not installed or not on PATH",
        )
    version, error = _probe_version([path, *probe_args])
    if error:
        return DependencyStatus(
            name=name, installed=True, required=required, version=version,
            detail=f"{path} (version probe failed: {error})", error=error)
    return DependencyStatus(name=name, installed=True, required=required,
                            version=version, detail=path)


def check_ffmpeg() -> DependencyStatus:
    return _check_binary("ffmpeg", required=False)


def check_ffprobe() -> DependencyStatus:
    return _check_binary("ffprobe", required=False)


def is_ffmpeg_installed() -> bool:
    return shutil.which("ffmpeg") is not None


def is_ffprobe_installed() -> bool:
    return shutil.which("ffprobe") is not None


def check_yt_dlp(importer=None) -> DependencyStatus:
    importer = importer or _import_module
    try:
        module = importer("yt_dlp")
    except ImportError as exc:
        exe = shutil.which("yt-dlp")
        detail = "yt_dlp Python package is not importable"
        if exe:
            detail += f" (standalone yt-dlp.exe found at {exe}, but the app needs the Python package)"
        return DependencyStatus(name="yt_dlp", installed=False, required=True,
                                detail=detail, error=str(exc))
    except Exception as exc:  # broken install raising something else
        return DependencyStatus(name="yt_dlp", installed=False, required=True,
                                detail="yt_dlp failed to import", error=str(exc))
    version = None
    try:
        version = getattr(module.version, "__version__", None) or getattr(module, "__version__", None)
    except Exception:
        version = None
    return DependencyStatus(name="yt_dlp", installed=True, required=True,
                            version=str(version) if version else None,
                            detail="yt-dlp Python package importable")


def is_yt_dlp_installed() -> bool:
    return check_yt_dlp().installed


def load_yt_dlp():
    """(Re)import yt_dlp after a pip install; return module or None."""
    try:
        _add_user_site_to_path()
        importlib.invalidate_caches()
        sys.modules.pop("yt_dlp", None)
        return _import_module("yt_dlp")
    except Exception as exc:
        logger.warning("yt_dlp still not importable after install attempt: %s", exc)
        return None


def check_python_package(module_name: str, importer=None) -> DependencyStatus:
    importer = importer or _import_module
    distribution = PIP_PACKAGE_MAP.get(module_name, module_name)
    try:
        module = importer(module_name)
    except ImportError as exc:
        return DependencyStatus(
            name=module_name, installed=False, required=True,
            detail=f"pip package '{distribution}' is not importable",
            error=str(exc))
    except Exception as exc:
        return DependencyStatus(name=module_name, installed=False, required=True,
                                detail=f"'{module_name}' failed to import", error=str(exc))
    version = getattr(module, "__version__", None)
    return DependencyStatus(name=module_name, installed=True, required=True,
                            version=str(version) if version else None,
                            detail=f"pip package '{distribution}' importable")


def collect_report(include_python_packages: bool = True,
                   include_yt_dlp: bool = True) -> DependencyReport:
    """Check every dependency. Pure checks only -- installs nothing."""
    statuses = [check_python(), check_ffmpeg(), check_ffprobe()]
    if include_yt_dlp:
        statuses.append(check_yt_dlp())
    if include_python_packages:
        for module_name in PIP_PACKAGE_MAP:
            if module_name == "yt_dlp":
                continue  # already covered above
            statuses.append(check_python_package(module_name))
    return DependencyReport(statuses=statuses)


# --------------------------------------------------------------------------
# Installation (never raises; every failure becomes an InstallResult)
# --------------------------------------------------------------------------

def _run_install_command(command: list[str], timeout: int) -> InstallResult:
    if not command:
        return InstallResult(False, "No installation command available.")
    try:
        logger.info("Running install command: %s", " ".join(command))
        proc = subprocess.run(command, capture_output=True, text=True,
                              timeout=timeout, shell=False)
    except FileNotFoundError:
        return InstallResult(False, f"Installer not found: {command[0]}", list(command))
    except subprocess.TimeoutExpired:
        return InstallResult(False, f"Installation timed out after {timeout}s: {command[0]}",
                             list(command))
    except PermissionError as exc:
        return InstallResult(False, f"Permission denied running {command[0]}: {exc}",
                             list(command))
    except OSError as exc:
        return InstallResult(False, f"Could not run {command[0]}: {exc}", list(command))

    if proc.returncode == 0:
        return InstallResult(True, f"Installed successfully via {command[0]}.", list(command))
    detail = _tail(proc.stderr) or _tail(proc.stdout) or "no output"
    return InstallResult(
        False, f"{command[0]} exited with code {proc.returncode}: {detail}", list(command))


def get_ffmpeg_install_commands() -> list[list[str]]:
    """OS-appropriate ffmpeg install command(s) as argument lists."""
    os_name = platform.system()
    if os_name == "Windows":
        if shutil.which("winget"):
            return [["winget", "install", "--id", "Gyan.FFmpeg", "-e",
                     "--accept-source-agreements", "--accept-package-agreements"]]
        return []
    if os_name == "Darwin":
        if shutil.which("brew"):
            return [["brew", "install", "ffmpeg"]]
        return []
    if os_name == "Linux":
        if shutil.which("apt-get") or shutil.which("apt"):
            apt = "apt-get" if shutil.which("apt-get") else "apt"
            return [["sudo", apt, "update"], ["sudo", apt, "install", "-y", "ffmpeg"]]
        if shutil.which("dnf"):
            return [["sudo", "dnf", "install", "-y", "ffmpeg"]]
        if shutil.which("pacman"):
            return [["sudo", "pacman", "-S", "--noconfirm", "ffmpeg"]]
        return []
    return []


def get_install_command() -> str | None:
    """Back-compat helper: first ffmpeg install command as a string."""
    commands = get_ffmpeg_install_commands()
    return " ".join(commands[0]) if commands else None


def install_ffmpeg(timeout: int = DEFAULT_INSTALL_TIMEOUT) -> tuple[bool, str]:
    """Attempt to install ffmpeg (and thus ffprobe). Never raises."""
    try:
        commands = get_ffmpeg_install_commands()
        if not commands:
            msg = ("No automated installation method found (winget/brew/apt/dnf/pacman "
                   f"missing). Please install FFmpeg manually: {FFMPEG_DOWNLOAD_URL}")
            logger.error(msg)
            return False, msg
        for command in commands:
            result = _run_install_command(command, timeout)
            if not result.success:
                logger.error("FFmpeg install failed: %s", result.message)
                return False, result.message
        _refresh_windows_path()
        if is_ffmpeg_installed():
            logger.info("FFmpeg installed successfully.")
            return True, "FFmpeg installed successfully!"
        msg = ("FFmpeg was installed but is still not on PATH in this session. "
               "Restart YT-Downloader, or add FFmpeg to PATH manually.")
        logger.warning(msg)
        return False, msg
    except Exception as exc:  # last-resort guard: installer must never crash
        logger.exception("Unexpected error installing FFmpeg")
        return False, str(exc)


def _in_virtualenv() -> bool:
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def _pip_install_command(distribution: str) -> list[str]:
    # pip rejects --user inside a venv ("User site-packages are not
    # visible in this virtualenv"), so only use it for system installs.
    command = [sys.executable, "-m", "pip", "install"]
    if not _in_virtualenv():
        command.append("--user")
    command.append(distribution)
    return command


def _add_user_site_to_path() -> None:
    """Make a (possibly newly created) user-site dir importable.

    site.py only puts the user-site directory on sys.path when it already
    exists at startup; if pip just created it, imports would still fail
    until a restart, so add it explicitly. Never raises.
    """
    if is_frozen() or _in_virtualenv():
        return
    try:
        user_site = site.getusersitepackages()
    except Exception:
        return
    def _norm(path: str) -> str:
        return os.path.normcase(os.path.abspath(path))

    if user_site and _norm(user_site) not in {_norm(p) for p in sys.path if p}:
        sys.path.append(user_site)
        importlib.invalidate_caches()


def _pip_install(distribution: str, timeout: int = DEFAULT_PIP_TIMEOUT) -> InstallResult:
    if is_frozen():
        return InstallResult(
            False,
            f"Cannot pip-install '{distribution}' inside the packaged app; "
            "reinstall YT-Downloader instead.")
    command = _pip_install_command(distribution)
    result = _run_install_command(command, timeout)
    if result.success:
        _add_user_site_to_path()
        return result
    # pip itself may be missing on bare/minimal installs: bootstrap once.
    if "No module named pip" in result.message:
        bootstrap = _run_install_command(
            [sys.executable, "-m", "ensurepip", "--default-pip"], timeout)
        if bootstrap.success:
            retry = _run_install_command(command, timeout)
            if retry.success:
                _add_user_site_to_path()
            return retry
        return InstallResult(False, f"pip bootstrap failed: {bootstrap.message}",
                             bootstrap.command)
    return result


def install_yt_dlp(timeout: int = DEFAULT_PIP_TIMEOUT) -> tuple[bool, str]:
    """pip-install yt-dlp (source runs only) and verify the import."""
    try:
        result = _pip_install("yt-dlp", timeout)
        if not result.success:
            return False, result.message
        if check_yt_dlp().installed:
            return True, "yt-dlp installed successfully!"
        return False, ("yt-dlp was installed but is still not importable. "
                       "Restart YT-Downloader and try again.")
    except Exception as exc:
        logger.exception("Unexpected error installing yt-dlp")
        return False, str(exc)


def install_python_package(module_name: str,
                           timeout: int = DEFAULT_PIP_TIMEOUT) -> tuple[bool, str]:
    distribution = PIP_PACKAGE_MAP.get(module_name, module_name)
    try:
        result = _pip_install(distribution, timeout)
        if not result.success:
            return False, result.message
        if check_python_package(module_name).installed:
            return True, f"{distribution} installed successfully!"
        return False, (f"{distribution} was installed but '{module_name}' is still "
                       "not importable. Restart YT-Downloader and try again.")
    except Exception as exc:
        logger.exception("Unexpected error installing %s", distribution)
        return False, str(exc)


def install_missing(report: DependencyReport | None = None,
                    log=None,
                    ffmpeg_timeout: int = DEFAULT_INSTALL_TIMEOUT,
                    pip_timeout: int = DEFAULT_PIP_TIMEOUT) -> dict[str, InstallResult]:
    """Install everything installable that *report* says is missing.

    Worker-thread safe (no UI calls). Never raises. Python-version
    problems are reported, not "installed". ffmpeg/ffprobe share one
    ffmpeg installation.
    """
    def _log(message: str) -> None:
        try:
            if log:
                log(message)
            else:
                logger.info(message)
        except Exception:
            pass

    results: dict[str, InstallResult] = {}
    try:
        report = report or collect_report()
    except Exception as exc:
        logger.exception("Dependency check failed before install")
        return {"check": InstallResult(False, f"Dependency check failed: {exc}")}

    ffmpeg_wanted = any(
        s.name in ("ffmpeg", "ffprobe") and not s.installed for s in report.statuses)

    for status in report.statuses:
        if status.installed:
            continue
        try:
            if status.name == "python":
                results[status.name] = InstallResult(
                    False, status.error or "Python version is too old; please upgrade Python.")
            elif status.name in ("ffmpeg", "ffprobe"):
                if ffmpeg_wanted and "ffmpeg" not in results:
                    _log("Installing FFmpeg…")
                    ok, message = install_ffmpeg(timeout=ffmpeg_timeout)
                    results["ffmpeg"] = InstallResult(ok, message)
                    _log(message)
                    ffmpeg_wanted = False
            elif status.name == "yt_dlp":
                _log("Installing yt-dlp via pip…")
                ok, message = install_yt_dlp(timeout=pip_timeout)
                results[status.name] = InstallResult(ok, message)
                _log(message)
            elif status.name in PIP_PACKAGE_MAP:
                _log(f"Installing {PIP_PACKAGE_MAP[status.name]} via pip…")
                ok, message = install_python_package(status.name, timeout=pip_timeout)
                results[status.name] = InstallResult(ok, message)
                _log(message)
        except Exception as exc:  # one dep failing must not stop the rest
            logger.exception("Installing %s failed unexpectedly", status.name)
            results[status.name] = InstallResult(False, str(exc))
    return results


def ensure_headless_dependencies(install: bool = False, log=None,
                                 ffmpeg_timeout: int = DEFAULT_INSTALL_TIMEOUT,
                                 pip_timeout: int = DEFAULT_PIP_TIMEOUT) -> DependencyReport:
    """Headless preflight for the CLI: report, optionally install, re-report."""
    def _print(message: str) -> None:
        if log:
            try:
                log(message)
                return
            except Exception:
                pass
        print(message)

    report = collect_report()
    for status in report.statuses:
        _print(f"{'OK  ' if status.installed else 'MISS'} {status.name}: {status.detail}")
    if install and not report.all_ok:
        install_missing(report, log=_print,
                        ffmpeg_timeout=ffmpeg_timeout, pip_timeout=pip_timeout)
        report = collect_report()
        for status in report.statuses:
            _print(f"{'OK  ' if status.installed else 'MISS'} {status.name}: {status.detail}")
    return report


# --------------------------------------------------------------------------
# Back-compat facade
# --------------------------------------------------------------------------

class DependencyManager:
    is_ffmpeg_installed = staticmethod(is_ffmpeg_installed)
    is_ffprobe_installed = staticmethod(is_ffprobe_installed)
    is_yt_dlp_installed = staticmethod(is_yt_dlp_installed)
    get_install_command = staticmethod(get_install_command)
    get_ffmpeg_install_commands = staticmethod(get_ffmpeg_install_commands)
    install_ffmpeg = staticmethod(install_ffmpeg)
    install_yt_dlp = staticmethod(install_yt_dlp)
    check_all = staticmethod(collect_report)


# --------------------------------------------------------------------------
# Interactive (GUI) entry point -- legacy semantics, never raises.
# Blocks while prompting/installing, so call it from a worker thread with
# dialogs marshalled to the UI thread, or accept the startup freeze.
# Returns True when the app can run (ffmpeg missing = degraded, allowed),
# False only when a critical dependency is missing and unfixable/declined.
# --------------------------------------------------------------------------

def _messagebox():
    try:
        from tkinter import messagebox
        return messagebox
    except Exception:
        return None


def check_dependencies(parent_window=None, interactive: bool | None = None) -> bool:
    try:
        return _check_dependencies_inner(parent_window, interactive)
    except Exception as exc:  # never let dependency checks crash the app
        logger.exception("Dependency check failed unexpectedly")
        try:
            mb = _messagebox()
            if mb is not None and parent_window is not None:
                mb.showerror("Dependency Error",
                             f"Dependency check failed:\n{exc}", parent=parent_window)
        except Exception:
            pass
        return False


def _check_dependencies_inner(parent_window, interactive) -> bool:
    report = collect_report()
    if report.all_ok:
        return True

    if interactive is None:
        interactive = parent_window is not None
    if not interactive:
        for status in report.critical_missing:
            logger.error("Missing critical dependency %s: %s", status.name, status.error or status.detail)
        for status in report.optional_missing:
            logger.warning("Missing optional dependency %s: %s", status.name, status.detail)
        return report.critical_ok

    mb = _messagebox()
    if mb is None:
        return report.critical_ok

    # Python too old: nothing we can install for the user.
    python_status = report.get("python")
    if python_status is not None and not python_status.installed:
        mb.showerror("Python Too Old",
                     f"{python_status.error}\n\nPlease install a newer Python and relaunch.",
                     parent=parent_window)
        return False

    critical_missing = report.critical_missing
    if critical_missing:
        names = ", ".join(s.name for s in critical_missing)
        if not mb.askyesno("Missing Dependencies",
                           f"The following required components are missing: {names}.\n\n"
                           "Would you like to attempt an automated installation?",
                           parent=parent_window):
            mb.showerror("Missing Dependencies",
                         "YT-Downloader cannot run without: " + names + "\n\n"
                         "Install them (e.g. `pip install -r requirements.txt`) and relaunch.",
                         parent=parent_window)
            return False
        results = install_missing(report,
                                  log=lambda m: logger.info(m))
        failed = [name for name, r in results.items() if not r.success]
        if failed:
            mb.showerror("Installation Failed",
                         "Could not install: " + ", ".join(failed) + "\n\n"
                         "Please install the missing dependencies manually and relaunch.",
                         parent=parent_window)
            return False
        mb.showinfo("Dependencies Installed",
                    "All required dependencies were installed successfully.",
                    parent=parent_window)
        report = collect_report()
        if not report.critical_ok:
            return False

    # Optional: ffmpeg/ffprobe (Safe Mode covers a decline/failure).
    optional_missing = report.optional_missing
    if optional_missing:
        names = ", ".join(s.name for s in optional_missing)
        if mb.askyesno("Missing Dependency",
                       f"{names} is missing, which is required for high-quality video "
                       "merging and audio conversion.\n\n"
                       "Would you like to attempt an automated installation?",
                       parent=parent_window):
            ok, message = install_ffmpeg()
            if ok:
                mb.showinfo("Success", message, parent=parent_window)
            else:
                mb.showerror("Installation Failed",
                             f"Automated installation failed:\n{message}\n\n"
                             "The app will continue in Safe Mode; some features "
                             "may not work correctly without FFmpeg.",
                             parent=parent_window)
        else:
            mb.showwarning("Warning",
                           "Some features may not work correctly without FFmpeg "
                           "(Safe Mode). You can install it later at any time.",
                           parent=parent_window)
    return report.critical_ok


# --------------------------------------------------------------------------
# Preflight CLI:  python -m dependency_manager [--check] [--install-missing] [--json]
# Exit 0 = critical deps present (ffmpeg missing is a warning), 1 = critical missing.
# --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check (and optionally install) YT-Downloader dependencies")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true",
                       help="only report status (default)")
    group.add_argument("--install-missing", action="store_true",
                       help="attempt to install missing dependencies")
    parser.add_argument("--json", action="store_true", help="emit JSON report")
    args = parser.parse_args(argv)

    try:
        if args.install_missing:
            # JSON mode must emit only JSON on stdout: silence progress text.
            report = ensure_headless_dependencies(
                install=True, log=(lambda _msg: None) if args.json else print)
        else:
            report = collect_report()
            if not args.json:
                for status in report.statuses:
                    print(f"{'OK  ' if status.installed else 'MISS'} "
                          f"{status.name}: {status.detail}")
    except Exception as exc:
        logger.exception("dependency_manager CLI failed")
        if args.json:
            print(json.dumps({"ok": False, "critical_ok": False, "error": str(exc)}))
        else:
            print(f"Dependency check failed: {exc}")
        return 1

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    return 0 if report.critical_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

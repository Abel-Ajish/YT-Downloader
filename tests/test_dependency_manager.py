"""Tests for dependency_manager: checks, installs, error handling, CLI.

Everything external is mocked (subprocess, PATH lookup, platform,
importer, messagebox) -- no real pip/winget/network calls.
"""
import subprocess
import types
from unittest.mock import Mock, patch

import dependency_manager as dm


def status(name, installed, required=True, version=None, detail="", error=None):
    return dm.DependencyStatus(name=name, installed=installed, required=required,
                               version=version, detail=detail, error=error)


def completed(returncode=0, stdout="", stderr=""):
    return types.SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


def report_with(*statuses):
    return dm.DependencyReport(statuses=list(statuses))


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def test_merge_paths_dedupes_and_drops_blanks():
    # Platform-native names only: Windows drive paths contain ':' which is
    # the separator on Linux/macOS and would split spuriously there.
    sep = dm.os.pathsep
    import os as _os
    alpha = _os.path.join("alpha", "one")
    beta = _os.path.join("beta", "two")
    gamma = _os.path.join("gamma", "three")
    merged = dm._merge_paths(f"{alpha}{sep}{beta}", f"{beta}{sep}{sep}{gamma}")
    assert merged.split(sep) == [alpha, beta, gamma]


def test_first_version_token():
    assert dm._first_version_token("ffmpeg version 9.0.2-full_build Copyright") == "9.0.2-full_build"
    assert dm._first_version_token("no digits here") is None


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------

def test_check_python_ok_and_too_old():
    assert dm.check_python((3, 12, 1)).installed is True
    too_old = dm.check_python((3, 9, 18))
    assert too_old.installed is False
    assert too_old.required is True
    assert "3.10" in too_old.error


def test_check_binary_missing_and_present():
    with patch("dependency_manager.shutil.which", return_value=None):
        missing = dm.check_ffmpeg()
    assert missing.installed is False
    assert missing.required is False  # ffmpeg degrades to Safe Mode

    with patch("dependency_manager.shutil.which", return_value="/usr/bin/ffmpeg"), \
            patch("dependency_manager.subprocess.run",
                  return_value=completed(stdout="ffmpeg version 7.1\n")) as run:
        present = dm.check_ffmpeg()
    assert present.installed is True
    assert present.version == "7.1"
    assert run.call_args.args[0] == ["/usr/bin/ffmpeg", "-version"]


def test_probe_version_timeout_is_reported_not_raised():
    with patch("dependency_manager.subprocess.run",
               side_effect=subprocess.TimeoutExpired(cmd="ffmpeg", timeout=10)):
        version, error = dm._probe_version(["ffmpeg", "-version"])
    assert version is None
    assert "timed out" in error


def test_check_yt_dlp_importable():
    fake = types.SimpleNamespace(version=types.SimpleNamespace(__version__="2026.01.01"))
    result = dm.check_yt_dlp(importer=lambda name: fake)
    assert result.installed is True
    assert result.version == "2026.01.01"


def test_check_yt_dlp_missing_mentions_standalone_exe():
    def importer(name):
        raise ImportError("No module named 'yt_dlp'")
    with patch("dependency_manager.shutil.which", return_value="C:\\tools\\yt-dlp.exe"):
        result = dm.check_yt_dlp(importer=importer)
    assert result.installed is False
    assert result.required is True
    assert "yt-dlp.exe" in result.detail


def test_check_yt_dlp_unexpected_import_error_does_not_raise():
    def importer(name):
        raise RuntimeError("broken native extension")
    result = dm.check_yt_dlp(importer=importer)
    assert result.installed is False
    assert "broken" in result.error


def test_check_python_package_missing_and_present():
    def missing_importer(name):
        raise ImportError("No module named 'customtkinter'")
    result = dm.check_python_package("customtkinter", importer=missing_importer)
    assert result.installed is False
    assert "customtkinter" in result.detail

    fake = types.SimpleNamespace(__version__="5.2.2")
    ok = dm.check_python_package("customtkinter", importer=lambda n: fake)
    assert ok.installed is True and ok.version == "5.2.2"


# ---------------------------------------------------------------------------
# Report aggregation
# ---------------------------------------------------------------------------

def test_report_classification_and_dict():
    report = report_with(
        status("python", True),
        status("yt_dlp", False),
        status("ffmpeg", False, required=False),
    )
    assert report.critical_ok is False
    assert report.all_ok is False
    assert [s.name for s in report.critical_missing] == ["yt_dlp"]
    assert [s.name for s in report.optional_missing] == ["ffmpeg"]
    data = report.to_dict()
    assert data["critical_missing"] == ["yt_dlp"]
    assert data["optional_missing"] == ["ffmpeg"]
    assert report.get("ffmpeg").name == "ffmpeg"


def test_report_ffmpeg_missing_alone_is_critical_ok():
    report = report_with(status("python", True), status("yt_dlp", True),
                         status("ffmpeg", False, required=False))
    assert report.critical_ok is True
    assert report.all_ok is False


def test_collect_report_shape_real_env():
    # Environment-dependent installed flags; shape must always be sane.
    report = dm.collect_report()
    names = {s.name for s in report.statuses}
    assert {"python", "ffmpeg", "ffprobe", "yt_dlp"} <= names
    assert isinstance(report.to_dict()["dependencies"], list)


# ---------------------------------------------------------------------------
# FFmpeg install command selection (argument lists, never shell strings)
# ---------------------------------------------------------------------------

def test_ffmpeg_commands_windows_winget():
    with patch("dependency_manager.platform.system", return_value="Windows"), \
            patch("dependency_manager.shutil.which", return_value="C:\\winget.exe"):
        commands = dm.get_ffmpeg_install_commands()
        install_command = dm.get_install_command()
    assert commands == [["winget", "install", "--id", "Gyan.FFmpeg", "-e",
                         "--accept-source-agreements", "--accept-package-agreements"]]
    assert all(isinstance(c, list) for c in commands)
    assert install_command.startswith("winget install")


def test_ffmpeg_commands_linux_apt_and_missing_managers():
    with patch("dependency_manager.platform.system", return_value="Linux"), \
            patch("dependency_manager.shutil.which",
                  side_effect=lambda n: "/usr/bin/apt-get" if n in ("apt-get", "apt") else None):
        commands = dm.get_ffmpeg_install_commands()
    assert commands == [["sudo", "apt-get", "update"],
                        ["sudo", "apt-get", "install", "-y", "ffmpeg"]]

    with patch("dependency_manager.platform.system", return_value="Linux"), \
            patch("dependency_manager.shutil.which", return_value=None):
        assert dm.get_ffmpeg_install_commands() == []

    with patch("dependency_manager.platform.system", return_value="Windows"), \
            patch("dependency_manager.shutil.which", return_value=None):
        assert dm.get_ffmpeg_install_commands() == []
        assert dm.get_install_command() is None


# ---------------------------------------------------------------------------
# FFmpeg installation -- success and every failure mode
# ---------------------------------------------------------------------------

def test_install_ffmpeg_success_verifies_and_uses_no_shell():
    which_calls = iter(["C:\\winget.exe", "C:\\ffmpeg.exe"])
    with patch("dependency_manager.platform.system", return_value="Windows"), \
            patch("dependency_manager.shutil.which", side_effect=lambda n: next(which_calls)), \
            patch("dependency_manager._refresh_windows_path", return_value=None), \
            patch("dependency_manager.subprocess.run", return_value=completed()) as run:
        ok, message = dm.install_ffmpeg()
    assert ok is True
    assert "successfully" in message
    assert run.call_args.kwargs.get("shell", False) is False
    assert isinstance(run.call_args.args[0], list)


def test_install_ffmpeg_no_installer_available():
    with patch("dependency_manager.platform.system", return_value="Windows"), \
            patch("dependency_manager.shutil.which", return_value=None):
        ok, message = dm.install_ffmpeg()
    assert ok is False
    assert "manually" in message
    assert dm.FFMPEG_DOWNLOAD_URL in message


def test_install_ffmpeg_nonzero_exit_reports_stderr_tail():
    with patch("dependency_manager.platform.system", return_value="Windows"), \
            patch("dependency_manager.shutil.which", return_value="winget"), \
            patch("dependency_manager.subprocess.run",
                  return_value=completed(returncode=3, stderr="package not found")):
        ok, message = dm.install_ffmpeg()
    assert ok is False
    assert "code 3" in message and "package not found" in message


def test_install_ffmpeg_timeout_and_missing_binary():
    with patch("dependency_manager.platform.system", return_value="Windows"), \
            patch("dependency_manager.shutil.which", return_value="winget"), \
            patch("dependency_manager.subprocess.run",
                  side_effect=subprocess.TimeoutExpired(cmd="winget", timeout=5)):
        ok, message = dm.install_ffmpeg(timeout=5)
    assert ok is False and "timed out" in message

    with patch("dependency_manager.platform.system", return_value="Windows"), \
            patch("dependency_manager.shutil.which", return_value="winget"), \
            patch("dependency_manager.subprocess.run", side_effect=FileNotFoundError):
        ok, message = dm.install_ffmpeg()
    assert ok is False and "not found: winget" in message


def test_install_ffmpeg_installed_but_not_on_path():
    which_calls = iter(["winget", None])  # winget found, ffmpeg still not on PATH
    with patch("dependency_manager.platform.system", return_value="Windows"), \
            patch("dependency_manager.shutil.which", side_effect=lambda n: next(which_calls)), \
            patch("dependency_manager._refresh_windows_path", return_value=None), \
            patch("dependency_manager.subprocess.run", return_value=completed()):
        ok, message = dm.install_ffmpeg()
    assert ok is False
    assert "not on PATH" in message


# ---------------------------------------------------------------------------
# pip installs (yt-dlp and friends)
# ---------------------------------------------------------------------------

def test_pip_install_refused_when_frozen():
    with patch("dependency_manager.is_frozen", return_value=True), \
            patch("dependency_manager.subprocess.run") as run:
        result = dm._pip_install("yt-dlp")
    assert result.success is False
    assert "packaged app" in result.message
    run.assert_not_called()


def test_pip_install_bootstraps_missing_pip_then_retries():
    with patch("dependency_manager.is_frozen", return_value=False), \
            patch("dependency_manager.sys.executable", "python.exe"), \
            patch("dependency_manager.subprocess.run", side_effect=[
                completed(returncode=1, stderr="No module named pip"),
                completed(returncode=0),   # ensurepip
                completed(returncode=0),   # pip install retry
            ]) as run:
        result = dm._pip_install("yt-dlp")
    assert result.success is True
    commands = [c.args[0] for c in run.call_args_list]
    assert any("ensurepip" in cmd for cmd in commands)
    assert commands[-1] == ["python.exe", "-m", "pip", "install", "--user", "yt-dlp"]


def test_pip_install_network_failure_is_result_not_exception():
    with patch("dependency_manager.is_frozen", return_value=False), \
            patch("dependency_manager.sys.executable", "python.exe"), \
            patch("dependency_manager.subprocess.run",
                  return_value=completed(returncode=1, stderr="Connection refused")):
        result = dm._pip_install("yt-dlp")
    assert result.success is False
    assert "Connection refused" in result.message


def test_install_yt_dlp_success_verifies_import():
    with patch("dependency_manager._pip_install",
               return_value=dm.InstallResult(True, "ok")), \
            patch("dependency_manager.check_yt_dlp",
                  return_value=status("yt_dlp", True)):
        ok, message = dm.install_yt_dlp()
    assert ok is True


def test_install_yt_dlp_import_still_broken_after_install():
    with patch("dependency_manager._pip_install",
               return_value=dm.InstallResult(True, "ok")), \
            patch("dependency_manager.check_yt_dlp",
                  return_value=status("yt_dlp", False)):
        ok, message = dm.install_yt_dlp()
    assert ok is False
    assert "not importable" in message


# ---------------------------------------------------------------------------
# install_missing orchestration
# ---------------------------------------------------------------------------

def test_install_missing_installs_ffmpeg_once_for_ffmpeg_and_ffprobe():
    report = report_with(
        status("python", True),
        status("ffmpeg", False, required=False),
        status("ffprobe", False, required=False),
        status("yt_dlp", True),
    )
    with patch("dependency_manager.install_ffmpeg", return_value=(True, "done")) as ffmpeg:
        results = dm.install_missing(report)
    ffmpeg.assert_called_once()
    assert results["ffmpeg"].success is True
    assert "ffprobe" not in results


def test_install_missing_never_raises_and_continues_after_failure():
    report = report_with(
        status("python", False),
        status("yt_dlp", False),
        status("requests", False),
    )
    with patch("dependency_manager.install_yt_dlp", side_effect=RuntimeError("boom")), \
            patch("dependency_manager.install_python_package",
                  return_value=(True, "ok")):
        results = dm.install_missing(report)
    assert results["python"].success is False
    assert results["yt_dlp"].success is False and "boom" in results["yt_dlp"].message
    assert results["requests"].success is True


def test_ensure_headless_dependencies_installs_and_rereports():
    missing = report_with(status("python", True), status("yt_dlp", False))
    ok_report = report_with(status("python", True), status("yt_dlp", True))
    logged = []
    with patch("dependency_manager.collect_report", side_effect=[missing, ok_report]), \
            patch("dependency_manager.install_missing", return_value={}) as install:
        report = dm.ensure_headless_dependencies(install=True, log=logged.append)
    install.assert_called_once()
    assert report.critical_ok is True
    assert any("yt_dlp" in line for line in logged)


# ---------------------------------------------------------------------------
# Interactive check_dependencies (legacy GUI entry point)
# ---------------------------------------------------------------------------

def _fake_mb(askyesno=True):
    mb = Mock()
    mb.askyesno = Mock(return_value=askyesno)
    return mb


def _ok_report(**overrides):
    base = {"python": True, "yt_dlp": True, "ffmpeg": True, "ffprobe": True}
    base.update(overrides)
    return report_with(*[status(n, v, required=(n not in ("ffmpeg", "ffprobe")))
                         for n, v in base.items()])


def test_check_dependencies_all_present_is_silent():
    with patch("dependency_manager.collect_report", return_value=_ok_report()), \
            patch("dependency_manager._messagebox", return_value=_fake_mb()) as mb_getter:
        assert dm.check_dependencies(parent_window=object()) is True
    mb_getter.assert_not_called()


def test_check_dependencies_critical_declined_is_false():
    with patch("dependency_manager.collect_report",
               return_value=_ok_report(yt_dlp=False)), \
            patch("dependency_manager._messagebox", return_value=_fake_mb(askyesno=False)):
        assert dm.check_dependencies(parent_window=object()) is False


def test_check_dependencies_critical_accepted_and_installed_is_true():
    with patch("dependency_manager.collect_report",
               side_effect=[_ok_report(yt_dlp=False), _ok_report()]), \
            patch("dependency_manager._messagebox", return_value=_fake_mb(askyesno=True)), \
            patch("dependency_manager.install_missing",
                  return_value={"yt_dlp": dm.InstallResult(True, "ok")}):
        assert dm.check_dependencies(parent_window=object()) is True


def test_check_dependencies_python_too_old_never_attempts_install():
    with patch("dependency_manager.collect_report",
               return_value=_ok_report(python=False)), \
            patch("dependency_manager._messagebox", return_value=_fake_mb()), \
            patch("dependency_manager.install_missing") as install:
        assert dm.check_dependencies(parent_window=object()) is False
    install.assert_not_called()


def test_check_dependencies_ffmpeg_declined_still_true_with_warning():
    mb = _fake_mb(askyesno=False)
    with patch("dependency_manager.collect_report",
               return_value=_ok_report(ffmpeg=False, ffprobe=False)), \
            patch("dependency_manager._messagebox", return_value=mb):
        assert dm.check_dependencies(parent_window=object()) is True
    mb.showwarning.assert_called_once()


def test_check_dependencies_ffmpeg_install_failure_degrades_not_blocks():
    mb = _fake_mb(askyesno=True)
    with patch("dependency_manager.collect_report",
               return_value=_ok_report(ffmpeg=False)), \
            patch("dependency_manager._messagebox", return_value=mb), \
            patch("dependency_manager.install_ffmpeg", return_value=(False, "boom")):
        assert dm.check_dependencies(parent_window=object()) is True
    mb.showerror.assert_called_once()


def test_check_dependencies_headless_returns_critical_ok_without_dialogs():
    with patch("dependency_manager.collect_report",
               return_value=_ok_report(ffmpeg=False)), \
            patch("dependency_manager._messagebox") as mb_getter:
        assert dm.check_dependencies(parent_window=None) is True
        assert dm.check_dependencies(parent_window=None, interactive=False) is True
    mb_getter.assert_not_called()


def test_check_dependencies_swallows_unexpected_exceptions():
    with patch("dependency_manager.collect_report", side_effect=RuntimeError("kaput")), \
            patch("dependency_manager._messagebox", return_value=Mock()):
        assert dm.check_dependencies(parent_window=object()) is False


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def test_cli_check_json_exit_codes(capsys):
    with patch("dependency_manager.collect_report", return_value=_ok_report()):
        assert dm.main(["--check", "--json"]) == 0
    assert "yt_dlp" in capsys.readouterr().out

    with patch("dependency_manager.collect_report",
               return_value=_ok_report(yt_dlp=False)):
        assert dm.main(["--check", "--json"]) == 1
    capsys.readouterr()


def test_cli_install_missing_exit_zero_and_ffmpeg_warning_only(capsys):
    with patch("dependency_manager.ensure_headless_dependencies",
               return_value=_ok_report(ffmpeg=False)) as ensure:
        assert dm.main(["--install-missing"]) == 0  # degraded is not failure
    ensure.assert_called_once()
    assert ensure.call_args.kwargs.get("install") is True or ensure.call_args[1].get("install") is True


def test_pip_command_omits_user_flag_inside_virtualenv():
    # pip rejects --user in a venv ("User site-packages are not visible").
    with patch.object(dm.sys, "prefix", "/fake/venv"), \
            patch.object(dm.sys, "base_prefix", "/fake/base"), \
            patch.object(dm.sys, "executable", "python.exe"):
        assert dm._pip_install_command("yt-dlp") == [
            "python.exe", "-m", "pip", "install", "yt-dlp"]
    with patch.object(dm.sys, "prefix", "/fake/base"), \
            patch.object(dm.sys, "base_prefix", "/fake/base"), \
            patch.object(dm.sys, "executable", "python.exe"):
        assert dm._pip_install_command("yt-dlp") == [
            "python.exe", "-m", "pip", "install", "--user", "yt-dlp"]


def test_add_user_site_to_path_when_missing():
    fake_site = "/fake-user-site-xyz"
    assert fake_site not in dm.sys.path
    try:
        with patch("dependency_manager.site.getusersitepackages",
                   return_value=fake_site):
            dm._add_user_site_to_path()
        assert fake_site in dm.sys.path
        # Idempotent: a second call does not append a duplicate.
        with patch("dependency_manager.site.getusersitepackages",
                   return_value=fake_site):
            dm._add_user_site_to_path()
        assert dm.sys.path.count(fake_site) == 1
    finally:
        while fake_site in dm.sys.path:
            dm.sys.path.remove(fake_site)


def test_add_user_site_to_path_ignores_equivalent_variant():
    fake_site = "/fake-user-site-variant"
    variant = fake_site + "/"  # same dir, different string form
    dm.sys.path.append(variant)
    try:
        with patch("dependency_manager.site.getusersitepackages",
                   return_value=fake_site):
            dm._add_user_site_to_path()
        assert fake_site not in dm.sys.path
    finally:
        while variant in dm.sys.path:
            dm.sys.path.remove(variant)


def test_cli_install_missing_json_is_pure_json(capsys):
    import json as _json
    with patch("dependency_manager.ensure_headless_dependencies",
               return_value=_ok_report()) as ensure:
        assert dm.main(["--install-missing", "--json"]) == 0
    out = capsys.readouterr().out
    parsed = _json.loads(out)  # whole stdout must be one JSON document
    assert parsed["ok"] is True
    # The progress logger passed in JSON mode must stay silent.
    log = ensure.call_args.kwargs.get("log")
    if log is None:
        log = ensure.call_args[1].get("log")
    assert log is not None
    log("should not appear")
    assert "should not appear" not in capsys.readouterr().out


def test_dependency_manager_facade_delegates():
    with patch("dependency_manager.shutil.which", return_value="ffmpeg"):
        assert dm.DependencyManager.is_ffmpeg_installed() is True
    assert dm.DependencyManager.check_all is dm.collect_report

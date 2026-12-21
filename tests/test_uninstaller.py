"""Tests for uninstaller.schedule_self_delete (mocked Popen, no real runs)."""
from pathlib import Path
from unittest.mock import patch

import uninstaller


def test_schedule_self_delete_writes_batch_and_launches_detached(tmp_path):
    captured = {}

    def fake_popen(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        captured["script"] = Path(args[2]).read_text(encoding="utf-8")
        return None

    directory = tmp_path / "YTDownloader"
    with patch("uninstaller.platform.system", return_value="Windows"), \
            patch("uninstaller.subprocess.Popen", side_effect=fake_popen):
        assert uninstaller.schedule_self_delete(directory) is True

    bat_path = Path(captured["args"][2])
    try:
        # Real batch file (not an inline cmd /c string), launched via COMSPEC.
        assert captured["args"][1] == "/c"
        assert bat_path.suffix == ".bat"
        assert 'rmdir /s /q "%_uninstall_dir%"' in captured["script"]
        assert "GEQ 60" in captured["script"]  # bounded wait
        # No pipes (they hang in a detached process): tasklist goes to a
        # file and ping provides the sleep (timeout needs a console).
        assert "%_pid_check_file%" in captured["script"]
        assert "ping -n 2" in captured["script"]
        assert "|" not in captured["script"]
        # Must not run inside the directory being deleted (would lock it).
        assert captured["kwargs"]["cwd"] == str(directory.parent)
        assert captured["kwargs"]["creationflags"] & 0x00000008  # DETACHED_PROCESS
        assert captured["kwargs"]["env"]["_uninstall_dir"] == str(directory)
        assert captured["kwargs"]["env"]["_uninstaller_pid"].isdigit()
    finally:
        bat_path.unlink(missing_ok=True)


def test_schedule_self_delete_failure_cleans_up_and_returns_false(tmp_path):
    seen = {}

    def failing_popen(args, **kwargs):
        seen["bat"] = Path(args[2])
        seen["pid_file"] = Path(kwargs["env"]["_pid_check_file"])
        raise OSError("cannot spawn")

    with patch("uninstaller.platform.system", return_value="Windows"), \
            patch("uninstaller.subprocess.Popen", side_effect=failing_popen):
        assert uninstaller.schedule_self_delete(tmp_path / "app") is False
    assert not seen["bat"].exists()
    assert not seen["pid_file"].exists()  # failure path cleans both temp files


def test_schedule_self_delete_non_windows_is_noop(tmp_path):
    with patch("uninstaller.platform.system", return_value="Linux"), \
            patch("uninstaller.subprocess.Popen") as popen:
        assert uninstaller.schedule_self_delete(tmp_path / "app") is False
    popen.assert_not_called()

"""Tests for theme_manager.py — preset theme generation and loading."""

import json
import pathlib
import pytest

import theme_manager as tm


def test_available_themes_returns_six():
    """All 6 preset themes are listed."""
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    assert mgr.available_themes() == ["indigo", "teal", "amber", "rose", "emerald", "slate"]


def test_available_modes_returns_two():
    """Both light and dark modes are supported."""
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    assert mgr.available_modes() == ["light", "dark"]


def test_generate_theme_json_light_returns_correct_primary():
    """Indigo light should produce the expected CTk JSON with primary accent."""
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    j = mgr.generate_theme_json("indigo", "light")
    assert j["CTkButton"]["fg_color"] == ["#5B4AE0"]
    assert j["CTk"]["fg_color"] == ["#F4F5F7"]
    assert j["CTkProgressBar"]["progress_color"] == ["#5B4AE0"]


def test_generate_theme_json_dark_returns_correct_primary():
    """Indigo dark should return the dark accent."""
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    j = mgr.generate_theme_json("indigo", "dark")
    assert j["CTkButton"]["fg_color"] == ["#A9A6FF"]
    assert j["CTk"]["fg_color"] == ["#0E0E14"]


def test_generate_theme_json_unknown_theme_raises():
    """Unknown theme_id should raise ValueError."""
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    with pytest.raises(ValueError):
        mgr.generate_theme_json("nonexistent", "light")


def test_generate_theme_json_returns_ctk_schema():
    """The generated dict must be a valid CTk theme JSON (token → [value])."""
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    j = mgr.generate_theme_json("teal", "light")
    assert "CTk" in j
    assert "CTkButton" in j
    assert "CTkFrame" in j
    assert "CTkEntry" in j
    assert "CTkProgressBar" in j
    for token, props in j.items():
        for fg_key, values in props.items():
            assert isinstance(values, list)
            assert len(values) == 1


def test_load_theme_writes_file_and_returns_true(tmp_path, monkeypatch):
    """load_theme should write a JSON file and return True."""
    monkeypatch.setattr(pathlib.Path, "home", lambda: tmp_path)
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    mgr.theme_dir = tmp_path / ".yt_downloader" / "themes"
    mgr.theme_dir.mkdir(parents=True, exist_ok=True)
    mgr._loaded_path = None
    ok = mgr.load_theme("indigo", "light")
    assert ok is True
    target = mgr.theme_dir / "indigo-light.json"
    assert target.exists()
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["CTkButton"]["fg_color"] == ["#5B4AE0"]


def test_load_theme_unknown_returns_false(tmp_path, monkeypatch):
    """load_theme should return False for unknown theme_id."""
    monkeypatch.setattr(pathlib.Path, "home", lambda: tmp_path)
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    mgr.theme_dir = tmp_path / ".yt_downloader" / "themes"
    mgr.theme_dir.mkdir(parents=True, exist_ok=True)
    mgr._loaded_path = None
    ok = mgr.load_theme("nonexistent", "light")
    assert ok is False


def test_apply_theme_noop_when_already_loaded(tmp_path, monkeypatch):
    """apply_theme should be a no-op (return True) when theme already loaded."""
    monkeypatch.setattr(pathlib.Path, "home", lambda: tmp_path)
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    mgr.theme_dir = tmp_path / ".yt_downloader" / "themes"
    mgr.theme_dir.mkdir(parents=True, exist_ok=True)
    mgr._loaded_path = str(mgr.theme_dir / "indigo-light.json")
    ok = mgr.apply_theme("indigo", "light")
    assert ok is True


def test_auto_load_saved_theme_defaults(tmp_path, monkeypatch):
    """auto_load_saved_theme should default to indigo/light when settings missing."""
    monkeypatch.setattr(pathlib.Path, "home", lambda: tmp_path)
    class FakeSettings:
        def __init__(self):
            self._s = {}
        def get(self, key, default=None):
            return self._s.get(key, default)
        def save_settings(self, s):
            self._s.update(s)
    fs = FakeSettings()
    ok = tm.auto_load_saved_theme(fs)
    assert ok is True
    assert fs.get("theme_id") == "indigo"
    assert fs.get("theme_mode") == "light"
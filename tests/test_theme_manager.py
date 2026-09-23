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
    """Both light and dark modes (light/dark) are supported."""
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    assert mgr.available_modes() == ["light", "dark"]


def test_generate_theme_json_light_returns_correct_primary():
    """Indigo light should produce the expected CTk JSON with primary accent."""
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    j = mgr.generate_theme_json("indigo")
    # Indigo light is first element, dark is second
    assert j["CTkButton"]["fg_color"][0] == "#5B4AE0"
    assert j["CTk"]["fg_color"][0] == "#F4F5F7"
    assert j["CTkProgressBar"]["progress_color"][0] == "#5B4AE0"


def test_generate_theme_json_dark_returns_correct_primary():
    """Indigo dark should return the dark accent."""
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    j = mgr.generate_theme_json("indigo")
    # Indigo dark is second element
    assert j["CTkButton"]["fg_color"][1] == "#A9A6FF"
    assert j["CTk"]["fg_color"][1] == "#0E0E14"


def test_generate_theme_json_unknown_theme_raises():
    """Unknown theme_id should raise ValueError."""
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    with pytest.raises(ValueError):
        mgr.generate_theme_json("nonexistent")


def test_generate_theme_json_returns_ctk_schema():
    """The generated dict must be a valid CTk theme JSON (token -> {prop: value}).
    Core CTk widgets must have at least one element for color properties.
    """
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    j = mgr.generate_theme_json("teal")
    # Validate the existence of key widgets
    for widget in ["CTk", "CTkButton", "CTkFrame", "CTkEntry", "CTkProgressBar"]:
        assert widget in j, f"Missing widget {widget}"
    # Validate that color-related properties for core widgets are present as lists
    color_props = {"fg_color", "hover_color", "border_color", "text_color", "text_color_disabled",
                   "top_fg_color", "progress_color"}
    for token, props in j.items():
        # Only validate color properties when they exist
        for fg_key, values in props.items():
            if fg_key in color_props:
                # Should be a list with at least one element
                assert isinstance(values, list), f"{token}.{fg_key} should be a list"
                assert len(values) >= 1, f"{token}.{fg_key} list should have at least one element"


def test_load_theme_writes_file_and_returns_true(tmp_path, monkeypatch):
    """load_theme should write a JSON file and return True."""
    monkeypatch.setattr(pathlib.Path, "home", lambda: tmp_path)
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    mgr.theme_dir = tmp_path / ".yt_downloader" / "themes"
    mgr.theme_dir.mkdir(parents=True, exist_ok=True)
    mgr._loaded_theme_id = None
    ok = mgr.load_theme("indigo")
    assert ok is True
    target = mgr.theme_dir / "indigo.json"
    assert target.exists()
    data = json.loads(target.read_text(encoding="utf-8"))
    # Indigo light is first element
    assert data["CTkButton"]["fg_color"][0] == "#5B4AE0"


def test_load_theme_unknown_returns_false(tmp_path, monkeypatch):
    """load_theme should return False for unknown theme_id."""
    monkeypatch.setattr(pathlib.Path, "home", lambda: tmp_path)
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    mgr.theme_dir = tmp_path / ".yt_downloader" / "themes"
    mgr.theme_dir.mkdir(parents=True, exist_ok=True)
    mgr._loaded_theme_id = None
    ok = mgr.load_theme("nonexistent")
    assert ok is False


def test_apply_theme_noop_when_already_loaded(tmp_path, monkeypatch):
    """apply_theme should be a no-op (return True) when theme already loaded."""
    monkeypatch.setattr(pathlib.Path, "home", lambda: tmp_path)
    mgr = tm.ThemeManager.__new__(tm.ThemeManager)
    mgr.theme_dir = tmp_path / ".yt_downloader" / "themes"
    mgr.theme_dir.mkdir(parents=True, exist_ok=True)
    mgr._loaded_theme_id = "indigo"
    ok = mgr.apply_theme("indigo")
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
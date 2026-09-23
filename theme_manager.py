"""
theme_manager.py

Preset theme system for YT-Downloader — Material You-inspired cool-indigo
palette with 6 named accents (indigo, teal, amber, rose, emerald, slate).
Each theme has light/dark JSON payloads compatible with CustomTkinter's
ThemeManager.load_theme(). Themes are persisted to ~/.yt_downloader/themes/.

The approach: each theme's JSON payload contains only the color overrides
we want (primary accent, etc.). When loaded, it merges with the built-in
blue theme so every CTk widget key gets a value — we never leave a widget
reading a bare dict that is missing keys like "border_color".
"""

from __future__ import annotations

import json
import logging
import pathlib
from typing import Optional

import customtkinter as ctk

logger = logging.getLogger("yt_downloader")


# ---------------------------------------------------------------------------
# The base blue theme is captured once on import by calling
# ThemeManager.load_theme("blue") and saved in _BASE_BLUE.  Every
# generated theme payload will deep-merge its overrides on top of this
# base so CTk widgets never hit a missing-key error.
# ---------------------------------------------------------------------------

_BASE_BLUE: dict[str, dict[str, list[str] | int]] | None = None

_COLOR_PROPS = {
    "fg_color",
    "hover_color",
    "border_color",
    "text_color",
    "text_color_disabled",
    "top_fg_color",
    "progress_color",
}


def _ensure_blue_loaded():
    global _BASE_BLUE
    if _BASE_BLUE is not None:
        return
    ctk.ThemeManager.load_theme("blue")
    _BASE_BLUE = ctk.ThemeManager.theme.copy()
    logger.debug("Built-in base blue theme captured, %d widget keys", len(_BASE_BLUE))


# ---------------------------------------------------------------------------
# 6 preset Material You–inspired palettes (light / dark). Each inner dict
# maps a CTk widget token → [light_value, dark_value].  Only the tokens
# we actively override are listed; the rest fall through to _BASE_BLUE.
# ---------------------------------------------------------------------------

BUILTIN: dict[str, dict[str, list[str] | int]] = {
    "indigo": {
        "CTk": {"fg_color": ["#F4F5F7", "#0E0E14"]},
        "CTkButton": {
            "fg_color": ["#5B4AE0", "#A9A6FF"],
            "hover_color": ["#36719F", "#6A66B2"],
        },
        "CTkFrame": {"fg_color": ["#FFFFFF", "#17171F"]},
        "CTkEntry": {"fg_color": ["#F9F9FA", "#2D2D37"]},
        "CTkProgressBar": {
            "fg_color": ["#ECEFF3", "#1F1F2B"],
            "progress_color": ["#5B4AE0", "#A9A6FF"],
        },
    },
    "teal": {
        "CTk": {"fg_color": ["#F0FDFa", "#0E0E14"]},
        "CTkButton": {
            "fg_color": ["#008393", "#4DD3D3"],
            "hover_color": ["#006b7a", "#2eaaa0"],
        },
        "CTkFrame": {"fg_color": ["#FFFFFF", "#17171F"]},
        "CTkEntry": {"fg_color": ["#F0FDFa", "#2D2D37"]},
        "CTkProgressBar": {
            "fg_color": ["#E6FFFA", "#1F1F2B"],
            "progress_color": ["#008393", "#4DD3D3"],
        },
    },
    "amber": {
        "CTk": {"fg_color": ["#FFFBEB", "#1E1E1E"]},
        "CTkButton": {
            "fg_color": ["#D38A00", "#FFB84D"],
            "hover_color": ["#A66600", "#CC9E3E"],
        },
        "CTkFrame": {"fg_color": ["#FFFFFF", "#1E1E1E"]},
        "CTkEntry": {"fg_color": ["#FFFBEB", "#32323C"]},
        "CTkProgressBar": {
            "fg_color": ["#FFFDAD", "#28282A"],
            "progress_color": ["#D38A00", "#FFB84D"],
        },
    },
    "rose": {
        "CTk": {"fg_color": ["#FDF2F8", "#1E1E1E"]},
        "CTkButton": {
            "fg_color": ["#D63384", "#FF8BB5"],
            "hover_color": ["#A81e5d", "#cc3366"],
        },
        "CTkFrame": {"fg_color": ["#FFFFFF", "#1E1E1E"]},
        "CTkEntry": {"fg_color": ["#FDF2F8", "#32323C"]},
        "CTkProgressBar": {
            "fg_color": ["#FDF2F8", "#28282A"],
            "progress_color": ["#D63384", "#FF8BB5"],
        },
    },
    "emerald": {
        "CTk": {"fg_color": ["#ECFDF5", "#0E0E14"]},
        "CTkButton": {
            "fg_color": ["#007F3D", "#3DCC7C"],
            "hover_color": ["#006532", "#2ab769"],
        },
        "CTkFrame": {"fg_color": ["#FFFFFF", "#17171F"]},
        "CTkEntry": {"fg_color": ["#ECFDF5", "#32323C"]},
        "CTkProgressBar": {
            "fg_color": ["#ECFDF5", "#1F1F2B"],
            "progress_color": ["#007F3D", "#3DCC7C"],
        },
    },
    "slate": {
        "CTk": {"fg_color": ["#F8FAFC", "#0E0E14"]},
        "CTkButton": {
            "fg_color": ["#52607D", "#9FB0D3"],
            "hover_color": ["#3e4e6b", "#5a7192"],
        },
        "CTkFrame": {"fg_color": ["#E2E8F0", "#17171F"]},
        "CTkEntry": {"fg_color": ["#F8FAFC", "#32323C"]},
        "CTkProgressBar": {
            "fg_color": ["#F1F5F9", "#1F1F2B"],
            "progress_color": ["#52607D", "#9FB0D3"],
        },
    },
}


class ThemeManager:
    """Manage preset themes and apply them to the running CustomTkinter app."""

    def __init__(self, settings_mgr):
        self.settings_mgr = settings_mgr
        self.theme_dir = pathlib.Path.home() / ".yt_downloader" / "themes"
        self.theme_dir.mkdir(parents=True, exist_ok=True)
        self._loaded_path: Optional[str] = None
        _ensure_blue_loaded()

    def available_themes(self) -> list[str]:
        return list(BUILTIN.keys())

    def available_modes(self) -> list[str]:
        return ["light", "dark"]

    def _deep_merge_overrides(self, custom_payload: dict[str, dict[str, list[str] | int]]) -> dict[str, dict[str, list[str] | int]]:
        """Merge custom payload on top of the built-in blue base."""
        if _BASE_BLUE is None:
            _ensure_blue_loaded()

        merged: dict[str, dict[str, list[str] | int]] = {}
        for token in _BASE_BLUE:
            merged[token] = {}
            for fg_key in _BASE_BLUE[token]:
                base_val = _BASE_BLUE[token][fg_key]
                if fg_key in _COLOR_PROPS:
                    val = base_val  # already a [light, dark] list
                    if token in custom_payload and fg_key in custom_payload[token]:
                        val = custom_payload[token][fg_key]
                else:
                    val = base_val  # scalar like int
                    if token in custom_payload and fg_key in custom_payload[token]:
                        val = custom_payload[token][fg_key]
                merged[token][fg_key] = val
        for token, props in custom_payload.items():
            if token not in merged:
                merged[token] = props
            else:
                for fg_key, val in props.items():
                    if fg_key not in merged[token]:
                        merged[token][fg_key] = val
        return merged

    def generate_theme_json(self, theme_id: str, mode: str = "light") -> dict:
        """Return the CTk JSON dict for theme_id and mode."""
        _ensure_blue_loaded()

        palette = BUILTIN.get(theme_id)
        if palette is None:
            raise ValueError(f"Unknown theme_id: {theme_id!r}")

        mode_idx = 0 if mode == "light" else 1
        payload: dict[str, dict[str, list[str] | int]] = {}
        for token, props in palette.items():
            payload[token] = {
                fg_key: [vals[mode_idx]] if fg_key in _COLOR_PROPS else vals
                for fg_key, vals in props.items()
            }
        return self._deep_merge_overrides(payload)

    def load_theme(self, theme_id: str, mode: str = "light") -> bool:
        """Write theme JSON to disk and load into CustomTkinter."""
        try:
            theme_json = self.generate_theme_json(theme_id, mode)
            target = self.theme_dir / f"{theme_id}-{mode}.json"
            with open(target, "w", encoding="utf-8") as f:
                json.dump(theme_json, f, indent=2, ensure_ascii=False)
            ctk.set_default_color_theme(str(target))
            self._loaded_path = str(target)
            logger.info(f"Theme '{theme_id} ({mode})' loaded from {target}")
            return True
        except Exception as exc:
            logger.error(f"Failed to load theme {theme_id} {mode}: {exc}")
            return False

    def apply_theme(self, theme_id: str, mode: str = "light") -> bool:
        """Switch running app to a different preset theme / mode."""
        if self._loaded_path and self._loaded_path.endswith(f"{theme_id}-{mode}.json"):
            return True
        return self.load_theme(theme_id, mode)


def auto_load_saved_theme(settings_mgr) -> bool:
    """Attempt to load the user's saved theme from settings."""
    theme_id = settings_mgr.get("theme_id", "indigo")
    mode = settings_mgr.get("theme_mode", "light")
    tm = ThemeManager(settings_mgr)
    ok = tm.load_theme(theme_id, mode)
    if ok:
        settings_mgr.save_settings({"theme_id": theme_id, "theme_mode": mode})
    return ok
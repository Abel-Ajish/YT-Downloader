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

The merged theme JSON contains for each property either:
   - a list of two elements [light_value, dark_value] if the property varies by appearance mode, or
   - a single value (string, int, etc.) if the property does not vary by appearance mode.

CTk, at render time, will use the first element of the list for light mode and the second
for dark mode. Properties that are single values are used as-is for both modes.
"""

from __future__ import annotations

import json
import logging
import os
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

_BASE_BLUE: dict[str, dict[str, list[str] | str | int]] | None = None

# Properties that are expected to vary by appearance mode and thus should be
# stored as [light, dark] lists in the theme JSON.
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
    base = ctk.ThemeManager.theme.copy()
    # Ensure that every color property in the base theme is a list of two elements
    # [light_value, dark_value]. If it's a scalar, duplicate it for both modes.
    for token in base:
        for prop in _COLOR_PROPS:
            if prop in base[token]:
                val = base[token][prop]
                if isinstance(val, list):
                    if len(val) == 2:
                        # Already a two-element list, leave as is
                        pass
                    else:
                        # Not two elements: duplicate the first element to make two
                        base[token][prop] = [val[0], val[0]]
                else:
                    # Scalar value: duplicate for both modes
                    base[token][prop] = [val, val]
    # Fix CTkLabel fg_color to be the same as CTk fg_color (window background) so it's a valid color
    if "CTkLabel" in base and "fg_color" in base["CTkLabel"] and "CTk" in base and "fg_color" in base["CTk"]:
        base["CTkLabel"]["fg_color"] = base["CTk"]["fg_color"]
    _BASE_BLUE = base
    logger.debug("Built-in base blue theme captured, %d widget keys", len(_BASE_BLUE))


# ---------------------------------------------------------------------------
# 6 preset Material You–inspired palettes (light / dark). Each inner dict
# maps a CTk widget token -> {prop: [light_value, dark_value]} or {prop: scalar_value}
# for properties that do not vary by mode. Only the tokens we actively override
# are listed; the rest fall through to _BASE_BLUE.
# ---------------------------------------------------------------------------

BUILTIN: dict[str, dict[str, dict[str, list[str]]]] = {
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


# ---------------------------------------------------------------------------
# ThemeManager — manages preset themes and applies them to the running app.
# ---------------------------------------------------------------------------

class ThemeManager:
    """Manage preset themes and apply them to the running CustomTkinter app."""

    def __init__(self, settings_mgr):
        self.settings_mgr = settings_mgr
        self.theme_dir = pathlib.Path.home() / ".yt_downloader" / "themes"
        self.theme_dir.mkdir(parents=True, exist_ok=True)
        self._loaded_theme_id: Optional[str] = None
        # Ensure _BASE_BLUE is available when a ThemeManager is constructed
        _ensure_blue_loaded()

    def available_themes(self) -> list[str]:
        """Return the 6 preset theme IDs."""
        return list(BUILTIN.keys())

    def available_modes(self) -> list[str]:
        return ["light", "dark"]

    def _deep_merge_overrides(self, custom_payload: dict[str, dict[str, list[str]]]) -> dict[str, dict[str, list[str] | str | int]]:
        """Merge custom payload on top of the built-in blue base.

        The result has every CTk widget key present.  For each property:
          - If the property value in custom_payload is a list of two elements, it replaces the base value.
          - If the property value in custom_payload is a scalar, it replaces the base value.
          - If the property is not in custom_payload, the base value is kept.
        The base value is guaranteed to be a list of two elements for color properties
        (see _ensure_blue_loaded) and may be a list of two or a scalar for other properties.
        """
        if _BASE_BLUE is None:
            _ensure_blue_loaded()

        merged: dict[str, dict[str, list[str] | str | int]] = {}
        for token in _BASE_BLUE:
            merged[token] = {}
            for prop, base_val in _BASE_BLUE[token].items():
                # Start with the base value
                val = base_val
                # If custom_payload has an override for this token and property, use it
                if token in custom_payload and prop in custom_payload[token]:
                    val = custom_payload[token][prop]
                merged[token][prop] = val
        # Also include any extra tokens the custom payload has that blue doesn't
        for token, props in custom_payload.items():
            if token not in merged:
                merged[token] = props
            else:
                for prop, val in props.items():
                    if prop not in merged[token]:
                        merged[token][prop] = val
        return merged

    def generate_theme_json(self, theme_id: str) -> dict:
        """Return the CTk JSON dict for *theme_id*.

        The dict has every CTk widget key present (merged with the built-in
        blue base), so ThemeManager.load_theme() never errors on a missing key.
        The JSON is suitable for loading via ctk.set_default_color_theme() and
        contains both light and dark values for properties that vary by mode.
        """
        _ensure_blue_loaded()

        palette = BUILTIN.get(theme_id)
        if palette is None:
            raise ValueError(f"Unknown theme_id: {theme_id!r}")

        # Build a payload dict with the values from our preset (lists of two for color properties)
        payload: dict[str, dict[str, list[str]]] = {}
        for token, props in palette.items():
            payload[token] = {
                prop: props[prop]  # list of two
                for prop in props.keys()
            }

        merged = self._deep_merge_overrides(payload)
        return merged

    def load_theme(self, theme_id: str) -> bool:
        """Write the theme JSON to disk and load it into CustomTkinter.

        Returns True on success, False if the theme_id is unknown.
        The generated JSON is deep-merged with the built-in blue theme so
        CTk widget keys that are not explicitly overridden still have values.
        The theme JSON contains both light and dark values for properties that
        vary by mode, so switching appearance mode does not require reloading
        the theme.
        """
        try:
            theme_json = self.generate_theme_json(theme_id)
            target = self.theme_dir / f"{theme_id}.json"
            with open(target, "w", encoding="utf-8") as f:
                json.dump(theme_json, f, indent=2, ensure_ascii=False)
            ctk.set_default_color_theme(str(target))
            self._loaded_theme_id = theme_id
            logger.info(f"Theme '{theme_id}' loaded from {target}")
            return True
        except Exception as exc:
            logger.error(f"Failed to load theme {theme_id}: {exc}")
            return False

    def apply_theme(self, theme_id: str) -> bool:
        """Switch the running app to a different preset theme.

        If the requested theme is already loaded, this is a no-op and returns True.
        Otherwise generates + writes + loads the new theme and returns True.
        """
        # If already on this theme, skip
        if self._loaded_theme_id == theme_id:
            logger.debug(f"Already on theme '{theme_id}' — no re-apply needed")
            return True
        return self.load_theme(theme_id)


def auto_load_saved_theme(settings_mgr) -> bool:
    """Attempt to load the user's saved theme from settings; return True if applied."""
    theme_id = settings_mgr.get("theme_id", "indigo")
    mode = settings_mgr.get("theme_mode", "light")
    tm = ThemeManager(settings_mgr)
    ok = tm.load_theme(theme_id)
    if ok:
        # Set the appearance mode separately
        ctk.set_appearance_mode(mode)
        settings_mgr.save_settings({
            "theme_id": theme_id,
            "theme_mode": mode,
        })
    return ok
"""
theme_manager.py

Preset theme system for YT-Downloader — Material You-inspired cool-indigo
palette with 6 named accents (indigo, teal, amber, rose, emerald, slate).
Each theme has light/dark JSON payloads compatible with CustomTkinter's
ThemeManager.load_theme(). Themes are persisted to ~/.yt_downloader/themes/.

Usage:
    from theme_manager import ThemeManager
    tm = ThemeManager(settings_mgr)
    tm.load_theme('indigo', 'light')   # writes JSON + loads into CTk
    tm.apply_theme('teal', 'dark')     # runtime switch
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
from typing import Optional

import customtkinter as ctk

logger = logging.getLogger("yt_downloader") if "logging" in dir() else None


# ---------------------------------------------------------------------------
# 6 preset Material You–inspired palettes (light / dark). Each dict maps
# CustomTkinter token names → list of 2 values [light, dark] that the
# built-in ThemeManager knows how to render.  The values here are the
# *primary* accent only; CTk handles surface/background from its own
# defaults unless we override them.
# ---------------------------------------------------------------------------

BUILTIN: dict[str, dict[str, list[str]]] = {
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

    # ------------------------------------------------------------------
    #  Constructor
    # ------------------------------------------------------------------
    def __init__(self, settings_mgr: "SettingsManager"):
        self.settings_mgr = settings_mgr
        self.theme_dir = pathlib.Path.home() / ".yt_downloader" / "themes"
        self.theme_dir.mkdir(parents=True, exist_ok=True)
        self._loaded_path: Optional[str] = None

    # ------------------------------------------------------------------
    #  Public API
    # ------------------------------------------------------------------

    def available_themes(self) -> list[str]:
        """Return the 6 preset theme IDs."""
        return list(BUILTIN.keys())

    def available_modes(self) -> list[str]:
        return ["light", "dark"]

    def generate_theme_json(self, theme_id: str, mode: str = "light") -> dict:
        """Return the CTk JSON dict for *theme_id* and *mode*.

        The dict has the same shape as a CustomTkinter built-in theme JSON
        (token → [light_value, dark_value]).  Caller may pass this straight
        to json.dump() or write it manually.
        """
        palette = BUILTIN.get(theme_id)
        if palette is None:
            raise ValueError(f"Unknown theme_id: {theme_id!r}")

        # Deep-merge light/dark values: CTk theme JSON maps each token to
        # a list [light, dark].  We already have that, so just return the
        # slice for the requested mode.
        mode_idx = 0 if mode == "light" else 1
        # The dict we stored has lists; extract the right-indexed value for
        # the token-level values, but we need to *return a dict* that mimics
        # the CTk schema.  The simplest correct approach: return the
        # per-token lists where each element is the right-mode value.
        result = {}
        for token, color_pair in palette.items():
            # color_pair is [light_values, dark_values]? Actually each inner
            # dict maps token → [light, dark].  So:
            light_dark_pair = color_pair  # e.g. ["#F4F5F7", "#0E0E14"]
            # We want just the mode's value.  Since the pair is [light, dark]:
            result[token] = [light_dark_pair[mode_idx]]
        return result

    def load_theme(self, theme_id: str, mode: str = "light") -> bool:
        """Write the theme JSON to disk and load it into CustomTkinter.

        Returns True on success, False if the theme_id is unknown.
        """
        try:
            theme_json = self.generate_theme_json(theme_id, mode)
            # Write to persistent location
            target = self.theme_dir / f"{theme_id}-{mode}.json"
            with open(target, "w", encoding="utf-8") as f:
                json.dump(theme_json, f, indent=2, ensure_ascii=False)
            # Load into CTk
            ctk.set_default_color_theme(str(target))
            self._loaded_path = str(target)
            logger.info(f"Theme '{theme_id} ({mode})' loaded from {target}")
            return True
        except Exception as exc:
            logger.error(f"Failed to load theme {theme_id} {mode}: {exc}")
            return False

    def apply_theme(self, theme_id: str, mode: str = "light") -> bool:
        """Switch the running app to a different preset theme / mode.

        If the requested theme is already loaded, this is a no-op and returns True.
        Otherwise writes + loads the new theme and returns True.
        """
        # If already on this theme+mode, skip
        if self._loaded_path and self._loaded_path.endswith(f"{theme_id}-{mode}.json"):
            logger.debug(f"Already on theme '{theme_id} ({mode})' — no re-apply needed")
            return True
        return self.load_theme(theme_id, mode)


# ---------------------------------------------------------------------------
#  Module-level convenience: auto-load the user's saved preference at start
# ---------------------------------------------------------------------------

def auto_load_saved_theme(settings_mgr: "SettingsManager") -> bool:
    """Attempt to load the user's saved theme from settings; return True if applied."""
    theme_id = settings_mgr.get("theme_id", "indigo")
    mode = settings_mgr.get("theme_mode", "light")
    tm = ThemeManager(settings_mgr)
    ok = tm.load_theme(theme_id, mode)
    if ok:
        settings_mgr.save_settings({
            "theme_id": theme_id,
            "theme_mode": mode,
        })
    return ok
# -*- mode: python ; coding: utf-8 -*-
import os
import sys

project_root = os.path.dirname(os.path.abspath(SPEC))
for _asset_dir in ('_tcl_data', '_tk_data'):
    _asset_path = os.path.join(project_root, 'build-assets', _asset_dir)
    if not os.path.isdir(_asset_path) or not os.listdir(_asset_path):
        raise SystemExit("Missing Tcl/Tk build assets. Run: python scripts/prepare_build_assets.py")

import customtkinter

block_cipher = None

ctk_path = os.path.dirname(customtkinter.__file__)
tcltk_data = [
    (os.path.join(project_root, 'build-assets', '_tcl_data'), '_tcl_data'),
    (os.path.join(project_root, 'build-assets', '_tk_data'), '_tk_data'),
]
base_prefix = sys.base_prefix
tcl_binaries = [
    (os.path.join(base_prefix, 'DLLs', 'tcl90.dll'), '.'),
    (os.path.join(base_prefix, 'DLLs', 'tcl9tk90.dll'), '.'),
    (os.path.join(base_prefix, 'DLLs', '_tkinter.pyd'), '.'),
]


a = Analysis(
    ['download.pyw'],
    pathex=[],
    binaries=tcl_binaries,
    datas=[
        (ctk_path, 'customtkinter'),
        ('dependency_manager.py', '.'),
        ('logger_config.py', '.'),
        ('settings_manager.py', '.'),
        ('updater.py', '.'),
        *tcltk_data,
    ],
    hiddenimports=['yt_dlp', 'dependency_manager'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='YT-Downloader',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'] if os.path.exists('icon.ico') else None,
)

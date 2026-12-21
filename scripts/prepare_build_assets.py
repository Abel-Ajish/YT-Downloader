"""Prepare build-assets/_tcl_data and _tk_data for the PyInstaller specs.

The .spec files bundle the current interpreter's Tcl/Tk script libraries
under those names. Those files come from the local Python installation
(they differ per Python version and are gitignored), so generate them
before building:

    python scripts/prepare_build_assets.py [--force]

Handles both layouts seen in CPython Windows installs: the zip archives
(``libtcl*.zip`` / ``libtk*.zip``, Python >= 3.13) and the plain
``tcl8.6`` / ``tk8.6`` directories (older versions).
"""
import shutil
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "build-assets"


def _already_prepared(dest: Path) -> bool:
    return dest.is_dir() and any(dest.iterdir())


def _from_zip(zip_path: Path, dest: Path) -> int:
    """Extract a libtcl/libtk zip, stripping its top-level folder."""
    count = 0
    with zipfile.ZipFile(zip_path) as archive:
        for name in archive.namelist():
            parts = name.split("/", 1)
            if len(parts) != 2 or not parts[1]:
                continue
            target = dest / parts[1]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(name))
            count += 1
    return count


def _from_dir(source: Path, dest: Path) -> int:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest)
    return len([p for p in dest.rglob("*") if p.is_file()])


def prepare(force: bool = False) -> int:
    tcl_dir = Path(sys.base_prefix) / "tcl"
    if not tcl_dir.is_dir():
        print(f"Error: Tcl directory not found at {tcl_dir}", file=sys.stderr)
        return 1

    plan = [
        ("libtcl*.zip", "tcl", "_tcl_data"),
        ("libtk*.zip", "tk", "_tk_data"),
    ]
    for zip_pattern, dir_prefix, dest_name in plan:
        dest = OUT_DIR / dest_name
        if _already_prepared(dest) and not force:
            print(f"OK {dest_name} already prepared (use --force to rebuild)")
            continue

        zips = sorted(tcl_dir.glob(zip_pattern))
        if zips:
            count = _from_zip(zips[0], dest)
            print(f"OK {dest_name}: extracted {count} files from {zips[0].name}")
            continue

        dirs = sorted(
            p for p in tcl_dir.glob(f"{dir_prefix}*")
            if p.is_dir() and p.name.lower().startswith(dir_prefix)
        )
        if dirs:
            count = _from_dir(dirs[0], dest)
            print(f"OK {dest_name}: copied {count} files from {dirs[0].name}")
            continue

        print(f"Error: no {zip_pattern} archive or {dir_prefix}* directory "
              f"found in {tcl_dir}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(prepare(force="--force" in sys.argv))

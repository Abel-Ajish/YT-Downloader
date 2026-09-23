import customtkinter as ctk
import json
import pathlib

orig = pathlib.Path(ctk.__file__).parent.parent.parent
print("CTk root:", orig)
themes_dir = orig / "assets" / "themes"
print("Themes dir exists:", themes_dir.exists())

if themes_dir.exists():
    for f in sorted(themes_dir.glob("*.json")):
        print(f"--- {f.name} ---")
        d = json.loads(f.read_text())
        for k in ["CTk", "CTkButton", "CTkFrame", "CTkEntry", "CTkProgressBar"]:
            if k in d:
                print(f"  {k}: {list(d[k].keys())}")
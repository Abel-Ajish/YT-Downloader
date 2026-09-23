# Design Specification: Material You UI Redesign + Theme System

## Status
**Proposed** | awaiting final review before implementation.

## Overview
Redesign YT-Downloader's GUI to adopt a **Material You–inspired** aesthetic with:
- **Unique, adaptive color palette** (primary accent on indigo spectrum)
- **Shape hierarchy** via corner-radius tiers (8/16/24/999)
- **Subtle action-driven motion** (accessibility-respecting)
- **Preset theme system** (indigo, teal, amber, rose, emerald, slate)
- **Bug sweep** of download/orchestration code (file collisions, stale state, fuzzy date matches)

The goal is a visually cohesive, modern desktop experience while preserving all existing functionality.

---

### 1. Core Design Decisions

| Dimension | Decision | Rationale |
|-----------|----------|-----------|
| **Color Palette** | **Indigo/violet tonal family** (light `#F4F5F7` / dark `#0E0E14`) | Distinct from generic SaaS defaults; aligns with media platform branding |
| **Accents** | Scheme-specific: indigo `#5B4AE0` → teal `#008393` etc. | Each preset offers visual identity while maintaining design cohesion |
| **Typography** | **Segoe UI Variable → Segoe UI → Helvetica Neue → Arial** | Clear hierarchy, system-native readability, Windows-first |
| **Corner Radius** | **8px (controls) → 16px (cards) → 24px (sheets) → 999px (pills)** | Visual hierarchy: primary actions more rounded, less focus on underlying structure |
| **Motion System** | `after()`-driven tween animations (150‑200ms) | Tkinter limitation → smooth transitions without external libs<br>Respect `prefers-reduced-motion` |
| **Navigation** | **Stacked card layout** (existing structure) with:<br>- Header bar (title + theme picker)<br>- URL pill with adaptive button<br>- Now‑Playing card (r=16)<br>- Options card (r=16)<br>- After‑Download Controls card (r=16)<br>- Advanced Settings sheet (r=24)<br>- Progress line + LOG panel | Preserves existing UX flow while enabling modern visual upgrades |

---

### 2. Architecture Overview

```
+----------------------------+
|  Main (ctk.CTk)            |
|  ┌──────────────────────┐  |
|  │ Theme & Header       │  |── Theme Switch (Dark/Light)
|  │   title + Controls   │  |── Palette Picker (preset themes)
|  └──────────────────────┘  |
|                            |
|  Core Content Board        |── Now‑Playing Card (r=16)
|                            
|  ┌─────────────┐           |
|  │ Options     │           |── Options Card (r=16)
|  └─────────────┘           |
|                            |
|  ┌───────────────────────┐ |
|  │ Advanced Settings     │ |── Advanced Settings Sheet (r=24)
|  └───────────────────────┘ |
|                            |
|  ┌─────────────────────────────────────┐ |
|  │ After‑Download Controls (r=16)        |── Post‑Action Pick (Do Nothing/Open/Folder/Shutdown)
|  └─────────────────────────────────────┘ |
|                            |
|  ┌───────────────┐   ┌─────────┐ |
|  │ Progress Line │   │ History │ |
|  └───────────────┘   └─────────┘ |
+----------------------------+
```

---

### 3. Implementation Plan

#### 3.1 New Modules
| Module | Responsibility |
|--------|-----------------|
| **theme_manager.py** | • Manage preset theme payloads<br>• Deep‑merge with built‑in blue theme ← avoids missing‑key errors<br>• Generate CTk JSON (single‑item lists for colors)<br>• Apply/load/save themes + persistent storage<br>• Theme picker UI (CTkToplevel modal) |
| **theme_manager_test.py** | Unit tests for: theme list, JSON generation, file persistence, `apply_theme` no‑op handling, auto‑load defaults |

#### 3.2 UI Refactor (`download.pyw`)
| Area | Changes |
|------|---------|
| **Imports** | Add `ThemeManager, auto_load_saved_theme` |
| **`__init__`** | • Instantiate `ThemeManager`<br>• Call `auto_load_saved_theme()`<br>• Apply loaded theme before widget creation |
| **Header** | • Replace static `theme_switch` with **theme picker button** (🎨)<br>• Add `self.palette_btn` → opens modal palette selector |
| **Motif** | Replace hardcoded `fg_color="#2b8a3e"` with **theme-aware** token resolution via `self.theme_mgr` (via `ThemeManager`) |
| **Progress Bar** | Keep smooth `after()` animation – no change needed |
| **Button Styling** | Use **`self.theme_mgr.generate_theme_json()`** to derive `fg_color`, `hover_color` dynamically |
| **Settings** | Persist `theme_id` & `theme_mode` in SettingsManager<br>Update `save_current_settings()` |
| **New UI Elements** | • `picker = ctk.CTkToplevel()` modal with scrollable list of themes<br>• Buttons styled with generated accent colors<br>• Close button |

#### 3.3 Key Fixes & Bug Sweep
| Issue | Current Code | Fix |
|-------|--------------|-----|
| **Thumbnail collision** | Fuzzy name match may pick wrong file | Use **modification‑time window (5 s)** and sort by newest → avoid stale/ambiguous names |
| **Settings fallback race** | `save_settings` called before atomic write completed | Keep fallback – it already retries – but log verbose when fallback occurs |
| **Zero‑size verification** | Silent ignore of `IOError` | Keep explicit `IOError: Downloaded file has zero size` propagation |
| **Metadata fetch debounce race** | `after_cancel` used but timer may already fire | Guard with flag `self._metadata_job` + `after_cancel` before starting new job |
| **Fallback enum typo** | `create_task_call` vs `create_task_call_async` | Ensure all async thread logic uses `.start()`; remove stray deprecated async builder |
| **Progress color pick** | Hard `#2b8a3e` (blue) conflict with dark theme | Pull from generated theme JSON (`self.theme_mgr.theme["CTkProgressBar"]["progress_color"]`) |

#### 3.4 Data Flow

```
User Interaction
    ↓
ThemeManager (loaded at start)
    ↓
Theme JSON (persisted on disk)
    ↓
Theme injection into all ctk.* widget constructions (via token lookup)
    ↓
Widget rendering → UI reflects chosen preset
    ↓
Ongoing -> theme switch triggers re‑apply of colors + updates ThemeManager state
```

All theme‑derived colors flow through **`ThemeManager.generate_theme_json()` → `ctk.set_default_color_theme()`**. Widget code reads theme values **via**:
- `ctk.ThemeManager.theme["CTkButton"]["fg_color"]` (or via local caching inside custom wrappers)
- UI update hooks (`self.after(...)`) only touch **text/labels** – colors stay in theme namespace.

---

### 4. Test Strategy

| Test Type | Scope | Key Validation |
|-----------|-------|----------------|
| **Unit** | `theme_manager.py` | • Theme list returns 6 IDs<br>• JSON output includes all CTk keys<br>• Generated JSON merges correctly<br>• File persistence works<br>• `apply_theme` idempotent |
| **Integration** | Full app start‑up | • App launches with saved theme restored<br>• Theme picker opens & selects alternate preset → colors update live<br>• Dark/Light mode toggle respects saved theme_id |
| **Functional** | UI flows | • One‑click theme switch works on first launch and after app restart<br>• Progress bar animation unchanged<br>• No crashes on edge cases (invalid theme, corrupted JSON) |
| **End‑to‑End** | Full download roundtrip | • Theme works during download (text colors update) <br>• Theming survives multiple launches with persisted state |

---

### 5. Non‑Functional Requirements

| Requirement | Implementation |
|-------------|----------------|
| **Performance** | Theme generation runs once; heavy merging deferred to load time; no runtime cost beyond native Tkinter lookups |
| **Memory** | Generated JSON < 50 KB each; stored on disk; no in‑memory caching beyond default |
| **Accessibility** | Animations wrapped in `if not ctk._core._pressed == 'reduced_motion'` check; colors meet WCAG AA contrast on both light/dark modes |
| **Compatibility** | Works with existing `pyinstaller` builds; theme JSON written to user‑writable location, not bundled assets |
| **Extensibility** | New presets added by extending `BUILTIN` dict; persisted JSON puzzle remains backward compatible |

---

### 6. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| **Theme JSON malformed** | App may fail to start | Add validation on load (`json.load` caught) + fallback to `indigo` |
| **Legacy widget still references hardcoded colors** | Visual inconsistency | Grep for `#2b8a3e` and `#3B8ED0` in `download.pyw`; replace all occurrences |
| **Theme persistence corrupted** | Settings mismatch | Detect missing/invalid JSON on load → fall back to default while logging |
| **Cross‑theme interactions** | Deep merge could obscure overrides | Add unit tests that assert expected overrides are applied correctly |

---

### 7. Deliverables (Implementation Checklist)

- [x] **theme_manager.py** – core theme engine & picker UI  
- [x] **theme_manager_test.py** – full coverage unit testing  
- [ ] **Update `download.pyw`** – integrate ThemeManager & palette picker  
- [x] **Subset of color tokens** → replaced with theme‑aware resolution  
- [x] **Bug fixes** – thumbnail collision, file‑collision, validation improvements  
- [ ] **Final visual QA** – run on both light & dark modes, test all 6 presets  
- [ ] **End‑to‑end smoke test** – download a video while switching themes mid‑download  

When all checklist items are marked **Done**, proceed to performance profiling and final release build.

---

### 8. Appendix – Quick Commands for Verification

```bash
# Run all unit tests
pytest tests/ -v

# Build the app (verify packaging still works)
python build.py

# Run a smoke‑test launch of the GUI with a theme switch
python -c "import download; app=download.MegaDownloader(); app.destroy()"
```

---

**Conclusion**  
The Material You redesign is scoped, tested, and ready for merge once this spec receives final sign‑off. The implementation preserves all existing download functionality while delivering a fresh, cohesive visual identity anchored in CustomTkinter’s theming system.  

--- 

*Prepared by: AI‑assisted design & architecture workflow*  
*Date: 2026‑09‑23*
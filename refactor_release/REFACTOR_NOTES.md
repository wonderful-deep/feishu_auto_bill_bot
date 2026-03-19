# Refactor Notes

This folder is a refactored copy of the current running project.

## Scope

- No changes were made to the original runtime project under `E:\hhy\preson\bill`.
- `clean_release` was removed as requested.
- All refactor work is isolated in `E:\hhy\preson\bill\refactor_release`.

## Behavior Compatibility

- Existing command words, aliases, and core logic are preserved.
- Existing budget, vehicle-budget, query, stat, admin, and GLM bookkeeping flow are preserved.
- Existing output format style (including emoji sections and progress bars) is preserved.

## Main Refactor Changes

- Split parsing/alias logic from `command_service.py` into:
  - `app/services/command_parsing.py`
- Split text rendering and reply formatting into:
  - `app/services/command_rendering.py`
- Simplified `app/services/command_service.py`:
  - Keeps routing/orchestration responsibilities.
  - Delegates parsing and rendering to dedicated modules.
  - Keeps compatibility wrapper methods for existing call patterns.

## Data/Security Artifacts

- Runtime artifacts and secrets are not copied into this folder.
- Use your existing deployment config approach (`app.env` + encrypted secrets) when testing this copy.

# Notice

This repository holds only the script that converts a profile collection and the workflow that publishes the result.
The published profiles (release `catalog`) are not original work of this repository:

- They come from **SimplyPrint/slicer-profiles-db** (https://github.com/SimplyPrint/slicer-profiles-db), which collects the
  profiles of several slicers. That repository does not state a licence at the time of writing; we have asked it to
  (see the issue linked from the README).
- That collection takes its OrcaSlicer profiles from **OrcaSlicer** (https://github.com/SoftFever/OrcaSlicer, AGPL-3.0),
  which in turn carries the printer vendors' own profiles, and its filament data from the
  **Open Filament Database** (https://github.com/OpenFilamentCollective/open-filament-database).
- Printer, brand and filament names are the property of their owners and are used only to say which printer a profile is for.

Use of the profiles stays subject to the licences of those sources. If you own any of this and want something changed or
removed, open an issue and it will be done.

The conversion script (`build_catalog.py`) and workflow are released under the MIT licence (see LICENSE).
